#!/usr/bin/env python3
"""Minimal Ubuntu host dependency inventory and reviewed package plan; no writes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import stat
import subprocess
import sys

PACKAGES = ("python3", "ca-certificates", "iproute2", "iptables", "apparmor",
            "docker.io", "docker-compose-v2")
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "HOME": "/root", "LANG": "C"}
VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9.+:~_-]{0,127}")
BASELINE = {"ID": "ubuntu", "VERSION_ID": "26.04", "VERSION_CODENAME": "resolute"}


def os_release(path=Path("/etc/os-release")):
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and key in BASELINE:
            if key in values:
                raise ValueError("Duplicate OS identity")
            values[key] = value.strip('"')
    return values


def supported(identity, arch):
    return identity == BASELINE and arch == "amd64"


def installed_version(output):
    status, sep, version = output.strip().partition("\t")
    if sep and status == "install ok installed" and VERSION.fullmatch(version):
        return version
    return None


def candidate_version(output):
    candidates = re.findall(r"(?m)^\s*Candidate:\s*(\S+)\s*$", output)
    if len(candidates) != 1 or candidates[0] == "(none)" or not VERSION.fullmatch(candidates[0]):
        return None
    return candidates[0]


def query(argv):
    return subprocess.run(argv, env=ENV, capture_output=True, text=True, timeout=20, check=False)


def inventory(run=query):
    installed, missing, unavailable, attention = {}, {}, [], []
    for package in PACKAGES:
        p = run(["dpkg-query", "-W", "-f=${Status}\t${Version}", package])
        version = installed_version(p.stdout) if p.returncode == 0 else None
        if version:
            installed[package] = version
            continue
        if p.returncode == 0 and p.stdout.strip() and not p.stdout.startswith(("deinstall ok config-files", "unknown ok not-installed")):
            attention.append(package)
            continue
        if p.returncode not in (0, 1):
            attention.append(package)
            continue
        candidate = run(["apt-cache", "policy", package])
        version = candidate_version(candidate.stdout) if candidate.returncode == 0 else None
        if version:
            missing[package] = version
        else:
            unavailable.append(package)
    return installed, missing, unavailable, attention


def package_plan(installed, missing, unavailable, attention):
    if unavailable or attention:
        return {"status": "STOP_REVIEW", "simulation": None,
                "reason": "Review package metadata or incomplete package state before installing."}
    if not missing:
        return {"status": "ALREADY_PRESENT", "simulation": None}
    if any(name not in PACKAGES or not VERSION.fullmatch(version) for name, version in missing.items()):
        raise ValueError("Invalid package candidate")
    args = ["apt-get", "--simulate", "--no-install-recommends", "--no-remove", "install"]
    args += [name+"="+missing[name] for name in PACKAGES if name in missing]
    return {"status": "REVIEW_SIMULATION", "simulation": shlex.join(args),
            "note": "Review dependency changes, package sources and service effects before a separate authorized install."}


def verify_os_image(path, expected):
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError("Independently reviewed SHA256 required")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        before = os.fstat(f.fileno())
        if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= 8 * 1024**3:
            raise ValueError("Invalid OS image file")
        h = hashlib.sha256()
        while block := f.read(1024*1024):
            h.update(block)
        after = os.fstat(f.fileno())
        if (before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (after.st_size, after.st_mtime_ns, after.st_ctime_ns):
            raise ValueError("OS image changed during verification")
        if h.hexdigest() != expected:
            raise ValueError("OS image checksum mismatch")
    return {"checksum": "PASS", "bytes": before.st_size,
            "artifact_origin": "INDEPENDENT_REVIEW_REQUIRED", "release_eligible": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    sub.add_parser("packages")
    q = sub.add_parser("verify-image")
    q.add_argument("image", type=Path)
    q.add_argument("--sha256", required=True)
    a = p.parse_args()
    try:
        if a.action == "verify-image":
            print(json.dumps(verify_os_image(a.image, a.sha256), sort_keys=True))
            return 0
        arch = query(["dpkg", "--print-architecture"])
        if arch.returncode or not supported(os_release(), arch.stdout.strip()):
            raise ValueError("Not the reviewed Ubuntu 26.04 amd64 host; separate platform review required")
        present, missing, unavailable, attention = inventory()
        result = {"installed": present, "missing": missing, "unavailable": unavailable,
                  "attention": attention, "plan": package_plan(present, missing, unavailable, attention),
                  "writes_performed": False, "release_eligible": False}
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0 if not (missing or unavailable or attention) else 2
    except (OSError, ValueError, subprocess.SubprocessError):
        print("STOP: OS or package inventory could not be verified; no packages changed.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
