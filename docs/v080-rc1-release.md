# v0.8.0 RC1 — release preparation and acceptance

Status: **candidate source staged, not approved or deployed**. This branch includes the accepted AI-first design from PR #6, the v0.7 release-helper work, and current main. The separate personal-desktop experiments (PRs #4/#5) are not RC1 prerequisites. Preserve them for future research.

## Evidence

The source baseline `cabd27532828d82c7d25447649d536bd5809c058` passed [CI run 47609462991](https://github.com/NPFS-STARS/STARS-Cloud-Browser/actions/runs/47609462991): 136 tests, 3 subtests, both graphical engine jobs and both offline HTTP/MCP service-process acceptance probes. This applies to that revision and those test artifacts, not a subsequently rebuilt production image.

Read-only reference VPS observation: existing v0.6.0 service is healthy, UID 10001:10001, read-only root, nonprivileged, loopback-only host binding and restart policy no. Root filesystem has 23 GB available. This is live preflight observation, not network containment or restore acceptance. No production files, containers, credentials or scheduler have been changed.

## Candidate artifact

The RC1 CI workflow checks out the explicit source revision, runs policy tests first, and tests each graphical engine inside disposable offline containers. After Chromium acceptance it exports only the Chromium image as `stars-cloud-browser:0.8.0-rc1-local`, with revision label, image ID, archive SHA-256, Debian and Python package inventories and run number. The candidate artifact is short-lived CI evidence, not a published production release. Official Chrome is tested as a local build only and its binary image is not exported. Verify overall run success (including Chrome), source revision, image ID and checksums independently before using any candidate. No production credentials or data belong in the artifact.

Package inventories record actual build inputs; dependency ranges and mutable package repositories mean independent reproducibility is not yet proven. Candidate checksum verification is not release signing or independent provenance. Release signing remains deferred until after v1.0.

## Required go/no-go evidence

| Gate | Current state | Required evidence |
| --- | --- | --- |
| Main reconciliation | Source baseline includes main, no divergent commits at comparison | Review complete PR diff and rerun on final candidate |
| RC1 artifact | CI scheduled by PR | Final run green, archive checksum and exact image ID verified |
| Host containment | Not verified for RC1 | Independent current host/network acceptance without widening access |
| Recovery | Not verified | Consistent protected configuration, profile and passkey-state backup; checksum and restore rehearsal |
| Mobile/passkeys | Not verified for RC1 | Owner device acceptance and explicit human handoff |
| Service cold boot | Not verified | Approved isolated restart/restore acceptance and scheduler validation |
| Cutover | Not approved | Exact host-specific approved change plan, independent recovery and external acceptance |

WebRTC, audio and Firefox automation remain follow-on features, not RC1 requirements. Existing bounded MJPEG remains the viewer transport.

## Migration and rollback boundaries

Compare the actual installed v0.6.0 configuration with the reviewed RC1 configuration before making any change. The existing release helper accepts pin-only image changes and explicitly refuses changes to runtime environment, network, ports, mounts and sandbox settings. If enabling graphical mode or another RC1 setting requires a configuration change, use a separately approved migration plan rather than forcing it through the pin-only helper. Preserve Tailnet-only viewer ingress, separate MCP credentials, existing sandbox, resource limits, owner grant policy, scheduler and independent recovery access.

Before any approved cutover: independently review the full source diff, verify the candidate artifact, establish owner session clearance and ingress/scheduler coordination, prepare the matching protected backup and perform an independent restore rehearsal. The v0.6.0 image and matching state/configuration must remain recoverable. A rollback must not discard a pending private or intervention latch or silently re-enable AI; preserve paused access and independently verify the matching restored state. If the rollback prerequisites cannot be proven, keep the browser stopped and use the reviewed recovery path. Never use an image-only downgrade as a substitute for a safe restoration.

No live change is authorized by this document. Use [RELEASE_HELPER.md](RELEASE_HELPER.md) for gate semantics; do not manufacture approval or mark unrun gates passed. PS-065 remains the central engineering record.
