#!/usr/bin/env python3
"""Read-only exact runtime version lock validation, not vulnerability clearance."""
import argparse
from pathlib import Path
import re

PIN = re.compile(r"([A-Za-z0-9_.-]+)==([A-Za-z0-9.!+_-]+)")

def canonical(name):
    return re.sub(r"[-_.]+", "-", name).lower()

def read_pins(path):
    pins = {}
    for raw in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = PIN.fullmatch(line)
        if not m:
            raise ValueError("Expected an exact version pin")
        name = canonical(m[1])
        if name in pins:
            raise ValueError("Duplicate canonical package name")
        pins[name] = m[2]
    if not pins:
        raise ValueError("Empty dependency inventory")
    return pins

def validate(lock, direct, inventory=None):
    if any(lock.get(name) != ver for name, ver in direct.items()):
        raise ValueError("Direct requirements do not match runtime lock")
    if inventory is not None and inventory != lock:
        raise ValueError("Runtime inventory differs from reviewed lock")
    return len(lock)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--lock", default="requirements.lock")
    p.add_argument("--direct", default="requirements.txt")
    p.add_argument("--inventory")
    a = p.parse_args()
    try:
        n = validate(read_pins(a.lock), read_pins(a.direct),
                     read_pins(a.inventory) if a.inventory else None)
    except (OSError, UnicodeError, ValueError) as exc:
        p.exit(1, "Dependency lock validation failed: " + str(exc) + "\n")
    print(f"PASS: {n} exact runtime package versions; no security clearance implied")

if __name__ == "__main__":
    main()
