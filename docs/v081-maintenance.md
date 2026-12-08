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

## Permanent memory envelope

Owner requested 1.5 GiB (1536 MiB, 1610612736 bytes). Compose defaults and qualification runs now use this ceiling, with CPU, PID, shared-memory and containment limits unchanged. Offline stopped upgrades explicitly bind the old ceiling using `memory_upgrade_from_mib` before rendering the new Compose and candidate boundary. The previous live journal is not altered by a source change. Historical evidence at 1200 MiB remains historical, not a claim that the new envelope was deployed.

## Inspection and adaptive viewer follow-up

Optional bounded text search, top-level table extraction and sample-digest comparison through existing authenticated read-only status. Fixed DOM traversal; no arbitrary evaluation, form values, hidden text or additional origins. Scope limited to 24,000 characters, 5,000 text nodes, 12 matches, 4 tables × 20 rows × 8 cells (200 characters/cell). A digest is only a bounded text comparison, not full visual change detection. Adaptive snapshot quality uses observed load latency (45/65/80); live streaming uses selected quality at connection start. Existing MJPEG duplicate suppression retained. Numeric process-local telemetry omits private navigation/preview events; recovery count reflects recovery attempts. Pending downloads show indeterminate progress and recorded staging capacity, not invented totals. Browser-health probe distinguishes unavailable service from failed viewer status; no action replay. Existing resource limits remain; new-tab results include advisory warning when cgroup utilization exceeds 85%.

## Consolidated release acceptance

PR28 viewer regression and cgroup memory composition evidence incorporated into the adaptive-viewer candidate at the 1536 MiB ceiling. Test fixed preview quality choices, indeterminate downloads, unavailable-browser versus viewer failure, and status-only recovery. Bounded inspection avoids converting full table row/cell collections into arrays, excludes nested table data from outer cells, skips transparent text where supported, and explicitly marks incomplete search coverage. Physical phone and production cutover remain distinct acceptance gates.

## Research and integrity follow-up

Optional research output joins the observed URL/title, bounded visible headings, heuristic article/main text and existing search excerpts. All page-derived strings remain untrusted. Optional label filtering and disabled/required flags are partial semantic metadata, not a complete accessibility tree. Document readiness wait is bounded to 2 seconds of polling, with a separate bounded page evaluation; no arbitrary condition evaluator. Existing authenticated download chunks add full-file and chunk SHA-256, optional smaller gzip payloads and uncompressed offsets. No extra dependencies. Capability reporting explicitly distinguishes unimplemented PDF parsing and persistent checkpoints. Download resume is existing offset-based staging only, not persistent transfer recovery. Further qualification required.

## PDF text inspection

pypdf 7.3.0 (BSD-3-Clause) is pinned in all three dependency manifests. On 2026-12-07 PT the official PyPI JSON and Simple Index and downloaded wheel (436212 bytes) agreed on SHA-256 `bbd889459bc177355eac656becfcfc17ea80f8e6f89d988326c9da360c1cd6eb`; a conflicting search snippet checksum was rejected. Wheel metadata confirms Python >=3.10 and no mandatory additional dependencies on Python 3.12. Exact upstream license is copied to `licenses/pypdf-7.3.0-LICENSE.txt` and retained by wheel installation. Upstream release: https://github.com/py-pdf/pypdf/releases/tag/7.3.0 ; package: https://pypi.org/project/pypdf/7.3.0/ . Existing authorized `browser_download_chunk` accepts `pdf_page` (1-based), `pdf_pages` (1–3) and optional `pdf_query`. Ready downloaded files only, SHA-256 checked, 8 MiB input limit, 12,000 text characters per call, 256 MiB subprocess address-space ceiling, 3 CPU seconds and 6-second wall timeout. No passwords, OCR, embedded-file extraction, scripts, arbitrary paths or additional network requests. Results are untrusted document data; scanned pages may yield no text. This is resource isolation within existing container containment, not a separate security sandbox. Exact artifact qualification and security review remain release gates.

## Session-local organization and navigation reporting

Explicit current-tab names (60 characters) follow browser page identity rather than index, are shown in viewer and optional MCP metadata, and are cleared on tab close, secure neutral handoff and browser stop. Labels do not persist across browser restart. MCP renaming requires existing write grant; UI control retains its existing authorization. Successful navigation reports observed HTTP status where available, and viewer failures map known browser network errors to fixed descriptions without raw URLs or exception text. No automatic retry or TLS bypass. Persistent session checkpoints remain unimplemented.
