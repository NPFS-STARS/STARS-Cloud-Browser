# Bookworm security maintenance — December 6, 2026

Scope: the Linux AMD64 Chromium image from main run 47688103910,
artifact 16003916526. The verified 277 binary-package inventory maps to
184 Debian source/version pairs. The source mapping was derived from the
image's installed dpkg status and checked against its binary inventory.

OSV returned matches for 69 of those source/version pairs. Independent
Debian Security Tracker snapshot SHA-256
13ee39e8576b085fafc36ab36da361cff3d53b77dbfd6468e4577e2d07096e2e
(2026-12-06 UTC) yielded:

| Distribution status | Source-package/advisory pairs |
|---|---:|
| Fixed version in Bookworm repository, installed version below it | 5 |
| Open with vendor no-DSA notation | 168 |
| Other open | 226 |
| Undetermined | 2 |

These are advisory/package pairs, not unique vulnerabilities or a reachability
assessment. 73 source packages have findings in this tracker snapshot; 54
source packages have no tracker entry, which does not establish clearance.
Vendor status and OSV coverage differ.

## Targeted remediation

The reviewed available source updates are libzstd, PAM and zlib. Refresh their
six installed binary packages during the normal distro package installation
and require the minimum versions listed in security/debian-security-floors.txt.
Allow newer supported distro versions. Do not alter host AppArmor, Chromium
sandboxing, seccomp, privileges, production configuration or data.
The normal distro repository authentication remains required.

The floor checker rejects missing/older packages and checks every reported
architecture. Independent tests (6/6), rejection of the old real inventory,
and acceptance of a corrected synthetic inventory passed. The synthetic
inventory does not establish a successful package installation.

Fresh CI builds of both browsers, exact post-build inventories, updated
advisory review and independent artifact verification are required before
claiming remediation. Open, no-DSA, and undetermined findings require separate
security disposition. Do not claim zero vulnerabilities or freeze an obsolete
OS baseline. Consider supported base-distribution migration in a separately
qualified branch rather than weakening host containment.

Sources: https://security-tracker.debian.org/tracker/ and
https://google.github.io/osv.dev/post-v1-querybatch/.

Rollback: revert the build-source change if it breaks qualification; retain
the previous exact verified artifact and matching recovery checkpoint.
Do not treat rollback to an older image as security clearance.
