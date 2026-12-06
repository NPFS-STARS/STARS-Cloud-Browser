#!/usr/bin/env python3
"""Validate the reviewed platform-specific wheel hash lock against version pins."""
import argparse
from pathlib import Path
import re
from check_dependency_lock import read_pins, canonical

PIN = re.compile(r"([A-Za-z0-9_.-]+)==([A-Za-z0-9.!+_-]+) --hash=sha256:([a-f0-9]{64})")

def read_hash_pins(path):
    pins = {}
    hashes = set()
    for raw in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = PIN.fullmatch(line)
        if not m:
            raise ValueError("Expected one exact wheel SHA-256 per package")
        name = canonical(m[1])
        if name in pins or m[3] in hashes:
            raise ValueError("Duplicate package or wheel digest")
        pins[name] = m[2]
        hashes.add(m[3])
    if not pins:
        raise ValueError("Empty wheel hash lock")
    return pins

def validate(version_lock, hash_lock):
    if version_lock != hash_lock:
        raise ValueError("Wheel hash coverage differs from runtime version lock")
    return len(hash_lock)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--versions", default="requirements.lock")
    p.add_argument("--wheels", default="requirements.wheels-linux-amd64-cp312.lock")
    a = p.parse_args()
    try:
        n = validate(read_pins(a.versions), read_hash_pins(a.wheels))
    except (OSError, UnicodeError, ValueError) as exc:
        p.exit(1, "Wheel lock validation failed: " + str(exc) + "\n")
    print(f"PASS: {n} exact wheel hash pins; actual bytes checked by pip")

if __name__ == "__main__":
    main()
