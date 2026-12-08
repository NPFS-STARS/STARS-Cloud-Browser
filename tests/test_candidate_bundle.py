"""Synthetic bundle contract: no image import, Docker or real recovery data."""
import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location(
    "check_candidate_bundle", Path(__file__).resolve().parents[1] / "scripts" / "check_candidate_bundle.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

REV = "a" * 40
IMAGE = "sha256:" + "b" * 64
RUN = "1234"


class CandidateBundleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / m.ARCHIVE).write_bytes(b"synthetic archive placeholder")
        (self.root / "manifest.txt").write_text(
            f"revision={REV}\nimage_id={IMAGE}\ntag=stars-cloud-browser:0.8.0-rc1-local\n"
            f"run={RUN}\nqualification=offline-only\n")
        (self.root / "python-packages.txt").write_text(
            "fastapi==0.120\nuvicorn==0.40\nplaywright==1.64.1\nmcp==1.20\n"
            "python-multipart==0.0.20\nwebauthn==2.7.0\nhttpx==0.28.1\n")
        (self.root / "debian-packages.txt").write_text("chromium\t123.0\n")
        self.rehash()

    def rehash(self):
        (self.root / "SHA256SUMS").write_text("".join(
            f"{hashlib.sha256((self.root / name).read_bytes()).hexdigest()}  {name}\n"
            for name in sorted(m.PAYLOADS)))

    def verify(self):
        return m.verify(self.root, REV, RUN, IMAGE)

    def test_consistency_never_grants_release(self):
        result = self.verify()
        self.assertEqual(result["checksum_entries"], 4)
        self.assertEqual(result["python_packages"], 7)
        self.assertFalse(result["release_eligible"])
        self.assertEqual(result["image_contents"], "NOT_INSPECTED")

    def test_versioned_bundle_and_wrong_version(self):
        version="0.9.0-rc1"
        archive=version+"-chromium.tar.gz"
        (self.root/m.ARCHIVE).rename(self.root/archive)
        manifest=self.root/"manifest.txt"
        manifest.write_text(manifest.read_text().replace("0.8.0-rc1",version))
        names={archive,"manifest.txt","python-packages.txt","debian-packages.txt"}
        (self.root/"SHA256SUMS").write_text("".join(
            f"{hashlib.sha256((self.root/name).read_bytes()).hexdigest()}  {name}\n"
            for name in sorted(names)))
        self.assertFalse(m.verify(self.root,REV,RUN,IMAGE,version)["release_eligible"])
        with self.assertRaises(ValueError):m.verify(self.root,REV,RUN,IMAGE)
        with self.assertRaises(ValueError):m.verify(self.root,REV,RUN,IMAGE,"../bad")

    def test_payload_tampering(self):
        (self.root / m.ARCHIVE).write_bytes(b"modified")
        with self.assertRaises(ValueError):
            self.verify()

    def test_wrong_revision_run_image(self):
        for rev, run, image in (("c"*40, RUN, IMAGE), (REV, "1235", IMAGE),
                                 (REV, RUN, "sha256:"+"c"*64)):
            with self.subTest(rev=rev, run=run), self.assertRaises(ValueError):
                m.verify(self.root, rev, run, image)

    def test_duplicate_checksum(self):
        f = self.root / "SHA256SUMS"
        f.write_text(f.read_text() + f.read_text().splitlines()[0] + "\n")
        with self.assertRaises(ValueError):
            self.verify()

    def test_extra_file(self):
        (self.root / "extra").touch()
        with self.assertRaises(ValueError):
            self.verify()

    def test_duplicate_inventory(self):
        f = self.root / "python-packages.txt"
        f.write_text(f.read_text() + "FastAPI==0.120\n")
        self.rehash()
        with self.assertRaises(ValueError):
            self.verify()

    def test_unpinned_inventory(self):
        f = self.root / "python-packages.txt"
        f.write_text(f.read_text().replace("fastapi==0.120", "fastapi>=0.120"))
        self.rehash()
        with self.assertRaises(ValueError):
            self.verify()

    def test_exact_pin_mismatch(self):
        f = self.root / "python-packages.txt"
        f.write_text(f.read_text().replace("playwright==1.64.1", "playwright==1.64.0"))
        self.rehash()
        with self.assertRaises(ValueError):
            self.verify()

    def test_symlink(self):
        f = self.root / m.ARCHIVE
        f.unlink()
        f.symlink_to(self.root / "manifest.txt")
        with self.assertRaises(ValueError):
            self.verify()

    def test_metadata_size(self):
        (self.root / "SHA256SUMS").write_bytes(b"x" * (m.MAX_META + 1))
        with self.assertRaises(ValueError):
            self.verify()
