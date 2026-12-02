"""Fail-closed personal desktop egress policy generator and exact-order checker.
No host mutations. Apply only in a separately reviewed firewall transaction.
"""
import ipaddress
import json
import subprocess
import sys

SUBNET = "172.30.252.0/28"
CHAIN = "STARS_PERSONAL_EGRESS"
DENY = ("0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8",
        "169.254.0.0/16", "172.16.0.0/12", "192.0.0.0/24", "192.0.2.0/24",
        "192.88.99.0/24", "192.168.0.0/16", "198.18.0.0/15",
        "198.51.100.0/24", "203.0.113.0/24", "224.0.0.0/4", "240.0.0.0/4")

def rules(public_subnets):
    subnets = [ipaddress.IPv4Network(s, strict=True) for s in public_subnets]
    if not subnets or not all(s.network_address.is_global for s in subnets):
        raise ValueError("Explicit public host subnets required")
    denied = list(dict.fromkeys((*DENY, *map(str, subnets))))
    output = [["-d", s, "-j", "REJECT"] for s in denied]
    for proto, port in (("tcp", "80"), ("tcp", "443"), ("tcp", "53"), ("udp", "53")):
        output.append(["-p", proto, "-m", proto, "--dport", port, "-j", "RETURN"])
    output.append(["-j", "REJECT"])
    return output

def discover():
    value = subprocess.check_output(["ip", "-j", "-4", "address", "show"], text=True, timeout=10)
    nets = set()
    for iface in json.loads(value):
        for a in iface.get("addr_info", ()):
            ip = ipaddress.IPv4Address(a["local"])
            if ip.is_global:
                nets.add(str(ipaddress.IPv4Interface(f"{ip}/{a['prefixlen']}").network))
    return sorted(nets)

def plan(subnets):
    return {
        "subnet": SUBNET,
        "chain": CHAIN,
        "rules_in_order": rules(subnets),
        "required_first_forward_rule": ["-s", SUBNET, "-j", CHAIN],
        "required_first_host_input_rule": ["-s", SUBNET, "-j", "REJECT"],
        "ipv6_enabled": False,
        "note": "Review only. Do not attach any browser before exact runtime firewall and network verification."
    }

if __name__ == "__main__":
    if sys.argv[1:] != ["--plan"]:
        raise SystemExit("usage: egress_policy.py --plan (read-only)")
    print(json.dumps(plan(discover()), indent=2))
