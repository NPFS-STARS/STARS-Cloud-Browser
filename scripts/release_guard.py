#!/usr/bin/env python3
"""Reference-host release helper. No acceptance test or approval is manufactured here.

Use doctor for a read-only inventory and readiness report, test for preflight,
smoke for basic offline runtime diagnostics,
status for gate reporting and checkpoint-config for a configuration-only backup.
Cutover is for independently accepted
artifacts only, under a root-protected administrator-approved maintenance plan.
Cryptographic release signing is deferred until after v1.0; acceptance is not.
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
import uuid
import signal

ROOT = Path("/opt/stars-cloud-browser")
NAME = "stars-cloud-browser-browser-1"
NETWORK = "stars-cloud-browser_browser-egress"
VOLUMES = {("stars-cloud-browser_browser-profile","/data/profile"),
           ("stars-cloud-browser_browser-passkeys","/data/passkeys")}
SAFE_ENV = {"PATH":"/usr/sbin:/usr/bin:/sbin:/bin", "HOME":"/root",
            "LANG":"C.UTF-8", "DOCKER_HOST":"unix:///var/run/docker.sock",
            "COMPOSE_PROJECT_NAME":"stars-cloud-browser",
            "COMPOSE_FILE":"/opt/stars-cloud-browser/compose.yaml"}
APPROVALS = ROOT / "security/release-approvals"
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
                              text=True, timeout=timeout, env=SAFE_ENV).stdout
    except subprocess.TimeoutExpired:
        raise Stop("Timed out: " + " ".join(args[:2])) from None
    except subprocess.CalledProcessError as exc:
        raise Stop("Command failed (exit "+str(exc.returncode)+"): " + " ".join(args[:2])) from None
    except OSError:
        raise Stop("Could not start: " + " ".join(args[:2])) from None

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

def unique_keys(pairs):
    result={}
    for key,value in pairs:
        need(key not in result,"Duplicate key in release record")
        result[key]=value
    return result

def read_record(path):
    protected(ROOT, True, private=False)
    protected(ROOT/"security", True, private=False)
    protected(APPROVALS, True)
    need(path.parent == APPROVALS and path.suffix == ".json", "Plan must reside in protected release-approvals directory")
    protected(path)
    need(path.stat().st_size <= 65536, "Approval plan exceeds size limit")
    plan = json.loads(path.read_text(), object_pairs_hook=unique_keys)
    need(isinstance(plan,dict),"Invalid approval record")
    return plan

def read_plan(path):
    plan=read_record(path)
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
            sorted(c["Config"].get("Env") or []), h["Privileged"], h.get("Devices"), h.get("CapAdd"), h.get("ShmSize"), h.get("Tmpfs"),
            h.get("PidMode"),h.get("IpcMode"),h.get("UTSMode"),h.get("UsernsMode"),
            h.get("DeviceRequests"),h.get("PublishAllPorts"),h.get("CgroupnsMode"),
            sorted(c["NetworkSettings"]["Networks"]))

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def healthy():
    # Never honor inherited proxy settings or a redirect off the local service.
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    with opener.open("http://127.0.0.1:8811/healthz",timeout=3) as response:
        data=json.loads(response.read(4096))
        return response.status==200 and data.get("service")=="stars-cloud-browser" and data.get("ready") is True

def verify_baseline(c):
    h=c["HostConfig"]
    need(c["Config"]["User"]=="10001:10001" and h["ReadonlyRootfs"] is True and
         h["Privileged"] is False and not h.get("CapAdd") and
         h["RestartPolicy"]["Name"]=="no" and h["PortBindings"]=={"8811/tcp":[{"HostIp":"127.0.0.1","HostPort":"8811"}]} and
         not h.get("PublishAllPorts") and set(h.get("CapDrop") or [])=={"ALL"},
         "Unexpected production security configuration")
    opts=h.get("SecurityOpt") or []
    sec=[x for x in opts if x.startswith("seccomp=")]
    need("no-new-privileges:true" in opts and len(sec)==1 and
         sec[0].startswith("seccomp={") and len(opts)==2,
         "Missing or unexpected production sandbox policy")
    need(h["NetworkMode"]==NETWORK and set(c["NetworkSettings"]["Networks"])=={NETWORK} and
         h.get("PidMode")!="host" and h.get("IpcMode")=="private" and
         h.get("UTSMode")!="host" and not h.get("Devices") and not h.get("DeviceRequests"),
         "Unexpected namespace, network or device access")
    need(0<h["Memory"]<=1258291200 and 0<h["PidsLimit"]<=160 and
         0<h["NanoCpus"]<=1250000000 and 0<h["ShmSize"]<=268435456,
         "Unexpected or unbounded production resources")
    mounts=c["Mounts"]
    need(len(mounts)==2 and all(m["Type"]=="volume" and m["RW"] is True for m in mounts)
         and {(m["Name"],m["Destination"]) for m in mounts}==VOLUMES,
         "Unexpected persistent storage or host mount")
    labels=c["Config"].get("Labels") or {}
    need(labels.get("com.docker.compose.project")=="stars-cloud-browser" and
         labels.get("com.docker.compose.service")=="browser" and
         labels.get("com.docker.compose.project.config_files")==str(ROOT/"compose.yaml") and
         labels.get("com.docker.compose.project.working_dir")==str(ROOT),
         "Unexpected Compose project ownership")


def check_step(label, fn):
    start=time.monotonic()
    try:
        result=fn()
    except (Stop,OSError,ValueError,KeyError,TypeError) as exc:
        print("FAIL: "+label+" — "+(str(exc) if isinstance(exc,Stop) else type(exc).__name__),flush=True)
        raise
    print("PASS: "+label+" ("+format(time.monotonic()-start,".2f")+"s)",flush=True)
    return result

def preflight(tag, expected):
    need(TAG.fullmatch(tag) and DIGEST.fullmatch(expected), "Invalid candidate reference")
    check_step("Candidate image identity",lambda:need(image(tag)["Id"]==expected,"Candidate digest mismatch"))
    c=check_step("Current container inspection",container)
    check_step("Current browser health",lambda:need(c["State"]["Running"] and c["State"]["Health"]["Status"]=="healthy" and healthy(),"Existing browser is not healthy"))
    check_step("Container containment",lambda:verify_baseline(c))
    free=shutil.disk_usage(ROOT).free
    check_step("Free disk ("+format(free/1024**3,".1f")+" GiB)",lambda:need(free>=2*1024**3,"Less than 2 GiB free"))
    check_step("Firewall policy",lambda:run("python3","security/firewall.py","--check"))
    check_step("Compose configuration",lambda:run("docker","compose","config","--quiet"))
    print("PASS: image identity, existing health, baseline containment, firewall and Compose.")
    print("This is preflight only, not exact-artifact runtime acceptance.")
    return c


def doctor():
    """Small, safe inventory; never chooses an image or approves a release."""
    print("STARS Cloud Browser — release readiness",flush=True)
    print("Mode: read-only; no service changes.",flush=True)
    c=container()
    current=c["Config"].get("Image","")
    current_id=c["Image"]
    need(TAG.fullmatch(current) and DIGEST.fullmatch(current_id),"Unexpected current image reference")
    print("Installed: "+current)
    print("Image ID: "+current_id)
    print("Container: "+("running" if c["State"]["Running"] else "stopped"))
    print("Free disk: "+format(shutil.disk_usage(ROOT).free/1024**3,".1f")+" GiB")
    rows=run("docker","image","ls","--no-trunc","--format","{{.Repository}}:{{.Tag}} {{.ID}}","stars-cloud-browser")
    print("Local release images (inventory only):")
    seen=set()
    for line in rows.splitlines():
        fields=line.split()
        if len(fields)==2 and TAG.fullmatch(fields[0]) and DIGEST.fullmatch(fields[1]) and tuple(fields) not in seen:
            seen.add(tuple(fields))
            print("  "+fields[0]+"  "+fields[1])
    if not seen: print("  No matching tagged images.")
    if os.path.lexists(pending_path()):
        print("BLOCKED: unresolved cutover journal; inspect with journal.")
        return False
    if not APPROVALS.exists():
        print("Approval directory not yet provisioned.")
    print("Next: compare a candidate ID to the reviewed release manifest, then run test.")
    print("Usage: test --tag CANDIDATE --image-id REVIEWED_DIGEST")
    print("Full runtime acceptance and administrator approval are separate requirements.")
    return True

def smoke(tag, expected):
    """Basic offline image diagnostics only; never exercises or approves auth."""
    preflight(tag, expected)
    seccomp = ROOT/"security/seccomp_profile.json"
    protected(seccomp, private=False)
    guard=ROOT/"security/startup_guard.py"
    protected(guard,private=False)
    pins=re.findall(r"(?m)^SECCOMP = '([0-9a-f]{64})'$",guard.read_text())
    need(len(pins)==1 and digest(seccomp)==pins[0],"Seccomp does not match installed guard")
    candidate = image(tag)
    need(candidate["Id"] == expected, "Candidate changed before smoke")
    need(candidate["Config"]["User"] == "10001:10001", "Candidate image user mismatch")
    need(not candidate["Config"].get("Volumes"), "Unexpected image-declared volumes")
    # Run the exact local image ID, never a mutable tag. No host profile,
    # credentials, published ports, bind mounts or live service connection.
    common = ("docker","run","--rm","--pull=never","--network","none",
              "--read-only","--user","10001:10001","--cap-drop","ALL",
              "--security-opt","no-new-privileges:true",
              "--security-opt","seccomp="+str(seccomp),"--init",
              "--pids-limit","160","--memory","1200m","--cpus","1.25",
              "--shm-size","256m","--env","STARS_BROWSER_CHROMIUM_SANDBOX=1",
              "--env","STARS_BROWSER_RENDER_MODE=headless",
              "--env","STARS_BROWSER_UNATTENDED_AI=0",
              "--tmpfs","/tmp:size=192m,mode=1777,nosuid,nodev",
              "--tmpfs","/data/profile:size=128m,uid=10001,gid=10001,mode=0700,nosuid,nodev",
              "--tmpfs","/home/browser/.cache:size=64m,uid=10001,gid=10001,mode=0700,nosuid,nodev")
    # Basic diagnostics have no service or MCP authentication interaction.
    def probe(entry,*args):
        # Docker can outlive a timed-out CLI. Bound and clean up only this
        # uniquely named disposable probe, never a production container.
        name="stars-browser-smoke-"+uuid.uuid4().hex
        try:
            return run(*common,"--name",name,"--entrypoint",entry,expected,*args,timeout=90)
        except BaseException:
            try: run("docker","rm","-f",name,timeout=20)
            except Stop: print("Probe cleanup not confirmed: "+name)
            raise
    probe("python","-m","pip","check")
    version=probe("/usr/bin/chromium","--version")
    need("Chromium" in version,"Unexpected browser version output")
    result=probe("python","-m","browser_control.diag")
    need("STARS_BROWSER_CHROMIUM_SMOKE_OK" in result.splitlines(),"Browser smoke did not report success")
    need(image(tag)["Id"]==expected,"Candidate tag changed during smoke")
    print("PASS: installed dependencies, Chromium version, offline sandbox startup and JPEG capture.")
    print("NOT RUN: full runtime security acceptance, private-session/MCP authorization and restart tests.")
    print("NOT APPROVED: smoke does not clear the independent runtime gate.")

def gate_report(p):
    """Read-only structured explanation; missing or blocked gates never pass."""
    gates=p.get("gates",{})
    need(isinstance(gates,dict),"Invalid gate record")
    return {key: ("passed" if gates.get(key)=="passed" else
                  gates.get(key) if gates.get(key) in ("failed","blocked","not_run") else
                  "missing") for key in REQUIRED}

def status(path):
    """Read a protected draft without requiring it to be approved."""
    p=read_record(path)
    report=gate_report(p)
    print("Release gates: "+str(sum(value=="passed" for value in report.values()))+"/"+str(len(report))+" passed")
    for name,value in report.items():
        print(f"{name}: {value}")
    try:
        validate_plan(p)
    except Stop as exc:
        print("NOT READY: "+str(exc))
        print("Next: resolve outstanding evidence and obtain administrator approval; do not change gate results without verification.")
        return False
    print("Plan fields complete; live preflight, checkpoint verification and confirmation still required.")
    return True

def config_checkpoint(tag, expected, change_id):
    """Create a config-only checkpoint; never copy live browser/auth contents."""
    need(re.fullmatch(r"[A-Za-z0-9_-]{1,80}",change_id),"Invalid checkpoint ID")
    c=preflight(tag,expected)
    protected(ROOT,True,private=False)
    protected(ROOT/"security",True,private=False)
    backups=ROOT/"backups"
    protected(backups,True)
    files={"compose.yaml":ROOT/"compose.yaml",
           "startup_guard.py":ROOT/"security/startup_guard.py",
           "seccomp_profile.json":ROOT/"security/seccomp_profile.json"}
    for source in files.values():
        protected(source,private=False)
    folder=backups/change_id
    # mkdir is exclusive; do not overwrite a previous recovery point.
    folder.mkdir(mode=0o700)
    record={"image":c["Image"],"candidate_image":expected,
            "created_at":dt.datetime.now(dt.timezone.utc).isoformat(),
            "kind":"configuration-only","files":{}}
    for name,source in files.items():
        before=digest(source)
        target=folder/name
        fd=os.open(target,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,"wb") as out,source.open("rb") as src:
            shutil.copyfileobj(src,out)
            out.flush()
            os.fsync(out.fileno())
        need(digest(target)==before==digest(source),"Configuration changed while copying")
        record["files"][name]=before
    fd=os.open(folder/"config-checkpoint.json",os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w") as out:
        json.dump(record,out,indent=2)
        out.flush()
        os.fsync(out.fileno())
    for directory in (folder,backups):
        fd=os.open(directory,os.O_DIRECTORY)
        try: os.fsync(fd)
        finally: os.close(fd)
    print("PASS: protected configuration checkpoint "+change_id)
    print("INCOMPLETE: consistent auth/profile/source backups and restore verification still required.")
    print("This checkpoint is not eligible for cutover until the full recovery manifest is independently verified.")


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
    data=json.loads(manifest.read_text(),object_pairs_hook=unique_keys)
    need(data.get("image")==p["old_image"],"Wrong recovery image")
    need(data.get("kind")=="complete-recovery","Checkpoint is not marked complete recovery")
    entries=data.get("files",{})
    need(isinstance(entries,dict) and {"compose.yaml","startup_guard.py","auth-backup","profile-backup","source-backup"}<=set(entries),"Recovery checkpoint incomplete")
    for name, value in entries.items():
        need(re.fullmatch(r"[A-Za-z0-9_.-]{1,80}",name) and name not in (".","..") and isinstance(value,str) and SHA.fullmatch(value),"Invalid checkpoint entry")
        path=folder/name
        protected(path)
        need(path.stat().st_size>0 and digest(path)==value,"Recovery checkpoint file empty or changed")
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


def pending_path():
    return APPROVALS/"cutover.pending.json"

def fsync_directory(path):
    fd=os.open(path,os.O_DIRECTORY)
    try: os.fsync(fd)
    finally: os.close(fd)

def begin_journal(p):
    record={"schema":1,"phase":"maintenance-intent",
            "old_image":p["old_image"],"new_image":p["new_image"],
            "checkpoint_id":p["checkpoint_id"],
            "checkpoint_sha256":p["checkpoint_sha256"],
            "started_at":dt.datetime.now(dt.timezone.utc).isoformat()}
    file=pending_path()
    fd=os.open(file,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w") as out:
        json.dump(record,out,sort_keys=True)
        out.flush()
        os.fsync(out.fileno())
    fsync_directory(file.parent)
    return record

def advance_journal(record,phase):
    record=dict(record,phase=phase,updated_at=dt.datetime.now(dt.timezone.utc).isoformat())
    write_atomic(pending_path(),json.dumps(record,sort_keys=True)+"\n")
    return record

def journal_status():
    protected(ROOT,True,private=False)
    protected(ROOT/"security",True,private=False)
    protected(APPROVALS,True)
    file=pending_path()
    if not os.path.lexists(file):
        print("No pending cutover journal.")
        return
    protected(file)
    need(file.stat().st_size<=16384,"Invalid journal size")
    record=json.loads(file.read_text(),object_pairs_hook=unique_keys)
    need(isinstance(record,dict) and record.get("schema")==1,"Invalid cutover journal")
    print("Pending release journal: "+str(record.get("phase","unknown")))
    print("Checkpoint: "+str(record.get("checkpoint_id","unknown")))
    print("A reviewed recovery or acceptance procedure is required before another cutover.")

def cutover(path):
    p=read_plan(path)
    # The administrator-approved host plan must already coordinate the real
    # external scheduler and quiesce viewer/MCP activity; this lock covers
    # concurrent invocations of this helper, not unrelated schedulers.
    lockfd=os.open(APPROVALS/"cutover.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        fcntl.flock(lockfd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        need(not os.path.lexists(pending_path()),"Pending cutover journal; resolve through reviewed recovery")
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
        print("Current release: "+p["old_tag"])
        print("Approved candidate: "+p["new_tag"])
        print("Candidate image ID: "+p["new_image"])
        print("Recovery checkpoint: "+p["checkpoint_id"])
        need(input("Type approved new image ID to begin maintenance: ").strip()==p["new_image"],"Cancelled")
        need(read_plan(path)==p,"Approval changed")
        # Recheck after interactive confirmation, before any production write.
        need(container()["Image"]==p["old_image"] and image(p["new_tag"])["Id"]==p["new_image"],"Image changed during confirmation")
        for file,k in ((compose,"compose_sha256"),(guard,"guard_sha256"),(ROOT/"security/seccomp_profile.json","seccomp_sha256")):
            need(digest(file)==p[k],"Configuration changed during confirmation")
        need(digest(ROOT/".env")==p["env_sha256"],"Private configuration changed during confirmation")
        checkpoint(p)
        record=begin_journal(p)
        print("Starting guarded change. On failure the browser will remain stopped; follow reviewed rollback.")
        try:
            run("docker","compose","stop","browser",timeout=90)
            need(not container()["State"]["Running"],"Existing browser did not stop")
            exclusive_profile(c)
            record=advance_journal(record,"old-stopped")
            write_atomic(compose,new_compose)
            write_atomic(guard,new_guard)
            record=advance_journal(record,"pins-written")
            run("docker","compose","config","--quiet")
            run("docker","compose","create","--no-build","--force-recreate","browser",timeout=90)
            n=container()
            need(not n["State"]["Running"] and n["Image"]==p["new_image"] and boundary(n)==boundary(c),"Stopped candidate boundary mismatch")
            verify_baseline(n)
            record=advance_journal(record,"candidate-created-stopped")
            run("python3","security/firewall.py","--check")
            record=advance_journal(record,"startup-intent")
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
            verify_baseline(n)
            record=advance_journal(record,"local-checks-passed-external-acceptance-pending")
            print("LOCAL CUTOVER CHECKS PASSED. Independent phone/MCP/TLS acceptance still required.")
        except BaseException:
            phase="failure-stop-unverified"
            try:
                run("docker","compose","stop","browser",timeout=90)
                if not container()["State"]["Running"]: phase="failure-stopped"
            except Exception: pass
            if phase=="failure-stop-unverified": print("STOP COULD NOT BE VERIFIED: use independent recovery console.")
            try: advance_journal(record,phase)
            except Exception: print("Journal update failed; preserve checkpoint and use recovery console.")
            raise
    finally: os.close(lockfd)

def main():
    parser=argparse.ArgumentParser(description=__doc__,epilog="Start with doctor. Use test for a dry run; no mode skips full runtime acceptance.")
    subs=parser.add_subparsers(dest="mode",required=True)
    subs.add_parser("doctor",help="Read-only release inventory and next steps")
    t=subs.add_parser("test",help="Non-destructive dry run"); t.add_argument("--tag",required=True); t.add_argument("--image-id",required=True)
    s=subs.add_parser("smoke",help="Basic isolated browser diagnostics (not full acceptance)"); s.add_argument("--tag",required=True); s.add_argument("--image-id",required=True)
    p=subs.add_parser("status",help="Show outstanding release gates in a protected plan"); p.add_argument("--plan",type=Path,required=True)
    b=subs.add_parser("checkpoint-config",help="Create configuration-only backup"); b.add_argument("--tag",required=True); b.add_argument("--image-id",required=True); b.add_argument("--change-id",required=True)
    subs.add_parser("journal",help="Inspect unresolved maintenance record")
    c=subs.add_parser("cutover",help="Deploy independently accepted release with administrator approval"); c.add_argument("--plan",type=Path,required=True)
    a=parser.parse_args()
    def interrupted(signum,frame):
        raise Stop("Interrupted; inspect pending journal before recovery")
    signal.signal(signal.SIGTERM,interrupted)
    signal.signal(signal.SIGHUP,interrupted)
    try:
        need(os.geteuid()==0,"Run through authorized root administration")
        if a.mode=="doctor":
            if not doctor(): raise SystemExit(2)
        elif a.mode=="test": preflight(a.tag,a.image_id)
        elif a.mode=="smoke": smoke(a.tag,a.image_id)
        elif a.mode=="status":
            if not status(a.plan): raise SystemExit(2)
        elif a.mode=="checkpoint-config": config_checkpoint(a.tag,a.image_id,a.change_id)
        elif a.mode=="journal": journal_status()
        else: cutover(a.plan)
    except (Stop,OSError,ValueError,KeyError,TypeError,KeyboardInterrupt) as exc:
        print("STOP: "+(str(exc) if isinstance(exc,Stop) else type(exc).__name__))
        raise SystemExit(2)

if __name__=="__main__":
    main()
