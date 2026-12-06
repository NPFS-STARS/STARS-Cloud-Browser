"""Synthetic wheel-lock contract tests; no downloads or installation."""
import sys
from pathlib import Path
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_wheel_lock as m

class WheelLockTests(unittest.TestCase):
    def parse(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "wheels.lock"
            p.write_text(text, encoding="utf-8")
            return m.read_hash_pins(p)

    def test_exact_pin(self):
        self.assertEqual(self.parse("# comment\nMy_Package==1.0 --hash=sha256:"+"a"*64),
                         {"my-package":"1.0"})

    def test_reject_missing_hash_or_extra_options(self):
        for value in ("a==1", "a>=1 --hash=sha256:"+"a"*64,
                      "a==1 --hash=sha256:"+"a"*64+" --extra-index-url https://example.invalid",
                      "a==1 --hash=sha256:abc", ""):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.parse(value)

    def test_duplicate_name(self):
        with self.assertRaises(ValueError):
            self.parse("a==1 --hash=sha256:"+"a"*64+"\nA==1 --hash=sha256:"+"b"*64)

    def test_duplicate_hash(self):
        with self.assertRaises(ValueError):
            self.parse("a==1 --hash=sha256:"+"a"*64+"\nb==1 --hash=sha256:"+"a"*64)

    def test_missing_extra_changed_versions(self):
        for pins in ({}, {"a":"2"}, {"a":"1","b":"2"}):
            with self.subTest(pins=pins), self.assertRaises(ValueError):
                m.validate({"a":"1"},pins)

    def test_matching_versions(self):
        self.assertEqual(m.validate({"a":"1"},{"a":"1"}),1)
