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

## Qualification record — 2026-12-05 Pacific time

- Run [47607305214](https://github.com/NPFS-STARS/STARS-Cloud-Browser/actions/runs/47607305214): 136 policy tests passed; both browser smoke tests passed. The added HTTP/MCP probe failed because its control-state response did not meet the structured-output contract.
- Run [47609168040](https://github.com/NPFS-STARS/STARS-Cloud-Browser/actions/runs/47609168040), revision `41b00cedf842f7f99e587a1fe3539e271a54bf9a`: Chromium and official Chrome passed both the graphical handoff smoke and the real HTTP/MCP service-process restart probe. The remaining six policy-test setup errors all reported that FakeMCP.tool did not accept the structured_output keyword; 130 policy tests passed. The fixture correction is commit `248ee53dd586266af4f3d98025887dc396f2b94e`, awaiting regression confirmation. This is not a runtime failure of either engine.
- Commit `24cced2ea91d8e46fc3248b15cd687be66e20ded` extends the disposable runtime probe to test ordinary intervention requested over MCP, restart persistence, redacted status, lease reacquisition, refusal of release by another viewer, and explicit owner release. This extension is source-staged, not yet qualified.

All integration runs used disposable offline containers, synthetic credentials and temporary state. Neither host-network acceptance, physical phone/passkey acceptance nor live deployment is established by these results. Production approval gates remain mandatory. WebRTC/audio and Firefox automation are not implemented or qualified by these runs.
