#!/usr/bin/env python3
"""Explicit operator stages around the existing protected release helpers."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys

SCRIPTS = Path(__file__).resolve().parent
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8",
       "HOME": "/root"}
APPROVALS = Path("/opt/stars-cloud-browser/security/release-approvals")
IMAGE = re.compile(r"sha256:[0-9a-f]{64}")
TAG = re.compile(r"stars-cloud-browser:[0-9]+\.[0-9]+\.[0-9]+(?:-rc[1-9][0-9]*)?-local")


def plan_path(value):
    p = Path(value)
    if p.parent != APPROVALS or not re.fullmatch(r"[A-Za-z0-9_.-]+\.json", p.name):
        raise ValueError("Use an exact JSON plan under the protected approval directory")
    return str(p)


def identity(tag, image):
    if not TAG.fullmatch(tag) or not IMAGE.fullmatch(image):
        raise ValueError("Use exact reviewed release tag and SHA-256 image ID")
    return ["--tag", tag, "--image-id", image]


def helper(name, *args):
    return [sys.executable, "-E", "-s", str(SCRIPTS / name), *args]


def commands(a):
    if a.step == "healthy-prepare":
        identity(a.tag, a.image_id)
        version = a.tag.removeprefix("stars-cloud-browser:").removesuffix("-local")
        return [helper("release_guard.py", "prepare-only", version, "--image-id", a.image_id)]
    if a.step == "offline-draft":
        ids = identity(a.tag, a.image_id)
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", a.checkpoint_id):
            raise ValueError("Invalid reviewed checkpoint identity")
        switches = [flag for flag in ("legacy-passkey-volume", "graphical-shared", "stop-grace-upgrade", "memory-upgrade")
                    if getattr(a, flag.replace("-", "_"), False)]
        if switches and a.baseline != "stopped":
            raise ValueError("Explicit legacy migrations require stopped baseline")
        return [helper("offline_release.py", "draft", "--baseline", a.baseline,
                       *ids, "--checkpoint-id", a.checkpoint_id, "--plan", plan_path(a.plan),
                       *["--" + flag for flag in switches])]
    if a.step == "offline-prepare":
        # accept itself re-runs the protected preflight; avoid duplicate test call.
        return [helper("offline_release.py", "accept", "--plan", plan_path(a.plan))]
    if a.step == "healthy-review":
        return [helper("release_guard.py", "status", "--plan", plan_path(a.plan))]
    if a.step == "healthy-cutover":
        return [helper("release_guard.py", "cutover", "--plan", plan_path(a.plan))]
    if a.step in ("offline-stage", "offline-activate"):
        mode = "stage" if a.step == "offline-stage" else "activate"
        return [helper("offline_release.py", mode, "--plan", plan_path(a.plan))]
    if a.step == "observe-running":
        return [helper("transaction_closeout.py", "observe-running", "--plan", plan_path(a.plan))]
    if a.step == "finalize-running":
        if plan_path(a.plan) == plan_path(a.review):
            raise ValueError("Closeout review must be a separate protected record")
        return [helper("transaction_closeout.py", "finalize-running", "--plan", plan_path(a.plan),
                       "--review", plan_path(a.review))]
    if a.step == "journal":
        return [helper("release_guard.py", "journal")]
    raise ValueError("Unknown installation stage")


STOP = {
    "healthy-prepare": "STOP 2: obtain separate reviewed recovery checkpoint and approval. No cutover.",
    "offline-draft": "STOP 2: inspect unapproved draft; obtain independent review. No staging.",
    "offline-prepare": "STOP 3: review isolated evidence and protected stage approval. No staging.",
    "healthy-review": "STOP 3: coordinate scheduler/ingress and independent recovery; invoke cutover separately.",
    "healthy-cutover": "STOP 4: local checks only. Complete independent external acceptance before closeout.",
    "offline-stage": "STOP 4: candidate remains stopped. Review staged boundary and separate activation approval.",
    "offline-activate": "STOP 5: local checks only. Complete independent external acceptance before closeout.",
    "observe-running": "STOP 5: obtain distinct protected closeout review.",
    "finalize-running": "STOP 6: separate scheduler/reboot acceptance required. Not stable production.",
    "journal": "STOP: review the journal; no automatic retry, rollback or deletion.",
}


def run_commands(argvs, runner=subprocess.run):
    for argv in argvs:
        result = runner(argv, env=ENV, check=False)
        if result.returncode:
            return result.returncode
    return 0


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="step", required=True)
    h = sub.add_parser("healthy-prepare")
    d = sub.add_parser("offline-draft")
    for q in (h, d):
        q.add_argument("--tag", required=True)
        q.add_argument("--image-id", required=True)
    d.add_argument("--baseline", choices=("absent", "stopped"), required=True)
    d.add_argument("--checkpoint-id", required=True)
    d.add_argument("--plan", required=True)
    for flag in ("legacy-passkey-volume", "graphical-shared", "stop-grace-upgrade", "memory-upgrade"):
        d.add_argument("--" + flag, action="store_true")
    for name in ("offline-prepare", "healthy-review", "healthy-cutover",
                 "offline-stage", "offline-activate", "observe-running", "finalize-running"):
        q = sub.add_parser(name)
        q.add_argument("--plan", required=True)
        if name == "finalize-running":
            q.add_argument("--review", required=True)
    sub.add_parser("journal")
    return p


def main():
    p = parser()
    a = p.parse_args()
    try:
        if os.geteuid() != 0:
            raise ValueError("Use authorized local root administration")
        argvs = commands(a)
        code = run_commands(argvs)
        if code:
            print("STOP: existing helper failed or blocked; inspect evidence/journal. No next stage executed.")
            return code if code > 0 else 2
        print(STOP[a.step])
        return 0
    except (ValueError, OSError, KeyboardInterrupt):
        print("STOP: invalid inputs or interrupted stage; review before continuing.")
        return 2


if __name__ == "__main__":
    sys.exit(main())
