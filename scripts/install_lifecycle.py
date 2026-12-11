#!/usr/bin/env python3
"""Read-only v0.9.1 installer lifecycle evidence and diagnostics.

No automatic resume, deployment, credentials, scheduling, or release approval.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys

import install_readiness as readiness

INSTALLER_VERSION = "0.9.1"
CONFIG_SCHEMA = 1
HEX = re.compile(r"[0-9a-f]{64}")
REV = re.compile(r"[0-9a-f]{40}")
VERSION = re.compile(r"0\.9\.1(?:-rc[1-9][0-9]*)?")
PUBLIC_FILES = {"compose.yaml", "security/startup_guard.py",
                "security/seccomp_profile.json", "security/firewall.py"}
EVIDENCE = {"debian_inventory", "python_inventory", "config_compatibility", "qualification"}
MAX = 1024 * 1024


def need(ok, why):
    if not ok:
        raise ValueError(why)


def unique(pairs):
    out = {}
    for k, v in pairs:
        need(k not in out, "Duplicate JSON field")
        out[k] = v
    return out


def read_private(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        s = os.fstat(f.fileno())
        need(stat.S_ISREG(s.st_mode) and s.st_uid == os.geteuid() and not s.st_mode & 0o077,
             "Unprotected evidence file")
        b = f.read(MAX + 1)
        need(len(b) <= MAX, "Evidence exceeds size bound")
    return b


def json_private(path):
    return json.loads(read_private(path), object_pairs_hook=unique)


def hash_private(path):
    return hashlib.sha256(read_private(path)).hexdigest()


def draft_status(path):
    """Inspect only public draft files and private-file metadata, not secret contents."""
    path = Path(path)
    if not os.path.lexists(path):
        return "not_created"
    try:
        s = path.lstat()
        need(stat.S_ISDIR(s.st_mode) and s.st_uid == os.geteuid() and not s.st_mode & 0o077,
             "Unprotected draft")
        m = json_private(path / "draft-manifest.json")
        need(m.get("schema") == 1 and m.get("approved") is False
             and m.get("release_eligible") is False and
             m.get("kind") == "unapproved-configuration-draft", "Unexpected draft manifest")
        need(set(m.get("files", {})) == PUBLIC_FILES, "Wrong draft file inventory")
        security = (path/"security").lstat()
        need(stat.S_ISDIR(security.st_mode) and security.st_uid==os.geteuid()
             and not security.st_mode&0o077, "Unprotected security directory")
        for name in PUBLIC_FILES:
            expected = m["files"][name]
            need(isinstance(expected, str) and HEX.fullmatch(expected), "Invalid draft digest")
            need(hash_private(path/name) == expected, "Draft drift")
        for name in ("backups","security/release-approvals"):
            s = (path/name).lstat()
            need(stat.S_ISDIR(s.st_mode) and s.st_uid==os.geteuid()
                 and not s.st_mode&0o077, "Unprotected draft directory")
        secret = (path/".env").lstat()
        need(stat.S_ISREG(secret.st_mode) and secret.st_uid==os.geteuid()
             and not secret.st_mode&0o077 and secret.st_size>0, "Unprotected private configuration")
        return "complete_unapproved"
    except (OSError, ValueError, TypeError, AttributeError):
        return "partial_or_changed"


def resume_report(baseline, draft, journal):
    # Reporting only. Existing release helpers remain the sole authority to proceed.
    if journal or baseline == "interrupted":
        next_step = "review_protected_transaction"
    elif baseline in ("unknown","partial","attention"):
        next_step = "inspect_baseline"
    elif draft == "partial_or_changed":
        next_step = "review_incomplete_draft"
    elif baseline == "absent":
        next_step = "review_draft" if draft == "complete_unapproved" else "prepare_local"
    elif baseline == "healthy":
        next_step = "review_existing_upgrade_evidence"
    elif baseline == "stopped":
        next_step = "review_existing_offline_evidence"
    else:
        next_step = "inspect_baseline"
    return {"baseline":baseline,"draft":draft,"next_review":next_step,
            "automatic_resume":False,"release_eligible":False}


def validate_manifest(m, expected_revision, expected_image):
    need(isinstance(m,dict) and set(m)=={"schema","installer_version","config_schema","version",
         "revision","image_id","tag","evidence","qualification_status"}, "Manifest fields differ")
    need(type(m["schema"]) is int and m["schema"]==1 and
         type(m["config_schema"]) is int and m["config_schema"]==CONFIG_SCHEMA and
         m["installer_version"]==INSTALLER_VERSION,"Manifest compatibility mismatch")
    need(isinstance(m["version"],str) and VERSION.fullmatch(m["version"]), "Wrong release series")
    need(isinstance(m["revision"],str) and REV.fullmatch(m["revision"]) and
         m["revision"]==expected_revision,"Wrong source revision")
    need(isinstance(m["image_id"],str) and re.fullmatch(r"sha256:[0-9a-f]{64}",m["image_id"]) and
         m["image_id"]==expected_image,"Wrong image ID")
    need(m["tag"]=="stars-cloud-browser:"+m["version"]+"-local","Wrong tag")
    need(m["qualification_status"] in ("pending","source_tested","independent_review_required"),
         "Manifest cannot assert deployment approval")
    need(isinstance(m["evidence"],dict) and set(m["evidence"])==EVIDENCE,"Incomplete evidence")
    for digest in m["evidence"].values():
        need(isinstance(digest,str) and HEX.fullmatch(digest),"Invalid evidence digest")
    return {"identity":"MATCH","installer_version":INSTALLER_VERSION,
            "config_schema":CONFIG_SCHEMA,"qualification_status":m["qualification_status"],
            "release_eligible":False}


def verify_manifest(path, revision, image):
    path=Path(path)
    m=json_private(path)
    report=validate_manifest(m,revision,image)
    # Fixed public evidence filenames, no arbitrary paths from manifest.
    for name in sorted(EVIDENCE):
        need(hash_private(path.parent/(name+".json"))==m["evidence"][name],
             "Release evidence digest mismatch")
    report["evidence_hashes"]="MATCH"
    return report


def migration_report(observed_schema, memory_mib, pids, stop_seconds, passkey, graphical):
    """Recommend review, not migration execution. Unknown or mixed state fails closed."""
    if type(observed_schema) is not int or observed_schema not in (0,CONFIG_SCHEMA):
        return {"status":"review_unknown_schema","migrations":[]}
    if (type(memory_mib) is not int or memory_mib not in (1200,1536) or
        type(pids) is not int or pids not in (160,256) or
        (stop_seconds is not None and (type(stop_seconds) is not int or stop_seconds not in (10,55))) or
        passkey not in ("legacy","canonical") or graphical not in ("legacy","shared")):
        return {"status":"review_unknown_configuration","migrations":[]}
    needed=[]
    if memory_mib==1200:needed.append("memory")
    if pids==160:needed.append("pids")
    if stop_seconds!=55:needed.append("stop_grace")
    if passkey=="legacy":needed.append("legacy_passkey")
    if graphical=="legacy":needed.append("graphical_shared")
    if observed_schema==CONFIG_SCHEMA and needed:
        return {"status":"review_schema_drift","migrations":[]}
    return {"status":"review_legacy" if observed_schema==0 else "current",
            "migrations":needed,"automatic_apply":False}


def trend(samples):
    """Bounded offline assessment of operator-supplied numeric samples."""
    need(isinstance(samples,list) and 2<=len(samples)<=144,"Require 2–144 samples")
    keys={"time","memory_bytes","disk_free_bytes","restarts","generation"}
    for x in samples:
        need(isinstance(x,dict) and set(x)==keys,"Unexpected resource fields")
        for k in keys-{"generation"}:
            need(type(x[k]) is int and 0<=x[k]<=2**63-1,"Invalid resource value")
        need(isinstance(x["generation"],str) and HEX.fullmatch(x["generation"]),"Invalid generation")
    need(all(a["time"]<b["time"] for a,b in zip(samples,samples[1:])),"Unordered timestamps")
    if len({x["generation"] for x in samples})!=1:
        return {"status":"generation_changed","compare":False}
    need(all(a["restarts"]<=b["restarts"] for a,b in zip(samples,samples[1:])),"Restart counter regressed")
    first,last=samples[0],samples[-1]
    return {"status":"observed","compare":True,"samples":len(samples),
            "memory_delta_bytes":last["memory_bytes"]-first["memory_bytes"],
            "minimum_free_disk_bytes":min(x["disk_free_bytes"] for x in samples),
            "restart_delta":last["restarts"]-first["restarts"],
            "memory_review":last["memory_bytes"]-first["memory_bytes"]>=256*1024**2,
            "disk_review":min(x["disk_free_bytes"] for x in samples)<6*1024**3,
            "restart_review":last["restarts"]>first["restarts"],
            "release_eligible":False}


def diagnostic(assess=readiness.assessment, disk=shutil.disk_usage):
    report=assess()
    return {"installer_version":INSTALLER_VERSION,"config_schema_supported":CONFIG_SCHEMA,
            "baseline":report["baseline"],"missing_commands":report["missing_commands"],
            "protected_file_status":report["files"],"root_free_bytes":disk("/").free,
            "next_review":report.get("next","Review existing evidence"),
            "runtime_acceptance":"NOT_TESTED","release_eligible":False}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="action",required=True)
    sub.add_parser("diagnostic")
    s=sub.add_parser("draft-status");s.add_argument("draft",type=Path)
    m=sub.add_parser("manifest");m.add_argument("path",type=Path);m.add_argument("--revision",required=True);m.add_argument("--image-id",required=True)
    t=sub.add_parser("trend");t.add_argument("path",type=Path)
    a=p.parse_args()
    try:
        if a.action=="diagnostic":
            result=diagnostic()
        elif a.action=="draft-status":
            result={"draft":draft_status(a.draft),"release_eligible":False}
        elif a.action=="manifest":
            result=verify_manifest(a.path,a.revision,a.image_id)
        else:
            result=trend(json_private(a.path))
        print(json.dumps(result,indent=2,sort_keys=True))
        return 0
    except (OSError,ValueError,TypeError,AttributeError):
        print("STOP: evidence unavailable, invalid or changed; review before continuing.",file=sys.stderr)
        return 2


if __name__=="__main__":
    sys.exit(main())
