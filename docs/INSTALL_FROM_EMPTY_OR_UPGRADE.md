# v0.9.1 installation reconciliation — empty host and existing host

This is a source-stage operator workflow for the next release, not authorization to modify a live host. Start with the reviewed source, trusted release evidence, and independent administrative access. The personal-browser experiment is not a prerequisite.

## Phase 0 — classify before acting

Run `sudo python3 scripts/install_readiness.py` from a reviewed checkout. It only inventories local commands, protected file metadata and dedicated Docker resources; never reads credentials or profile contents, and never creates or deletes resources. An unavailable Docker daemon or failed list is UNKNOWN, not ABSENT. Pending journal, partial/orphaned resources and unhealthy/paused/restarting state require review. A present configuration is not proof of correctness. Use existing release guards for exact policy validation.

| Requirement | Genuinely empty host | Existing healthy/stopped installation |
|---|---|---|
| Linux and dependencies | Provision supported maintained Linux, Python 3, Docker Engine and Compose plugin, iproute2, iptables and local administration using reviewed distribution instructions; optional Tailnet client separately | Verify existing tools; reuse functioning versions, do not reinstall |
| Host resources | Prefer 2 vCPU, 4 GiB RAM, 10+ GiB storage; check root and actual Docker data mount | Check both filesystems, current memory and concurrent workloads; never remove rollback images to meet a floor |
| Source | Reviewed exact release checkout; prepare dedicated protected installation directory | Separate candidate checkout, no blind Git pull/copy over live config |
| Browser configuration | Review template and host-specific Compose, guard, seccomp and firewall pins; prepare root-only private configuration and approval/checkpoint directories, using the existing setup guide | Preserve installed host-specific configuration, independent credentials, passkeys and profile. Change only exact reviewed differences |
| Artifact | Verified release bundle; separately authorized import; verify exact image identity and revision | Reuse exact local candidate if already verified; preserve rollback image, import separately only if missing |
| Recovery | Verify genuinely absent project resources; protected preinstall checkpoint including absence evidence, rollback/recovery review | Matching old image/configuration, consistent protected data backup and independent restore/recovery evidence, or exact owner-deferred backup risk |
| Route | offline-draft --baseline absent | healthy-prepare or offline-draft --baseline stopped |
| Existing pending transaction | STOP; use reviewed recovery | STOP; same |

The reference fresh host must match the existing supported network/confinement policy; NAT-only recovery hosts and one-CPU hosts need the reviewed portability path. Do not turn off sandbox, AppArmor, seccomp, host isolation or authentication to make the install succeed. See [SETUP_AND_SECURITY](SETUP_AND_SECURITY.md), [INSTALLATION_PREFLIGHT](INSTALLATION_PREFLIGHT.md), [OFFLINE_RELEASE](OFFLINE_RELEASE.md), and the official Docker installation guide already linked there.

## Phase 1 — verify and prepare

Run install_preflight before import. Cheap prerequisites precede large archive hashes; check Compose, root and actual Docker data filesystem (6 GiB floor each), total and available RAM, CPU, and advertised confinement. Low memory or one CPU stops the standard production path for capacity review. These are conservative screening floors, not an estimate of archive expansion or sufficient resources. Independently review free capacity and effective runtime confinement. For an already imported, independently reviewed artifact, use `install_preflight.py --local-only --version VERSION --revision SOURCE_COMMIT --image-id EXACT_IMAGE_ID`; it checks identity and metadata without rereading a bundle. It is not artifact-origin or runtime acceptance. Use existing exact verified artifacts instead of rebuilding or redownloading them. The v0.9.1 bundle must include the reviewed custom Pillow dependency provenance; do not substitute upstream wheel.

Fresh host: obtain exact reviewed host-specific files and separate credentials using the existing setup guide. The reference templates have historical image pins: do not start them as supplied. Prepare exact candidate-pinned Compose and guard as required by absent-baseline preflight. Ensure absence before any project creation. Use a reviewed preinstall-recovery checkpoint with the exact config file hashes, absence-evidence.json and the required restore/rollback review records; never fabricate a passed review. Import alone does not start a container.

Existing installation: do not re-create a checkpoint or regenerate secrets simply because a newer installer runs. Existing matching approved recovery artifacts may be reused only if still valid and bound to the exact baseline. Healthy path retains the current service during candidate preparation. For stopped upgrades, the existing helper handles reviewed narrow migration switches; PR50 exposes them explicitly. Do not reapply graphical/shared migration to an already migrated configuration. Legacy passkey volume adoption is fingerprint-bound; preserve its canonical declaration. No inferred upgrade flags.

## Phase 2 — protected acceptance and staging

Use INSTALL_STAGES.md. Offline-prepare calls the existing accept mode once; accept already performs its own preflight, eliminating a redundant test invocation. All independent security, recovery, and owner approval gates remain. Fresh/stopped path creates the candidate stopped and separates stage approval from activation. Healthy path uses prepare-only, then separate review and cutover. No automatic rollback or retries.

## Phase 3 — known historical failure handling

- Crashpad missing database: use the existing reviewed diagnostic with writable disposable XDG/profile/cache paths, not a bare browser launch.
- Graphical display missing: use the canonical graphical supervisor/probe, not direct graphical invocation.
- AppArmor namespace denial: stop and use platform-specific reviewed confinement qualification.
- One CPU: standard production 1.25 CPU probe is unsuitable; use reviewed recovery portability qualification.
- PID saturation at 160: retained 256-PID profile, 1536 MiB RAM, 256 MiB shm, 55-second stop grace, 90-second health start. Check exact artifact under actual resource limits.
- Stale Chromium locks or health timeout: stop and use the existing exclusive ownership and protected recovery procedure. Never automatically delete profile locks or retry activation.
- Already adopted passkey volume: preserve exact declaration; do not insert duplicate YAML.
- Missing firewall after reboot: independent guarded-startup verification; no unguarded compose start.
- Incorrect approval fields, expired plan, unresolved journal: stop before stage; use original protected validation, no fabricated approvals.
- Prior pip preferred the upstream Pillow wheel: reuse the custom wheel hash and local-first installation in PR49.
- Older instructions showing direct Compose starts are historical, not the v0.9.1 production path.

## Phase 4 — acceptance and closeout

Actual independent browser/MCP/mobile, restore/recovery, resource and guarded reboot acceptance remain separate. Preserve owner-accepted historical v0.9.0-rc1 stability as historical evidence; v0.9.1 has fresh acceptance. Retain rollback and verify external readiness before closeout. Source tests do not certify either installation path. A clean-host provisioning rehearsal and a healthy and stopped upgrade rehearsal on the independent recovery host are required before calling this turnkey.

Not implemented by these wrappers: installing OS packages, creating installation-specific credentials, automatically rendering host-specific network policy, generating independent recovery approval, importing/retagging images or changing live service configuration. These are intentionally separately reviewed operator phases, not hidden omissions. The existing approved helper remains authoritative.
