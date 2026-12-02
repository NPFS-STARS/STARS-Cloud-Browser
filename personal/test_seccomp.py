import json
from pathlib import Path
import unittest

class SeccompTests(unittest.TestCase):
    def test_clone3_remains_denied(self):
        root = Path(__file__).resolve().parents[1]
        base = json.loads((root / "security/seccomp_profile.json").read_text())
        desktop = json.loads((root / "personal/seccomp-desktop.json").read_text())
        overrides = [r for r in desktop["syscalls"] if "clone3" in r["names"]]
        self.assertEqual(len(overrides), 1)
        self.assertEqual(overrides[0]["action"], "SCMP_ACT_ERRNO")
        self.assertEqual(overrides[0]["errnoRet"], 38)
        desktop["syscalls"].remove(overrides[0])
        self.assertEqual(base, desktop)

if __name__ == "__main__":
    unittest.main()
