#!/usr/bin/env python3
"""Verify a reviewed offline bundle and local host prerequisites; never import."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys

import check_candidate_bundle as bundle

ROOT = Path(__file__).resolve().parents[1]
ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8",
       "HOME": "/root"}


def verify_bundle(directory, version, revision, run, image, sums_sha256):
    directory = Path(directory)
    if not re.fullmatch(r"[0-9a-f]{64}", sums_sha256):
        raise ValueError("An independently reviewed checksum-list SHA-256 is required")
    if bundle.digest(directory / "SHA256SUMS", bundle.MAX_META) != sums_sha256:
        raise ValueError("Checksum list does not match independently reviewed identity")
    result = bundle.verify(directory, revision, run, image, version)
    # Check the independently supplied identity again after all payload reads.
    if bundle.digest(directory / "SHA256SUMS", bundle.MAX_META) != sums_sha256:
        raise ValueError("Checksum list changed during verification")
    return result


def check_host():
    if os.geteuid() != 0:
        raise ValueError("Use authorized local root administration")
    if sys.platform != "linux":
        raise ValueError("Linux Docker host required")
    if not stat.S_ISSOCK(Path("/var/run/docker.sock").stat().st_mode):
        raise ValueError("Expected local Docker Unix socket")
    usage = shutil.disk_usage("/")
    if usage.free < 6 * 1024**3:
        raise ValueError("Less than 6 GiB free on root filesystem; review storage")
    subprocess.run([sys.executable, "-E", "-s", str(ROOT / "security/recovery_host_preflight.py"),
                    "--socket", "/var/run/docker.sock"], env=ENV, check=True)
    print("Host prerequisites observed; effective confinement still requires isolated runtime tests.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("--version", required=True)
    p.add_argument("--revision", required=True)
    p.add_argument("--run", required=True)
    p.add_argument("--image-id", required=True)
    p.add_argument("--sums-sha256", required=True,
                   help="Digest of checksum list obtained independently of the downloaded bundle")
    args = p.parse_args()
    try:
        result = verify_bundle(args.directory, args.version, args.revision,
                               args.run, args.image_id, args.sums_sha256)
        check_host()
        print(json.dumps(result, sort_keys=True))
        print("STOP 1: verify artifact origin and tag ownership before separately authorized import.")
        print("No images imported, services changed, or release approvals created.")
    except (OSError, ValueError, subprocess.SubprocessError):
        p.exit(2, "STOP: bundle or host preflight failed; inspect reviewed evidence before continuing.\n")


if __name__ == "__main__":
    main()
