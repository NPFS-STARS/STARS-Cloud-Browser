"""Read-only preflight for the separate online personal-browser canary.
No firewall edits, no container startup, no automatic promotion.
"""
import ipaddress
import json
import shlex
import subprocess
import sys

from egress_policy import CHAIN, SUBNET, plan, discover

NETWORK = "stars-personal-egress"
ADDRESS = "172.30.252.2"

def run(*args):
    return subprocess.check_output(args, text=True, timeout=15)

def parse_rules(text, chain):
    result = []
    for line in text.splitlines():
        row = shlex.split(line)
        if row[:2] != ["-A", chain]:
            continue
        row = row[2:]
        # iptables -S prints an explicit default reject type on some versions.
        if row[-2:] == ["--reject-with", "icmp-port-unreachable"]:
            row = row[:-2]
        result.append(row)
    return result

def check_firewall(snapshot, policy):
    expected = policy["rules_in_order"]
    if parse_rules(snapshot[CHAIN], CHAIN) != expected:
        raise RuntimeError("Personal egress chain differs from reviewed ordered rules")
    for chain, key in (("DOCKER-USER", "required_first_forward_rule"),
                       ("INPUT", "required_first_host_input_rule")):
        rows = parse_rules(snapshot[chain], chain)
        if not rows or rows[0] != policy[key]:
            raise RuntimeError(f"Missing first-position personal rule: {chain}")
        if rows.count(policy[key]) != 1:
            raise RuntimeError(f"Duplicate personal rule: {chain}")
    # Reject an earlier forwarding accept that could bypass Docker's chain.
    forwarding = parse_rules(snapshot["FORWARD"], "FORWARD")
    if not forwarding or forwarding[0] != ["-j", "DOCKER-USER"]:
        raise RuntimeError("FORWARD does not enter DOCKER-USER first")

def check_network(net):
    if (net.get("Name") != NETWORK or net.get("Driver") != "bridge"
            or net.get("EnableIPv6") is not False or net.get("Internal") is not False):
        raise RuntimeError("Incorrect dedicated IPv4 network")
    configs = net.get("IPAM", {}).get("Config") or []
    if len(configs) != 1 or configs[0].get("Subnet") != SUBNET:
        raise RuntimeError("Unexpected network subnet")
    gateway = configs[0].get("Gateway")
    if gateway != "172.30.252.1":
        raise RuntimeError("Unexpected gateway")
    if net.get("Containers"):
        raise RuntimeError("Preflight requires an empty dedicated network")
    options = net.get("Options") or {}
    if options.get("com.docker.network.bridge.enable_ip_masquerade", "true") != "true":
        raise RuntimeError("Unsupported masquerade setting")
    if options.get("com.docker.network.bridge.gateway_mode_ipv4", "nat") != "nat":
        raise RuntimeError("Unsupported bridge gateway mode")
    if options.get("com.docker.network.bridge.enable_icc", "true") != "false":
        raise RuntimeError("Inter-container communication must be disabled")
    if not ipaddress.IPv4Address(ADDRESS) in ipaddress.IPv4Network(SUBNET):
        raise RuntimeError("Invalid candidate address")

def main():
    if sys.argv[1:] != ["--check"]:
        raise SystemExit("usage: online_gate.py --check (read-only)")
    policy = plan(discover())
    snapshot = {c: run("iptables", "-w", "3", "-S", c)
                for c in (CHAIN, "DOCKER-USER", "INPUT", "FORWARD")}
    check_firewall(snapshot, policy)
    networks = json.loads(run("docker", "network", "inspect", NETWORK))
    if len(networks) != 1:
        raise RuntimeError("Expected exactly one network")
    check_network(networks[0])
    print("PASS: personal online-canary preflight; does not authorize startup or prove live egress")

if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        raise SystemExit(f"DENY: {exc}")
