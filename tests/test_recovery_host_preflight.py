import importlib.util
from pathlib import Path
import unittest

path = Path(__file__).resolve().parents[1] / "security" / "recovery_host_preflight.py"
spec = importlib.util.spec_from_file_location("recovery_host_preflight", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
assess = module.assess

class RecoveryPreflightTests(unittest.TestCase):
    def info(self, cpus=1, security=None):
        return {"NCPU": cpus, "SecurityOptions": security if security is not None else
                ["name=apparmor", "name=seccomp,profile=builtin"]}
    def test_single_cpu(self):
        self.assertEqual(assess(self.info())["recommended_cpu_ceiling"], 1.0)
    def test_multi_cpu(self):
        self.assertEqual(assess(self.info(8))["recommended_cpu_ceiling"], 1.25)
    def test_missing_security(self):
        for opts in ([], ["name=apparmor"], ["name=seccomp"]):
            self.assertFalse(assess(self.info(security=opts))["preflight_pass"])
    def test_never_claims_acceptance(self):
        result = assess(self.info())
        self.assertTrue(result["preflight_pass"])
        self.assertFalse(result["release_eligible"])
        self.assertEqual(result["chromium_sandbox_acceptance"], "NOT_TESTED")
    def test_invalid_resources(self):
        for cpus in (0, -1, True, None, "1"):
            with self.assertRaises(ValueError):
                assess(self.info(cpus))
        for limit in (0, 2, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                assess(self.info(), limit)
    def test_invalid_security_info(self):
        with self.assertRaises(ValueError):
            assess(self.info(security="name=apparmor"))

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
