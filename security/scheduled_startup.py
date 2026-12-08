#!/usr/bin/env python3
"""Separate scheduler entrypoint; never start during unresolved maintenance."""
import fcntl
import os
from pathlib import Path
import stat
import subprocess
import sys

ROOT = Path("/opt/stars-cloud-browser")


def root_owned(info):
    return info.st_uid == 0


def guarded_tick(root=ROOT):
    approvals = root / "security/release-approvals"
    for folder in (root, root / "security", approvals):
        s = folder.lstat()
        if not stat.S_ISDIR(s.st_mode) or not root_owned(s) or s.st_mode & (0o077 if folder == approvals else 0o022):
            raise RuntimeError("Unprotected startup directory")
    fd = os.open(approvals / "cutover.lock",
                 os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        s = os.fstat(fd)
        if not stat.S_ISREG(s.st_mode) or not root_owned(s) or s.st_mode & 0o077:
            raise RuntimeError("Unprotected startup lock")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        if any(os.path.lexists(approvals / name) for name in
               ("cutover.pending.json", "successor-startup.hold.json")):
            return False
        # This wrapper is only installed/enabled after independent release
        # acceptance, not automatically by transaction closeout.
        guard = root / "security/startup_guard.py"
        s = guard.lstat()
        if not stat.S_ISREG(s.st_mode) or not root_owned(s) or s.st_mode & 0o022:
            raise RuntimeError("Unprotected startup guard")
        subprocess.run(["/usr/bin/python3", str(guard)], check=True, timeout=120)
        return True
    finally:
        os.close(fd)


if __name__ == "__main__":
    try:
        if os.geteuid() != 0:
            raise RuntimeError("Root required")
        if not guarded_tick():
            print("STARS scheduled startup inhibited: unresolved maintenance or busy lock")
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print("STARS scheduled startup stopped: " + type(exc).__name__, file=sys.stderr)
        raise SystemExit(2)
