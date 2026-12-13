#!/usr/bin/env python3
"""Bounded local installer evidence storage; never start or modify browser services."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

import install_lifecycle as lifecycle

LIMIT = 144
SAMPLE_KEYS = {"time", "memory_bytes", "disk_free_bytes", "restarts", "generation"}


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def private_dir(path):
    s = path.lstat()
    need(stat.S_ISDIR(s.st_mode) and s.st_uid == os.geteuid() and not s.st_mode & 0o077
         and path == path.resolve(), "Use a protected local evidence directory")


def sample_valid(sample):
    need(isinstance(sample, dict) and set(sample) == SAMPLE_KEYS, "Unexpected sample fields")
    for k in SAMPLE_KEYS - {"generation"}:
        need(type(sample[k]) is int and 0 <= sample[k] <= 2**63-1, "Invalid sample number")
    need(isinstance(sample["generation"], str) and lifecycle.HEX.fullmatch(sample["generation"]),
         "Invalid generation")


def validate_history(samples):
    need(isinstance(samples,list) and len(samples) <= LIMIT, "Invalid history size")
    for s in samples:
        sample_valid(s)
    for a,b in zip(samples,samples[1:]):
        need(a["time"] < b["time"], "Unordered history")
        if a["generation"] == b["generation"]:
            need(a["restarts"] <= b["restarts"], "Restart count regressed")
    return samples


def load_history(folder):
    private_dir(folder)
    target = folder/"samples.json"
    if not os.path.lexists(target):
        return []
    return validate_history(lifecycle.json_private(target))


def store_sample(folder,sample):
    """Atomic replacement, bounded retention, exclusive writer, no automatic retry."""
    folder=Path(folder)
    private_dir(folder)
    sample_valid(sample)
    fd=os.open(folder/"samples.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    try:
        s=os.fstat(fd)
        need(stat.S_ISREG(s.st_mode) and s.st_uid==os.geteuid() and not s.st_mode&0o077,
             "Unprotected sample lock")
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        history=load_history(folder)
        if history:
            validate_history([history[-1],sample])
        rows=(history+[sample])[-LIMIT:]
        tmp=None
        try:
            with tempfile.NamedTemporaryFile(mode="w",dir=folder,prefix=".samples-",delete=False) as f:
                tmp=Path(f.name)
                json.dump(rows,f,sort_keys=True,separators=(",",":"))
                f.write("\n");f.flush();os.fsync(f.fileno())
            os.replace(tmp,folder/"samples.json")
            d=os.open(folder,os.O_RDONLY|os.O_DIRECTORY)
            try:os.fsync(d)
            finally:os.close(d)
        finally:
            if tmp is not None and tmp.exists():
                tmp.unlink()
        return len(rows)
    finally:
        os.close(fd)


def report(folder):
    rows=load_history(Path(folder))
    if not rows:
        return {"retained":0,"status":"no_samples","release_eligible":False}
    # Analyze only the most recent contiguous generation, not across a reboot.
    tail=[]
    for row in reversed(rows):
        if row["generation"]!=rows[-1]["generation"]:
            break
        tail.append(row)
    result={"retained":len(rows),"current_generation_samples":len(tail),
            "release_eligible":False}
    if len(tail)>=2:
        result.update(lifecycle.trend(list(reversed(tail))))
    else:
        result["status"]="need_more_current_samples"
    return result


def schema_evidence(draft,version,image,hostname):
    """Review persisted schema against a complete inert configuration draft."""
    draft=Path(draft)
    need(lifecycle.draft_status(draft)=="complete_unapproved","Incomplete, changed or legacy draft")
    m=lifecycle.json_private(draft/"draft-manifest.json")
    need(m.get("release_identity")=={"version":version,"image_id":image,"hostname":hostname},
         "Draft identity differs")
    return {"installer_version":m["installer_version"],"config_schema":m["config_schema"],
            "public_config_hashes":m["files"],"draft_identity_match":True,
            "deployed_schema_acceptance":"NOT_TESTED","release_eligible":False}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="action",required=True)
    for name in ("sample","report"):
        a=sub.add_parser(name);a.add_argument("directory",type=Path)
    a=sub.add_parser("schema-evidence");a.add_argument("draft",type=Path)
    a.add_argument("--version",required=True);a.add_argument("--image-id",required=True);a.add_argument("--hostname",required=True)
    args=p.parse_args()
    try:
        if args.action=="sample":
            private_dir(args.directory)
            count=store_sample(args.directory,lifecycle.collect_sample())
            result={"retained":count,"release_eligible":False}
        elif args.action=="report":
            result=report(args.directory)
        else:
            result=schema_evidence(args.draft,args.version,args.image_id,args.hostname)
        print(json.dumps(result,sort_keys=True))
        return 0
    except (OSError,ValueError,TypeError,AttributeError):
        print("STOP: evidence invalid, changed or unavailable. No deployment performed.",file=sys.stderr)
        return 2


if __name__=="__main__":
    sys.exit(main())
