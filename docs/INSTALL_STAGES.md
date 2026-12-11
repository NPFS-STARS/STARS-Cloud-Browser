# Guarded Cloud Browser installation stages — v0.9.1 candidate

This is the next-version operator interface, not approval to modify the running v0.9.0-rc1 browser. Use an independently reviewed, protected source checkout. All commands are run individually under the existing authorized local administrator account. Do not use a remote Docker context. Never copy production credentials to the test host.

## Stop 0 — host preparation (operator-owned)

Begin with [the empty-host and upgrade reconciliation](INSTALL_FROM_EMPTY_OR_UPGRADE.md) and the read-only `sudo python3 scripts/install_readiness.py` inventory. Then start from a supported Linux Docker/Compose installation, with AppArmor and seccomp, independently reviewed host-specific firewall/Compose/guard, separate recovery access, root-protected configuration, approvals and checkpoints. The scripts do not install OS packages, edit firewall/SSH/Tailnet policies, generate credentials, enable schedulers, or install the helper files on a live host. Follow INSTALLATION_PREFLIGHT.md and SETUP_AND_SECURITY.md for that separately reviewed provision. A fresh host and a stopped upgrade use the existing absent/stopped protected path; do not infer absence from a failing Docker query. A host with an unresolved journal must stop and follow reviewed recovery.

## Stop 1 — verify an offline release bundle, then separate import

```sh
sudo python3 scripts/install_preflight.py /path/to/verified-bundle --version VERSION --revision SOURCE_COMMIT --run RUN_ID --image-id EXACT_IMAGE_ID --sums-sha256 REVIEWED_SHA256SUMS_DIGEST
```

The checksum-list digest must be obtained independently from the trusted release evidence, not calculated from an untrusted download and then treated as approval. The existing bundle checker verifies exact payload coverage and inner identities. Host preflight requires the local Unix socket, Linux, at least 6 GiB free on both root and actual Docker data filesystems, Compose, advertised AppArmor/seccomp, and reviewed RAM/CPU screening. These floors do not prove sufficient capacity for archive expansion or concurrent workloads. A one-CPU host requires the separately reviewed recovery portability path. Keep the verified bundle protected from modification and recheck its hashes immediately before any authorized import. Confirm artifact origin and tag ownership; do not replace existing tags or import an unreviewed archive. Import is deliberately a separate operator action under the existing offline release procedure. Verify the exact image ID and source label after import. No service starts at this step. For an already imported, independently reviewed image, use:

```sh
sudo python3 scripts/install_preflight.py --local-only --version VERSION --revision SOURCE_COMMIT --image-id EXACT_IMAGE_ID
```

This avoids rereading a large archive or redownloading a matching artifact; it checks local identity, tag, revision and image metadata, not origin, full runtime or approval. The historic bundle verifier still has pinned direct dependency checks; revise those with evidence when the next release changes them.

## Path A — existing healthy installation

```sh
sudo python3 scripts/install_steps.py healthy-prepare --tag stars-cloud-browser:VERSION-local --image-id EXACT_IMAGE_ID
```

The new release_guard prepare-only mode performs the existing smoke and isolated runtime acceptance, then creates an exclusive unapproved draft. An existing plan, unresolved journal, bad identity or failed probe stops preparation. It cannot enter cutover. It records observed tests, not independent gate passes.

STOP 2: independently review all 11 release gates, verify a matching protected checkpoint and approve the exact short-lived plan. A configuration-only checkpoint is not complete data recovery. The owner-deferred backup policy remains an explicit recorded risk decision, never a verified restore. Do not weaken existing confinement or bypass failed tests.

```sh
sudo python3 scripts/install_steps.py healthy-review --plan /opt/stars-cloud-browser/security/release-approvals/VERSION.json
```

STOP 3: coordinate scheduler, ingress and owner session; retain independent administrative access. Review the plan before separately invoking the existing protected cutover:

```sh
sudo python3 scripts/install_steps.py healthy-cutover --plan /opt/stars-cloud-browser/security/release-approvals/VERSION.json
```

This delegates the exact-image confirmation, durable journal, configuration and boundary rechecks to release_guard. Local readiness is not external acceptance.

## Path B — stopped upgrade or new installation

```sh
sudo python3 scripts/install_steps.py offline-draft --baseline absent --tag stars-cloud-browser:VERSION-local --image-id EXACT_IMAGE_ID --checkpoint-id REVIEWED_CHECKPOINT --plan /opt/stars-cloud-browser/security/release-approvals/stage.json
```

Use stopped instead of absent for an existing intentionally stopped service. The protected offline helper checks the actual baseline; residual volumes/networks must be reviewed. The wrapper exposes the existing reviewed stopped-only migration switches (`--legacy-passkey-volume`, `--graphical-shared`, `--stop-grace-upgrade`, `--memory-upgrade`). Select only explicitly reviewed changes needed by this exact baseline. Do not repeat migrations.

```sh
sudo python3 scripts/install_steps.py offline-prepare --plan /opt/stars-cloud-browser/security/release-approvals/stage.json
```

The offline accept mode includes its own protected preflight; do not repeat a redundant test invocation. STOP 3: independently review the observations, existing 11 gates, checkpoint, separate stage approval, and maintenance coordination. No automatic staging on successful tests.

```sh
sudo python3 scripts/install_steps.py offline-stage --plan /opt/stars-cloud-browser/security/release-approvals/stage.json
```

STOP 4: the candidate is stopped. Independently review the exact staged boundary and approved activation plan, then use:

```sh
sudo python3 scripts/install_steps.py offline-activate --plan /opt/stars-cloud-browser/security/release-approvals/activate.json
```

The original helper owns every protected journal and identity check; the wrapper performs exactly one stage. It has no force, skip, automatic retry, or journal deletion.

## Stop 5 — external acceptance and closeout

With the exact applicable activation plan, complete independent actual MCP, attended mobile, containment, negative auth, and resource/recovery checks. Review the running transaction using the existing closeout helper:

```sh
sudo python3 scripts/install_steps.py observe-running --plan /opt/stars-cloud-browser/security/release-approvals/activate.json
```

Obtain a distinct, protected closeout review before invoking:

```sh
sudo python3 scripts/install_steps.py finalize-running --plan /opt/stars-cloud-browser/security/release-approvals/activate.json --review /opt/stars-cloud-browser/security/release-approvals/closeout-review.json
```

For the healthy path, use its actual approved activation/cutover plan instead. Review applicability with the existing closeout tool; the wrapper cannot resolve an incompatible historical transaction. STOP 6: scheduler enablement, guarded reboot, and post-reboot stability are separate. Follow the existing protected procedure; do not announce a stable release from this command.

On failure or interruption: stop. Keep the checkpoint, prior image and journal. The read-only journal command reports unresolved state:

```sh
sudo python3 scripts/install_steps.py journal
```

Do not retry, force start, overwrite a plan, delete a profile or clear the journal. Recovery requires the existing independently reviewed recovery plan. No automatic downgrade.

## Qualification status

Exact source blobs verified; 31 source tests passed in isolated temporary storage using mocks, including independent bundle identity, fail-fast execution, explicit baseline and plan selection, no automatic cutover, existing-plan refusal, failed-acceptance refusal and distinct closeout review. No host install, live candidate activation, independent recovery, or production acceptance executed. The next-version full runtime probe must be reconciled with PR #49's new tool inventory before candidate acceptance; a probe failure must not be waived. The wrapper is intentionally not a turnkey clean-OS bootstrap or credential installer.
