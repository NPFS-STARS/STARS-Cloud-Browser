import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import install_steps as steps
import install_preflight as pre
import release_guard as guard


class InstallStages(TestCase):
    tag = "stars-cloud-browser:0.9.1-rc1-local"
    image = "sha256:" + "a" * 64
    plan = str(steps.APPROVALS / "example.json")

    def args(self, *args):
        return steps.parser().parse_args(args)

    def test_healthy_preparation_never_applies(self):
        cmds = steps.commands(self.args("healthy-prepare", "--tag", self.tag, "--image-id", self.image))
        self.assertEqual([x[4] for x in cmds], ["prepare-only"])
        self.assertTrue(all("cutover" not in x and "upgrade" not in x for x in cmds))

    def test_draft_explicit_baseline(self):
        argv = steps.commands(self.args("offline-draft", "--baseline", "absent", "--tag", self.tag,
                                        "--image-id", self.image, "--checkpoint-id", "reviewed", "--plan", self.plan))
        self.assertEqual(len(argv), 1)
        self.assertEqual(argv[0][4], "draft")
        self.assertIn("absent", argv[0])

    def test_preparation_stops_at_first_failure(self):
        called = []
        def run(argv, **kwargs):
            called.append(argv)
            return SimpleNamespace(returncode=2)
        self.assertEqual(steps.run_commands([["test"], ["accept"]], run), 2)
        self.assertEqual(called, [["test"]])

    def test_no_stage_chaining(self):
        for name, expected in (("offline-stage", "stage"), ("offline-activate", "activate"),
                               ("healthy-cutover", "cutover"), ("observe-running", "observe-running")):
            result = steps.commands(self.args(name, "--plan", self.plan))
            self.assertEqual(len(result), 1)
            self.assertEqual(result[0][4], expected)

    def test_invalid_identity(self):
        with self.assertRaises(ValueError):
            steps.identity("latest", self.image)
        with self.assertRaises(ValueError):
            steps.identity(self.tag, "sha256:123")

    def test_invalid_plan_location(self):
        for name in ("/tmp/example.json", str(steps.APPROVALS / ".." / "x.json"), "example.json"):
            with self.assertRaises(ValueError):
                steps.plan_path(name)

    def test_finalization_requires_distinct_review_input(self):
        a = self.args("finalize-running", "--plan", self.plan, "--review", str(steps.APPROVALS / "review.json"))
        argv = steps.commands(a)
        self.assertEqual(len(argv), 1)
        self.assertIn("--review", argv[0])

    def test_same_closeout_review_rejected(self):
        a = self.args("finalize-running", "--plan", self.plan, "--review", self.plan)
        with self.assertRaises(ValueError):
            steps.commands(a)

    def test_prepare_only_never_activates(self):
        with patch.object(guard.os.path, "lexists", return_value=False), \
             patch.object(guard, "smoke") as smoke, \
             patch.object(guard, "runtime_acceptance") as accept, \
             patch.object(guard, "prepare_draft") as draft, \
             patch.object(guard, "cutover") as cutover:
            guard.prepare_only("0.9.1-rc1", self.image)
            smoke.assert_called_once_with(self.tag, self.image)
            accept.assert_called_once_with(self.tag, self.image)
            draft.assert_called_once_with("0.9.1-rc1", self.tag, self.image)
            cutover.assert_not_called()

    def test_prepare_only_existing_plan_fails_closed(self):
        with patch.object(guard.os.path, "lexists", side_effect=[False, True]), \
             patch.object(guard, "smoke") as smoke:
            with self.assertRaises(guard.Stop):
                guard.prepare_only("0.9.1-rc1", self.image)
            smoke.assert_not_called()

    def test_prepare_only_failed_acceptance_never_drafts(self):
        with patch.object(guard.os.path, "lexists", return_value=False), \
             patch.object(guard, "smoke"), \
             patch.object(guard, "runtime_acceptance", side_effect=guard.Stop("blocked")), \
             patch.object(guard, "prepare_draft") as draft:
            with self.assertRaises(guard.Stop):
                guard.prepare_only("0.9.1-rc1", self.image)
            draft.assert_not_called()

    @patch.object(pre.bundle, "verify")
    @patch.object(pre.bundle, "digest", return_value="b" * 64)
    def test_wrong_outer_pin_stops_before_bundle_verify(self, digest, verify):
        with self.assertRaises(ValueError):
            pre.verify_bundle(Path("/not-used"), "0.9.1-rc1", "a" * 40, "1", self.image, "c" * 64)
        verify.assert_not_called()

    @patch.object(pre.bundle, "verify", return_value={"release_eligible": False})
    @patch.object(pre.bundle, "digest", side_effect=["b" * 64, "c" * 64])
    def test_changed_outer_pin_stops(self, digest, verify):
        with self.assertRaises(ValueError):
            pre.verify_bundle(Path("/not-used"), "0.9.1-rc1", "a" * 40, "1", self.image, "b" * 64)

    @patch.object(pre.bundle, "verify", return_value={"release_eligible": False})
    @patch.object(pre.bundle, "digest", return_value="b" * 64)
    def test_bundle_never_grants_approval(self, digest, verify):
        result = pre.verify_bundle(Path("/not-used"), "0.9.1-rc1", "a" * 40, "1", self.image, "b" * 64)
        self.assertFalse(result["release_eligible"])


if __name__ == "__main__":
    main()
