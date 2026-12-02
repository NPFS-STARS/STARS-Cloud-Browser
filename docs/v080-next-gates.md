# v0.8 development follow-up — 2026-12-02

PR #4 remains a draft and production v0.6.0 is not being replaced.

## Evidence and corrections

Initial Actions run 46924985651: both image builds and source policy jobs succeeded. Runtime failed closed at gateway credential validation; the original htpasswd stdout fixture did not satisfy the one-record policy. Use htpasswd in direct file-creation mode and validate the fixture before Docker start. Do not weaken the policy. Firefox also emitted content process failures. Add a D-Bus session and require a real local scripted page title before calling any browser healthy; sandbox settings unchanged. Firefox root cause is not established.

Chrome is now an optional amd64 local build from Google's signed APT repository, scoped to the published primary key fingerprint EB4C1BFD4F042F6DDDCCEC917721F63BD38B4796 (https://www.google.com/linuxrepositories/). No bundled Chrome release or authentication-policy evasion. The three-engine workflow must pass before selecting a production engine.

The new authenticated landing page uses noVNC's stock touch toolbar and viewport scaling. It does not yet integrate the biometric AI viewer or switch engines during a running session.

## Network boundary

Live read-only port check found 127.0.0.1:8812 already occupied and no TCP listener at 8813; recheck before any change. Proposed private HTTPS port 10002 is not reserved or validated. Separate proposed desktop egress subnet 172.30.252.0/28 does not overlap the sampled Docker subnets; full host route, Tailnet, firewall and public subnet overlap checks remain required. The current offline compose must remain network_mode: none. Do not enable Internet or expose the gateway until a separately approved firewall transaction, exact ordered rules verification, IPv6 deny, cross-container/host negative tests and startup guard are complete.

personal/egress_policy.py is a read-only policy generator, not a deployer. It produces the required ordered rules for a separately scoped chain with private/host/public-host subnet denies before public TCP HTTP(S) and DNS permissions, followed by a default deny. The separate gateway stays on an internal network. No AI profile or credentials are shared.

## Unimplemented

Production network activation, biometric single-owner integration with revocation, mode selector in existing UI, WebRTC/audio, bounded separate personal file transfer, on-demand lifecycle, concurrent session and reboot tests, actual mobile-device acceptance, and release promotion. Google login may still be declined in a remote environment; use a supported local sign-in or official integration rather than defeating provider checks.
