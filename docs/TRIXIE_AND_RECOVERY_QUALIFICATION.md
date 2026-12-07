# Distribution and recovery-host qualification — 2026-12-06

## Bookworm disposition

Retain the exact independently verified main artifact 16006211247 and
matching rollback checkpoint. Debian 12 moved to LTS in July 2026;
package-specific browser support limits require continuing review. Debian's
LTS announcement index nevertheless lists a Chromium security update on
2026-12-05, so do not claim Chromium is categorically unsupported.

The latest reviewed consolidated inventory has 277 binary packages mapped
to 184 Debian source/version pairs. The official security tracker snapshot
SHA-256 13ee39e8576b085fafc36ab36da361cff3d53b77dbfd6468e4577e2d07096e2e
classifies 396 unresolved advisory/package pairs: 168 open with no-DSA,
226 other open, 2 undetermined. Severity labels: 266 not yet assigned,
125 unimportant, 5 low. Vendor no-DSA reasons: 117 postponed, 37
unspecified, 14 ignored. 72 source packages have findings and 54 have no
tracker entry. Tracker snapshots vary; do not conflate this with the
prior 398-pair snapshot or treat missing entries as clearance.

For the same advisory/source pairs in Trixie: 94 have a fixed version
available from the distribution repositories, 290 remain open, 2 are
undetermined, and 10 lack a Trixie record. This is prospective comparison,
not the Trixie image's actual installed inventory or a runtime exposure
analysis. No-DSA and unassigned records require risk disposition; prioritize
browser-facing libraries, TLS/cryptography, media/rendering and data parsers
before approving deployment. No universal advisory waiver follows.

## Trixie evaluation

Debian 13 is the preferred supported glibc-based container alternative.
Debian full support runs through 2028-08-09 and LTS through 2030-06-30.
The official python:3.12-slim-trixie tag was resolved using the registry
manifest API; response-body digests matched registry digest headers and the
Linux amd64 descriptor. Index:
sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016.
AMD64 manifest:
sha256:4a68d3169325c47e1bafbb86425220f03fbdff6f079a419e8d39407183288217.
Keep Python 3.12, 39 hash-pinned runtime wheels, Chromium and optional local
Chrome, non-root identity, existing Chromium sandbox, seccomp, resource limits
and runtime permission boundaries. Trial uses Trixie-specific version floors
for the six previously tracked binaries. It is not an approved release.
After CI, independently inspect the actual candidate, map its source
packages and repeat the vendor/OSV advisory assessment. Do not count the
94 prospective resolutions as verified remediation until the installed
inventory is verified. Keep the current main base unchanged.

Ubuntu 26.04 LTS is the preferred separate recovery host (standard security
maintenance through May 2031), not the first-choice container migration:
Ubuntu's packaged Chromium uses a different distribution mechanism.
Alpine's musl architecture is inconsistent with the existing glibc-based
wheel selection and browser runtime. Do not introduce it into RC1.

## Confinement compatibility conclusion

Observed Debian 13 host failure: Chromium sandbox namespace creation denied
by enforcing AppArmor under both Podman and Docker. CPU allocation and
writable XDG corrections resolve separate errors, not this security denial.
Container distribution migration does not change host kernel/LSM policy.
Docker and Chromium upstream documentation establish that confinement is a
host and application integration issue; use supported, independently reviewed
host/runtime combinations. No broad relaxation, privileged operation,
unconfined profile, global namespace change or sandbox disablement is a
candidate fix.

Reference VPS Ubuntu 26.04.1 / Docker 29.1.3 previously passed isolated
runtime acceptance; this does not establish independent recovery. The original Home recovery VM was retained with its checkpoint. A separate
Ubuntu 26.04.1 LTS recovery guest was installed and operator-verified over
key-only SSH. Docker 29.1.3, Compose 2.40.3, 2 GiB swap and a static private
address survived guest reboot. No host-wide confinement change was needed.
On source revision 2e98504705a5f385c98689cbb8eeacefdb51b3f2, both locally
built Bookworm browser engines passed offline graphical handoff and service
restart probes on the Ubuntu host, with native sandbox and existing seccomp
retained. Chromium image ID was
sha256:142b0ee4c07b92812e3e7f3238e1ad146f99ffb9ed11c9031dd1009bc9c2817d.
Chrome's full image ID was not captured. Evidence is owner-supplied terminal
output, not an assistant-controlled host attestation. This is not acceptance
of the later hash-pinned or Trixie artifact, production state restoration,
external network containment, or a complete host-policy audit.

References:
- https://www.debian.org/News/2026/20260712
- https://www.debian.org/releases/trixie/
- https://www.debian.org/releases/trixie/release-notes/issues
- https://www.debian.org/lts/security/
- https://security-tracker.debian.org/tracker/
- https://ubuntu.com/project/docs/release-team/list-of-releases/
- https://chromium.googlesource.com/chromium/src/+/main/docs/security/apparmor-userns-restrictions.md
- https://docs.docker.com/engine/security/apparmor/

No production change, host-policy deployment, recovery acceptance or security
clearance follows from this evaluation. Rollback: abandon the trial branch
and retain the pinned Bookworm artifact and matching recovery checkpoint.

## Follow-up evidence — 2026-12-06

- PR #15 merged after functional CI (47708247462) and paired clean-build
  comparison (47708247479) passed. PR #16 retargeted to main and remains a
  draft. Its functional CI (47708269771) and paired comparison (47708269691)
  passed at revision 04c513d242d9190e3837be2a9f64c1b333467534. Both comparisons
  reported equal source revision, inventories, config, rootfs diff IDs and
  image ID. These are same-revision comparisons, not a guarantee about
  mutable future repositories or cross-revision identity.
- Independent audit 47708269609 inspected the artifact from revision
  48b3c5e61c69e42d64e9a6073ade3ea418b41559: 174 Debian source/version pairs,
  312 unresolved or unclassified advisory pairs, 39 Python packages and zero
  OSV advisory matches. The audit marked release_eligible=false. Its revision
  predates the current candidate; inspect the new exact artifact and dispose
  of remaining findings before promotion. Zero OSV matches is not proof of
  absence of vulnerabilities.
- The default enforcing host policy worked for the tested Bookworm browsers;
  no custom profile or exception was applied. Keep the named profile overlay
  optional and unqualified; do not load or use it without independent review.
- Remaining gates: exact post-merge artifact and recovery-host qualification,
  installed package audit/risk disposition, real protected state restoration,
  network containment, and separately authorized production cutover. Preserve
  the prior artifact and matching checkpoint. No production change follows.
