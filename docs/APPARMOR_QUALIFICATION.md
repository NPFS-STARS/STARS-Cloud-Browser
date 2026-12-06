# Dedicated AppArmor confinement qualification

Status: staged, not host-qualified. The normal Compose configuration and existing deployment remain unchanged.

## Scope

The opt-in compose.confinement-qualification.yaml binds only the browser service to a separately reviewed named enforcing profile, stars-cloud-browser. It retains the existing seccomp option and no-new-privileges setting. The base Compose file retains non-root execution, read-only root filesystem, capability drop, resource limits, local publication, network restrictions, and native Chromium sandbox. Docker must refuse startup if the named profile is unavailable. Never fall back to unconfined operation.

## Host admission

Use an isolated recovery host with a verified console/recovery route and disposable browser state. Record exact kernel, AppArmor userspace/parser, Docker engine, and effective default profile. Obtain the host/runtime-matched baseline from a trusted distribution or vendor source. Have the administrator independently review the complete dedicated enforcing policy, its narrow application-specific namespace requirements and executable identity boundaries. Do not alter docker-default, host-wide namespace restrictions, or the native browser sandbox. No policy is bundled or automatically loaded until that review has been completed. Record the profile content hash, owner, revision and effective enforcement state.

## Acceptance and stop conditions

- Verify the selected profile is loaded in enforce mode, and the actual container and browser processes are confined by the expected reviewed policy; absent or mismatched evidence blocks admission.
- Inspect the resolved Compose security options, effective runtime user, seccomp status, capabilities, read-only root filesystem, resource limits and network rules.
- Run the existing Chromium and optional locally installed Chrome functional acceptance with native sandbox enabled, using disposable data.
- Independently confirm isolation of unrelated workloads, restricted host paths and administrative interfaces, and unchanged host default policy.
- Recreate the test container and repeat after host reboot; repeat authenticated application recovery before considering production.
- Stop on any confinement regression, new unexpected denial, ambiguous enforcement state, or failed recovery. Remove only the trial workload and restore its prior approved configuration; preserve default host policy, existing production image, profile data and rollback checkpoint.

No production promotion, host mutation, exception installation or security clearance is implied by this overlay.

References:
- https://docs.docker.com/engine/security/apparmor/
- https://chromium.googlesource.com/chromium/src/+/main/docs/security/apparmor-userns-restrictions.md
