#!/usr/bin/env python3
"""Reference-host release helper. No acceptance test or approval is manufactured here.

Use 'test' for non-mutating preflight. 'cutover' is for independently accepted
artifacts only, under an explicitly approved maintenance plan. See the runbook.
"""
import argparse
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import time
import urllib.request

ROOT = Path("/opt/stars-cloud-browser")
NAME = "stars-cloud-browser-browser-1"
TRUST = ROOT / "security/release-trust"
KEY = TRUST / "reviewer-public.pem"
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
TAG = re.compile(r"stars-cloud-browser:[0-9A-Za-z][0-9A-Za-z._-]{0,79}")
SHA = re.compile(r"[0-9a-f]{64}")
REV = re.compile(r"[0-9a-f]{40}")
REQUIRED = ("source_regression", "race_suite", "exact_artifact_runtime",
            "privacy_restart", "negative_auth", "resource_limits", "rollback_review",
            "scheduler_coordinated", "owner_session_clear", "ingress_quiesced", "independent_recovery")
class Stop(RuntimeError):
    pass

def need(condition, reason):
    if not condition:
        raise Stop(reason)

def run(*args, timeout=60):
    # Do not echo subprocess output or command errors containing secret data.
    try:
        return subprocess.run(args, cwd=ROOT, check=True, capture_output=True,
                              text=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        raise Stop("Command failed: " + " ".join(args[:2])) from None

def digest(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""):
            h.update(block)
    return h.hexdigest()

def protected(path, directory=False, private=True):
    info = path.lstat()
    need(not path.is_symlink() and info.st_uid == 0 and not info.st_mode & (0o077 if private else 0o022),
         "Unprotected release record")
    need(stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode),
         "Invalid release record type")

def read_plan(path):
    protected(ROOT, True, private=False)
    protected(ROOT/"security", True, private=False)
    protected(TRUST, True)
    protected(KEY)
    need(path.parent == TRUST, "Plan must reside in protected release-trust directory")
    protected(path)
    sig = path.with_suffix(path.suffix + ".sig")
    protected(sig)
    run("openssl", "dgst", "-sha256", "-verify", str(KEY), "-signature", str(sig), str(path))
    plan = json.loads(path.read_text())
    validate_plan(plan)
    return plan

def validate_plan(p):
    need(isinstance(p, dict), "Invalid approval plan")
    for field in ("old_tag", "new_tag"):
        need(isinstance(p.get(field), str) and TAG.fullmatch(p[field]), "Invalid image tag")
    for field in ("old_image", "new_image"):
        need(isinstance(p.get(field), str) and DIGEST.fullmatch(p[field]), "Invalid image ID")
    need(p["old_tag"] != p["new_tag"] and p["old_image"] != p["new_image"], "Not an upgrade")
    need(isinstance(p.get("revision"), str) and REV.fullmatch(p["revision"]), "Missing revision")
    gates = p.get("gates", {})
    need(isinstance(gates, dict) and all(gates.get(k) == "passed" for k in REQUIRED),
         "Independent release acceptance incomplete")
    need(p.get("approved") is True and p.get("direction") == "upgrade", "No upgrade approval")
    now = dt.datetime.now(dt.timezone.utc)
    try:
        expires = dt.datetime.fromisoformat(p["expires_at"])
        need(now < expires <= now + dt.timedelta(hours=24), "Approval expired or too broad")
    except (ValueError, TypeError, KeyError):
        raise Stop("Invalid approval expiry") from None
    for k in ("compose_sha256", "guard_sha256", "seccomp_sha256", "checkpoint_sha256", "env_sha256"):
        need(isinstance(p.get(k), str) and SHA.fullmatch(p[k]), "Missing pinned config/checkpoint hash")
    need(isinstance(p.get("checkpoint_id"), str) and re.fullmatch(r"[A-Za-z0-9_-]{1,80}", p["checkpoint_id"]),
         "Invalid checkpoint ID")
    need(isinstance(p.get("evidence_ref"), str) and 1 <= len(p["evidence_ref"]) <= 512,
         "Missing independently reviewed evidence reference")

def inspect(*args):
    value = json.loads(run("docker", *args))
    need(isinstance(value,list) and len(value)==1,"Unexpected Docker inspection result")
    return value[0]

def image(tag):
    return inspect("image","inspect",tag)

def container():
    return inspect("inspect",NAME)

def boundary(c):
    h = c["HostConfig"]
    return (c["Config"]["User"], h["ReadonlyRootfs"], h["NetworkMode"],
            h["RestartPolicy"]["Name"], h["PortBindings"], sorted(h.get("CapDrop") or []),
            sorted(h.get("SecurityOpt") or []), h["Memory"], h["PidsLimit"], h["NanoCpus"],
            sorted((m["Type"],m.get("Name",m.get("Source","")),m["Destination"],m["RW"]) for m in c["Mounts"]),
            sorted(c["Config"].get("Env") or []), h["Privileged"], h.get("Devices"), h.get("CapAdd"), h.get("ShmSize"), h.get("Tmpfs"))

def healthy():
    with urllib.request.urlopen("http://127.0.0.1:8811/healthz", timeout=3) as response:
        return json.loads(response.read(4096)).get("ready") is True

def preflight(tag, expected):
    need(TAG.fullmatch(tag) and DIGEST.fullmatch(expected), "Invalid candidate reference")
    need(image(tag)["Id"] == expected, "Candidate digest mismatch")
    c = container()
    need(c["State"]["Running"] and c["State"]["Health"]["Status"]=="healthy" and healthy(),
         "Existing browser is not healthy")
    h=c["HostConfig"]
    need(c["Config"]["User"]=="10001:10001" and h["ReadonlyRootfs"] and
         h["RestartPolicy"]["Name"]=="no" and h["PortBindings"]=={"8811/tcp":[{"HostIp":"127.0.0.1","HostPort":"8811"}]} and
         "ALL" in (h.get("CapDrop") or []) and
         "no-new-privileges:true" in (h.get("SecurityOpt") or []), "Unexpected production security configuration")
    need(shutil.disk_usage(ROOT).free >= 2*1024**3,"Less than 2 GiB free")
    run("python3","security/firewall.py","--check")
    run("docker","compose","config","--quiet")
    print("PASS: image identity, existing health, baseline containment, firewall and Compose.")
    print("This is preflight only, not exact-artifact runtime acceptance.")
    return c

def replace_once(text, old, new):
    need(text.count(old)==1,"Expected exactly one version pin")
    return text.replace(old,new,1)

def render(p, compose, guard):
    pattern = re.compile(r"(?m)^(\s*image:\s*)" + re.escape(p["old_tag"]) + r"(\s*)$")
    new_compose, count = pattern.subn(lambda m:m[1]+p["new_tag"]+m[2],compose)
    need(count==1,"Compose image pin not uniquely identified")
    new_guard=replace_once(guard, "IMAGE = '"+p["old_image"]+"'", "IMAGE = '"+p["new_image"]+"'")
    new_guard=replace_once(new_guard, "'"+p["old_tag"]+"'", "'"+p["new_tag"]+"'")
    return new_compose,new_guard

def checkpoint(p):
    folder=ROOT/"backups"/p["checkpoint_id"]
    protected(ROOT/"backups", True)
    protected(folder,True)
    manifest=folder/"release-checkpoint.json"
    protected(manifest)
    need(digest(manifest)==p["checkpoint_sha256"],"Recovery checkpoint manifest mismatch")
    data=json.loads(manifest.read_text())
    need(data.get("image")==p["old_image"],"Wrong recovery image")
    entries=data.get("files",{})
    need(isinstance(entries,dict) and {"compose.yaml","startup_guard.py","auth-backup","profile-backup","source-backup"}<=set(entries),"Recovery checkpoint incomplete")
    for name, value in entries.items():
        need(re.fullmatch(r"[A-Za-z0-9_.-]{1,80}",name) and name not in (".","..") and SHA.fullmatch(value),"Invalid checkpoint entry")
        path=folder/name
        protected(path)
        need(digest(path)==value,"Recovery checkpoint file changed")
    need(entries["compose.yaml"]==p["compose_sha256"] and entries["startup_guard.py"]==p["guard_sha256"],"Recovery configuration does not match approval")
    return folder

def write_atomic(path, content):
    protected(path, private=False)
    mode=stat.S_IMODE(path.stat().st_mode)
    temp=path.with_name(path.name+".release-next")
    fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    try:
        with os.fdopen(fd,"w") as f:
            os.fchmod(f.fileno(),mode)
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp,path)
        fd=os.open(path.parent,os.O_DIRECTORY)
        try: os.fsync(fd)
        finally: os.close(fd)
    finally:
        temp.unlink(missing_ok=True)

def exclusive_profile(c):
    for mount in c["Mounts"]:
        if mount["Type"]=="volume":
            need(not run("docker","ps","--filter","volume="+mount["Name"],"--format","{{.ID}}").strip(),
                 "Persistent volume still attached to a running container")

def cutover(path):
    p=read_plan(path)
    # The independently approved host plan must already coordinate the real
    # external scheduler and quiesce viewer/MCP activity; this lock covers
    # concurrent invocations of this helper, not unrelated schedulers.
    lockfd=os.open(TRUST/"cutover.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        fcntl.flock(lockfd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        c=preflight(p["new_tag"],p["new_image"])
        need(c["Image"]==p["old_image"] and image(p["old_tag"])["Id"]==p["old_image"],"Rollback image mismatch")
        need(image(p["new_tag"])["Config"].get("Labels",{}).get("org.opencontainers.image.revision")==p["revision"],"Candidate revision mismatch")
        compose=ROOT/"compose.yaml"; guard=ROOT/"security/startup_guard.py"
        for file,k in ((compose,"compose_sha256"),(guard,"guard_sha256"),(ROOT/"security/seccomp_profile.json","seccomp_sha256")):
            protected(file, private=False)
            need(digest(file)==p[k],"Installed configuration changed")
        protected(ROOT/".env")
        need(digest(ROOT/".env")==p["env_sha256"],"Private configuration changed")
        checkpoint(p)
        new_compose,new_guard=render(p,compose.read_text(),guard.read_text())
        need(input("Type approved new image ID to begin maintenance: ").strip()==p["new_image"],"Cancelled")
        need(read_plan(path)==p,"Approval changed")
        # Recheck after interactive confirmation, before any production write.
        need(container()["Image"]==p["old_image"] and image(p["new_tag"])["Id"]==p["new_image"],"Image changed during confirmation")
        for file,k in ((compose,"compose_sha256"),(guard,"guard_sha256"),(ROOT/"security/seccomp_profile.json","seccomp_sha256")):
            need(digest(file)==p[k],"Configuration changed during confirmation")
        need(digest(ROOT/".env")==p["env_sha256"],"Private configuration changed during confirmation")
        checkpoint(p)
        print("Starting guarded change. On failure the browser will remain stopped; follow reviewed rollback.")
        try:
            run("docker","compose","stop","browser",timeout=90)
            exclusive_profile(c)
            write_atomic(compose,new_compose)
            write_atomic(guard,new_guard)
            run("docker","compose","config","--quiet")
            run("docker","compose","create","--no-build","--force-recreate","browser",timeout=90)
            n=container()
            need(not n["State"]["Running"] and n["Image"]==p["new_image"] and boundary(n)==boundary(c),"Stopped candidate boundary mismatch")
            run("python3","security/firewall.py","--check")
            run("python3","security/startup_guard.py",timeout=120)
            for _ in range(45):
                try:
                    if healthy() and container()["State"]["Health"]["Status"]=="healthy": break
                except (OSError,ValueError,Stop): pass
                time.sleep(2)
            else: raise Stop("Candidate health timeout")
            n=container()
            need(n["Image"]==p["new_image"] and boundary(n)==boundary(c) and digest(ROOT/".env")==p["env_sha256"],"Running boundary mismatch")
            run("python3","security/firewall.py","--check")
            print("LOCAL CUTOVER CHECKS PASSED. Independent phone/MCP/TLS acceptance still required.")
        except BaseException:
            try: run("docker","compose","stop","browser",timeout=90)
            except Stop: print("STOP COULD NOT BE VERIFIED: use independent recovery console.")
            raise
    finally: os.close(lockfd)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    subs=parser.add_subparsers(dest="mode",required=True)
    t=subs.add_parser("test"); t.add_argument("--tag",required=True); t.add_argument("--image-id",required=True)
    c=subs.add_parser("cutover"); c.add_argument("--plan",type=Path,required=True)
    a=parser.parse_args()
    try:
        need(os.geteuid()==0,"Run through authorized root administration")
        if a.mode=="test": preflight(a.tag,a.image_id)
        else: cutover(a.plan)
    except (Stop,OSError,ValueError,KeyError,TypeError) as exc:
        print("STOP: "+(str(exc) if isinstance(exc,Stop) else type(exc).__name__))
        raise SystemExit(2)

if __name__=="__main__":
    main()
