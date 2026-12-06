# RC1 dependency version qualification

Baseline: independently downloaded GitHub Actions artifact 16003916526 from main
revision ea7adb49bb7f8f3bd31f93c1576bb57a7c93f30a, run 47688103910.
Outer ZIP SHA-256 93d3fb21e9f6670d291d8eb1dc6cf27c8afd0fd10d2a2244f92d256f24986108.
All four payload checksums, 16 OCI blobs and descriptor closure independently
verified. The Python inventory contains 39 versions and matches the retained
earlier RC1 inventory byte-for-byte (SHA-256
6815aac3eb3904ece53f37903ce80c4766dcd3b0590c77f34b72a74629f5d54a).

## Version lock

Seven direct Python requirements are pinned and the complete 39-entry runtime
version inventory is constrained. Both browser builds check the installed
inventory against this lock; pip check must succeed. Test-only dependencies
remain separate from the runtime inventory. Refresh the lock only after
reviewing advisory and compatibility evidence, then repeat the full qualification.

This is a version lock, not wheel hash pinning or bit-identical reproducibility.
Debian package repositories, test tools and the optional Chrome package remain
mutable. Do not freeze OS packages merely to reproduce known security findings.
Keep the existing base-image digest until a supported replacement is separately
qualified.

## Advisory evidence (2026-12-06 UTC)

OSV exact PyPI version queries: 39/39 returned, no matching advisory records.
This is a database snapshot, not a claim of zero vulnerabilities.

The 277 Debian binary packages map to 184 source-package/version pairs.
OSV Debian:12 queries returned matches for 69 source-package versions; these
require distribution-specific triage and mitigation review. Counts are
package matches, not unique vulnerabilities or proven runtime exploitability.
Consult the Debian Security Tracker for status, fixed versions, and support
limitations. Do not treat a green functional regression or a completed inventory
as security clearance.

References:
- https://google.github.io/osv.dev/post-v1-querybatch/
- https://security-tracker.debian.org/tracker/

No live image import, production deployment, sandbox change, independent signed
provenance or release approval follows from this document. Preserve the
previously verified artifact and matching recovery checkpoint.
