# Final qualification suites

These suites partition the complete current Python regression inventory. A missing, extra or duplicate test module fails the inventory check. Existing full CI, paired reproducibility, real-browser graphical and headless acceptance, and exact-image tests remain mandatory and independent. No production endpoint, existing profile, real account or production secret is used by the suites.

| Suite | Scope | Additional release evidence required |
|---|---|---|
| A — Security and containment | Authorization policy, passkeys, dependency pins and Debian dispositions, containment declarations, input bounds, staged PDF handling | Fresh dependency advisory disposition, independently observed container and network containment |
| B — Concurrency and lifecycle | Existing handoff and privacy stress tests, cancellation, references, transfer and screenshot contracts, controller and inspection | Real-browser concurrency, fresh-frame correctness, transfer intake quiescence and orderly shutdown evidence |
| C — Production resilience | Release guard, simulated interrupted migration and rollback, artifact identity, resource monitoring, mocked adapters and deployment preflight | Exact artifact runtime and independent recovery, actual Android acceptance, 24-hour soak, live MCP compatibility |

Run from the repository with its pinned Python dependencies and pytest:

    python scripts/qualification_suites.py A --junit suite-A.xml
    python scripts/qualification_suites.py B --junit suite-B.xml
    python scripts/qualification_suites.py C --junit suite-C.xml

The Final qualification suites workflow runs the three groups independently, using pinned runtime dependencies and source compilation, and saves JUnit evidence. Source-only policy and mock tests are not proof of live isolation, real device compatibility, or successful production deployment. The existing AI-first acceptance workflow separately exercises real Chromium and Chrome on disposable offline images, including the existing 600-cycle headless and graphical endurance gates.

Retain the earlier artifact and production configuration; no deployment is authorized by these tests. Track unresolved source-review concerns as explicit remediation and acceptance gates. Do not treat passing suites as proof that all potential races have been removed.
