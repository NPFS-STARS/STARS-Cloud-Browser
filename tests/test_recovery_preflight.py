"""Pure regression tests: no Docker daemon, network, browser or production state."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "recovery_preflight", Path(__file__).resolve().parents[1] / "security" / "recovery_preflight.py"
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class RecoveryPreflightTests(unittest.TestCase):
    def test_one_cpu(self):
        self.assertEqual(module.cpu_limit(1), 1.0)

    def test_multi_cpu_preserves_ceiling(self):
        self.assertEqual(module.cpu_limit(8), 1.25)

    def test_invalid_cpu_counts(self):
        for value in (0, -1, True, 1.5, None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                module.cpu_limit(value)

    def test_invalid_ceiling(self):
        for value in (0, 1.5, float("nan"), float("inf")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                module.cpu_limit(4, value)

    def test_distinct_failure_signatures(self):
        for text, expected in [
            ('apparmor="DENIED" operation="userns_create"', "APPARMOR_NAMESPACE_DENIAL"),
            ("chrome_crashpad_handler: --database is required", "CRASHPAD_CONFIG_PATH"),
            ("Range of CPUs is from 0.01 to 1.00", "CPU_LIMIT_REJECTED"),
            ("Result=timeout", "TEMPORARY_SERVICE_TIMEOUT"),
            ("Permission denied", "UNCLASSIFIED"),
            ("PASS: synthetic HTTP health", "UNCLASSIFIED"),
        ]:
            with self.subTest(expected=expected):
                self.assertEqual(module.classify(text), expected)
