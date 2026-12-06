"""Read-only resource and recovery evidence preflight; never launches a browser."""
import argparse
import json
import math
import os
import platform
import subprocess
from pathlib import Path


def cpu_limit(engine_cpus, ceiling=1.25):
    """Never request more CPUs than the selected Docker engine reports."""
    if isinstance(engine_cpus, bool) or not isinstance(engine_cpus, int) or engine_cpus < 1:
        raise ValueError("Docker engine CPU count must be a positive integer")
    if not math.isfinite(ceiling) or not 0.01 <= ceiling <= 1.25:
        raise ValueError("CPU ceiling must be between 0.01 and 1.25")
    return min(float(engine_cpus), ceiling)


def classify(text):
    """Classify known failure signatures without assuming they share a cause."""
    s = text.lower()
    if "operation=\"userns_create\"" in s and "apparmor=\"denied\"" in s:
        return "APPARMOR_NAMESPACE_DENIAL"
    if "chrome_crashpad_handler: --database is required" in s:
        return "CRASHPAD_CONFIG_PATH"
    if "range of cpus is from" in s:
        return "CPU_LIMIT_REJECTED"
    if "result=timeout" in s:
        return "TEMPORARY_SERVICE_TIMEOUT"
    return "UNCLASSIFIED"


def engine_cpu_count(executable, socket=None):
    args = [executable]
    if socket:
        args.append("--host=" + socket)
    args += ["info", "--format", "{{.NCPU}}"]
    result = subprocess.run(args, capture_output=True, text=True, timeout=10, check=True)
    return int(result.stdout.strip())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docker", default="docker")
    parser.add_argument("--socket", help="Explicit Docker endpoint, when using an isolated daemon")
    parser.add_argument("--engine-cpus", type=int, help="Use independently observed engine CPU count")
    parser.add_argument("--cpu-only", action="store_true")
    args = parser.parse_args(argv)
    try:
        count = args.engine_cpus if args.engine_cpus is not None else engine_cpu_count(args.docker, args.socket)
        cpus = cpu_limit(count)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(2, "Preflight failed: Docker engine CPU count unavailable or invalid.\n")
    if args.cpu_only:
        print(f"{cpus:g}")
        return 0
    release = {}
    try:
        release = platform.freedesktop_os_release()
    except OSError:
        pass
    enabled = None
    try:
        enabled = Path("/sys/module/apparmor/parameters/enabled").read_text().strip()
    except OSError:
        pass
    print(json.dumps({
        "scope": "read-only resource inventory; not browser or release acceptance",
        "host_os": release.get("PRETTY_NAME", "unknown"),
        "kernel": platform.release(),
        "engine_cpus": count,
        "recommended_cpu_limit": cpus,
        "apparmor_host_module": enabled,
        "sandbox_acceptance": "NOT_RUN",
        "recovery_acceptance": "NOT_RUN",
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
