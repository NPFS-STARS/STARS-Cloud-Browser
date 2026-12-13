import hashlib,sys,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import install_host as h

class HostTests(unittest.TestCase):
    def test_supported(self):
        self.assertTrue(h.supported(h.BASELINE,"amd64"))
        self.assertFalse(h.supported(h.BASELINE,"arm64"))
    def test_installed(self):
        self.assertEqual(h.installed_version("install ok installed\t29.1.3"),"29.1.3")
        self.assertIsNone(h.installed_version("install ok unpacked\t29.1.3"))
    def test_candidate(self):
        self.assertEqual(h.candidate_version("  Candidate: 2.40.3-1ubuntu1\n"),"2.40.3-1ubuntu1")
        self.assertIsNone(h.candidate_version("  Candidate: (none)\n"))
    def test_only_missing(self):
        p=h.package_plan({"python3":"3.14.0"},{"docker.io":"29.1.3"},[],[])
        self.assertIn("docker.io=29.1.3",p["simulation"])
        self.assertNotIn("python3",p["simulation"])
        self.assertIn("--simulate",p["simulation"])
        self.assertIn("--no-remove",p["simulation"])
    def test_all_present(self):
        self.assertEqual(h.package_plan({}, {}, [], [])["status"],"ALREADY_PRESENT")
    def test_missing_metadata(self):
        self.assertIsNone(h.package_plan({}, {}, ["docker.io"], [])["simulation"])
    def test_interrupted_package(self):
        def run(args):
            if args[0]=="dpkg-query":
                return SimpleNamespace(returncode=0,stdout="install ok unpacked\t1.0")
            raise AssertionError("Do not propose installation over incomplete package")
        self.assertEqual(set(h.inventory(run)[3]),set(h.PACKAGES))
    def test_image_hash(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"os.img";p.write_bytes(b"synthetic")
            digest=hashlib.sha256(b"synthetic").hexdigest()
            self.assertFalse(h.verify_os_image(p,digest)["release_eligible"])
            with self.assertRaises(ValueError):h.verify_os_image(p,"a"*64)
    def test_image_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"os.img";p.write_bytes(b"synthetic")
            alias=Path(d)/"link";alias.symlink_to(p)
            with self.assertRaises(OSError):h.verify_os_image(alias,"a"*64)

if __name__=="__main__":unittest.main()
