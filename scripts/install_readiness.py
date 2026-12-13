#!/usr/bin/env python3
"""Read-only first-pass inventory for empty, stopped and healthy installations."""
import argparse
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys

ROOT = Path("/opt/stars-cloud-browser")
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "HOME": "/root", "LANG": "C.UTF-8"}
DOCKER = ["docker", "--host=unix:///var/run/docker.sock"]
PROJECT = "stars-cloud-browser"
NAME = PROJECT + "-browser-1"
VOLUMES = {PROJECT + "_browser-profile", PROJECT + "_browser-passkeys"}
NETWORK = PROJECT + "_browser-egress"
COMMANDS = ("python3", "docker", "ip", "iptables", "ss")
FILES = ("compose.yaml", "security/startup_guard.py", "security/seccomp_profile.json",
         "security/firewall.py", "scripts/release_guard.py", "scripts/offline_release.py",
         "scripts/transaction_closeout.py", "security/scheduled_startup.py")
PRIVATE_DIRS = ("backups", "security/release-approvals")


def baseline(names, volumes, networks, state=None, pending=False):
    if pending:
        return "interrupted"
    if not (names or volumes or networks):
        return "absent"
    if (names, volumes, networks) != ({NAME}, VOLUMES, {NETWORK}):
        return "partial"
    if not isinstance(state, dict):
        return "unknown"
    if state.get("Paused") or state.get("Restarting") or state.get("OOMKilled"):
        return "attention"
    if state.get("Running") is True:
        if (state.get("Health") or {}).get("Status") == "healthy":
            return "healthy"
        return "attention"
    if state.get("Running") is False and state.get("Status") in ("created", "exited"):
        return "stopped"
    return "attention"


def safe_path(path, directory=False, private=False):
    try:
        s = path.lstat()
    except FileNotFoundError:
        return "missing"
    correct_type = stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode)
    if not correct_type or s.st_uid != 0 or s.st_mode & (0o077 if private else 0o022):
        return "review"
    return "present"


def file_report(root):
    report = {}
    for name in ("", "security", "scripts"):
        report[name or "."] = safe_path(root / name, directory=True)
    for name in FILES:
        report[name] = safe_path(root / name)
    for name in PRIVATE_DIRS:
        report[name] = safe_path(root / name, directory=True, private=True)
    report[".env"] = safe_path(root / ".env", private=True)
    return report


def docker_query(*args):
    return subprocess.check_output(DOCKER + list(args), env=ENV, cwd="/",
                                   text=True, timeout=15, stderr=subprocess.DEVNULL)


def inventory(query=docker_query):
    project = "label=com.docker.compose.project=" + PROJECT
    names = set(query("ps", "-a", "--filter", project, "--format", "{{.Names}}").splitlines())
    names.update(query("ps", "-a", "--filter", "name=^/" + NAME + "$", "--format", "{{.Names}}").splitlines())
    volumes = set(query("volume", "ls", "--filter", project, "--format", "{{.Name}}").splitlines())
    volumes.update(set(query("volume", "ls", "--format", "{{.Name}}").splitlines()) & VOLUMES)
    networks = set(query("network", "ls", "--filter", project, "--format", "{{.Name}}").splitlines())
    networks.update(set(query("network", "ls", "--format", "{{.Name}}").splitlines()) & {NETWORK})
    state = None
    if NAME in names:
        # Deliberately inspect only state, never environment, profile or credentials.
        state = json.loads(query("inspect", "--format", "{{json .State}}", NAME))
    return names, volumes, networks, state


def assessment(root=ROOT):
    report = {"release_eligible": False, "writes_performed": False,
              "missing_commands": [c for c in COMMANDS if shutil.which(c, path=ENV["PATH"]) is None],
              "optional_tailnet_client_present": shutil.which("tailscale", path=ENV["PATH"]) is not None,
              "files": file_report(root), "baseline": "unknown"}
    pending = os.path.lexists(root / "security/release-approvals/cutover.pending.json")
    if pending:
        report["baseline"] = "interrupted"
        report["next"] = "Resolve protected journal before further preparation."
        return report
    if "docker" in report["missing_commands"]:
        report["next"] = "Provision reviewed Linux Docker/Compose prerequisites; absence not established."
        return report
    try:
        if not stat.S_ISSOCK(Path("/var/run/docker.sock").stat().st_mode):
            raise ValueError("Invalid local socket")
        docker_query("compose", "version")
        names, volumes, networks, state = inventory()
    except (OSError, ValueError, subprocess.SubprocessError):
        report["next"] = "Local Docker/Compose inventory failed; never treat failure as an absent installation."
        return report
    report["baseline"] = baseline(names, volumes, networks, state)
    report["resource_counts"] = {"containers": len(names), "volumes": len(volumes), "networks": len(networks)}
    if report["baseline"] in ("partial", "attention", "unknown", "interrupted"):
        report["next"] = "Review existing resources or recovery state; no automatic creation or deletion."
    elif report["missing_commands"] or any(v != "present" for v in report["files"].values()):
        report["next"] = ("Complete reviewed fresh-host configuration and checkpoint preparation."
                          if report["baseline"] == "absent" else "Repair missing or unprotected prerequisites without overwriting existing state.")
    elif report["baseline"] == "absent":
        report["next"] = "Verify bundle, review preinstall checkpoint, then use offline absent draft."
    elif report["baseline"] == "stopped":
        report["next"] = "Verify candidate and matching recovery checkpoint, then use offline stopped draft."
    else:
        report["next"] = "Verify candidate, then healthy prepare-only; keep current service running."
    return report


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    if sys.platform != "linux" or os.geteuid() != 0:
        print("STOP: use authorized local Linux administration for inventory.")
        return 2
    try:
        result = assessment()
    except OSError:
        print("STOP: host inventory unavailable; no baseline inferred.")
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    # Inventory is informative, not a release gate. Missing prerequisites are not success.
    return 0 if result["baseline"] in ("absent", "healthy", "stopped") and not result["missing_commands"] and all(v == "present" for v in result["files"].values()) else 2


if __name__ == "__main__":
    sys.exit(main())
