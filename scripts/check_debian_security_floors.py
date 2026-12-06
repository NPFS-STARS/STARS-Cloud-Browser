#!/usr/bin/env python3
"""Check selected Debian security-version floors; never grants security clearance."""
import argparse
from pathlib import Path
import re
import subprocess

NAME = re.compile(r"[a-z0-9][a-z0-9+.-]+")
VERSION = re.compile(r"[0-9][A-Za-z0-9.:+~\-]*")


def parse_floors(text):
    result = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) != 2:
            raise ValueError("Malformed security floor")
        name, version = parts
        if not NAME.fullmatch(name) or not VERSION.fullmatch(version) or name in result:
            raise ValueError("Invalid or duplicate security floor")
        result[name] = version
    if not result:
        raise ValueError("No security floors")
    return result


def parse_inventory(text):
    result = {}
    for line in text.splitlines():
        name, sep, version = line.partition("\t")
        base = name.partition(":")[0]
        if not sep or not NAME.fullmatch(base) or not VERSION.fullmatch(version):
            raise ValueError("Malformed Debian inventory entry")
        if name in result:
            raise ValueError("Duplicate Debian inventory entry")
        result[name] = version
    return result


def meets_floor(installed, minimum):
    result = subprocess.run(["dpkg", "--compare-versions", installed, "ge", minimum],
                            capture_output=True, timeout=5)
    if result.returncode not in (0, 1):
        raise ValueError("Debian version comparison failed")
    return result.returncode == 0


def check(floors, inventory):
    for name, minimum in floors.items():
        installed = [v for n, v in inventory.items() if n.partition(":")[0] == name]
        if not installed:
            raise ValueError("Required package absent: " + name)
        if not all(meets_floor(v, minimum) for v in installed):
            raise ValueError("Package below reviewed floor: " + name)
    return len(floors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--floor", required=True, type=Path)
    parser.add_argument("--inventory", required=True, type=Path)
    args = parser.parse_args()
    try:
        n = check(parse_floors(args.floor.read_text()), parse_inventory(args.inventory.read_text()))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, "Security floor check failed: " + str(exc) + "\n")
    print(f"PASS: {n} selected Debian package floors; no general security clearance implied")


if __name__ == "__main__":
    main()
