#!/usr/bin/env python3
"""Protected offline deployment: stage stopped, review exact boundary, then activate.

No implicit fallback from the healthy upgrade path. No pulls/builds, volume
deletion, credential creation, journal clearing, or automatic downgrade.
"""
import argparse
from contextlib import contextmanager
import copy
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import time

try:
    from . import release_guard as g
except ImportError:
    import release_guard as g

PROJECT = "stars-cloud-browser"
CONFIGS = {"compose.yaml":"compose_sha256","security/startup_guard.py":"guard_sha256",
           "security/seccomp_profile.json":"seccomp_sha256","security/firewall.py":"firewall_sha256",
           ".env":"env_sha256"}
VOLUME_NAMES = {n for n,_ in g.VOLUMES}
PASSKEY_VOLUME = PROJECT+"_browser-passkeys"
PASSKEY_METADATA_KEYS = ("Name","Driver","Scope","CreatedAt","Mountpoint","Labels","Options")

def passkey_fingerprint(v):
    g.need(v.get("Name")==PASSKEY_VOLUME and v.get("Driver")=="local"
           and v.get("Scope")=="local" and not v.get("Labels") and not v.get("Options")
           and isinstance(v.get("CreatedAt"),str) and bool(v["CreatedAt"])
           and isinstance(v.get("Mountpoint"),str) and v["Mountpoint"].startswith("/"),
           "Unexpected legacy passkey volume metadata")
    return fingerprint({k:v.get(k) for k in PASSKEY_METADATA_KEYS})

def fingerprint(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":")).encode()).hexdigest()

def never_started(c):
    state=c["State"]
    return (state.get("Status")=="created" and state.get("Running") is False
            and state.get("StartedAt")=="0001-01-01T00:00:00Z"
            and c.get("RestartCount")==0)


def pending_default_apparmor(c):
    """Docker may not populate AppArmorProfile until its first start."""
    if not (never_started(c) and c.get("AppArmorProfile")=="" and
            not any(x.startswith("apparmor") for x in c["HostConfig"].get("SecurityOpt",[]))):
        return False
    options=json.loads(g.run("docker","info","--format","{{json .SecurityOptions}}"))
    return isinstance(options,list) and "name=apparmor" in options


def staged_boundary_hash(c):
    data=copy.deepcopy(c)
    if pending_default_apparmor(data):
        # Expected boundary, not a claim of running enforcement.
        data["AppArmorProfile"]="docker-default"
    return boundary_hash(data)


def boundary_hash(c, pid=None):
    data=copy.deepcopy(c)
    if pid is not None:data["HostConfig"]["PidsLimit"]=pid
    h=data["HostConfig"]
    return fingerprint([g.boundary(data),data.get("AppArmorProfile"),h.get("Init"),
                        h.get("Runtime"),h.get("CgroupParent"),h.get("MaskedPaths"),
                        h.get("ReadonlyPaths"),data["Config"].get("Healthcheck")])

def expected_boundary(c,p):
    data=copy.deepcopy(c)
    if p.get("memory_upgrade_from_mib") is not None:
        h=data["HostConfig"]
        old=p["memory_upgrade_from_mib"]*1048576
        g.need(h["Memory"]==old,"Old memory ceiling changed")
        h["Memory"]=1610612736
        # Boundary hash retains every other field it previously bound.
    if p.get("graphical_shared",False):
        additions={"STARS_BROWSER_RENDER_MODE":"graphical","STARS_BROWSER_PROFILE_ROLE":"shared"}
        env=dict(item.split("=",1) for item in data["Config"].get("Env",[]))
        g.need(not any(k in env for k in additions),"Unexpected existing render/profile configuration")
        env.update(additions)
        data["Config"]["Env"]=[k+"="+v for k,v in env.items()]
    return boundary_hash(data,256)


def core_hash(p):
    # Activation may add only its independently approved boundary/evidence and
    # a new expiry; all stage identity, gates and recovery data remain bound.
    return fingerprint({k:v for k,v in p.items() if k not in
                        ("activation_approved","target_boundary_sha256","activation_evidence_ref","expires_at")})

def validate(p, phase="draft"):
    g.need(p.get("schema")==1 and p.get("baseline") in ("stopped","absent"),"Explicit offline baseline required")
    g.need(p.get("direction")==("offline-upgrade" if p["baseline"]=="stopped" else "fresh-install"),"Wrong offline direction")
    for field,pattern in (("new_tag",g.TAG),("new_image",g.DIGEST),("revision",g.REV),
                           ("target_compose_sha256",g.SHA),("target_guard_sha256",g.SHA),
                           ("checkpoint_sha256",g.SHA)):
        g.need(isinstance(p.get(field),str) and pattern.fullmatch(p[field]),"Invalid "+field)
    for field in CONFIGS.values():
        g.need(isinstance(p.get(field),str) and g.SHA.fullmatch(p[field]),"Invalid "+field)
    g.need(isinstance(p.get("checkpoint_id"),str) and re.fullmatch(r"[A-Za-z0-9_-]{1,80}",p["checkpoint_id"]),"Invalid checkpoint")
    g.backup_verification_deferred(p)
    legacy=p.get("legacy_passkey_volume_sha256")
    g.need(legacy is None or (p["baseline"]=="stopped" and isinstance(legacy,str)
           and g.SHA.fullmatch(legacy)), "Invalid legacy passkey adoption")
    graphical=p.get("graphical_shared",False)
    g.need(type(graphical) is bool and (not graphical or p["baseline"]=="stopped"),
           "Invalid graphical migration")
    memory=p.get("memory_upgrade_from_mib")
    g.need(memory is None or (p["baseline"]=="stopped" and type(memory) is int and memory in (1200,1536)),
           "Invalid memory migration")
    if "stop_timeout_from" in p:
        timeout=p["stop_timeout_from"]
        g.need(p["baseline"]=="stopped" and (timeout is None or (type(timeout) is int and timeout==10)),
               "Invalid stop grace migration")
    if p["baseline"]=="stopped":
        for field,pattern in (("old_tag",g.TAG),("old_image",g.DIGEST),("old_boundary_sha256",g.SHA)):
            g.need(isinstance(p.get(field),str) and pattern.fullmatch(p[field]),"Invalid "+field)
        g.need(p["new_image"]!=p["old_image"] and p["new_tag"]!=p["old_tag"],"Not an upgrade")
        g.need(type(p.get("old_pid_limit")) is int and p["old_pid_limit"] in (160,256),"Unsupported stopped PID baseline")
    else:
        g.need(all(k in p and p[k] is None for k in ("old_tag","old_image","old_boundary_sha256","old_pid_limit")),
               "Fresh install must explicitly have no old installation")
        g.need(p["target_compose_sha256"]==p["compose_sha256"] and p["target_guard_sha256"]==p["guard_sha256"],
               "Fresh install requires pre-provisioned candidate-pinned configuration")
    if phase!="draft":
        g.need(p.get("approved") is True,"No offline stage approval")
        gates=p.get("gates",{})
        g.need(isinstance(gates,dict) and all(gates.get(k)=="passed" for k in g.REQUIRED),
               "Independent release acceptance incomplete")
        now=dt.datetime.now(dt.timezone.utc)
        expires=dt.datetime.fromisoformat(p["expires_at"])
        g.need(expires.tzinfo is not None and now<expires<=now+dt.timedelta(hours=24),"Approval expired or too broad")
        g.need(isinstance(p.get("evidence_ref"),str) and 0<len(p["evidence_ref"])<=512,"Missing evidence reference")
        if phase=="stage":
            g.need(p.get("activation_approved") is False and p.get("target_boundary_sha256") is None,
                   "Stage plan must not pre-approve activation")
        else:
            g.need(p.get("activation_approved") is True and isinstance(p.get("target_boundary_sha256"),str)
                   and g.SHA.fullmatch(p["target_boundary_sha256"]),"No exact staged-boundary approval")
            g.need(isinstance(p.get("activation_evidence_ref"),str) and 0<len(p["activation_evidence_ref"])<=512,
                   "Missing activation evidence")

def inventory():
    # Every list operation must succeed; an inspection failure is not absence.
    project="label=com.docker.compose.project="+PROJECT
    names=set(g.run("docker","ps","-a","--filter",project,"--format","{{.Names}}").splitlines())
    names.update(g.run("docker","ps","-a","--filter","name=^/"+g.NAME+"$","--format","{{.Names}}").splitlines())
    volumes=set(g.run("docker","volume","ls","--filter",project,"--format","{{.Name}}").splitlines())
    volumes.update(set(g.run("docker","volume","ls","--format","{{.Name}}").splitlines()) & VOLUME_NAMES)
    networks=set(g.run("docker","network","ls","--filter",project,"--format","{{.Name}}").splitlines())
    networks.update(set(g.run("docker","network","ls","--format","{{.Name}}").splitlines()) & {g.NETWORK})
    return names,volumes,networks

def stopped(c):
    return c["State"]["Running"] is False and c["State"]["Status"] in ("exited","created") and not c["State"].get("Restarting") and not c["State"].get("Paused")

def owned(c):
    labels=c["Config"].get("Labels") or {}
    return labels.get("com.docker.compose.project")==PROJECT and labels.get("com.docker.compose.service")=="browser"

def check_config(p,target=False):
    for name,key in CONFIGS.items():
        path=g.ROOT/name
        g.protected(path,private=(name==".env"))
        if target and name=="compose.yaml":key="target_compose_sha256"
        if target and name=="security/startup_guard.py":key="target_guard_sha256"
        g.need(g.digest(path)==p[key],"Configuration changed: "+name)

def checkpoint(p):
    if p["baseline"]=="stopped":
        folder=g.checkpoint(p)
    else:
        folder=g.ROOT/"backups"/p["checkpoint_id"]
        g.protected(g.ROOT/"backups",True);g.protected(folder,True)
    manifest=folder/"release-checkpoint.json";g.protected(manifest)
    g.need(g.digest(manifest)==p["checkpoint_sha256"],"Checkpoint digest mismatch")
    data=json.loads(manifest.read_text(),object_pairs_hook=g.unique_keys)
    deferred = g.backup_verification_deferred(p)
    if not deferred:
        g.need(data.get("cutover_eligible") is True and data.get("independent_review_pending") is False,
               "Independent recovery checkpoint not accepted")
    if p["baseline"]=="absent":
        g.need(data.get("kind")=="preinstall-recovery" and data.get("baseline")=="absent"
               and "image" in data and data["image"] is None,"Wrong fresh recovery manifest")
    entries=data.get("files",{})
    required={"compose.yaml":p["compose_sha256"],"startup_guard.py":p["guard_sha256"],
              "seccomp_profile.json":p["seccomp_sha256"],"firewall.py":p["firewall_sha256"]}
    if deferred:
        g.verify_checkpoint_entries(folder, entries, required)
        if p["baseline"]=="absent":
            g.need(isinstance(entries.get("absence-evidence.json"),str)
                   and g.SHA.fullmatch(entries["absence-evidence.json"]),
                   "Missing preinstall absence evidence")
            g.verify_checkpoint_entries(folder, entries, {"absence-evidence.json":entries["absence-evidence.json"]})
        print("NOTICE: owner-deferred data backup verification; independent release gates unchanged.")
        return folder
    g.need(isinstance(entries,dict) and all(entries.get(k)==v for k,v in required.items())
           and "restore-evidence.json" in entries and "rollback-evidence.json" in entries,
           "Incomplete offline recovery evidence")
    if p["baseline"]=="absent":g.need("absence-evidence.json" in entries,"Missing preinstall absence evidence")
    for name,digest in entries.items():
        g.need(re.fullmatch(r"[A-Za-z0-9_.-]{1,80}",name) and name not in (".","..")
               and isinstance(digest,str) and g.SHA.fullmatch(digest),"Invalid checkpoint entry")
        path=folder/name;g.protected(path)
        g.need(path.stat().st_size>0 and g.digest(path)==digest,"Changed checkpoint artifact")
    return folder

def candidate(p):
    image=g.image(p["new_tag"])
    cfg=image["Config"]
    g.need(image["Id"]==p["new_image"] and cfg["User"]=="10001:10001" and not cfg.get("Volumes"),
           "Candidate image identity or metadata mismatch")
    g.need((cfg.get("Labels") or {}).get("org.opencontainers.image.revision")==p["revision"],"Candidate revision mismatch")

def preserve_legacy_passkey_declaration(compose):
    """Adopt only the canonical bare volume or preserve the exact prior adoption."""
    lines = compose.splitlines(keepends=True)
    sections = [i for i, line in enumerate(lines)
                if re.fullmatch(r"volumes:[ \t]*\n", line)]
    g.need(len(sections) == 1, "Legacy passkey volumes section not unique")
    start = sections[0] + 1
    end = next((i for i in range(start, len(lines))
                if lines[i].strip() and not lines[i][0].isspace()
                and not lines[i].startswith("#")), len(lines))
    declarations = [i for i in range(start, end)
                    if re.match(r"""^  (?:browser-passkeys|"browser-passkeys"|'browser-passkeys')[ \t]*:""", lines[i])]
    g.need(len(declarations) == 1, "Legacy passkey declaration not unique")
    i = declarations[0]
    g.need(re.fullmatch(r"  browser-passkeys:[ \t]*\n", lines[i]) is not None,
           "Unsupported legacy passkey declaration")
    stop = next((k for k in range(i + 1, end)
                 if lines[k].strip() and not lines[k].startswith("   ")),
                end)
    body_end = stop
    while body_end > i + 1 and not lines[body_end - 1].strip():
        body_end -= 1
    body = lines[i + 1:body_end]
    canonical = ["    external: true\n", "    name: " + PASSKEY_VOLUME + "\n"]
    if body == canonical:
        return compose
    g.need(not body, "Conflicting legacy passkey declaration")
    return "".join(lines[:i + 1] + canonical + lines[i + 1:])


def target_texts(p):
    compose=(g.ROOT/"compose.yaml").read_text()
    guard=(g.ROOT/"security/startup_guard.py").read_text()
    if p["baseline"]=="stopped":
        compose,guard=g.render(p,compose,guard)
        pattern=r"(?m)^([ \t]*pids_limit:[ \t]*)"+str(p["old_pid_limit"])+r"([ \t]*)$"
        compose,count=re.subn(pattern,lambda m:m[1]+"256"+m[2],compose)
        g.need(count==1,"PID migration not unique")
        if p.get("memory_upgrade_from_mib") is not None:
            pattern=r"(?m)^([ \t]*mem_limit:[ \t]*)"+str(p["memory_upgrade_from_mib"])+r"m([ \t]*)$"
            compose,count=re.subn(pattern,lambda m:m[1]+"1536m"+m[2],compose)
            g.need(count==1,"Memory migration not unique")
        if "stop_timeout_from" in p:
            prior=p["stop_timeout_from"]
            if prior is None:
                g.need(not re.search(r"(?m)^\s*stop_grace_period\s*:",compose),
                       "Unexpected existing stop grace period")
                compose,count=re.subn(r"(?m)^(    restart:[^\n]+)$",
                                      r"\1"+'\n    stop_grace_period: 55s',compose)
            else:
                compose,count=re.subn(r"(?m)^(    stop_grace_period:[ \t]*)10s[ \t]*$",
                                      r"\g<1>55s",compose)
            g.need(count==1,"Stop grace migration not unique")
        if p.get("legacy_passkey_volume_sha256"):
            compose = preserve_legacy_passkey_declaration(compose)
        if p.get("graphical_shared",False):
            g.need(not re.search(r"(?m)^\s+STARS_BROWSER_(RENDER_MODE|PROFILE_ROLE):",compose),
                   "Existing render/profile configuration requires separate review")
            compose,count=re.subn(r"(?m)^(      STARS_BROWSER_PROFILE: /data/profile)[ \t]*$",
                 r'\1'+'\n      STARS_BROWSER_RENDER_MODE: "graphical"\n      STARS_BROWSER_PROFILE_ROLE: "shared"',compose)
            g.need(count==1,"Profile declaration not unique")
    return compose,guard

def render(p):
    compose,guard=target_texts(p)
    g.need(hashlib.sha256(compose.encode()).hexdigest()==p["target_compose_sha256"]
           and hashlib.sha256(guard.encode()).hexdigest()==p["target_guard_sha256"],"Unapproved target configuration")
    g.need(re.findall(r"(?m)^\s*image:\s*(\S+)\s*$",compose)==[p["new_tag"]],"Wrong Compose image pin")
    g.need(re.findall(r"(?m)^\s*pids_limit:\s*(\d+)\s*$",compose)==["256"],"Wrong target PID ceiling")
    if p.get("memory_upgrade_from_mib") is not None:
        g.need(re.findall(r"(?m)^\s*mem_limit:\s*(\S+)\s*$",compose)==["1536m"],"Wrong target memory ceiling")
    if "stop_timeout_from" in p:
        g.need(re.findall(r"(?m)^\s*stop_grace_period:\s*(\S+)\s*$",compose)==["55s"],
               "Wrong target stop grace period")
    g.need(re.findall(r"(?m)^IMAGE = '([^']+)'$",guard)==[p["new_image"]]
           and guard.count("'"+p["new_tag"]+"'")==1,"Wrong startup image pin")
    g.need(re.findall(r"(?m)^SECCOMP = '([0-9a-f]{64})'$",guard)==[p["seccomp_sha256"]],"Wrong startup seccomp pin")
    return compose,guard

def compose_check(tag):
    g.run("docker","compose","config","--quiet")
    g.need(g.run("docker","compose","config","--services").splitlines()==["browser"],"Unexpected Compose services")
    g.need(g.run("docker","compose","config","--images").splitlines()==[tag],"Unexpected resolved image")

def containment(c, allow_pending=False):
    g.verify_baseline(c)
    h=c["HostConfig"]
    actual=c.get("AppArmorProfile")
    g.need(h.get("Init") is True and
           ((bool(actual) and actual!="unconfined") or
            (allow_pending and pending_default_apparmor(c))),
           "Missing init or AppArmor confinement")
    g.need(h.get("PidMode")!="host" and h.get("UsernsMode")!="host" and h.get("CgroupnsMode")!="host",
           "Host namespace not permitted")
    sec=[x[len("seccomp="):] for x in h["SecurityOpt"] if x.startswith("seccomp=")]
    g.need(len(sec)==1 and json.loads(sec[0])==json.loads((g.ROOT/"security/seccomp_profile.json").read_text()),
           "Installed seccomp differs from pinned policy")
    g.need(re.fullmatch(r"[0-9a-f]{64}",c["Id"]) is not None,"Invalid container identity")

def verify_resources(c,p):
    g.need(inventory()==({g.NAME},VOLUME_NAMES,{g.NETWORK}),"Unexpected project resources")
    net=g.inspect("network","inspect",g.NETWORK)
    g.need(net["Name"]==g.NETWORK and net["Driver"]=="bridge" and net.get("EnableIPv6") is False
           and (net.get("Labels") or {}).get("com.docker.compose.project")==PROJECT
           and len(net["IPAM"]["Config"])==1 and net["IPAM"]["Config"][0]["Subnet"]=="172.30.251.0/28",
           "Unexpected project network")
    g.need(set((net.get("Containers") or {}))<={c["Id"]},"Foreign network attachment")
    for name in VOLUME_NAMES:
        v=g.inspect("volume","inspect",name)
        legacy=p.get("legacy_passkey_volume_sha256") if name==PASSKEY_VOLUME else None
        if legacy:
            g.need(passkey_fingerprint(v)==legacy,"Legacy passkey volume identity changed")
            g.need(any(m.get("Name")==name and m.get("Destination")=="/data/passkeys"
                       and m.get("RW") is True for m in c["Mounts"]),"Missing legacy passkey mount")
        else:
            g.need(v["Name"]==name and v["Driver"]=="local" and not v.get("Options")
                   and (v.get("Labels") or {}).get("com.docker.compose.project")==PROJECT,"Unexpected volume ownership")
        refs=set(g.run("docker","ps","-a","--filter","volume="+name,"--format","{{.Names}}").splitlines())
        g.need(refs<={g.NAME},"Foreign persistent-volume attachment")
        if legacy:
            g.need(refs=={g.NAME},"Legacy passkey volume is not exclusively attached to browser")

def preflight(p):
    g.need(not os.path.lexists(g.pending_path()),"Pending cutover journal")
    check_config(p);candidate(p);render(p)
    g.need(shutil.disk_usage(g.ROOT).free>=2*1024**3,"Less than 2 GiB free")
    found=inventory()
    if p["baseline"]=="absent":
        g.need(found==(set(),set(),set()),"Fresh baseline has existing resources; refusing adoption")
        compose_check(p["new_tag"])
        return None
    g.need(found==({g.NAME},VOLUME_NAMES,{g.NETWORK}),"Stopped baseline resources missing or unexpected")
    c=g.container()
    g.need(stopped(c),"Existing browser is not stopped")
    g.need(c["Image"]==p["old_image"] and c["Config"]["Image"]==p["old_tag"]
           and g.image(p["old_tag"])["Id"]==p["old_image"],"Rollback image mismatch")
    containment(c);verify_resources(c,p);g.exclusive_profile(c)
    if p.get("memory_upgrade_from_mib") is not None:
        g.need(c["HostConfig"]["Memory"]==p["memory_upgrade_from_mib"]*1048576,"Old memory ceiling changed")
    if "stop_timeout_from" in p:
        g.need(c["Config"].get("StopTimeout")==p["stop_timeout_from"],
               "Old stop grace period changed")
    g.need(c["HostConfig"]["PidsLimit"]==p["old_pid_limit"] and boundary_hash(c)==p["old_boundary_sha256"],
           "Stopped baseline boundary changed")
    compose_check(p["old_tag"])
    return c

@contextmanager
def lock():
    g.protected(g.ROOT,True,private=False);g.protected(g.ROOT/"security",True,private=False)
    g.protected(g.APPROVALS,True)
    fd=os.open(g.APPROVALS/"cutover.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    try:
        st=os.fstat(fd)
        g.need(stat.S_ISREG(st.st_mode) and st.st_uid==0 and not st.st_mode&0o077,"Unprotected cutover lock")
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally:os.close(fd)

def load(path,phase):
    p=g.read_record(path);validate(p,phase);return p

def staged_candidate(p, expected_id=None):
    check_config(p,target=True);candidate(p)
    c=g.container()
    g.need(c["Image"]==p["new_image"] and c["Config"]["Image"]==p["new_tag"]
           and (expected_id is None or c["Id"]==expected_id),"Staged candidate changed")
    containment(c,allow_pending=True);verify_resources(c,p)
    h=c["HostConfig"]
    g.need(h["PidsLimit"]==256,"Wrong candidate PID limit")
    if "stop_timeout_from" in p:
        g.need(c["Config"].get("StopTimeout")==55,"Wrong candidate stop grace period")
    if p.get("memory_upgrade_from_mib") is not None:
        g.need(h["Memory"]==1610612736,"Wrong candidate memory ceiling")
    if p["baseline"]=="absent":
        g.need((h["Memory"],h["NanoCpus"],h["ShmSize"])==(1610612736,1250000000,268435456),
               "Fresh container resource envelope differs from qualified configuration")
    return c

def failure(p,record):
    phase="failure-stop-unverified"
    try:
        names,_,_=inventory()
        if g.NAME not in names:phase="failure-stopped"
        else:
            c=g.container()
            if owned(c) and c["Image"]==p["new_image"] and c["State"]["Running"]:
                g.need(re.fullmatch(r"[0-9a-f]{64}",c["Id"]),"Invalid failure container identity")
                g.run("docker","stop",c["Id"],timeout=90)
                c=g.container()
            if owned(c) and stopped(c):phase="failure-stopped"
    except Exception:pass
    try:g.advance_journal(record,phase)
    except Exception:print("Journal update failed; preserve checkpoint and use independent recovery.")
    print("Offline release failed; "+phase+". Keep ingress/scheduler quiesced; reviewed rollback required.")

def stage(path):
    with lock():
        p=load(path,"stage");old=preflight(p);checkpoint(p)
        target=render(p)
        g.need(input("Type approved candidate image ID to stage STOPPED: ").strip()==p["new_image"],"Cancelled")
        g.need(load(path,"stage")==p,"Stage approval changed")
        old=preflight(p);checkpoint(p)
        target=render(p)
        expected=expected_boundary(old,p) if old is not None else None
        record=g.begin_journal(p)
        try:
            record=g.advance_journal(dict(record,offline=True,baseline=p["baseline"],plan_identity=core_hash(p),
                                          expected_boundary_sha256=expected),
                                     "offline-maintenance-intent")
            if old is not None:
                g.need(stopped(g.container()),"Old container restarted")
                g.exclusive_profile(old)
                g.write_atomic(g.ROOT/"compose.yaml",target[0])
                g.write_atomic(g.ROOT/"security/startup_guard.py",target[1])
            check_config(p,target=True);compose_check(p["new_tag"])
            record=g.advance_journal(record,"offline-pins-written")
            # Both paths create stopped; the absent path does not force-adopt or delete resources.
            args=("docker","compose","create","--no-build","--pull","never")
            if old is not None:args+=("--force-recreate",)
            g.run(*args,"browser",timeout=90)
            c=staged_candidate(p)
            g.need(stopped(c),"Candidate is not stopped")
            g.need(expected is None or staged_boundary_hash(c)==expected,"Non-PID boundary changed during stopped upgrade (outside approved rendering changes)")
            g.run("python3","security/firewall.py","--apply")
            g.run("python3","security/firewall.py","--check")
            c=staged_candidate(p,c["Id"]);g.need(stopped(c),"Candidate restarted before approval")
            g.need(expected is None or staged_boundary_hash(c)==expected,"Staged boundary changed")
            record=g.advance_journal(dict(record,candidate_id=c["Id"],staged_boundary_sha256=staged_boundary_hash(c)),
                                     "offline-staged-awaiting-activation")
            print("STAGED STOPPED; independent activation review required.")
            print("Protected staged boundary SHA-256: "+record["staged_boundary_sha256"])
        except BaseException:
            failure(p,record);raise

def verify_failed_create(p,recovery):
    """Reconcile only a never-started, exact candidate; no generic journal reset."""
    g.need(p["baseline"]=="stopped","Recovery requires stopped upgrade baseline")
    g.need(recovery.get("schema")==1 and recovery.get("approved") is True
           and recovery.get("direction")=="recover-never-started-stage",
           "No specific recovery approval")
    expires=dt.datetime.fromisoformat(recovery["expires_at"])
    now=dt.datetime.now(dt.timezone.utc)
    g.need(expires.tzinfo is not None and now<expires<=now+dt.timedelta(hours=24),
           "Recovery approval expired or too broad")
    g.need(recovery.get("plan_identity")==core_hash(p),"Recovery plan identity mismatch")
    g.need(isinstance(recovery.get("evidence_ref"),str) and 1<=len(recovery["evidence_ref"])<=512,
           "Missing recovery evidence")
    file=g.pending_path();g.protected(file)
    g.need(file.stat().st_size<=16384 and g.digest(file)==recovery.get("journal_sha256"),
           "Recovery journal changed")
    record=json.loads(file.read_text(),object_pairs_hook=g.unique_keys)
    g.need(record.get("schema")==1 and record.get("offline") is True
           and record.get("phase")=="failure-stopped" and record.get("baseline")=="stopped"
           and record.get("plan_identity")==core_hash(p)
           and all(record.get(k)==p[k] for k in ("old_image","new_image","checkpoint_id","checkpoint_sha256"))
           and not record.get("candidate_id") and not record.get("staged_boundary_sha256"),
           "Not a matching failed pre-stage transaction")
    checkpoint(p)
    c=staged_candidate(p,recovery.get("candidate_id"))
    g.need(recovery.get("candidate_id")==c["Id"] and pending_default_apparmor(c),
           "Candidate is not the never-started default-AppArmor case")
    g.need(g.image(p["old_tag"])["Id"]==p["old_image"],"Rollback image mismatch")
    original=copy.deepcopy(c)
    original["AppArmorProfile"]="docker-default"
    original["HostConfig"]["PidsLimit"]=p["old_pid_limit"]
    if p.get("memory_upgrade_from_mib") is not None:
        original["HostConfig"]["Memory"]=p["memory_upgrade_from_mib"]*1048576
    if p.get("graphical_shared",False):
        additions={"STARS_BROWSER_RENDER_MODE=graphical","STARS_BROWSER_PROFILE_ROLE=shared"}
        env=original["Config"].get("Env",[])
        g.need(additions<=set(env) and all(env.count(x)==1 for x in additions),
               "Unexpected rendering migration values")
        original["Config"]["Env"]=[x for x in env if x not in additions]
    g.need(boundary_hash(original)==p["old_boundary_sha256"],
           "Reverse-normalized candidate does not match original approved boundary")
    expected=expected_boundary(original,p)
    g.need(staged_boundary_hash(c)==expected and record.get("expected_boundary_sha256",expected)==expected,
           "Recovered target boundary mismatch")
    g.exclusive_profile(c);compose_check(p["new_tag"])
    g.run("python3","security/firewall.py","--check")
    return record,c,expected


def recover_stage(path,recovery_path):
    with lock():
        p=load(path,"stage");recovery=g.read_record(recovery_path)
        record,c,expected=verify_failed_create(p,recovery)
        g.need(input("Type approved candidate image ID to reconcile STOPPED: ").strip()==p["new_image"],
               "Cancelled")
        g.need(load(path,"stage")==p and g.read_record(recovery_path)==recovery,"Recovery approval changed")
        record,c,expected=verify_failed_create(p,recovery)
        g.advance_journal(dict(record,candidate_id=c["Id"],staged_boundary_sha256=expected,
                               recovered_from_phase=record["phase"],
                               prior_journal_sha256=recovery["journal_sha256"],
                               recovery_evidence_ref=recovery["evidence_ref"]),
                          "offline-staged-awaiting-activation")
        print("RECOVERED STAGED STOPPED; independent activation review required.")
        print("Protected staged boundary SHA-256: "+expected)


def staged_record(p):
    file=g.pending_path();g.protected(file)
    g.need(file.stat().st_size<=16384,"Invalid journal size")
    record=json.loads(file.read_text(),object_pairs_hook=g.unique_keys)
    g.need(record.get("schema")==1 and record.get("offline") is True
           and record.get("phase")=="offline-staged-awaiting-activation"
           and record.get("plan_identity")==core_hash(p)
           and record.get("staged_boundary_sha256")==p["target_boundary_sha256"],
           "No matching independently reviewed staged transaction")
    return record

def activation_preflight(p):
    record=staged_record(p);checkpoint(p)
    c=staged_candidate(p,record["candidate_id"])
    g.need(stopped(c) and staged_boundary_hash(c)==p["target_boundary_sha256"],"Staged boundary or stopped state changed")
    g.exclusive_profile(c)
    compose_check(p["new_tag"])
    g.run("python3","security/firewall.py","--check")
    return record,c

def start_verified(p, record, c, require_runtime_apparmor=False):
    """Common activation checks. Caller holds lock and has verified approval."""
    try:
        record=g.advance_journal(record,"offline-startup-intent")
        g.run("docker","start",c["Id"],timeout=90)
        for _ in range(45):
            try:
                if g.healthy() and g.container()["State"]["Health"]["Status"]=="healthy":break
            except (OSError,ValueError,g.Stop):pass
            time.sleep(2)
        else:raise g.Stop("Candidate health timeout")
        n=staged_candidate(p,c["Id"])
        containment(n)
        g.need(n["State"]["Running"] and boundary_hash(n)==p["target_boundary_sha256"],"Running boundary mismatch")
        if require_runtime_apparmor or pending_default_apparmor(c):
            g.need(n.get("AppArmorProfile")=="docker-default","Default AppArmor not enforced after start")
            label=g.run("docker","exec",n["Id"],"cat","/proc/self/attr/current").strip()
            g.need(label=="docker-default (enforce)","Runtime AppArmor enforcement not verified")
        g.run("python3","security/firewall.py","--check")
        g.advance_journal(record,"local-checks-passed-external-acceptance-pending")
        print("LOCAL ACCEPTANCE ONLY; complete independent phone/MCP/TLS checks.")
    except BaseException:
        failure(p,record);raise


def activate(path):
    with lock():
        p=load(path,"activate");record,c=activation_preflight(p)
        g.need(input("Type approved candidate image ID to ACTIVATE: ").strip()==p["new_image"],"Cancelled")
        g.need(load(path,"activate")==p,"Activation approval changed")
        record,c=activation_preflight(p)
        start_verified(p,record,c)


def failed_activation_preflight(plan_path, recovery_path):
    """Authorize a single reviewed retry of an exact failed health-start.

    Refuse ambiguous failures, missing confinement, changed journal/configuration,
    running consumers, stale approvals, or attempts to reuse another transaction.
    No data, firewall, scheduler, or journal mutation occurs here.
    """
    p=load(plan_path,"activate")
    review=g.read_record(recovery_path)
    now=dt.datetime.now(dt.timezone.utc)
    expires=dt.datetime.fromisoformat(review["expires_at"])
    g.need(review.get("schema")==1 and review.get("approved") is True
           and review.get("direction")=="retry-failed-activation"
           and expires.tzinfo is not None and now<expires<=now+dt.timedelta(hours=24),
           "Fresh specific retry approval required")
    g.need(review.get("external_acceptance")=="unverified"
           and review.get("scheduler_state")=="disabled"
           and review.get("ingress_state")=="quiesced",
           "Retry requires coordinated maintenance and incomplete acceptance")
    for key in ("reviewer","evidence_ref","recovery_evidence_ref","scheduler_evidence_ref","ingress_evidence_ref"):
        value=review.get(key)
        g.need(isinstance(value,str) and 1<=len(value.strip())<=512,"Missing retry review: "+key)
    g.need(review.get("activation_plan_sha256")==g.digest(plan_path),"Retry approval plan changed")
    file=g.pending_path();g.protected(file)
    g.need(0<file.stat().st_size<=16384,"Invalid failed journal size")
    raw=file.read_bytes();journal_digest=hashlib.sha256(raw).hexdigest()
    g.need(review.get("journal_sha256")==journal_digest,"Failed journal changed")
    record=json.loads(raw,object_pairs_hook=g.unique_keys)
    g.need(p["baseline"]=="stopped" and record.get("schema")==1
           and record.get("offline") is True and record.get("baseline")=="stopped"
           and record.get("phase")=="failure-stopped"
           and record.get("plan_identity")==core_hash(p)
           and all(record.get(k)==p[k] for k in ("old_image","new_image","checkpoint_id","checkpoint_sha256"))
           and record.get("backup_verification","required")==p.get("backup_verification","required")
           and record.get("backup_risk_accepted",False)==p.get("backup_risk_accepted",False)
           and record.get("expected_boundary_sha256")==record.get("staged_boundary_sha256")==p["target_boundary_sha256"],
           "Not an exact failed activation transaction")
    g.need(review.get("candidate_id")==record.get("candidate_id")
           and review.get("target_boundary_sha256")==p["target_boundary_sha256"]
           and review.get("checkpoint_sha256")==p["checkpoint_sha256"],"Retry identity mismatch")
    hold=g.APPROVALS/"successor-startup.hold.json"
    held=g.read_record(hold)
    g.need(held.get("kind")=="successor-acceptance-hold"
           and held.get("successor_approved") is False
           and review.get("hold_sha256")==g.digest(hold),"Startup hold changed")
    name=review.get("remediation_evidence_name")
    g.need(isinstance(name,str) and re.fullmatch(r"[A-Za-z0-9_-]{1,100}\.json",name),"Invalid remediation evidence name")
    evidence=g.APPROVALS/name
    g.read_record(evidence)
    g.need(review.get("remediation_evidence_sha256")==g.digest(evidence),"Remediation evidence changed")
    checkpoint(p)
    c=staged_candidate(p,record["candidate_id"])
    state=c["State"]
    g.need(stopped(c) and state.get("Status")=="exited"
           and state.get("StartedAt") not in (None,"","0001-01-01T00:00:00Z")
           and state.get("Health",{}).get("Status")=="unhealthy"
           and state.get("OOMKilled") is False
           and c["HostConfig"]["RestartPolicy"]["Name"]=="no"
           and c.get("AppArmorProfile")=="docker-default"
           and boundary_hash(c)==p["target_boundary_sha256"],
           "Not an exact stopped unhealthy candidate")
    g.need(g.image(p["old_tag"])["Id"]==p["old_image"],"Rollback image mismatch")
    g.exclusive_profile(c)
    compose_check(p["new_tag"])
    g.run("python3","security/firewall.py","--check")
    return p,review,record,c,raw


def retry_activation(plan_path,recovery_path):
    """Preserve failed history, then retry the same inspected container once."""
    with lock():
        p,review,record,c,raw=failed_activation_preflight(plan_path,recovery_path)
        g.need(input("Type approved candidate image ID to RETRY ACTIVATE: ").strip()==p["new_image"],"Cancelled")
        current=failed_activation_preflight(plan_path,recovery_path)
        g.need(current[:3]==(p,review,record) and current[3]["Id"]==c["Id"] and current[4]==raw,
               "Retry approval or failed transaction changed")
        # Reuse the existing exclusive durable archive implementation. The
        # pending journal is never removed and the previous bytes remain intact.
        try:
            from .transaction_closeout import persist_bytes
        except ImportError:
            from transaction_closeout import persist_bytes
        digest=hashlib.sha256(raw).hexdigest()
        archive=g.APPROVALS/("failed-activation-"+digest+".json")
        persist_bytes(archive,raw)
        g.need(g.pending_path().read_bytes()==raw and archive.read_bytes()==raw,
               "Failed journal changed before retry")
        # Freshly repeat every precondition after the archive is durable.
        current=failed_activation_preflight(plan_path,recovery_path)
        g.need(current[:3]==(p,review,record) and current[3]["Id"]==c["Id"] and current[4]==raw,
               "Retry evidence changed")
        retry_record=dict(record,prior_failed_journal_sha256=digest,
                          retry_approval_sha256=g.digest(recovery_path))
        start_verified(p,retry_record,current[3],require_runtime_apparmor=True)

def prepare_draft(path,baseline,tag,expected,checkpoint_id,legacy_passkey=False,graphical_shared=False,stop_grace_upgrade=False,memory_upgrade=False):
    """Collect exact pins in an exclusive, unapproved root-only plan."""
    g.protected(g.ROOT,True,private=False);g.protected(g.ROOT/"security",True,private=False)
    g.protected(g.APPROVALS,True)
    g.need(path.parent==g.APPROVALS and path.suffix==".json","Draft must be in protected approval directory")
    g.need(not os.path.lexists(path) and not os.path.lexists(g.pending_path()),"Existing draft or pending journal")
    g.need(baseline in ("stopped","absent") and g.TAG.fullmatch(tag or "") and g.DIGEST.fullmatch(expected or ""),
           "Explicit baseline and exact candidate required")
    g.need(isinstance(checkpoint_id,str) and re.fullmatch(r"[A-Za-z0-9_-]{1,80}",checkpoint_id),"Invalid checkpoint")
    img=g.image(tag)
    g.need(img["Id"]==expected,"Candidate changed")
    revision=(img["Config"].get("Labels") or {}).get("org.opencontainers.image.revision")
    p=dict(schema=1,baseline=baseline,direction="offline-upgrade" if baseline=="stopped" else "fresh-install",
           new_tag=tag,new_image=expected,revision=revision,approved=False,activation_approved=False,
           target_boundary_sha256=None,gates={k:"not_run" for k in g.REQUIRED},
           checkpoint_id=checkpoint_id,evidence_ref=None,expires_at=None,
           old_tag=None,old_image=None,old_boundary_sha256=None,old_pid_limit=None)
    for name,key in CONFIGS.items():
        file=g.ROOT/name;g.protected(file,private=(name==".env"));p[key]=g.digest(file)
    g.need(not (legacy_passkey or graphical_shared or stop_grace_upgrade or memory_upgrade) or baseline=="stopped","Migration requires stopped baseline")
    if legacy_passkey:
        p["legacy_passkey_volume_sha256"]=passkey_fingerprint(g.inspect("volume","inspect",PASSKEY_VOLUME))
    if graphical_shared:
        p["graphical_shared"]=True
    found=inventory()
    if baseline=="stopped":
        g.need(found==({g.NAME},VOLUME_NAMES,{g.NETWORK}),"Unexpected stopped resources")
        c=g.container();g.need(stopped(c),"Existing browser is not stopped");containment(c)
        p.update(old_tag=c["Config"]["Image"],old_image=c["Image"],old_boundary_sha256=boundary_hash(c),
                 old_pid_limit=c["HostConfig"]["PidsLimit"])
        if stop_grace_upgrade:
            p["stop_timeout_from"]=c["Config"].get("StopTimeout")
        if memory_upgrade:
            g.need(c["HostConfig"]["Memory"] in (1258291200,1610612736),"Unsupported memory baseline")
            p["memory_upgrade_from_mib"]=c["HostConfig"]["Memory"]//1048576
    else:g.need(found==(set(),set(),set()),"Fresh baseline has existing resources")
    folder=g.ROOT/"backups"/checkpoint_id
    g.protected(g.ROOT/"backups",True);g.protected(folder,True)
    manifest=folder/"release-checkpoint.json";g.protected(manifest)
    p["checkpoint_sha256"]=g.digest(manifest)
    compose,guard=target_texts(p)
    p.update(target_compose_sha256=hashlib.sha256(compose.encode()).hexdigest(),
             target_guard_sha256=hashlib.sha256(guard.encode()).hexdigest())
    validate(p);preflight(p)
    fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w") as out:
        json.dump(p,out,sort_keys=True,indent=2);out.write("\n");out.flush();os.fsync(out.fileno())
    g.fsync_directory(g.APPROVALS)
    print("Created unapproved offline draft; no gates promoted.")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("draft","test","accept","stage","recover-stage","activate","retry-activation"))
    parser.add_argument("--plan",type=Path,required=True)
    parser.add_argument("--baseline",choices=("stopped","absent"))
    parser.add_argument("--tag");parser.add_argument("--image-id");parser.add_argument("--checkpoint-id")
    parser.add_argument("--recovery-plan",type=Path)
    parser.add_argument("--legacy-passkey-volume",action="store_true")
    parser.add_argument("--graphical-shared",action="store_true")
    parser.add_argument("--stop-grace-upgrade",action="store_true")
    parser.add_argument("--memory-upgrade",action="store_true")
    a=parser.parse_args()
    def interrupted(signum,frame):raise g.Stop("Interrupted; inspect durable journal")
    signal.signal(signal.SIGTERM,interrupted);signal.signal(signal.SIGHUP,interrupted)
    try:
        g.need(os.geteuid()==0,"Run through authorized root administration")
        if a.mode=="draft":prepare_draft(a.plan,a.baseline,a.tag,a.image_id,a.checkpoint_id,a.legacy_passkey_volume,a.graphical_shared,a.stop_grace_upgrade,a.memory_upgrade)
        elif a.mode=="stage":stage(a.plan)
        elif a.mode=="recover-stage":
            g.need(a.recovery_plan is not None,"Specific recovery plan required")
            recover_stage(a.plan,a.recovery_plan)
        elif a.mode=="activate":activate(a.plan)
        elif a.mode=="retry-activation":
            g.need(a.recovery_plan is not None,"Specific retry approval required")
            retry_activation(a.plan,a.recovery_plan)
        else:
            p=load(a.plan,"draft");preflight(p)
            if a.mode=="accept":
                g.smoke_isolated(p["new_tag"],p["new_image"])
                g.runtime_acceptance_isolated(p["new_tag"],p["new_image"])
            print("Offline preflight/probe observations only; no approval.")
    except (g.Stop,OSError,ValueError,KeyError,TypeError,KeyboardInterrupt) as exc:
        print("STOP: "+(str(exc) if isinstance(exc,g.Stop) else type(exc).__name__))
        raise SystemExit(2)

if __name__=="__main__":main()
