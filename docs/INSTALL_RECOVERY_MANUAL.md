# v0.9.1 installation and recovery manual

Authoritative entry point for the versioned installer. Supporting existing runbooks remain authoritative for protected release operations. No automatic release eligibility is granted here.

## Fresh host

Use the reviewed Ubuntu 26.04.1 amd64 cloud image and NoCloud provisioning. Verify the actual OS image against independent evidence; the historical cloud-image digest is still missing. See INSTALL_HOST.md and INSTALL_INPUTS.md. Run initial questionnaire once. Local dependency preparation requires exact package plan approval. The fresh configuration draft is not a live installation. Review host-specific configuration, storage, containment and independent recovery before import and protected installation. STOP on any failed or interrupted step.

## Existing installation

Use INSTALL_FROM_EMPTY_OR_UPGRADE.md to classify healthy, stopped, partial or absent baseline. A failed Docker query is not absence. Preserve secrets, existing volumes, configuration, and prior artifact. Use INSTALL_STAGES.md for protected preparation, staging, activation, closeout and rollback. Do not repeat legacy migrations or overwrite a partial draft. Restore through existing reviewed recovery procedures, not a generated resume command.

## P0 — Resume evidence and manifest

install_lifecycle.py draft-status DRAFT inspects public draft hashes and protected metadata; it never reads secret values or claims approval. resume_report is a pure review classifier, not a transaction runner. Pending journals take precedence. Final image manifest schema 1 binds installer version 0.9.1, configuration schema 1, exact revision/tag/image ID and SHA-256 of four fixed evidence JSON files: debian_inventory.json, python_inventory.json, config_compatibility.json and qualification.json. Use root/owner-private files and independently reviewed expected identities. The manifest verifier checks identity and file hashes, not signatures, evidence truth, external acceptance or provenance. Never use it to clear release guards. The release artifact still needs the actual integrated source revision and OCI identity label.

## P1 — Schema, diagnostics and trends

Migration assessment accepts observed explicit schema 0 (legacy) or 1 (current) plus known resource and profile settings. Unknown values and schema drift require review. It recommends only narrow historical changes and never applies them. Actual deployed schema persistence and integration with protected migration gates require further qualification.

install_lifecycle.py diagnostic uses existing read-only readiness and root disk capacity. It emits only selected fields; does not inspect secrets, browser state or external MCP. install_lifecycle.py trend FILE accepts 2–144 ordered numeric samples with a common hashed generation identifier, time, memory_bytes, disk_free_bytes and restarts. It reports changes and flags a 256 MiB memory increase, disk under 6 GiB and restart growth for review; thresholds are advisory, not leak proof. A generation change prevents comparison. No scheduler, collection service or retention policy installed.

## P2 — Qualification suite and closeout

Run python3 -m unittest discover -s tests -p 'test_install*.py' from reviewed source. All results are source-level; separate actual host provisioning, independent fresh and upgrade rehearsals, recovery and rollback, and exact-artifact acceptance are mandatory. Preserve original historical v0.9.0-rc1 evidence. This manual does not authorize service start, automatic retries, firewall changes or deployment. Keep failed evidence, exact revisions and independently reviewed approval records. STOP if any required check is missing or failed.

## Lifecycle follow-up

Fresh draft manifests now persist installer version 0.9.1, configuration schema 1 and the saved release/hostname identity. Unversioned or changed drafts require review, not silent migration. `install_inputs.py resume-local --inputs PRIVATE_INPUTS` automatically checks actual absent baseline and already installed prerequisites; it reuses a complete matching draft or completes only a missing inert configuration draft. It never installs packages on resume, overwrites incomplete files, changes live configuration, stages or activates the browser. Deployed schema adoption remains separate.

`install_lifecycle.py collect` reads a single current sample from the fixed local service: Docker CLI memory usage (rounded), minimum free space on root and Docker storage, restart count and hashed generation. It checks that the generation stays constant across observation. Capture multiple samples through separately reviewed local monitoring if needed; no service or schedule is installed. The trend parser consumes a private JSON array of these observations.

The v0.9.1 installer preflight requires an independently pinned release manifest (`--release-manifest PATH --manifest-sha256 SHA256`); version, revision, image identity and evidence hashes must match before artifact verification. New questionnaires collect both values once. Older saved inputs remain readable, but the v0.9.1 preflight stops if those fields are missing. This is not final release provenance or approval; the integrated candidate has not yet been built.

## Persistent evidence and recovery qualification

`install_evidence.py sample DIRECTORY` appends one fixed-service observation to an existing owner-private directory using an exclusive lock and atomic, fsynced bounded JSON replacement (last 144 samples). `report DIRECTORY` analyzes only the latest contiguous generation. A corrupt, unordered or unprotected history stops; no automatic retry or scheduler is installed. Use separately reviewed periodic execution and archive requirements. A persistent file is not a long-soak acceptance result.

`schema-evidence DRAFT --version VERSION --image-id IMAGE --hostname HOST` checks persisted draft identity, public file hashes and versioned schema; it explicitly reports deployed migration NOT_TESTED. Never use it as authorization to alter installed configuration. Protected transaction journal tests exercise the actual exclusive intent and durable update functions only in a temporary directory. Independent recovery, actual deployed migration and final integrated artifact binding remain mandatory.
