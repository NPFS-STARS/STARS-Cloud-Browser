import importlib.util
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "security_floors", Path(__file__).resolve().parents[1] / "scripts" / "check_debian_security_floors.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class DebianSecurityFloorTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(m.parse_floors("# comment\nzlib1g 1:1.2.13.dfsg-1+deb12u1\n"),
                         {"zlib1g":"1:1.2.13.dfsg-1+deb12u1"})
        self.assertEqual(m.parse_inventory("zlib1g:amd64\t1:1.2.13.dfsg-1\n"),
                         {"zlib1g:amd64":"1:1.2.13.dfsg-1"})

    def test_invalid_or_duplicate_floors(self):
        for text in ("", "zlib1g >=1", "zlib1g 1\nzlib1g 2", "zlib1g"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                m.parse_floors(text)

    def test_duplicate_inventory(self):
        with self.assertRaises(ValueError):
            m.parse_inventory("zlib1g\t1\nzlib1g\t2")

    def test_missing_package(self):
        with self.assertRaises(ValueError):
            m.check({"zlib1g":"1"},{})

    def test_every_architecture_checked(self):
        with patch.object(m, "meets_floor", side_effect=[True, False]):
            with self.assertRaises(ValueError):
                m.check({"zlib1g":"2"},{"zlib1g:amd64":"2","zlib1g:i386":"1"})

    @unittest.skipUnless(shutil.which("dpkg"),"Debian version comparator required")
    def test_real_debian_version_ordering(self):
        minimum = "1:1.2.13.dfsg-1+deb12u1"
        self.assertTrue(m.meets_floor(minimum,minimum))
        self.assertTrue(m.meets_floor("1:1.2.13.dfsg-1+deb12u2",minimum))
        self.assertFalse(m.meets_floor("1:1.2.13.dfsg-1",minimum))
        self.assertFalse(m.meets_floor("2.0",minimum))
