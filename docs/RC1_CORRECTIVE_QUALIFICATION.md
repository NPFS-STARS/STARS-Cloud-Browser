# RC1 corrective security qualification

The prior frozen Trixie image remains the historical evidence baseline, not a deployable successor. The final offline suite reproduced a fail-open missing-latch-row condition and an orphaned partial streamed upload on cancellation.

## Fresh or lost state

Missing privacy or intervention state is now treated as active protection. An authenticated owner must select Secure sign-in / secure take, then explicitly end privacy via secure release, which runs the existing sensitive-tab cleanup. This is required after a fresh installation or recovery of missing latch state. Ordinary release does not initialize a missing secure latch. Never pre-seed a production database to bypass this authorization. Existing valid persisted inactive rows retain their behavior; active rows remain active. If a restored database is damaged or stale, do not infer authorization from a successful file restore.

## Transfers

Cancellation during a streamed upload removes the partial staged file and propagates cancellation; the uploaded file is closed by the existing finally clause. Repeated cancellation, capacity recovery and subsequent successful transfer are regression-tested.

## Qualification and rollback

The existing complete policy suite plus Chromium/Chrome graphical and HTTP/MCP restart probes must pass. Those probes explicitly exercise a fresh protected store and secure owner release. Run the independent paired build comparison on the corrective revision and audit the exact resulting Chromium artifact. Do not inherit the earlier image's audit, advisory decisions, or runtime acceptance. Preserve the old artifact and recovery checkpoint; do not deploy either as a workaround. Source rollback is a reviewed revert; any deployment rollback must restore matching application state and configuration while ingress remains quiesced.

No feature expansion, live state change, advisory waiver or production approval is implied.

## Chrome resource containment correction

The controlled comparison (run 47784727094) reproduced a stall at 160 tasks with PID-limit rejection events. Two complete comparisons at 320 tasks passed, peaking at 162 tasks; neither memory exhaustion nor shared-memory exhaustion was observed. This supports PID/thread exhaustion in the diagnostic environment, not retrospective proof of every crash.

The proposed supported ceiling is 256 Linux tasks (threads count toward this budget), not an unlimited setting. The shared, AI staging and human staging Compose profiles, reference release guard and CI acceptance use the same ceiling. Memory (1200 MiB), CPU (1.25), shared memory (256 MiB), network restrictions, seccomp and browser sandbox remain unchanged. The historical 160/320 comparison is retained as diagnostic evidence only.

Qualification requires 20 repeated two-tab operations and five complete five-tab cycles, selecting and capturing every tab, rejecting a sixth tab, checking cleanup and retaining the restart/secure handoff checks. These are synthetic blank tabs, not a guarantee that arbitrary heavy websites will fit. Resource counters must show zero PID-limit rejections and memory max/OOM events. A failed test does not authorize a larger limit or automatic retry.

Existing installed configuration is not changed by this source revision. The release helper deliberately preserves the installed boundary across cutover; changing an existing 160-task deployment to 256 requires a separately reviewed host configuration migration with checkpoint, rollback, re-verification and approval. Do not bypass the boundary comparison or edit a protected plan to manufacture acceptance. Roll back the source change through a reviewed revert; retain both old and corrected artifacts.
