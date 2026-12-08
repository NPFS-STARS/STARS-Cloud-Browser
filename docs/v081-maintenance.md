# v0.8.1 maintenance work (candidate, not production)

Includes PR23 preview/download/form-label corrections and PR24 HTTPS address entry/tab-mode fixes. This batch adds bounded read-only combined inspection via optional browser_status(details=true), unique ID selectors where available (not persistent element handles), document ready-state observation, per-stream hash-based JPEG deduplication with heartbeat, explicit DuckDuckGo search, user-saved shared bookmarks (query/fragment stripped), resource and last authenticated MCP activity diagnostics, and closed-context readiness. A bounded single context-recovery attempt durably pauses AI before relaunch and requires owner handoff. Existing CI now runs a 60-cycle offline Chromium endurance probe on each qualified build. Existing MCP names, default status payload, token separation, privacy/owner checks, confinement, limits and destination validation remain.

No automatic replay, no arbitrary script or multi-action mutation batch. The diagnostics show last observed authenticated MCP activity, not tunnel health. Search sends text only after explicit confirmation. Bookmarks are stored in the existing protected SQLite volume; no writes during private handoff. Do not bookmark secret-bearing paths. Do not assume a page is interactable merely because document.readyState is complete. Selectors can still become stale when a page changes.

Still to qualify: physical phone preview, exact release artifact, prolonged endurance beyond the new 60-cycle probe, actual crash recovery versus deliberate closure, and startup-guard integration, explicit external tunnel diagnostics. A new source revision requires independent release review; retain existing working production image. No release approval or deployment is implied by these changes.

## Release identity and bounded tab operation

The candidate archive is `0.8.1-chromium.tar.gz`, tag `stars-cloud-browser:0.8.1-local`, with an explicit version passed to the bundle verifier. Historical RC1 verification remains supported. The health endpoint returns 503 if the browser context is unavailable. `browser_tabs` optionally accepts a viewport mode when creating/selecting a tab, reducing local UI round trips without accepting arbitrary action sequences. Existing default tool calls remain valid. Tunnel state is verified by host-side diagnostics, never by giving the browser container host access.

## Exact element references

Optional element inspection retains at most 16 browser-native handles for 120 seconds, bound to the current tab, URL and manual-control epoch. A new reference inspection invalidates the previous set; detached elements fail instead of silently selecting a replacement. Existing single click/fill grant checks remain required. No arbitrary action-list executor or script evaluation tool has been added. The disposable graphical smoke now checks replacement and handoff invalidation.

## Viewer polish after the v0.8.1 qualified baseline

Follow-up candidate: bounded status request timeout, stale-response epoch checks across owner handoff and visibility transitions, clearing visible private data on disconnect/release, rejecting coordinate input until an image has loaded with matching viewport dimensions, preview reset on tab/address/viewport changes, single local navigation/control operation at a time, compact mobile search row and bookmark layout. These viewer checks reduce stale-image mistakes but do not make arbitrary website actions transactional; server permissions remain authoritative. No changes to container privileges, network, or authentication.

## Repeatable viewer and memory regression

The offline `viewer_smoke` module exercises real Chromium/Chrome against synthetic same-origin UI fixtures, blocks all external requests, and checks frame dimensions, MJPEG fallback, mobile layout, explicit bookmarks/search, diagnostics, privacy and disconnect cleanup. It is required before candidate export in CI. Endurance now records cgroup current/peak and anonymous/file/shared/kernel memory at fixed intervals to distinguish cached pages from resident browser allocations. No limit increase or memory-optimization claim is implied by this instrumentation. Physical-phone and production network acceptance are separate.

Graphical Chromium endurance is also required before export. In disposable VPS tests against the previously qualified image, a first graphical run raised `Page.captureScreenshot: Unable to capture screenshot`; a separate ten-cycle comparison passed both with and without bringing the tab to the foreground, and an unchanged 60-cycle rerun passed with a 423690240-byte peak and no cgroup violations. Root cause is unconfirmed; no capture workaround, suppression or memory-limit increase is applied. The viewer regression initially encountered Playwright polling incompatible with strict CSP; bounded direct fixed DOM polling passed without changing CSP.
