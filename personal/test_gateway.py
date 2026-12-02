import importlib.util
import pathlib
import unittest

path = pathlib.Path(__file__).with_name("gateway.py")
spec = importlib.util.spec_from_file_location("personal_gateway", path)
gateway = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gateway)

class GatewayPolicyTests(unittest.TestCase):
    def test_valid_origins(self):
        for origin in ("http://127.0.0.1:8812", "http://127.0.0.1:8813", "https://host.example.ts.net:10001", "https://host.example.ts.net:10002", "https://host.example.ts.net"):
            self.assertEqual(gateway.validate_origin(origin), origin.split("://")[1])

    def test_invalid_origins(self):
        for origin in ("http://host.example.ts.net", "https://example.com", "https://host.example.ts.net/path", "https://user@host.example.ts.net", "https://host.example.ts.net:1234", "https://host.example.ts.net?x=1", "https://host.example.ts.net.evil.com", "http://127.0.0.1:8811", "https://HOST.example.ts.net"):
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                gateway.validate_origin(origin)

    def test_secret_policy(self):
        gateway.validate_auth("owner:$2y$12$" + "a"*53 + "\n")
        for invalid in ("", "owner:password", "owner:$2y$04$" + "a"*53, "owner:$2y$12$" + "a"*53 + "\nother:x"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                gateway.validate_auth(invalid)

    def test_offline_boundary(self):
        root = path.parent.parent
        compose = (root / "compose.personal-offline.yaml").read_text()
        self.assertIn("network_mode: none", compose)
        self.assertEqual(compose.count("personal-profile:/data/personal"), 1)
        self.assertEqual(compose.count("network_mode: none"), 2)
        self.assertNotIn("ports:", compose)
        self.assertIn("listen 127.0.0.1:8080;", (path.parent / "nginx.conf.in").read_text())
        self.assertNotIn("8811:", compose)
        self.assertNotIn("privileged: true", compose)
        desktop = (path.parent / "desktop.sh").read_text()
        self.assertNotIn("--no-sandbox", desktop)
        self.assertNotIn("--remote-debugging", desktop)
        self.assertIn("-input KMB", desktop)
        self.assertIn("flock -n", desktop)

if __name__ == "__main__":
    unittest.main()
