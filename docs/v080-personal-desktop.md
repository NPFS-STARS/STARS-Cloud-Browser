# v0.8 — Independent personal desktop (development candidate)

## Problem / evidence

Engineering KB PS-065 was consulted. The live v0.6.0 browser is healthy but uses Playwright headless Chromium; owner observed Google rejecting authentication. Exact provider risk decision is unknown. v0.7 RC3 is still staged. The personal desktop is for normal human browsing and UI compatibility, not to defeat a provider's authentication decisions. Google explicitly lists software automation among unsupported sign-in environments: https://support.google.com/accounts/answer/7675428. If remote sign-in is declined, use the user's native local browser or provider-supported OAuth/API flow. Do not transfer cookies or credentials to MCP.

## Implemented candidate

Independent Chromium / Firefox ESR, real Xvfb desktop and Openbox, RFB via a local-only VNC server and Unix socket, noVNC client, separate unprivileged Nginx gateway with exact origin and bcrypt Basic authentication. No MCP, browser remote-debugging interface, AI profile, token, passkey or transfer mounts. Clipboard and VNC file transfer are disabled. The existing v0.7 branch is untouched. Native graphical browser retains its sandbox; no stealth or fingerprint spoofing. Browser volume persists separately from the AI browser.

The offline candidate explicitly uses network_mode: none for the desktop, and an internal IPv4-only network for the gateway. Only the gateway is published, on host loopback 8812; no Tailscale route is created. Gateway authentication is separate from existing biometric UI authentication, which remains unchanged. HTTP is only for local SSH-forwarded offline tests. Never expose HTTP Basic credentials on a public or unencrypted network. The gateway secret must be independently generated, not copied from the AI browser. Authenticated WebSockets require the configured exact Origin and Host. VNC itself is not authenticated because it binds only inside the desktop namespace and reaches the gateway through the dedicated socket volume.

## Disposable offline acceptance

On a disposable Linux Docker test host, install apache2-utils. Create a protected file with htpasswd -B -C 12, using a strong unique password entered interactively. Ensure it is owned by UID 10002 and mode 0400 (Compose file secrets are bind mounts). Export STARS_PERSONAL_AUTH_FILE as its absolute path. Run docker compose -f compose.personal-offline.yaml config, build, then up -d --no-build. Access only via a local SSH port forward to 127.0.0.1:8812; browser URL http://127.0.0.1:8812/vnc.html. In the offline candidate no Internet browsing is possible. Select engine by STARS_PERSONAL_ENGINE=chromium or firefox before recreating the desktop. The CI script uses a disposable test credential and checks actual WebSocket/RFB handshake. Test both engines, mobile interaction and profile persistence before use. Stop with docker compose -f compose.personal-offline.yaml down (no -v on any profile you intend to retain).

## Outstanding promotion gates

- Complete image builds and runtime acceptance (including both browsers, actual sandbox checks, negative network tests, port and socket inspection, invalid or missing credentials, concurrent session denial, restart and profile isolation).
- Introduce a distinct firewall-gated production egress bridge with independent host and private-address denies, DNS/HTTPS policy, negative tests and startup ordering; do not attach the offline desktop to an unrestricted network. Keep the personal gateway off the MCP tunnel. Verify reverse proxy/Tailnet route, HTTPS, device ACL, authentication expiry and revocation; require owner approval before enabling it.
- Integrate the existing biometric viewer using a reviewed independent authentication boundary; do not hand AI credentials or personal session state to the gateway or vice versa. Add personal mode selector and browser switching without disturbing active AI sessions.
- Evaluate official Google Chrome package and provenance separately (this candidate uses Debian Chromium and Firefox ESR only).
- Evaluate WebRTC/audio, adaptive frame pacing, mobile keyboard/gestures, safe bounded file delivery and on-demand lifecycle. Current transport is noVNC WebSocket/RFB, not WebRTC, and personal downloads remain in the personal profile.
- Verify capacity on the reference 3.8 GiB VPS with production AI browser running; stop the test if swap or memory pressure is excessive. No always-on multi-browser deployment yet.
- Actual owner-controlled mobile acceptance; provider sign-in remains subject to provider policy. No promise Google will accept a remote environment.
- Preserve v0.6 active image and v0.7 candidate; no production change until exact artifact gate passes. Rollback removes only the separate gateway/desktop containers and approved separate route; retain profile securely, never downgrade through an active privacy latch. No production profile migration.

## Evidence status

Source implementation and proposed tests; no production modification. Record exact image digests, test outputs, and independent mobile verification separately. KB update belongs to PS-065 after review, not a duplicate case.
