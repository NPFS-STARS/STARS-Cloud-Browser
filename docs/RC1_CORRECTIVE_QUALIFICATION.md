# RC1 corrective security qualification

The prior frozen Trixie image remains the historical evidence baseline, not a deployable successor. The final offline suite reproduced a fail-open missing-latch-row condition and an orphaned partial streamed upload on cancellation.

## Fresh or lost state

Missing privacy or intervention state is now treated as active protection. An authenticated owner must select Secure sign-in / secure take, then explicitly end privacy via secure release, which runs the existing sensitive-tab cleanup. This is required after a fresh installation or recovery of missing latch state. Ordinary release does not initialize a missing secure latch. Never pre-seed a production database to bypass this authorization. Existing valid persisted inactive rows retain their behavior; active rows remain active. If a restored database is damaged or stale, do not infer authorization from a successful file restore.

## Transfers

Cancellation during a streamed upload removes the partial staged file and propagates cancellation; the uploaded file is closed by the existing finally clause. Repeated cancellation, capacity recovery and subsequent successful transfer are regression-tested.

## Qualification and rollback

The existing complete policy suite plus Chromium/Chrome graphical and HTTP/MCP restart probes must pass. Those probes explicitly exercise a fresh protected store and secure owner release. Run the independent paired build comparison on the corrective revision and audit the exact resulting Chromium artifact. Do not inherit the earlier image's audit, advisory decisions, or runtime acceptance. Preserve the old artifact and recovery checkpoint; do not deploy either as a workaround. Source rollback is a reviewed revert; any deployment rollback must restore matching application state and configuration while ingress remains quiesced.

No feature expansion, live state change, advisory waiver or production approval is implied.
