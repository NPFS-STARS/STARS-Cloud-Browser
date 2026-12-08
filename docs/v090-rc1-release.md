# v0.9.0-rc1 — feature-frozen candidate

The accumulated additions since v0.8.0 warrant a minor version rather than a patch. This is the next candidate identity, not a production designation.

- Bounded research, PDF text inspection, named tabs, explicit research checkpoints and response deduplication.
- Improved transfer acknowledgements and integrity, streaming, advisory resource monitoring and lifecycle handling.
- Three independently reported regression suites and reproducibility acceptance.

The earlier v0.8.0-rc1 and v0.8.1 artifacts, approved deployment configuration and recovery identities are retained. The repository's default compose image and historical verification workflows deliberately continue to identify their existing baseline; promotion must use the reviewed protected migration with an exact new artifact digest, not a global tag substitution. The general bundle verifier accepts explicit versions and retains the historical default.

Required before production: remediate outstanding review findings, repeat exact-artifact qualification, independently verify containment and recovery, qualify the Android viewer, reconcile PS-065 and the protected cutover journal. No deployment or release promotion is implied by the version change. See [final qualification](final-qualification.md).

Owner decision: the 24-hour stability observation is a live, post-cutover acceptance gate; it is not required as a separate pre-cutover offline soak. Record actual uptime, resource trends and interruptions before stable promotion.

The stable v0.9.0 designation is reserved for production acceptance.

First defensive correction batch: permanently quiesce retired transfer stores, drain tracked tasks before clearing records, bind a fresh store to the neutral handoff page, revalidate viewer authorization under the handoff lock and invalidate stale viewer work on observed privacy transitions. Source and synthetic regression evidence only until exact-image CI completes. Remaining: complete resource budgets, state generation/preview binding, shutdown and signal acceptance, PDF isolation review and live containment. No production configuration changes.

Second corrective batch: preview revision binding for observed browser transitions and coordinate actions (not proof of exact DOM/layout identity), bounded overflow-page retirement and background staging task count; existing cgroup/tmpfs limits remain the hard backstop. PDF worker stdout is incrementally bounded and worker file-size/descriptor limits added; it remains in the same container and is not a separate security sandbox. Pypdf 7.3.0 retained after preliminary December 7 advisory lookup (https://security.snyk.io/package/pip/pypdf); full exact package advisory disposition remains required. Graphical signal forwarding, stopped production config grace, real containment and independent recovery remain acceptance gates. No production changes.

Graphical shutdown candidate retains authenticated xvfb-run, relays a stop request to Uvicorn through an inherited pipe, and bounds the supervisor wait. The repository template specifies 55 seconds, not yet migrated to the existing protected production configuration. The exact-image restart probe now requires a clean shutdown marker and rejects forced stops. These changes require fresh runtime acceptance; no live recovery or new release approval is implied.

### Graphical shutdown follow-up

Both browser runtime jobs on revision 58e1eb5 failed the graceful-stop gate after the five-tab resource stress passed. The installed Debian xvfb-run script was independently read from a previously qualified local image: it reserves descriptor 3 and closes it before launching the client. A low-numbered inherited shutdown pipe can therefore collide. The corrected supervisor allocates its read descriptor at 10 or above while preserving close-on-exec except for explicit inheritance. The runtime probe now reports fixed shutdown indicators and avoids re-reading a closed log during cleanup. This is a source-level correction supported by wrapper evidence, pending exact candidate acceptance; do not waive the graceful-stop gate.

On revision 48eb732, both real-browser runtime probes recorded three graceful stops each (exit 0, shutdown complete, no forced termination or relay exception). Chrome passed its viewer test; Chromium's viewer polling encountered a transient absent image src during quality selection. The follow-up makes only the polling expressions null-safe, preserving the required image quality, dimensions and bounded wait. Full acceptance must still pass on the new head.
