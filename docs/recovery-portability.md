# Recovery host portability — qualification plan

**Status:** resource preflight and unit tests implemented; host-security compatibility and independent browser recovery are NOT qualified by this change. This is not a release approval or a host-policy installer.

## Observed failure classes

| Signature | Interpretation | Safe disposition |
|---|---|---|
| Docker CPU range rejects 1.25 on a one-CPU engine | Resource admission | Query the selected engine and cap the request at its reported CPU count and the existing 1.25 ceiling |
| Crashpad reports database is required | Writable configuration path missing or inaccessible | Verify the image's explicit XDG configuration and cache paths and their designated writable storage |
| AppArmor audit denies userns_create for Chromium | Browser sandbox namespace policy mismatch | Fail closed; request independent distribution-specific policy review or a qualified recovery host |
| Transient service Result=timeout | Bounded test daemon expired | Distinguish service lifecycle from application failures |

The RC1 Dockerfile already sets XDG_CONFIG_HOME to the persistent profile's .config directory and XDG_CACHE_HOME to the designated cache mount. Preserve these paths in production; disposable tests need their own non-production writable directories. A successful generic HTTP smoke is not proof that Chromium's sandbox works.

## Read-only resource preflight

Run `python3 security/recovery_preflight.py` with access to the selected Docker engine. To retrieve only the bounded CPU recommendation, use `--cpu-only`. For a separately managed engine use its explicit `--docker` and `--socket` options. The tool does not start containers, modify Compose, inspect credentials, or grant permission. For an independently observed engine count, `--engine-cpus 1` produces 1.0 CPU (formatted as 1 in CPU-only mode). Invalid or unavailable counts fail closed. Existing production Compose stays pinned at its reviewed setting; use the recommended value in a separately approved recovery test configuration.

## P0 — production-matched independent VM

Use a dedicated guest matching the supported production Ubuntu LTS release and a verified Docker/AppArmor/kernel baseline. Before provisioning, inventory Hyper-V capacity, current workloads, free storage, and approved installation media provenance. Allocate a separate disk and VM identity; do not replace, clone credentials from, or reconfigure the existing Debian CI guest. Suggested starting allocation: 2 vCPU, 4 GiB RAM, 32 GiB thin-provisioned disk, subject to measured capacity. No automatic external ingress or production credentials. Use synthetic acceptance first, then only approved protected recovery copies. Record exact versions, image identities, checksums, effective confinement, browser health and cleanup. VM creation and qualification remain separate approved infrastructure work.

## P1 — Debian-specific support

Require independent security review of a versioned, distribution-supported application confinement policy and supported runtime updates. Do not install an unreviewed policy, change global defaults, disable AppArmor/seccomp/Chromium sandboxing, run privileged, or introduce broad capabilities. A policy denial is a failed acceptance gate, not an instruction to weaken controls. Keep all other workloads under their existing policies. If the compatibility issue is not resolved by a supported reviewed profile, retain the separate qualified recovery environment instead.

## Regression matrix

| Environment | Pure unit tests | Generic HTTP smoke | Sandbox and browser rendering | Restored application health |
|---|---|---|---|---|
| Debian 13 dedicated test runner | Required | Required | Required; fail closed on denial | Required before qualifying |
| Production-matched Ubuntu recovery guest | Required | Required | Required | Required before qualifying |

Test against exact image/configuration identifiers; include checks of effective UID, privileges, read-only root, confinement and resource limits. Require positive and negative acceptance from an independent reviewer. Test records must distinguish NOT_RUN, FAIL and PASS. Never turn an expected denial into a success. Existing release gates still apply. No real host matrix or restored application acceptance is asserted here.

References:
- Chromium: https://chromium.googlesource.com/chromium/src/+/main/docs/security/apparmor-userns-restrictions.md
- Docker: https://docs.docker.com/engine/security/apparmor/
- Puppeteer: https://pptr.dev/troubleshooting
- PS-065: central engineering case; private infrastructure evidence remains outside the public repository.

Rollback: revert this source-only follow-up or remove its branch; no existing production configuration, CI host policy or VM is changed by this package.
