# v0.9.0-rc1 — feature-frozen candidate

The accumulated additions since v0.8.0 warrant a minor version rather than a patch. This is the next candidate identity, not a production designation.

- Bounded research, PDF text inspection, named tabs, explicit research checkpoints and response deduplication.
- Improved transfer acknowledgements and integrity, streaming, advisory resource monitoring and lifecycle handling.
- Three independently reported regression suites and reproducibility acceptance.

The earlier v0.8.0-rc1 and v0.8.1 artifacts, approved deployment configuration and recovery identities are retained. The repository's default compose image and historical verification workflows deliberately continue to identify their existing baseline; promotion must use the reviewed protected migration with an exact new artifact digest, not a global tag substitution. The general bundle verifier accepts explicit versions and retains the historical default.

Required before production: remediate outstanding review findings, repeat exact-artifact qualification, independently verify containment and recovery, qualify the 24-hour soak and Android viewer, reconcile PS-065 and the protected cutover journal. No deployment or release promotion is implied by the version change. See [final qualification](final-qualification.md).

The stable v0.9.0 designation is reserved for production acceptance.
