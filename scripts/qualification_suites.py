"""Run explicit, local regression suites; fail closed on missing test coverage."""
import argparse
import pathlib
import subprocess
import sys

ROOT=pathlib.Path(__file__).resolve().parents[1]
SUITES={
    "A": (
        "test_ai_policy.py", "test_debian_qualification.py",
        "test_debian_security_floors.py", "test_dependency_lock.py",
        "test_firewall_public_subnet.py", "test_passkeys.py",
        "test_pdf_inspect.py", "test_request_limits.py",
        "test_secure_auth.py", "test_security.py",
        "test_slim_container.py", "test_wheel_lock.py", "test_transaction_integrity.py",
    ),
    "B": (
        "test_ai_first_handoff.py", "test_controller.py",
        "test_element_references.py", "test_inspection.py",
        "test_manual_control.py", "test_privacy_races.py",
        "test_recovery_fail_closed.py", "test_screenshot_contract.py",
        "test_transfers_stream.py", "test_transaction_resilience.py",
    ),
    "C": (
        "test_browser_host_health.py", "test_candidate_bundle.py",
        "test_compact_features.py", "test_compare_image_layers.py",
        "test_deployment.py", "test_external_adapters.py",
        "test_maintenance.py", "test_offline_release.py",
        "test_recovery_host_preflight.py", "test_release_acceptance.py",
        "test_release_guard.py", "test_transaction_lifecycle.py",
    ),
}


def validate_partition():
    observed={p.name for p in (ROOT/"tests").glob("test_*.py")}
    listed=[name for names in SUITES.values() for name in names]
    if len(listed)!=len(set(listed)) or observed!=set(listed):
        raise SystemExit(
            f"Suite inventory mismatch: missing={sorted(observed-set(listed))}; "
            f"unknown={sorted(set(listed)-observed)}; duplicates={len(listed)-len(set(listed))}")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite",choices=(*SUITES,"all"))
    parser.add_argument("--junit",type=pathlib.Path)
    args=parser.parse_args()
    validate_partition()
    names=tuple(SUITES) if args.suite=="all" else (args.suite,)
    tests=[str(ROOT/"tests"/name) for key in names for name in SUITES[key]]
    cmd=[sys.executable,"-m","pytest","-q","-ra","--strict-markers",*tests]
    if args.junit:
        cmd.extend(["--junitxml",str(args.junit.resolve())])
    return subprocess.run(cmd,cwd=ROOT,check=False).returncode


if __name__=="__main__":
    raise SystemExit(main())
