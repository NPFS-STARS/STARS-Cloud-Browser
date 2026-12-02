import copy
import unittest
from egress_policy import plan, CHAIN, SUBNET
from online_gate import NETWORK, check_firewall, check_network

def fixtures():
    p = plan(["8.8.8.0/24"])
    chains = {CHAIN: p["rules_in_order"],
              "DOCKER-USER": [p["required_first_forward_rule"], ["-j", "RETURN"]],
              "INPUT": [p["required_first_host_input_rule"], ["-j", "ACCEPT"]],
              "FORWARD": [["-j", "DOCKER-USER"], ["-j", "DOCKER-FORWARD"]]}
    snapshot = {c: "\n".join("-A " + c + " " + " ".join(r) for r in rules)
                for c, rules in chains.items()}
    net = {"Name": NETWORK, "Driver": "bridge", "EnableIPv6": False, "Internal": False,
           "IPAM": {"Config": [{"Subnet": SUBNET, "Gateway": "172.30.252.1"}]},
           "Containers": {}, "Options": {"com.docker.network.bridge.enable_icc": "false"}}
    return p, snapshot, net

class GateTests(unittest.TestCase):
    def test_reviewed_snapshot(self):
        p, s, n = fixtures()
        check_firewall(s, p)
        check_network(n)

    def test_reject_type_normalization(self):
        p, s, _ = fixtures()
        s[CHAIN] = s[CHAIN].replace("-j REJECT", "-j REJECT --reject-with icmp-port-unreachable")
        check_firewall(s, p)

    def test_changed_policy(self):
        p, s, _ = fixtures()
        s[CHAIN] = s[CHAIN].replace("-d 10.0.0.0/8 -j REJECT", "-d 10.0.0.0/8 -j RETURN")
        with self.assertRaises(RuntimeError):
            check_firewall(s, p)

    def test_bypass(self):
        for chain in ("INPUT", "DOCKER-USER", "FORWARD"):
            p, s, _ = fixtures()
            s[chain] = f"-A {chain} -j ACCEPT\n" + s[chain]
            with self.subTest(chain=chain), self.assertRaises(RuntimeError):
                check_firewall(s, p)

    def test_duplicate_hook(self):
        p, s, _ = fixtures()
        s["INPUT"] += "\n" + s["INPUT"].splitlines()[0]
        with self.assertRaises(RuntimeError):
            check_firewall(s, p)

    def test_wrong_network(self):
        _, _, n = fixtures()
        for key, value in (("EnableIPv6", True), ("Internal", True),
                           ("Containers", {"other": {}}), ("Driver", "host"),
                           ("Options", {}), ("IPAM", {"Config": [{"Subnet": "172.17.0.0/16"}]})):
            candidate = copy.deepcopy(n)
            candidate[key] = value
            with self.subTest(key=key), self.assertRaises(RuntimeError):
                check_network(candidate)

if __name__ == "__main__":
    unittest.main()
