"""Offline runtime lock regressions."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("check_dependency_lock",
    Path(__file__).resolve().parents[1] / "scripts" / "check_dependency_lock.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class LockTests(unittest.TestCase):
    def parse(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "lock.txt"
            p.write_text(text)
            return m.read_pins(p)

    def test_normalized_names(self):
        self.assertEqual(self.parse("# note\nPyJWT==2.15.1\npydantic_core==2.50.5\n"),
                         {"pyjwt":"2.15.1","pydantic-core":"2.50.5"})

    def test_reject_duplicate(self):
        with self.assertRaises(ValueError):
            self.parse("pydantic_core==1\nPydantic-Core==1\n")

    def test_reject_unpinned(self):
        for value in ("a>=1", "a==1.*", "a @ https://example.invalid/a", "-r file", ""):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.parse(value)

    def test_direct_must_match(self):
        with self.assertRaises(ValueError):
            m.validate({"a":"1"},{"a":"2"})

    def test_missing_extra_changed_inventory(self):
        for inventory in ({}, {"a":"1","b":"2"}, {"a":"2"}):
            with self.subTest(inventory=inventory), self.assertRaises(ValueError):
                m.validate({"a":"1"},{"a":"1"},inventory)

    def test_exact_inventory(self):
        self.assertEqual(m.validate({"a":"1","b":"2"},{"a":"1"},{"b":"2","a":"1"}),2)
