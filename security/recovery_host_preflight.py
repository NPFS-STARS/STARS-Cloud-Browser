"""Read-only Docker recovery host preflight. No policy edits or container launches."""
import argparse
import json
import math
import subprocess
import sys

def assess(info, requested=1.25):
    if not isinstance(info, dict):
        raise ValueError("Docker info must be a JSON object")
    n = info.get("NCPU")
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise ValueError("Docker did not report a valid CPU count")
    if (isinstance(requested, bool) or not isinstance(requested, (int, float))
            or not math.isfinite(requested) or requested < 0.01 or requested > 1.25):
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

def classify_all(text):
    """Report distinct signatures in a bounded log; never echo log contents."""
    s = text.lower()
    findings = []
    if any('operation="userns_create"' in line and 'apparmor="denied"' in line
           for line in s.splitlines()):
        findings.append("APPARMOR_NAMESPACE_DENIAL")
    if "chrome_crashpad_handler: --database is required" in s:
        findings.append("CRASHPAD_CONFIG_PATH")
    if "range of cpus is from" in s:
        findings.append("CPU_LIMIT_REJECTED")
    if "result=timeout" in s:
        findings.append("TEMPORARY_SERVICE_TIMEOUT")
    return findings or ["UNCLASSIFIED"]


def classify(text):
    """Retain the original single-result interface."""
    return classify_all(text)[0]


MAX_LOG_BYTES = 1024 * 1024


def read_bounded_log(stream):
    data = stream.read(MAX_LOG_BYTES + 1)
    if len(data) > MAX_LOG_BYTES:
        raise ValueError("Log exceeds 1 MiB; supply a smaller excerpt")
    return data.decode("utf-8", errors="replace")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docker", default="docker", help="Docker client executable")
    parser.add_argument("--socket", help="Explicit local Unix socket")
    parser.add_argument("--cpu-ceiling", type=float, default=1.25)
    parser.add_argument("--classify-log", action="store_true",
                        help="Read a bounded log excerpt from stdin; no Docker call")
    args = parser.parse_args()
    if args.classify_log:
        try:
            findings = classify_all(read_bounded_log(sys.stdin.buffer))
        except (OSError, ValueError) as exc:
            print("Log classification failed: " + str(exc), file=sys.stderr)
            return 1
        print(json.dumps({"findings": findings, "release_eligible": False,
                          "chromium_sandbox_acceptance": "NOT_TESTED"}, indent=2))
        return 0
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
