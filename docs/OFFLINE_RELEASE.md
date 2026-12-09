# Offline release path (stopped upgrade or fresh install)

Use this secondary path only when the service is intentionally stopped or the dedicated Compose project has never been installed. The original healthy-running upgrade remains unchanged. Never infer absence from a Docker failure.

## Scope and prerequisites

The reviewed `scripts/offline_release.py` and `scripts/release_guard.py` must be installed together via an approved host change. Docker, protected reference directory, reviewed Compose, startup guard, firewall, seccomp policy, root-only .env, release approval directory and checkpoint directory must already exist. This is not an unattended OS bootstrap or credential provisioning tool.

- Stopped: exact existing container, image, volumes, network, ownership and containment must match. Only old/new image pins and the qualified 160-to-256 PID ceiling may change. Other boundary differences stop staging; separately review them instead of weakening comparison.
- Absent: successful Docker listings must show no project containers, expected named volumes or network, including orphaned resources. Pre-provision the candidate-pinned Compose/guard and 256-task ceiling. Any residual project state requires recovery review, not a fresh-install label.
- Import the independently reviewed exact candidate locally before running either path. No automatic pull/build or credential manipulation.
- Independently coordinate scheduler and ingress before any staging; keep them quiesced until external acceptance or reviewed recovery. This helper shares the existing release lock/journal; it does not control unrelated schedulers.
- Recovery checkpoint: stopped uses the existing complete-recovery format plus matching seccomp/firewall files, restore-evidence.json and rollback-evidence.json. Fresh uses preinstall-recovery, baseline absent, image null, matching config hashes, restore/rollback evidence and absence-evidence.json. Both require independent review, cutover_eligible true, independent_review_pending false and exact file hashes; no invented evidence. Fresh rollback means returning to a reviewed absent baseline, not deleting volumes indiscriminately.

## Commands (reviewed operator, not authorization)

```sh
sudo python3 scripts/offline_release.py draft --baseline stopped --tag CANDIDATE_TAG --image-id EXACT_IMAGE_ID --checkpoint-id REVIEWED_CHECKPOINT --plan /opt/stars-cloud-browser/security/release-approvals/offline-stage.json
sudo python3 scripts/offline_release.py test --plan /opt/stars-cloud-browser/security/release-approvals/offline-stage.json
sudo python3 scripts/offline_release.py accept --plan /opt/stars-cloud-browser/security/release-approvals/offline-stage.json
```

Use `--baseline absent` instead for a clean first deployment. Draft is exclusive, root-only and unapproved. It collects configuration/boundary digests without emitting private values. Test is read-only; accept launches disposable probes with no production volumes or network. Neither promotes gates. A protected independent stage approval must satisfy all 11 existing gates, exact checkpoint and expiry within 24 hours.

```sh
sudo python3 scripts/offline_release.py stage --plan /opt/stars-cloud-browser/security/release-approvals/offline-stage.json
```

Stage prompts for the exact candidate ID, rechecks inputs, writes a durable shared journal, creates the candidate stopped, checks boundaries, and applies/checks the pinned scoped firewall. No browser is started. It outputs a protected staged boundary digest. Independently review the resulting container, firewall and recovery path. Create a separate protected activation plan from the stage plan, adding activation_approved=true, target_boundary_sha256 equal to the verified staged digest, activation_evidence_ref, and refreshed short expiry. All other stage fields must remain identical.

```sh
sudo python3 scripts/offline_release.py activate --plan /opt/stars-cloud-browser/security/release-approvals/offline-activate.json
```

Activation requires the matching journal phase and exact staged container ID, image, resources, security boundary, pins, protected checkpoint and firewall. Starts the inspected container ID, never compose up. Local health and boundary checks leave external acceptance pending. Both paths fail closed; a failed or interrupted journal must be reconciled under the independently approved recovery procedure. There is no force mode, automatic downgrade, destructive cleanup or journal-clear command.

## Evidence limits

Source/mock tests are not host acceptance. Real Docker Compose compatibility, host confinement, firewall negatives, restored application state, scheduler and owner/device acceptance remain required. A fresh host without a public IPv4 interface requires an independently qualified host policy; do not bypass the reference firewall guard. Existing older checkpoints may lack the additional files and require a new reviewed recovery checkpoint. Neither an audit-only PR nor a test pass authorizes deployment.


## Owner-deferred data-backup verification

Independent data-backup or application-restore verification is a recommended
default, not an unavoidable requirement when the administrator explicitly
accepts the risk for an exact protected release plan. The administrator may
set `backup_verification` to `owner_deferred`, `backup_risk_accepted` to
true, and `backup_risk_reason` to the recorded reason. Omission preserves the
original required-verification policy. An unapproved draft cannot authorize a
change. The plan and durable journal record the actual policy; an owner-deferred
backup is never reported as a verified restore.

This option still requires an intact, hash-pinned configuration checkpoint
matching the installed Compose, startup guard, seccomp and firewall. For an
absent baseline, absence evidence is still required. The same decision applies
to staging and activation, and may not be changed between them. All eleven
release gates, including independent administrative recovery access and a
reviewed rollback plan, remain mandatory. Backup recovery itself may remain
unverified; the rollback plan must disclose that limitation. This option does
not permit removal of the only recoverable state, bypass of isolation,
authentication, scheduler or owner-session controls, or fabrication of evidence.
Existing backups need not be destroyed. A later owner can select required
verification again. No production migration is performed by this policy change.


## Legacy local passkey volume and graphical migration

For an explicitly reviewed stopped baseline only, `draft --legacy-passkey-volume`
pins the original dedicated, unlabeled local passkey volume's Docker metadata.
The expected exact volume name, mount destination, exclusive attachment, local
driver, lack of options and full metadata fingerprint are rechecked at each
stage. Compose declares the existing volume external by its exact name; it is
not copied, relabeled, recreated or deleted. Fresh installs cannot use this path.
On a subsequent stopped upgrade, keep the legacy metadata fingerprint and
exclusive attachment checks. An already canonical external declaration is
preserved byte-for-byte; conflicting or duplicate declarations fail closed.
Do not reapply graphical/shared migration flags to an already migrated baseline.

The optional `--graphical-shared` draft switch adds only the two reviewed
render/profile environment values. The boundary comparison models exactly
those additions and the 256-task ceiling, while continuing to reject any other
runtime change. Both choices are included in the protected plan identity. No
approval or recovery evidence is inferred by drafting.


## Docker AppArmor creation lifecycle and narrow failed-stage reconciliation

On AppArmor-enabled Docker hosts, a never-started container can report an empty
`AppArmorProfile` even though Docker will apply its default enforced profile
when started. The observed VPS probe confirmed blank at create, then
`docker-default (enforce)` inside the isolated runtime. Staging may model the
expected default profile only when the candidate is demonstrably never
started, Docker reports AppArmor support, and no explicit AppArmor override
exists. Running activation still requires the actual profile and enforcement
readback. This does not permit unconfined execution.

If a previously approved stopped upgrade failed at this creation-time check,
`recover-stage --plan STAGE_PLAN --recovery-plan RECOVERY_PLAN` may reconcile
only the exact never-started candidate. The separate root-protected recovery
record must contain schema 1, approved=true, direction
`recover-never-started-stage`, the original plan identity, exact failed journal
SHA-256, exact candidate ID, reviewed evidence reference and a short expiry.
The helper rechecks the original checkpoint, image, firewall, exclusive volumes,
configuration pins, and reconstructs the original approved boundary by
reversing only the approved PID/render changes and expected default profile.
It records the prior failed phase and journal hash, never clears the journal,
never starts a container, and never changes data. A separately approved
activation plan is still required. Any drift or evidence of a previous start
refuses this recovery path.

## Explicit shutdown budget and memory migration

For a stopped upgrade to v0.9.0-rc1, the draft options `--stop-grace-upgrade` and `--memory-upgrade` bind the existing exact container stop timeout and memory limit to the reviewed plan. The supported stop-timeout migration is from an unspecified Docker default or an explicitly configured 10 seconds to 55 seconds. The memory migration continues to use the qualified 1536 MiB target. Target Compose content remains hash-pinned. Staging and activation verify the new stop timeout separately, preserving historical boundary-hash compatibility. Neither option authorizes a pending-journal reset, nor does it relax recovery, containment, approval or activation requirements. The previous journal must be resolved through its own reviewed procedure before drafting another upgrade.


## Interrupted activated transaction: protected disposition evidence

`scripts/transaction_closeout.py observe --plan HISTORICAL_ACTIVATION_PLAN`
checks the historical plan identity, journal, exact previously-started and now
stopped container, retained rollback image, configuration and checkpoint,
exclusive storage and installed firewall. An expired historical approval is
evidence only. It does not authorize a new action.

After a separate reviewer has checked independent recovery, ingress and
scheduler coordination, a root-protected disposition review may bind the
observation fingerprint, review evidence, and expiry. The `record` mode
requires that review, an exact journal confirmation and a repeated observation.
It publishes the exact original journal bytes and the disposition as an
exclusive, durable historical receipt. It records external acceptance as
unverified; it never marks the successor approved. A conflict stops; an
identical repeated receipt does not replace history. The pending journal remains
the authoritative gate until a separate finalization approval is reviewed.
Recording alone does not authorize retirement or startup.

For automatic recovery after completed acceptance, migrate the existing
scheduler to the independently reviewed `security/scheduled_startup.py`
entrypoint. It shares the cutover lock and inhibits startup while any pending
journal exists. The scheduler itself must remain disabled throughout maintenance;
neither receipt creation nor this source change enables it. Preserve the
original healthy-running release path and its independently approved activation.
A root-protected review is a record of independently obtained authorization,
not cryptographic proof of reviewer identity.

Qualification adds integrity tests to Suite A, interruption and duplicate
receipt tests to Suite B, and successor-gate and scheduled-startup tests to
Suite C. Fixtures do not touch production. Separate administrative closeout and
new release approval remain necessary.


### Separately authorized finalization

The new `finalize` mode accepts the historical activation plan and a separate
root-protected finalization review. The review must bind the exact history
receipt digest, observation fingerprint and journal digest, identify the
independent reviewer and recovery/ingress/scheduler evidence, expire within
24 hours, explicitly retain unverified external acceptance and deny successor
approval. The scheduler must be disabled and ingress quiesced. The helper
rechecks the original historical configuration, stopped container, boundary,
checkpoint and rollback image before and after interactive confirmation.

The transaction lock serializes publication. A durable successor startup hold
and exclusive retirement authorization are written first. The exact original
journal is archived under a digest-specific name and the directory synced
before retiring the pending directory entry. Interrupted operations keep the
pending record or its byte-exact archive; identical retries never replace
history. Finalization changes no application data or live service state.
A conflicting archive, changed journal or another pending transaction stops.

A subsequent deployment requires a new independently approved plan, all
existing release gates and separate activation. The startup hold remains
until independently accepted successor closeout and reviewed scheduler
enablement; finalization does not release it. This release adds no automatic
hold removal or production activation. Qualification uses synthetic protected
fixtures, not the live journal.

Archives use independent file bytes, not a hard link to the mutable pending record. Each authorization receipt is named by both journal and authorization digests, allowing a fresh independent review after an interrupted or expired attempt without replacing prior evidence. An identical post-retirement retry verifies its receipt and re-syncs the directory without changing transaction state.


### Recovering a failed health-start without resetting history

For a previously started, now exited and unhealthy stopped-upgrade candidate, the normal activate and historical-success closeout commands still refuse the failed journal. The dedicated `retry-activation` operation requires an unexpired protected activation plan and a separate, fresh root-protected recovery approval in the release-approvals directory. The recovery reviewer must confirm the actual startup fault was addressed, the rollback path remains available, ingress and scheduler remain quiesced, and the external acceptance remains unverified. This is a bounded retry, not a rollback or a new release approval.

The recovery record must specify schema 1, approved true, direction `retry-failed-activation`, expiry no more than 24 hours ahead, reviewer and independent recovery/scheduler/ingress/evidence references, external_acceptance unverified, scheduler_state disabled, ingress_state quiesced, activation_plan_sha256, journal_sha256, candidate_id, target_boundary_sha256, checkpoint_sha256, hold_sha256, and the protected remediation_evidence_name and remediation_evidence_sha256. These identify the specific reviewed inputs; the helper does not create or infer approval evidence.

The operator uses `offline_release.py retry-activation --plan ACTIVATION_PLAN --recovery-plan RETRY_APPROVAL` and types the exact candidate image ID interactively. The helper refuses missing or changed inputs, a nonmatching project or container, an active consumer, OOM or ambiguous non-health failure, absent startup hold, expired approval, changed boundary, recovery checkpoint or firewall. It archives the original failed journal bytes durably under their SHA-256 before writing a new startup intent referencing the archived failure and retry approval. It never clears the pending journal or restages the container. The existing local health, runtime AppArmor, boundary and firewall checks still apply. A second failure requires another independently reviewed recovery record bound to the new journal; no automatic retry is provided. Successful local acceptance still leaves external acceptance pending and startup held. Do not enable ingress or automatic restart before the separate acceptance and scheduler review.


### Accepted running-candidate closeout

The historical stopped/interrupted disposition remains unchanged. A successful running candidate has its own administrative closeout:

`transaction_closeout.py observe-running --plan ACTIVATION_PLAN`

The observer requires the exact approved offline journal, candidate image/container, running boundary, configuration pins, checkpoint, retained rollback image where applicable, healthy local application, enforced runtime AppArmor, exclusive profile, scoped firewall and a protected reviewed scheduler wrapper. It refuses an incomplete 24-hour running observation, OOM, restart count, or a changed startup hold. Uptime alone does not establish stability; the independent review must also cite actual resource and health observation evidence.

After independent review, `transaction_closeout.py finalize-running --plan ACTIVATION_PLAN --review RUNNING_REVIEW` requires a fresh root-protected approval bound to the exact activation plan digest, observation fingerprint, pending journal digest and hold digest. It must record schema 1, approved true, direction `finalize-running-candidate`, external_acceptance passed, scheduler_state disabled, ingress_state private-tailnet-verified, stable_production false, reboot_acceptance pending, the unchanged backup_verification disposition, reviewer, expiry within 24 hours, and a gate map with passed status and nonempty independent evidence references for phone, physical_passkey, tls, live_mcp, recovery_review, stability_24h and scheduler_review. These evidence references are reviewed attestations, not automated proof or a replacement for the underlying tests.

The operator types the exact pending journal digest interactively. The helper repeats its observations and validates the approval, durably archives both original records and the authorization, retires the pending journal, then retires the startup hold last. An interrupted retirement with the same valid review may resume against the identical archives and unchanged candidate. Conflicting history, expired approval, missing evidence or a changed live state fail closed; do not manually remove records. A completed duplicate with identical observed state verifies the archives without writing a new approval. The scheduler remains disabled throughout; no restart, automatic-start enablement, container recreation, configuration change or production promotion occurs here. A separate reviewed scheduler enablement and actual recovery/reboot acceptance are still required before stable designation. If acceptance or the running instance changes, use a new reviewed recovery procedure, not the historical success receipt.


### Reboot-first qualification order

The owner may explicitly select reboot before the stability observation. This changes the qualification order, not the required security evidence or the meaning of stable production.

Use `transaction_closeout.py observe-pre-reboot --plan ACTIVATION_PLAN` to obtain the separate running observation. It requires the same exact running candidate, checkpoint, containment, local readiness, firewall, sole running volume consumer and protected scheduler wrapper as `observe-running`, but records `qualification_order: reboot-then-stability` and `stability_24h: pending` instead of requiring elapsed pre-reboot uptime.

Use `transaction_closeout.py prepare-reboot --plan ACTIVATION_PLAN --review RUNNING_REVIEW` only after the same independent review of phone, physical passkey, TLS, live MCP, recovery and scheduler evidence. The protected review must use direction `prepare-reboot-qualification`, qualification_order `reboot-then-stability`, stability_24h `pending`, and gates.stability_24h.status `pending` with a reference to the actual planned post-reboot observation. The other gate statuses remain passed. External acceptance must be passed, scheduler disabled, private ingress verified, reboot_acceptance pending, stable_production false. Exact approval bindings, confirmation, expiry, archival, drift checks and interrupted-retirement behavior remain unchanged. A successful command retires the maintenance journal and hold with explicit pending qualification evidence; it does not enable the scheduler, restart anything, or grant stable production.

Independently verify the existing scheduler is disabled, retain its previous definition, replace it with the reviewed wrapper without creating a competing active job, verify firewall-first startup and recovery access, and separately authorize the actual host reboot. The operator must confirm the host is back on a different boot identity and the exact candidate recovered through the guarded schedule, with fresh containment, local and external application acceptance. Start the 24-hour uninterrupted stability observation from the recovered candidate's verified start, preserving resource/health evidence and interruption history. Stable production requires a distinct final evidence review including completed reboot and stability; the pre-reboot administrative receipt never supplies those results. Do not use the earlier pre-reboot running time toward the post-reboot gate. On recovery failure stop automatic retry as appropriate and use the retained independent recovery procedure.
