# v0.8 AI-first shared graphical browser

Owner clarification, 2026-12-02: the primary consumer is AI, with human assistance for challenges and sensitive input. The separate desktop experiment (PRs #4/#5) remains available for reuse, not the main architecture. This branch starts from the v0.7 acceptance candidate and uses one shared browser/profile and the existing authenticated viewer, MCP and network boundaries.

## Control lifecycle
- AI uses the existing bounded MCP browser tools. No stealth, CAPTCHA automation, fingerprint manipulation or attempts to circumvent a website's access decision.
- AI may request assistance via browser_request_human. It cannot release that request. browser_control_state returns only three boolean flags, not page contents, title, URL, files or owner identity. During human control all other MCP tools are denied, including reads, screenshots and downloads.
- The authenticated owner chooses Take control for ordinary permitted interaction or Secure sign-in for credentials/sensitive material. Both block AI access before returning the lease; requests already running drain first.
- Ordinary intervention keeps the current page and requires an explicit owner release. It is for non-sensitive tasks that the site permits. Do not return to AI if the site prohibits automation, or if credentials or private files remain exposed. Use the existing Secure sign-in option instead for sensitive tasks.
- Secure sign-in closes tabs and clears temporary transfers before explicit release. Cookies remain in the shared profile; subsequent authorized site access is not guaranteed. If the site refuses the remote browser, use a supported native browser or official integration rather than bypassing the provider.
- Two durable SQLite latches use the existing owner/passkey state store; a lost connection, expired lease or restart does not resume AI. A current owner session must reacquire control, then release it explicitly. Failed state writes or scrub leave access paused. No credential values or page contents are persisted by the handoff state.

Graphical Chromium is the default in the development Compose candidate. Existing production v0.6.0 and v0.7 candidate are unchanged. Official Chrome is an optional candidate engine, not a guarantee of provider sign-in compatibility. Firefox automation parity, full desktop UI/streaming and WebRTC/audio remain separate work; existing page streaming and file transfer are retained. Do not install separate VNC or CDP ports in production.

## Acceptance and promotion
Run the complete inherited suite plus shared-session tests (including actual FastMCP dispatch and authenticated viewer routes). Run an offline graphical browser interaction test, grant expiry/revocation, credential and file scrub, process restart and device takeover acceptance. Production upgrade requires independent artifact acceptance, protected backup of profile and passkey DB, firewall verification, owner approval and rollback that never downgrades through an active latch. Existing v0.6 rollback image preserved; no production change in this branch. PS-065 remains the engineering record; source, CI and live evidence must be separated.
