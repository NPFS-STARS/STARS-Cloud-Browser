# Separate online personal-browser canary — source only

The offline browser remains the default. The live v0.6 service and its private network remain untouched. This gate is a read-only precondition check, not a firewall installer or authorization to bring a browser online.

The proposed desktop-only external bridge is stars-personal-egress, IPv4 172.30.252.0/28, gateway .1, candidate .2. Gateway must remain network_mode: none, communicating only over the dedicated RFB socket; do not publish browser debugging or VNC ports. The optional HTTPS ingress is separately reviewed and requires revocable owner-only authentication.

Before attaching any candidate: reserve and verify the subnet against current host routes and Docker networks; use a separately approved firewall transaction to install the exact ordered chain from personal/egress_policy.py; confirm Docker's firewall backend and INPUT/FORWARD ordering; confirm all unrelated services still work. The new online_gate.py --check refuses changed order, missing hooks, foreign containers, IPv6, or unexpected network configuration. The guard assumes Docker's iptables backend and fails closed on unfamiliar configurations. No rules are installed by it.

Before any live sign-in: run runtime containment tests from the new namespace against private, host, Tailnet and metadata destinations, plus public HTTP(S), DNS, IPv6 and cross-container negative tests. Verify the sandbox, egress during restart and firewall drift, authentication revocation, separate profile and physical mobile use. A preflight PASS does not establish those properties. Do not use an online candidate until these are independently accepted.

No production deployment, firewall change, route reservation, or credential change in this branch. Rollback: stop only the isolated candidate; remove only its separately approved network, scoped rules and ingress after checking ownership; preserve its profile and existing production browser.
