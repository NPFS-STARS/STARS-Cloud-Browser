# Release helper — reference VPS, staged

The [release helper](../scripts/release_guard.py) accompanies [the SSH upgrade runbook](SETUP_AND_SECURITY.md#14a-updating-an-existing-installation-from-ssh). It is intended for future independently accepted releases of the reference single-service Compose deployment. It is not an installation script, an acceptance-evidence generator, or a way around a blocked test. No production files or scheduler are changed by adding it to the repository.

## Quick start

Start with `sudo python3 release_guard.py doctor` from a reviewed copy of the helper. It lists the installed version, local image tags and IDs, free storage and unresolved recovery state without selecting or approving a release. Compare the candidate against the reviewed release manifest. `--help` describes each mode. The dry run now prints each check and its elapsed time; failures identify the stage and a sanitized reason without dumping subprocess output or secrets. The cutover prompt displays the current version, target version, exact image ID and recovery checkpoint before requiring confirmation.

## Modes

- `doctor`: read-only image inventory and next-step guidance. A pending recovery journal returns nonzero. An inventory listing is not acceptance evidence.

- `test`: read-only preflight; checks local candidate image ID, existing service health, non-root/read-only/loopback baseline, dedicated network, exact persistent volume scope, capability and namespace restrictions, seccomp presence, bounded resources, Compose ownership, disk, firewall and Compose validation. It does **not** launch a candidate, generate an acceptance receipt, or certify runtime behavior.
- `smoke`: preflight plus offline dependency verification, Chromium version, sandbox startup and JPEG capture, using the exact candidate image ID. Temporary containers have no network, host mounts, production secrets or published ports; the installed seccomp policy must match its guard pin. Smoke is not full runtime security acceptance and produces no approval record.
- `status`: inspect a protected plan, show every gate as passed, failed, blocked, not run or missing, and exit nonzero when the plan is not ready. This is plan-field reporting, not evidence generation.
- `checkpoint-config`: create an exclusive root-only configuration checkpoint and verify file hashes. Copies only Compose, guard and seccomp; no live profile, auth database or `.env` contents. Writes a deliberately distinct `config-checkpoint.json`, never the complete recovery manifest required for cutover.
- `journal`: read-only recovery status for an unresolved maintenance transaction. The pending journal survives process interruption; it does not execute recovery.
- `cutover`: guarded maintenance for an independently accepted artifact, using a root-protected, short-lived administrator approval plan. Refuses incomplete evidence, unexpected pins, changed configurations, missing recovery checkpoint and missing protected approval. Does not build or pull images, change credentials, alter firewall rules outside the existing guard, delete volumes, remove Singleton locks, or automatically downgrade.

From a reviewed checkout, run the read-only preflight with values from the release manifest, substituting actual values for placeholders:

~~~bash
sudo python3 scripts/release_guard.py test --tag <CANDIDATE-TAG> --image-id <EXPECTED-IMAGE-ID>
~~~

A successful preflight or basic smoke is **not** full runtime acceptance. The new modes support routine release preparation; see `release_guard.py --help` for parameters. If full acceptance remains blocked, stop; do not use the cutover mode. The script never converts smoke or a config-only checkpoint into a passed security gate or complete recovery manifest.

## Cutover prerequisites

The authorized VPS administrator approves the host-specific maintenance plan after independently verifying the exact artifact and all required evidence and preparing the protected recovery checkpoint. The helper does not manufacture acceptance evidence or approval. Do not treat a blocked test as a pass.

The operator's approval directory is `/opt/stars-cloud-browser/security/release-approvals/` (root-owned, mode 0700). The helper expects an administrator-approved JSON plan in that directory, root-owned and not group/world accessible, and revalidates it before the first production change. No signing key, detached signature or OpenSSL verification is required before v1.0. **This uses local root administration as the trust boundary, not independent cryptographic attestation.** The original signing implementation, tests and documentation are preserved on [feature/post-1.0-release-signing](https://github.com/NPFS-STARS/STARS-Cloud-Browser/tree/feature/post-1.0-release-signing); revisit signer custody and integration after v1.0.

The protected approval plan binds an upgrade direction, explicit approval, old/new tags and exact image IDs, candidate source revision, UTC expiry within 24 hours, independently reviewed evidence reference, SHA-256 hashes of existing Compose, guard, seccomp and private configuration, and a pinned checkpoint manifest. All named gates in `REQUIRED` must be independently established as passed, including actual artifact runtime acceptance, privacy/restart, regression and concurrency, negative authentication, resource limits, backup/rollback review, scheduler coordination, session clearance, ingress quiescence and independent recovery. A source test or a prior candidate's runtime result is not sufficient.

The protected recovery folder under `/opt/stars-cloud-browser/backups/<CHANGE-ID>/` must contain an approval-plan-pinned `release-checkpoint.json` with the old image ID and hashes of the matching `compose.yaml`, `startup_guard.py`, `auth-backup`, `profile-backup` and `source-backup` artifacts. The latter names are the helper's checkpoint convention, not files that already exist on every VPS. Each artifact must have been created through the separately reviewed backup procedure and verified for restore compatibility. Hash validation alone does not prove restorability. Do not publish those files or the private configuration hash.

The complete recovery manifest must declare `kind: complete-recovery`; empty backup files and duplicate JSON keys are rejected. This is an additional format/integrity check, not a substitute for restore verification.

The approved maintenance plan must independently quiesce viewer/MCP ingress and coordinate the actual installed scheduler throughout the change; the helper's exclusive lock only prevents concurrent invocations of itself. Keep independent SSH/provider-console recovery available. Do not use the helper for migrations that alter container environment, network, volumes, ports, sandbox or other runtime security settings; those require a separate reviewed change.

For a future accepted release, after administrator approval, backup and maintenance prerequisites are met, the operator invokes cutover with the authorized plan path. It asks for the full approved image ID before stopping the existing browser. There is no force or skip-acceptance option.

## Failure and verification

The helper pins subprocesses to the local Docker socket and reference Compose project, rather than inheriting caller Docker/Compose overrides. Health checks ignore proxy settings and reject redirects. It refuses unsafe container settings rather than merely comparing two potentially unsafe configurations.

The helper checks the prior and candidate image IDs, validates configuration and checkpoint hashes, makes narrow pin-only changes, recreates stopped, compares container containment and original mounts, and invokes the existing firewall-first startup guard. It verifies local health and boundary after startup. It does not prove external HTTPS, physical device or MCP acceptance; complete those independently before closing maintenance.

Before stopping the browser it durably creates `cutover.pending.json` in the protected approval directory. It records maintenance intent, stopped state, pin writes, stopped candidate creation, startup intent and local acceptance. A new cutover refuses to proceed while this journal exists. On failure after maintenance begins, it attempts to stop the browser, verifies the stopped state where possible, records the failure phase and leaves the checkpoint in place. A successful local check deliberately leaves external acceptance pending. Use `journal` to inspect the phase; a reviewed host-specific recovery/acceptance procedure must resolve and archive the journal before another cutover. There is no automated journal-clearing or rollback command. SIGTERM/SIGHUP handling is best effort; abrupt process death or power loss leaves the last durable phase, not proof of the actual container state. It does **not** silently restore an older image: v0.6 and earlier do not enforce the v0.7 privacy latch. Keep ingress and scheduler quiesced, inspect the failure, and use the reviewed matching rollback plan. If stopping fails, use the independent recovery console. A full host rollback rehearsal remains required.

## Evidence and limitations

Operator UX revision `0e8ae91ad79edd35d925a80c5b294d2cfbc88b55`: 44 targeted tests, 124 full regression tests and three subtests passed; compilation passed. Live read-only doctor and timed preflight passed on the reference VPS with v0.6.0 running and RC3 staged. Seven checks completed in approximately 0.25 seconds (sum of rounded stage timings); this is a single observation, not a performance benchmark. No acceptance gate was changed, no candidate was started and no production service was modified. Repeated integrity checks at the interactive approval boundary remain intentionally uncached.


Hardened helper source revision `d829401c83417388026074d8cebebbd138158c21`: 40 targeted tests and 120 full regression tests plus three subtests passed; compilation passed. The stricter read-only `test` mode also passed against the actual reference VPS and exact staged RC3 image. This verifies preflight compatibility only. Journal transitions, failure containment, environment isolation and unsafe-setting rejection were exercised with simulated host operations; no real crash/power-loss, candidate runtime acceptance, full backup restore or cutover rehearsal was performed. Production was not changed.


Expanded helper source revision `0e9e4f5e0a405da1a21c8591e04fe93e1a417efd`: 23 targeted tests, 103 full-suite tests and three subtests passed; compilation passed. The new tests mock Docker calls and verify offline containment, exact image selection, unique probe cleanup, seccomp pin rejection, explicit blocked/missing gate reporting, and config-only checkpoint isolation. No actual candidate smoke, full runtime security acceptance, live checkpoint or cutover was executed by this revision's test run. Full data backup creation and independently verified runtime security acceptance remain separate release operations.


Historical signed-helper source revision `995dcf3f43abc0ebbd1e0a89dd154ea03b470f1f`: 17 targeted release-helper tests passed; full suite 97 tests and three subtests passed. Administrator-only revision `0993994a2dcc4be1d5c64bbd66203f4f1be23e56`: 18 targeted tests and 98 full regression tests plus three subtests passed. The added test verifies unsigned protected plans without a signing subprocess and rejects blocked runtime evidence. Tests simulate host operations, including stop-on-failure, wrong candidate boundary and absent approval. Python compilation passed. **No real cutover or backup restore rehearsal has been performed with this helper.** The helper has not been installed on the production VPS. RC3 remains staged with its exact-artifact acceptance gate outstanding; no approval exists for it through this helper.
