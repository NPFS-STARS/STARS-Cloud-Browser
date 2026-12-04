# v0.7.0 — Browser compatibility and secure authentication

## Decision and evidence
Retain the accepted v0.6.0 production service. Stage v0.7 as a stacked branch; no promotion without owner approval. The VPS has about 3.8 GiB total RAM; do not run several full browser instances persistently without measuring resource headroom.

* OpenAI agent documents human takeover for sensitive inputs: https://help.openai.com/en/articles/11752874-chatgpt-agent
* OpenAI cloud browser and site allowlisting: https://help.openai.com/en/articles/20001280-using-cloud-browser-in-chatgpt and https://help.openai.com/en/articles/11845367-chatgpt-works-cloud-browser-allowlisting
* Google disallows developer-controlled embedded OAuth user agents: https://developers.google.com/identity/protocols/oauth2/policies ; supported external flows: https://developers.google.com/identity/protocols/oauth2/web-server and https://developers.google.com/identity/protocols/oauth2/resources/best-practices
* RFC 9700: exact redirect, state and PKCE: https://datatracker.ietf.org/doc/html/rfc9700
* Playwright headed Linux execution requires Xvfb: https://playwright.dev/docs/ci
* Chrome extension least privilege and native messaging: https://developer.chrome.com/docs/extensions/develop/security-privacy/user-privacy and https://developer.chrome.com/docs/extensions/develop/concepts/native-messaging

Google rejected an owner sign-in in v0.6.0; the exact provider risk decision is not known. Graphical rendering is an ordinary compatibility option, not a solution to a provider prohibition. No spoofing, stealth flags, CAPTCHA bypass, credential or cookie transfer, or weakening of the sandbox is proposed. If Google refuses a remote login, use the owner's normal browser and supported OAuth/API integrations; an API token does not grant a website SSO session.

## Packages and acceptance
| Package | Staged implementation | Remaining gate |
|---|---|---|
| P0 privacy | SQLite persistent latch, single-worker serialized MCP read/write gate, owner viewer checks, manual secure take and explicit release. No AI page reads, screenshots, files or mutations during latch. Release closes all tabs and clears temporary transfers; cookies remain in the shared profile. | Actual owner mobile test; process-restart/recovery rehearsal; confirm private page absent from AI tool responses. |
| P0 rendering | Opt-in local Xvfb/Xauthority with sandbox intact; default headless. RC1 tested both on synthetic content with real Chromium and no network. | Live controlled cutover and browser site compatibility testing. No Google remote-login acceptance claim. |
| P1 OAuth/API | External authorization URL, session-bound state, PKCE S256, exact callback, expiry, single consume, read-only fixed-endpoint adapter with mock transport. Tokens transient, no token relay, refresh or production route. | Register owner-controlled OAuth client and verified callback domain, choose scopes, complete provider consent/verification, separate token custody and revocation, integration review. |
| P1 profiles | Offline human and origin-scoped AI staging manifests have independent profile/passkey volumes; human profile denies MCP at HTTP perimeter. | Separate secrets, guard, port, firewall/egress, and measured memory; do not run concurrently on current VPS until budget is confirmed. No cookie copying. |
| P1 sites | Exact HTTPS origin request filter (including routed subresources), operator-configured. Isolated roles require allowlist. | Not yet a complete per-site permission system: add owner policy UI, independent egress enforcement including startup/restored tabs and subframes, review redirects and third-party assets, test denial. No promise of hard network isolation from this application filter alone. |
| P2 desktop | MV3 activeTab/nativeMessaging origin-only local preview; bounded host protocol, no remote transport or browser control. | Review native host installation/extension ID, signed explicit pairing, session-bound permission, per-action scopes, revocation and audit; physical desktop acceptance. |
| P2 streaming | Optional 1–5 fps, elapsed-time pacing and serialized captures. | Measure bandwidth, CPU, latency and frame drops on actual phone; do not claim WebRTC or adaptive bitrate. |

## Privacy boundaries
The privacy latch survives manual lease expiry and service restart; it does not automatically resume AI. An authenticated viewer may reacquire secure control after lease expiry under the current single-owner trust model. Prior data already delivered cannot be retracted. Existing browser and auth credentials are preserved. Shared-profile cookies may allow future authorized AI site access after explicit release; use a dedicated profile for stronger account segregation. Owner must save any wanted temporary downloads before ending private mode.

## Staging and deployment
Branch feature/v070-secure-auth is stacked on feature/v060-manual-takeover (e2a2def1b6f4081740dd0a848c3da91f811ff59c). RC1 image sha256:cfae9d9b4e100ecfe81e1b09266d0cdcd8877ef8713f72bca824fb9bef9af846 passed real headless and graphical offline smoke; RC2 includes API and packaging additions. Production v0.6.0 remains unchanged. Candidate profiles use network none and distinct volumes; do not publish them. The existing production startup guard must be reconciled to the exact approved digest only during a separately approved cutover.

Before promotion: full isolated regression, exact digest verification, protected backup of compose/guard/source/auth state, unchanged credentials and profile, firewall and SSH recovery checks, independent MCP live acceptance, owner Pixel test, no active privacy session. If rolling back to v0.6, remember it does not understand the privacy latch: require explicit owner secure exit and neutral browser state before downgrade; otherwise keep AI disconnected and preserve recovery. No automatic downgrade with an active privacy latch. No full reboot or rollback rehearsal yet.
