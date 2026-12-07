"""Verify the minimal service package surface against an exact dpkg inventory."""
import argparse
import json
from pathlib import Path

# Keep client libraries needed by Chromium; reject full unused services.
FORBIDDEN = {
    "cups", "cups-daemon", "cups-browsed", "cups-filters",
    "avahi-daemon", "openssh-server", "telnetd",
    "xserver-xorg", "xserver-xorg-core", "x11vnc", "tigervnc-standalone-server",
    "dbus-user-session", "systemd", "systemd-sysv", "libpam-systemd",
}
REQUIRED = {"chromium", "chromium-common", "ca-certificates", "xvfb", "xauth", "dbus-x11"}


def check(text):
    packages = set()
    for line in text.splitlines():
        name, version = line.split("\t")
        if not name or not version:
            raise ValueError("Malformed package inventory")
        packages.add(name.split(":")[0])
    return {"installed_binary_names": len(packages),
            "forbidden_installed": sorted(packages & FORBIDDEN),
            "required_missing": sorted(REQUIRED - packages)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path)
    args = parser.parse_args()
    report = check(args.inventory.read_text())
    print(json.dumps(report, sort_keys=True))
    return int(bool(report["forbidden_installed"] or report["required_missing"]))


if __name__ == "__main__":
    raise SystemExit(main())
