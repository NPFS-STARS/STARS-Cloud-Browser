import sys
from pathlib import Path
from unittest import TestCase, main
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import install_readiness as r
import install_preflight as pre
import install_steps as steps


class Readiness(TestCase):
    def test_empty(self):
        self.assertEqual(r.baseline(set(), set(), set()), "absent")

    def test_pending_journal_wins(self):
        self.assertEqual(r.baseline(set(), set(), set(), pending=True), "interrupted")

    def test_orphaned_volume_not_fresh(self):
        self.assertEqual(r.baseline(set(), r.VOLUMES, set()), "partial")

    def test_healthy_and_stopped(self):
        args = ({r.NAME}, r.VOLUMES, {r.NETWORK})
        self.assertEqual(r.baseline(*args, {"Running": True, "Health": {"Status": "healthy"}}), "healthy")
        self.assertEqual(r.baseline(*args, {"Running": False, "Status": "exited"}), "stopped")

    def test_unhealthy_never_healthy(self):
        args = ({r.NAME}, r.VOLUMES, {r.NETWORK})
        self.assertEqual(r.baseline(*args, {"Running": True}), "attention")
        self.assertEqual(r.baseline(*args, {"Running": True, "Paused": True, "Health": {"Status": "healthy"}}), "attention")

    def test_failed_listing_is_not_empty(self):
        def fail(*a):
            raise OSError("failed")
        with self.assertRaises(OSError):
            r.inventory(fail)

    def test_unlabelled_named_resources_detected(self):
        def query(*a):
            if a[:2] == ("volume", "ls") and "--filter" not in a:
                return next(iter(r.VOLUMES)) + "\n"
            return ""
        names, volumes, nets, state = r.inventory(query)
        self.assertEqual(r.baseline(names, volumes, nets, state), "partial")

    def test_missing_docker_stops(self):
        with patch.object(r.shutil, "which", return_value=None), patch.object(r, "file_report", return_value={}), patch.object(r.os.path, "lexists", return_value=False), patch.object(r, "docker_query") as q:
            self.assertEqual(r.assessment()["baseline"], "unknown")
            q.assert_not_called()

    def test_separate_docker_storage_checked(self):
        info = {"NCPU": 2, "MemTotal": 4 * pre.GIB, "DockerRootDir": "/var/lib/docker",
                "SecurityOptions": ["name=apparmor", "name=seccomp,profile=builtin"]}
        with self.assertRaises(ValueError):
            pre.host_report(info, lambda p: 8 * pre.GIB if p == "/" else 2 * pre.GIB, 3000000)

    def test_small_cpu_is_recovery_review(self):
        info = {"NCPU": 1, "MemTotal": 4 * pre.GIB, "DockerRootDir": "/var/lib/docker",
                "SecurityOptions": ["name=apparmor", "name=seccomp,profile=builtin"]}
        result = pre.host_report(info, lambda p: 10 * pre.GIB, 3000000)
        self.assertTrue(result["recovery_cpu_review_required"])
        self.assertFalse(result["release_eligible"])

    def test_memory_pressure_review(self):
        info = {"NCPU": 2, "MemTotal": 4 * pre.GIB, "DockerRootDir": "/var/lib/docker",
                "SecurityOptions": ["name=apparmor", "name=seccomp,profile=builtin"]}
        self.assertTrue(pre.host_report(info, lambda p: 10 * pre.GIB, 1000)["capacity_review_required"])

    def test_no_confinement_no_preflight(self):
        with self.assertRaises(ValueError):
            pre.host_report({"NCPU": 2, "MemTotal": 4 * pre.GIB, "DockerRootDir": "/var/lib/docker",
                             "SecurityOptions": []}, lambda p: 10 * pre.GIB, 3000000)

    def test_offline_preparation_uses_one_existing_accept_preflight(self):
        args = steps.parser().parse_args(["offline-prepare", "--plan", str(steps.APPROVALS / "draft.json")])
        self.assertEqual([x[4] for x in steps.commands(args)], ["accept"])

    def test_migration_options_explicit_and_stopped_only(self):
        common = ["offline-draft", "--tag", "stars-cloud-browser:0.9.1-rc1-local",
                  "--image-id", "sha256:"+"a"*64, "--checkpoint-id", "reviewed",
                  "--plan", str(steps.APPROVALS / "draft.json"), "--legacy-passkey-volume"]
        with self.assertRaises(ValueError):
            steps.commands(steps.parser().parse_args(common + ["--baseline", "absent"]))
        self.assertIn("--legacy-passkey-volume", steps.commands(steps.parser().parse_args(common + ["--baseline", "stopped"]))[0])

    def local_image(self):
        return {"Id": "sha256:" + "a"*64, "RepoTags": ["stars-cloud-browser:0.9.1-rc1-local"],
                "Config": {"User": "10001:10001", "Labels": {"org.opencontainers.image.revision": "b"*40}}}

    def test_local_image_no_approval(self):
        info = self.local_image()
        result = pre.local_image_report(info, "0.9.1-rc1", "b"*40, info["Id"])
        self.assertFalse(result["release_eligible"])
        self.assertEqual(result["runtime_acceptance"], "NOT_TESTED")

    def test_local_image_wrong_identity_stops(self):
        info = self.local_image()
        with self.assertRaises(ValueError):
            pre.local_image_report(info, "0.9.1-rc1", "c"*40, info["Id"])
        with self.assertRaises(ValueError):
            pre.local_image_report(info, "0.9.1-rc1", "b"*40, "sha256:"+"c"*64)

    def test_local_image_wrong_tag_or_privilege_stops(self):
        info = self.local_image()
        with self.assertRaises(ValueError):
            pre.local_image_report(info, "0.9.1-rc2", "b"*40, info["Id"])
        info["Config"]["User"] = "0"
        with self.assertRaises(ValueError):
            pre.local_image_report(info, "0.9.1-rc1", "b"*40, info["Id"])


if __name__ == "__main__":
    main()
