import unittest
from egress_policy import rules, plan, DENY, CHAIN, SUBNET

class EgressTests(unittest.TestCase):
    def test_private_host_and_ports(self):
        result = rules(["8.8.8.0/24"])
        self.assertEqual(result[0], ["-d", DENY[0], "-j", "REJECT"])
        self.assertIn(["-d", "8.8.8.0/24", "-j", "REJECT"], result)
        self.assertLess(result.index(["-d", "8.8.8.0/24", "-j", "REJECT"]), result.index(["-p", "tcp", "-m", "tcp", "--dport", "443", "-j", "RETURN"]))
        self.assertEqual(result[-1], ["-j", "REJECT"])
        self.assertNotIn(["-p", "udp", "-m", "udp", "--dport", "443", "-j", "RETURN"], result)
    def test_fail_closed(self):
        for bad in ([], ["10.0.0.0/8"], ["8.8.8.8/24"], ["::/0"]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                rules(bad)
    def test_distinct_boundary(self):
        p = plan(["8.8.8.0/24"])
        self.assertEqual(p["required_first_forward_rule"], ["-s", SUBNET, "-j", CHAIN])
        self.assertFalse(p["ipv6_enabled"])
        self.assertNotEqual(SUBNET, "172.30.251.0/28")

if __name__ == "__main__":
    unittest.main()
