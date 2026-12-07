# Debian advisory disposition and release gate

The independent audit is evidence collection, not security approval. Vendor
triage, local review, approved residual risk, and verified remediation are
separate states. Never treat a successful audit job, a missing tracker record,
a no-DSA decision, or zero OSV matches as production clearance.

## Four review suites

- A: unclassified/open without vendor deferral, unknown or undetermined
  status, and ignored findings. Confirm vendor identity and disposition,
  current official package availability, applicability, and required action.
  Hold unacceptable or insufficiently assessed risks.
- B: Debian unimportant findings. Validate the vendor rationale against
  shipped binaries and supported usage; record exceptions independently.
- C: general no-DSA and postponed findings. Record the official maintenance
  decision and its rationale, monitor updates, and review on a dated schedule.
  Vendor deferral is not local acceptance.
- D: source packages absent from the tracker and advisories lacking a release
  record. Verify source mapping, support limitations, and alternative
  authoritative coverage. Missing data is not a clean result.

Run the review on the exact candidate audit bundle, with the image identity,
tracker digest, source inventory and timestamp retained. The baseline audit
(47745490653, artifact 16027572044) reconciles 312 advisory records plus 53
missing source records: A=70, B=97, C=145, D=53. It did not measure missing
release-specific records, so D is a lower bound. No findings are accepted
by that count. The next audit explicitly records missing release rows.

## Repeatable checks

Generate the review queue using:

```sh
python3 scripts/check_debian_dispositions.py audit --output disposition-queue.json
```

The audit workflow runs this in reporting mode. The protected release
review must additionally run:

```sh
python3 scripts/check_debian_dispositions.py audit --reviews approved-reviews.json --output disposition-queue.json --require-reviewed
```

Review data must identify the exact image and contain a decisions array.
Each decision requires the queue record id, decision, reviewer, rationale,
evidence and timezone-aware expiry. Allowed advisory decisions are
not_affected or accepted_residual_risk; a coverage gap needs
coverage_verified. Never use a review decision to represent a package fix:
verify a rebuilt artifact against current vendor evidence instead. The
checker rejects duplicate or stale decision identifiers, invalid identity,
expired/incomplete reviews and audits older than seven days. Changed image
or relevant row data invalidates earlier IDs. A matching reviewer string
is not authentication; only independently authorized review decisions may
be supplied to the protected gate. This is a documentation-completeness
check, not an authorization or vulnerability assessment engine.

Keep detailed review records protected; do not publish environment-specific
exposure assessments. Require an independent reviewer to approve every
residual risk, verify official support limits using debian-security-support
and check-support-status against the installed source inventory, and verify
separate browser, CPython and non-Debian component coverage. The tracker
does not establish upstream CPython or optional Chrome coverage. A tracker
or support data change requires a fresh audit. The current implementation
does not fetch or evaluate support limits automatically and is not yet
integrated into a protected production-promotion workflow.

Prefer official security updates. Changes to dependency pins or package
selection require new clean paired builds, full application regression,
new exact-image audit and independent recovery/containment qualification.
Preserve the existing Bookworm artifact and matching rollback checkpoint.
No relaxation of confinement or promotion follows from this policy.

References:
- https://security-team.debian.org/triage.html
- https://security-team.debian.org/security_tracker.html
- https://packages.debian.org/trixie/debian-security-support
- https://www.debian.org/releases/trixie/release-notes/issues
