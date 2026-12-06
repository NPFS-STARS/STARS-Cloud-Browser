"""Read-only Docker recovery host preflight. No policy edits or container launches."""
import argparse
import json
import math
import subprocess
import sys

def assess(info, requested=1.25):
    n = info.get("NCPU")
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise ValueError("Docker did not report a valid CPU count")
    if not math.isfinite(requested) or requested < 0.01 or requested > 1.25:
        raise ValueError("CPU ceiling must be between 0.01 and 1.25")
    opts = info.get("SecurityOptions", [])
    if not isinstance(opts, list) or not all(isinstance(x, str) for x in opts):
        raise ValueError("Docker did not report valid security options")
    apparmor = any(x.split(",")[0] == "name=apparmor" for x in opts)
    seccomp = any(x.split(",")[0] == "name=seccomp" for x in opts)
    return {
        "docker_cpus": n,
        "recommended_cpu_ceiling": min(requested, float(n)),
        "apparmor_advertised": apparmor,
        "seccomp_advertised": seccomp,
        "preflight_pass": apparmor and seccomp,
        "chromium_sandbox_acceptance": "NOT_TESTED",
        "release_eligible": False,
    }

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



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docker", default="docker", help="Docker client executable")
    parser.add_argument("--socket", help="Explicit local Unix socket")
    parser.add_argument("--cpu-ceiling", type=float, default=1.25)
    args = parser.parse_args()
    cmd = [args.docker]
    if args.socket:
        if not args.socket.startswith("/"):
            parser.error("socket must be an absolute local path")
        cmd += ["--host=unix://" + args.socket]
    cmd += ["info", "--format", "{{json .}}"]
    try:
        info = json.loads(subprocess.check_output(cmd, timeout=15, text=True))
        result = assess(info, args.cpu_ceiling)
    except (OSError, subprocess.SubprocessError, ValueError, TypeError) as exc:
        print("Preflight failed: " + type(exc).__name__, file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["preflight_pass"] else 1

if __name__ == "__main__":
    sys.exit(main())
