#!/usr/bin/env python3
"""Verify a reviewed offline bundle and local host prerequisites; never import."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys

import check_candidate_bundle as bundle
import install_lifecycle as lifecycle
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "security"))
from recovery_host_preflight import assess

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


GIB = 1024**3
DOCKER = ["docker", "--host=unix:///var/run/docker.sock"]


def host_report(info, disk_free, memory_available_kib):
    report = assess(info)
    root = info.get("DockerRootDir")
    if not isinstance(root, str) or not Path(root).is_absolute():
        raise ValueError("Docker did not report an absolute data directory")
    if not report["preflight_pass"]:
        raise ValueError("Host does not advertise AppArmor and seccomp")
    root_free, docker_free = disk_free("/"), disk_free(root)
    if min(root_free, docker_free) < 6 * GIB:
        raise ValueError("Insufficient free space on root or Docker storage")
    mem = info.get("MemTotal")
    if type(mem) is not int or mem < 2 * GIB:
        raise ValueError("Insufficient total host RAM")
    report.update({"root_free_bytes": root_free, "docker_free_bytes": docker_free,
                   "memory_total_bytes": mem, "memory_available_kib": memory_available_kib,
                   "reviewed_memory_mib": 1536, "reviewed_pids": 256,
                   "reviewed_shm_mib": 256, "reviewed_stop_grace_seconds": 55,
                   "reviewed_health_start_seconds": 90,
                   "capacity_review_required": memory_available_kib is None or memory_available_kib < 1536*1024,
                   "recovery_cpu_review_required": report["docker_cpus"] < 2,
                   "release_eligible": False})
    return report


def memory_available():
    with Path("/proc/meminfo").open(encoding="ascii") as stream:
        for line in stream:
            if line.startswith("MemAvailable:"):
                return int(line.split()[1])
    return None


def check_host():
    if os.geteuid() != 0:
        raise ValueError("Use authorized local root administration")
    if sys.platform != "linux":
        raise ValueError("Linux Docker host required")
    if not stat.S_ISSOCK(Path("/var/run/docker.sock").stat().st_mode):
        raise ValueError("Expected local Docker Unix socket")
    info = json.loads(subprocess.check_output(
        DOCKER + ["info", "--format", "{{json .}}"], env=ENV, text=True, timeout=15))
    result = host_report(info, lambda path: shutil.disk_usage(path).free, memory_available())
    subprocess.run(DOCKER + ["compose", "version"], env=ENV, check=True, timeout=15)
    print(json.dumps(result, sort_keys=True))
    if result["capacity_review_required"]:
        print("STOP: review available RAM and concurrent workloads before import/probes.")
        raise ValueError("Host memory capacity needs review")
    if result["recovery_cpu_review_required"]:
        print("STOP: use separately reviewed recovery portability path for a one-CPU host.")
        raise ValueError("Host CPU capacity needs review")
    return result


def local_image_report(info, version, revision, image):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-rc[1-9][0-9]*)?", version):
        raise ValueError("Invalid reviewed version")
    if not re.fullmatch(r"[0-9a-f]{40}", revision) or not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
        raise ValueError("Exact reviewed revision and image ID required")
    cfg = info.get("Config") or {}
    if (info.get("Id") != image or (cfg.get("Labels") or {}).get("org.opencontainers.image.revision") != revision
            or cfg.get("User") != "10001:10001" or cfg.get("Volumes")):
        raise ValueError("Local candidate identity or metadata differs")
    tag = "stars-cloud-browser:" + version + "-local"
    if tag not in (info.get("RepoTags") or []):
        raise ValueError("Reviewed tag does not identify this local image")
    return {"local_image_identity": "PASS", "image_id": image, "revision": revision, "tag": tag,
            "artifact_origin": "INDEPENDENT_REVIEW_REQUIRED", "runtime_acceptance": "NOT_TESTED",
            "release_eligible": False}


def verify_local(version, revision, image):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-rc[1-9][0-9]*)?", version):
        raise ValueError("Invalid reviewed version")
    tag = "stars-cloud-browser:" + version + "-local"
    # Read only the local image, never pull or retag.
    rows = json.loads(subprocess.check_output(DOCKER + ["image", "inspect", tag],
                                              env=ENV, text=True, timeout=15))
    if not isinstance(rows, list) or len(rows) != 1:
        raise ValueError("Local image identity unavailable")
    return local_image_report(rows[0], version, revision, image)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path, nargs="?")
    p.add_argument("--local-only", action="store_true", help="Check an already imported independently reviewed image; never pull")
    p.add_argument("--version", required=True)
    p.add_argument("--revision", required=True)
    p.add_argument("--run")
    p.add_argument("--image-id", required=True)
    p.add_argument("--sums-sha256",
                   help="Digest of checksum list obtained independently of the downloaded bundle")
    p.add_argument("--release-manifest",type=Path)
    p.add_argument("--manifest-sha256")
    args = p.parse_args()
    if bool(args.release_manifest)!=bool(args.manifest_sha256):
        p.error("Both manifest path and independent digest required")
    if lifecycle.VERSION.fullmatch(args.version) and not args.release_manifest:
        p.error("v0.9.1 requires independently pinned release manifest")
    if args.local_only:
        if args.directory is not None or args.run is not None or args.sums_sha256 is not None:
            p.error("Local-only mode does not take archive inputs")
    elif args.directory is None or args.run is None or args.sums_sha256 is None:
        p.error("Bundle mode requires directory, run and independently reviewed sums digest")
    try:
        # Cheap prerequisites before large archive reads.
        check_host()
        evidence=None
        if args.release_manifest:
            evidence=lifecycle.verify_manifest(args.release_manifest,args.revision,args.image_id,args.version,args.manifest_sha256)
        if args.local_only:
            result = verify_local(args.version, args.revision, args.image_id)
            print("STOP 1: reuse only after independent artifact-origin review; continue with exact-image acceptance.")
        else:
            result = verify_bundle(args.directory, args.version, args.revision,
                                   args.run, args.image_id, args.sums_sha256)
            print("STOP 1: verify artifact origin and tag ownership before separately authorized import.")
        if evidence is not None:
            result["release_manifest"]=evidence
        print(json.dumps(result, sort_keys=True))
        print("No images imported, services changed, or release approvals created.")
    except (OSError, ValueError, subprocess.SubprocessError):
        p.exit(2, "STOP: bundle or host preflight failed; inspect reviewed evidence before continuing.\n")


if __name__ == "__main__":
    main()
