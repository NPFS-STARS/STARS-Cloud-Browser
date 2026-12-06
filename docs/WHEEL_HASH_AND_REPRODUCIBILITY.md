# Wheel hash lock and independent clean-build comparison

Platform: Linux AMD64, CPython 3.12, glibc >= 2.36. The existing 39 runtime
versions are unchanged from independently verified main artifact 16006211247.
On 2026-12-06 each exact-version PyPI metadata record was queried; one
compatible non-yanked wheel was selected per package. All 39 actual wheel
downloads (59,915,067 bytes) matched the published SHA-256 and size. The lock
does not imply a publisher signature or prove the previous artifact used
these exact wheel bytes. It establishes the approved inputs for future builds.

The runtime Docker build installs the complete wheel lock in pip hash-checking
mode, permits binary wheels only, checks Python 3.12 and amd64, avoids
install-time bytecode compilation, and runs pip check. CI verifies that the
hash lock covers exactly the version lock; its separate test-only dependencies
are constrained but not part of the runtime wheel lock.

Reference: https://pip.pypa.io/en/stable/topics/secure-installs/
Reference: https://pip.pypa.io/en/stable/topics/repeatable-installs/

The independent paired-build workflow builds Chromium twice from the same
explicit revision on separate fresh GitHub-hosted runners with no Docker build
cache. It captures both inventories, runtime image config, rootfs diff IDs,
and image IDs. Differences fail the comparison and both evidence sets are
retained. This is a test of actual same-revision build identity, not a
promise that it will pass. Both builds still consume mutable distro package
repositories, CI images and tooling, so equal inventories alone are not
byte-identical image reproducibility. The existing functional acceptance
workflow remains distinct; no paired result is production approval.

The fixed base digest and wheel hashes must be reviewed and refreshed for
security updates. Do not freeze unsupported browser/OS versions to obtain
reproducible but obsolete images. Rollback: revert this build-only change
while preserving the independently verified prior artifact and matching
recovery checkpoint. No live host configuration or recovery credentials are
changed.
