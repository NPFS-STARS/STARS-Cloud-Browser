# Recovery host portability — review draft

## Evidence and scope

A Debian 13 recovery host with AppArmor 4.1.0 and kernel 6.12.118 rejected Chromium sandbox namespace creation under both Podman and Docker. Kernel audit recorded operation userns_create, comm chromium, and an enforcing container profile. A synthetic HTTP container passed, so engine health is not browser health. CPU quota 1.25 was rejected on a one-CPU guest; writable temporary XDG directories removed the earlier Crashpad error. Neither change establishes full browser acceptance.

The known-good reference was Ubuntu 26.04.1 LTS, kernel 7.0.0-44-generic, AppArmor 5.0.2 and Docker 29.1.3. The reference image and exact runtime evidence must be retained. Package versions alone do not establish equivalent confinement.

## P0: independent recovery VM

Use a separate generation-2 Hyper-V VM, Secure Boot with Microsoft UEFI CA, two virtual CPUs, 4 GiB RAM, 40 GiB dynamic disk. Keep disconnected until a deliberate networking review. Install official Ubuntu Server 26.04.1 LTS from verified installation media: https://releases.ubuntu.com/26.04/ . Verify the signed checksum manifest using independently trusted Ubuntu signing keys. Use supported, security-maintained packages; record exact kernel, Docker, AppArmor and image identity. Do not pin a vulnerable runtime just to match production.

Use synthetic data for initial qualification. Maintain an owner-controlled recovery procedure, encrypted backup custody, dedicated scratch space, no exposed Docker API, and no production data until recovery authorization and containment review. Verify the original checkpoint hashes before and after any approved restore. Keep the original backup and existing Debian runner unchanged.

## P1: Debian containment portability

Treat the namespace denial as a platform security compatibility issue, not a reason to disable protection. A separately versioned browser-specific AppArmor policy is a design requirement, not an approved profile. Obtain independent security review of the complete policy and its interaction with Chromium's sandbox, Docker, kernel and AppArmor versions. Preserve unrelated workloads' default policies; reject unknown, missing or unenforced profiles. Do not change global namespace restrictions, use an unconfined profile, privileged containers, additional capabilities or disable Chromium sandboxing. No policy is installed by this branch.

References:
- https://chromium.googlesource.com/chromium/src/+/main/docs/security/apparmor-userns-restrictions.md
- https://docs.docker.com/engine/security/apparmor/
- https://docs.docker.com/engine/security/seccomp/

## Staged portability helpers

Run `python3 security/recovery_host_preflight.py` with a local Docker context. For an isolated daemon use the explicit local client and socket options. This reports a CPU ceiling capped at 1.25 and whether AppArmor/seccomp are advertised, not whether a container is effectively confined. It never marks the release eligible.

The optional compose.recovery-portability.yaml overlay requires a CPU ceiling supplied by the operator and places configuration/cache directories in the existing bounded temporary filesystem. It must be reviewed together with resolved Compose settings before use. Do not apply it to the already-qualified RC1 production artifact without a new review. It is not a substitute for recovery or ingress gates. The default compose file remains unchanged.

### Offline failure classification

Pipe a relevant local log excerpt into `python3 security/recovery_host_preflight.py --classify-log`. This mode never invokes Docker and reports distinct known failure signatures without echoing raw log contents. Input is limited to 1 MiB; larger inputs fail explicitly. An unclassified result is not a pass, and classified results never grant release eligibility.

The XDG overlay is intended for disposable synthetic qualification only. Do not use it to establish fidelity of restored persistent Chromium configuration; restoration must preserve and separately verify the matching production XDG paths and state.

## Required regression and approval

Use the same pinned image for a synthetic offline acceptance matrix on both hosts. Record effective UID, capabilities, AppArmor enforcement, seccomp, no-new-privileges, read-only root, resource ceilings, Chromium sandbox report, local rendering and capture, clean restart/shutdown and prohibited-operation denial. No external browsing or recovered state is needed for these initial checks. Review kernel audit for unexpected denials and record failures without relaxing controls. Independent administrator approval and separate exact-artifact recovery/application and production-network acceptance remain required.

Rollback: discard the optional overlay and revert this branch. Do not alter default host profiles. Keep the reference recovery image, original encrypted checkpoint, existing CI runner and previous production release intact. A new VM can be removed only after confirming it contains no unique recovery evidence.

Status: source-only portability changes; no Debian policy installed, no complete recovery or production qualification claimed.
