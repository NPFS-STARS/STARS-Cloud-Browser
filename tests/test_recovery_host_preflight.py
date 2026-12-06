import importlib.util
import io
import json
import subprocess
import sys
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

    def test_invalid_info_shapes(self):
        for value in (None, [], 42, "bad"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                assess(value)
        for value in (True, "1", None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                assess(self.info(), value)

    def test_multiple_findings(self):
        sample = ('Range of CPUs is from 0.01 to 1.00\n'
                  'chrome_crashpad_handler: --database is required\n'
                  'apparmor="DENIED" operation="userns_create"\n'
                  'Result=timeout\n')
        self.assertEqual(module.classify_all(sample), [
            "APPARMOR_NAMESPACE_DENIAL", "CRASHPAD_CONFIG_PATH",
            "CPU_LIMIT_REJECTED", "TEMPORARY_SERVICE_TIMEOUT"])
        self.assertEqual(module.classify_all(
            'apparmor="DENIED" operation="open"\noperation="userns_create"'),
            ["UNCLASSIFIED"])

    def test_log_size_limit(self):
        self.assertEqual(module.read_bounded_log(io.BytesIO(b"x" * module.MAX_LOG_BYTES)),
                         "x" * module.MAX_LOG_BYTES)
        with self.assertRaises(ValueError):
            module.read_bounded_log(io.BytesIO(b"x" * (module.MAX_LOG_BYTES + 1)))
        self.assertEqual(module.read_bounded_log(io.BytesIO(b"\xff")), "\ufffd")

    def test_classification_cli_never_calls_docker_or_echoes_log(self):
        result = subprocess.run(
            [sys.executable, str(path), "--classify-log", "--docker", "nonexistent-test-binary"],
            input=b"private sample marker\nResult=timeout\n",
            capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 0)
        self.assertNotIn(b"private sample marker", result.stdout + result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["findings"], ["TEMPORARY_SERVICE_TIMEOUT"])
        self.assertFalse(data["release_eligible"])
        self.assertEqual(data["chromium_sandbox_acceptance"], "NOT_TESTED")

    def test_oversized_cli_log_fails(self):
        result = subprocess.run(
            [sys.executable, str(path), "--classify-log"],
            input=b"x" * (module.MAX_LOG_BYTES + 1),
            capture_output=True, timeout=5)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b"")
