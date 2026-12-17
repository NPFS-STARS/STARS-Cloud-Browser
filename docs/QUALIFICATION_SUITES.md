# RC1 unattended qualification suites

## Documentation reconciliation — 2026-12-16

[PR #50](https://github.com/NPFS-STARS/STARS-Cloud-Browser/pull/50) merged v0.9.1 guarded installation lifecycle and personal-browser reconciliation. See [empty host versus upgrade](https://github.com/NPFS-STARS/STARS-Cloud-Browser/blob/main/docs/INSTALL_FROM_EMPTY_OR_UPGRADE.md). This is a development-source checkpoint, not a production release. Preserve v0.9.0-rc1 evidence as revision-specific; exact-artifact qualification, interrupted recovery, fresh/upgrade acceptance and release approval are separate.


The two suites produce evidence only. They never approve a release, change host
security policy, install an image, access production profiles, or enable ingress.
Preserve the previously verified candidate and rollback checkpoint.

## Suite A — release and artifact qualification

- Reconcile source and confirm the exact revision under test.
- Run the existing full policy / Chrome / Chromium workflow on the relevant PR
  or main revision. Require overall success and both engine jobs.
- Run the release-guard and artifact-consistency regressions:
  `python -m pytest -q tests/test_release_guard.py tests/test_release_acceptance.py tests/test_candidate_bundle.py`.
- Obtain the candidate through an authenticated artifact channel. Compare the
  outer artifact digest with trusted run metadata, then validate the five-file
  directory using `scripts/check_candidate_bundle.py`, with independent expected
  revision, run ID and image ID. The workflow also invokes this checker during
  export. That producer-side check is not independent artifact verification.
- Review the exact dependency inventories against the declared constraints.
  Report dependency changes, missing provenance and unpinned input ranges; a
  matching inventory does not establish independent reproducibility or absence
  of known vulnerabilities.
- Reconcile deployment and rollback documentation with the exact release
  revision and existing release approval requirements. Do not reinterpret
  a previous runtime acceptance result as proof for a rebuilt image.

## Suite B — recovery and portability qualification

- Run `python -m pytest -q tests/test_recovery_host_preflight.py tests/test_privacy_races.py`.
- Review the recovery-only CPU/XDG overlay and verify it does not replace
  containment or persistent-profile recovery settings.
- Validate protected checkpoint and evidence hashes through authorized,
  read-only local operations. Never publish recovery state or credentials.
- Review the supported Debian confinement compatibility path and the separate
  Ubuntu recovery VM. The actual host-specific sandbox and restore tests remain
  separate, independently reviewed gates. Classify denied or unrun checks as
  FAIL or NOT_RUN, not PASS.
- Reconcile results into PS-065 without losing historical evidence.

## Evidence and limitations

A clean synthetic fixture demonstrates the checker contract, not a real image
or operating-system installation. A positive bundle consistency result does
not authenticate source, inspect OCI contents, prove reproducibility, or
authorize a deployment. A failed, unavailable, or blocked independent download
must remain explicit. Record exact source revision, run ID, artifact ID, hash,
test counts and host scope for each result. Do not reuse a previous artifact's
evidence for a new one. The attended Ubuntu installation, independent recovery
application acceptance, mobile acceptance and explicit cutover gates remain
unchanged.
