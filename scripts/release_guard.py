#!/usr/bin/env python3
"""Reference-host release helper. No acceptance test or approval is manufactured here.

Use doctor for a read-only inventory and readiness report, test for preflight,
smoke for basic offline runtime diagnostics, accept for isolated exact-image integration,
upgrade for the guided gated workflow,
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

def backup_verification_deferred(p):
    """Separate owner-accepted backup risk from all release/security gates."""
    mode = p.get("backup_verification", "required")
    need(mode in ("required", "owner_deferred"), "Invalid backup verification policy")
    if mode == "owner_deferred":
        reason = p.get("backup_risk_reason")
        need(p.get("backup_risk_accepted") is True and isinstance(reason, str)
             and 1 <= len(reason.strip()) <= 512,
             "Explicit backup risk acceptance required")
        return True
    need(p.get("backup_risk_accepted", False) is False,
         "Inconsistent backup risk acceptance")
    return False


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
    backup_verification_deferred(p)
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
    need(0<h["Memory"]<=1610612736 and 0<h["PidsLimit"]<=256 and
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
    """Healthy-baseline smoke; unchanged existing entry point."""
    preflight(tag, expected)
    return smoke_isolated(tag, expected)


def smoke_isolated(tag, expected):
    """Disposable probe, called only after explicit baseline preflight."""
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
              "--pids-limit","256","--memory","1536m","--cpus","1.25",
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


# This program executes INSIDE the exact candidate, with only disposable
# secrets, loopback networking and tmpfs storage. No host files are mounted.
RUNTIME_PROBE = r'''
import asyncio, os, secrets, signal, socket, subprocess, sys, time
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from browser_control.security import issue_session

HOST = "browser-acceptance.invalid"
BASE = "http://127.0.0.1:8811"
UI = secrets.token_urlsafe(48)
TOKEN = secrets.token_urlsafe(48)
os.environ.update(STARS_BROWSER_UI_SECRET=UI, STARS_BROWSER_MCP_TOKEN=TOKEN,
                  STARS_BROWSER_ALLOWED_HOST=HOST,
                  STARS_BROWSER_PROFILE="/data/profile",
                  STARS_BROWSER_PASSKEY_DB="/data/passkeys/credentials.sqlite3")
ARGS = {
    "browser_status": {}, "browser_snapshot": {}, "browser_elements": {},
    "browser_files": {}, "browser_screenshot": {},
    "browser_navigate": {"url":"https://example.com"},
    "browser_history":{"operation":"reload"}, "browser_viewport":{"mode":"compact"},
    "browser_click":{"selector":"body"}, "browser_type":{"text":"fixture"},
    "browser_press":{"key":"Escape"}, "browser_scroll":{"dy":1},
    "browser_tabs":{"operation":"list"},
    "browser_attach_file":{"file_id":"fixture"},
    "browser_upload_small":{"filename":"fixture.txt","data_base64":"YQ=="},
    "browser_upload_begin":{"filename":"fixture.txt"},
    "browser_upload_append":{"file_id":"fixture","offset":0,"data_base64":"YQ=="},
    "browser_upload_finish":{"file_id":"fixture"},
    "browser_download_chunk":{"file_id":"fixture"},
    "browser_remove_file":{"file_id":"fixture"}
}
def need(condition, label):
    if not condition:
        raise RuntimeError(label)

def start():
    import tempfile
    log=tempfile.TemporaryFile(mode="w+b",dir="/tmp")
    proc=subprocess.Popen([sys.executable,"-m","browser_control.entrypoint"],
                          stdout=log,stderr=log,start_new_session=True)
    proc.shutdown_log=log
    return proc

def stop(proc):
    forced=False
    if proc.poll() is None:
        proc.terminate()
        try: proc.wait(timeout=55)
        except subprocess.TimeoutExpired:
            forced=True
            os.killpg(proc.pid,signal.SIGKILL)
            proc.wait(timeout=5)
    log=proc.shutdown_log
    if not log.closed:
        try:
            log.seek(max(0,log.seek(0,2)-65536))
            tail=log.read(65536)
            completed=b"Application shutdown complete" in tail
            print("STARS_STOP_EVIDENCE", {"forced":forced,"exit":proc.returncode,
                  "shutdown_started":b"Shutting down" in tail,
                  "shutdown_completed":completed,
                  "relay_exception":b"Exception in thread" in tail},flush=True)
            need(not forced and proc.returncode in (0,-signal.SIGTERM) and
                 completed,"graceful service shutdown not verified")
            print("STARS_GRACEFUL_STOP_OK",flush=True)
        finally:
            log.close()
    # Prove the old listener is gone before accepting a new process.
    for _ in range(50):
        with socket.socket() as sock:
            sock.settimeout(0.2)
            if sock.connect_ex(("127.0.0.1",8811)) != 0: return
        time.sleep(0.2)
    raise RuntimeError("old service listener did not stop")

def verify_service_isolation():
    # This probe runs in the exact candidate's isolated container namespace.
    forbidden = {"cupsd", "cups-browsed", "sshd", "avahi-daemon", "Xorg", "Xvnc", "x11vnc"}
    from pathlib import Path
    running = set()
    for entry in Path("/proc").glob("[0-9]*/comm"):
        try:
            running.add(entry.read_text().strip())
        except FileNotFoundError:
            continue  # A short-lived process may exit during enumeration.
    need(not (forbidden & running), "unexpected daemon in isolated runtime")
    listeners = set()
    for name in ("tcp", "tcp6"):
        path = Path("/proc/net") / name
        if not path.exists():
            continue
        for line in path.read_text().splitlines()[1:]:
            fields = line.split()
            if fields[3] == "0A":
                listeners.add(int(fields[1].split(":")[1], 16))
    need(listeners == {8811}, "unexpected TCP listener in isolated runtime")
    print("isolated service surface verified: only application TCP port; unused daemons absent")

async def ready(client, proc):
    for _ in range(90):
        need(proc.poll() is None,"service exited")
        try:
            r=await client.get("/healthz")
            if r.status_code==200 and r.json().get("ready") is True:
                verify_service_isolation()
                return
        except httpx.HTTPError: pass
        await asyncio.sleep(1)
    raise RuntimeError("candidate startup timeout")

async def login(client):
    r=await client.post("/login",data={"token":UI})
    need(r.status_code==303,"synthetic login")
    cookie=r.cookies.get("stars_browser_session")
    need(bool(cookie),"session cookie absent")
    header="; ".join(r.headers.get_list("set-cookie")).lower()
    need(all(x in header for x in ("secure","httponly","samesite=strict")),"cookie attributes")
    return {"Cookie":"stars_browser_session="+cookie,
            "Origin":"https://"+HOST,"X-Stars-Browser-UI":"1"}

async def mcp_check(private):
    async with streamablehttp_client(BASE+"/mcp/mcp",
                                   headers={"Authorization":"Bearer "+TOKEN}) as (r,w,_):
        async with ClientSession(r,w) as session:
            await session.initialize()
            tools=(await session.list_tools()).tools
            control = {"browser_control_state", "browser_request_human"}
            need({t.name for t in tools}==set(ARGS)|control,"MCP tool inventory changed; update reviewed coverage")
            state = await session.call_tool("browser_control_state", {})
            need(not state.isError,"control-state query failed")
            # The two control-only tools are intentionally exempt from content denial.
            # Their response must contain only the three boolean state flags.
            payload = state.structuredContent
            need(isinstance(payload,dict) and set(payload)=={
                "ai_paused","human_intervention_requested","manual_active"} and
                all(type(v) is bool for v in payload.values()),"unsafe control-state response")
            need(payload["ai_paused"] is private,"control-state pause mismatch")
            if private:
                for name,args in ARGS.items():
                    result=await session.call_tool(name,args)
                    need(result.isError and "Human-only privacy mode" in str(result.content),
                         "missing privacy denial: "+name)
            else:
                result=await session.call_tool("browser_status",{})
                need(not result.isError,"authorized MCP status failed")

async def request_intervention():
    async with streamablehttp_client(BASE+"/mcp/mcp",
                                   headers={"Authorization":"Bearer "+TOKEN}) as (r,w,_):
        async with ClientSession(r,w) as session:
            await session.initialize()
            result=await session.call_tool("browser_request_human",{})
            need(not result.isError and result.structuredContent=={
                "ai_paused":True,"human_intervention_requested":True,
                "manual_active":False},"human request did not pause AI")

def resource_sample():
    # Test container only: numeric cgroup counters, never process arguments,
    # browser data, environment, cookies, or response contents.
    from pathlib import Path
    result = {}
    for name in ("memory.current", "memory.peak", "memory.max", "memory.events",
                 "pids.current", "pids.peak", "pids.max", "pids.events", "cpu.stat"):
        try:
            value = (Path("/sys/fs/cgroup") / name).read_text()[:1024].strip()
        except OSError:
            continue
        if all(ch.isdigit() or ch.isalpha() or ch in "_ \n\t" for ch in value):
            result[name] = value
    return result

async def tab_stress(client, owner, proc):
    """Repeat the timed-out owner operation; never retry an uncertain mutation."""
    import json
    from statistics import median
    headers = {**owner, "X-Stars-Manual":"1"}
    timings = []
    phase = "initial"
    cycle = 0
    print("TAB_STRESS_START", json.dumps(resource_sample(), sort_keys=True), flush=True)
    try:
        for cycle in range(1, 21):
            phase = "lease_renew"
            need((await client.post("/api/manual", headers=owner,
                                    json={"action":"renew"})).status_code == 200, phase)
            phase = "before_status"
            before = await client.get("/api/status", headers=owner)
            need(before.status_code == 200 and len(before.json().get("tabs", [])) == 1
                 and before.json().get("manual_owned") is True, phase)
            phase = "owner_screenshot"
            picture = await client.get("/api/screenshot", headers=owner)
            need(picture.status_code == 200 and picture.content.startswith(bytes.fromhex("ffd8")), phase)
            phase = "tab_new"
            started = time.monotonic()
            response = await client.post("/api/command", headers=headers, json={"op":"tab_new"})
            elapsed = time.monotonic() - started
            need(response.status_code == 200 and response.json().get("tab") == 1, phase)
            timings.append(elapsed)
            phase = "after_create_status"
            after = await client.get("/api/status", headers=owner)
            need(after.status_code == 200 and len(after.json().get("tabs", [])) == 2
                 and after.json().get("tab") == 1, phase)
            print(f"TAB_STRESS_CYCLE {cycle} new_ms={elapsed*1000:.1f}", flush=True)
            # Keep the final second tab for the existing privacy restart check.
            if cycle < 20:
                phase = "tab_close"
                closed = await client.post("/api/command", headers=headers, json={"op":"tab_close"})
                need(closed.status_code == 200 and closed.json().get("tab") == 0, phase)
        print("TAB_STRESS_OK", json.dumps({"cycles": len(timings),
              "median_new_ms": round(median(timings)*1000, 1),
              "max_new_ms": round(max(timings)*1000, 1),
              "resources": resource_sample()}, sort_keys=True), flush=True)
    except Exception as exc:
        print("TAB_STRESS_FAILURE", json.dumps({"cycle": cycle, "phase": phase,
              "exception": type(exc).__name__, "service_alive": proc.poll() is None,
              "resources": resource_sample()}, sort_keys=True), flush=True)
        raise

async def five_tab_stress(client, owner):
    """Exercise the supported five-tab ceiling and deny a sixth, under the same sandbox."""
    import json
    headers = {**owner, "X-Stars-Manual":"1"}
    initial = resource_sample()
    need(initial.get("pids.max") == "256", "unexpected qualification PID ceiling")
    need("pids.events" in initial and "memory.events" in initial,
         "missing cgroup resource counters")
    def count_events(sample, filename, key):
        return int(dict(line.split() for line in sample[filename].splitlines())[key])
    async def status(expected):
        r = await client.get("/api/status", headers=owner)
        need(r.status_code == 200, "five-tab status")
        data = r.json()
        need(data.get("manual_owned") is True and data.get("privacy_active") is True
             and len(data.get("tabs", [])) == expected, "five-tab ownership or count")
    async def command(op, expected):
        r = await client.post("/api/command", headers=headers, json={"op":op})
        need(r.status_code == 200 and r.json().get("tab") == expected, "five-tab " + op)
    # The two-tab stress leaves two tabs open for the privacy restart check.
    await status(2)
    await command("tab_close", 0)
    await status(1)
    for cycle in range(1, 6):
        need((await client.post("/api/manual", headers=owner,
                                json={"action":"renew"})).status_code == 200, "five-tab renewal")
        for index in range(1, 5):
            await command("tab_new", index)
            await status(index + 1)
        peak = resource_sample()
        r = await client.post("/api/command", headers=headers, json={"op":"tab_new"})
        need(r.status_code == 400, "sixth tab must be rejected")
        await status(5)
        for index in range(5):
            r = await client.post("/api/command", headers=headers,
                                  json={"op":"tab_select","index":index})
            need(r.status_code == 200 and r.json().get("tab") == index, "five-tab selection")
            picture = await client.get("/api/screenshot", headers=owner)
            need(picture.status_code == 200 and picture.content.startswith(bytes.fromhex("ffd8")),
                 "five-tab screenshot")
        for index in range(3, -1, -1):
            await command("tab_close", index)
            await status(index + 1)
        print("FIVE_TAB_CYCLE", json.dumps({"cycle": cycle, "resources": peak}, sort_keys=True), flush=True)
    # Retain the existing restart scenario with a second tab.
    await command("tab_new", 1)
    await status(2)
    final = resource_sample()
    need(count_events(final,"pids.events","max") == 0, "PID ceiling rejected tasks")
    for key in ("oom", "oom_kill", "max"):
        need(count_events(final,"memory.events",key) == 0, "memory pressure event: " + key)
    print("FIVE_TAB_STRESS_OK", json.dumps({"cycles": 5, "max_tabs": 5,
          "extra_tab_rejections": 5, "resources": final}, sort_keys=True), flush=True)

async def main():
    proc=start()
    try:
        async with httpx.AsyncClient(base_url=BASE,headers={"Host":HOST},timeout=10,
                                     follow_redirects=False,trust_env=False) as c:
            await ready(c,proc)
            need((await c.get("/api/status")).status_code==401,"anonymous viewer accepted")
            need((await c.get("/healthz",headers={"Host":"wrong.invalid"})).status_code==421,"wrong host accepted")
            need((await c.post("/login",data={"token":"incorrect"})).status_code==401,"wrong secret accepted")
            need((await c.post("/mcp/mcp",json={})).status_code==401,"anonymous MCP accepted")
            need((await c.post("/mcp/mcp",headers={"Authorization":"Bearer incorrect"},json={})).status_code==401,"wrong MCP token accepted")
            a=await login(c)
            b=await login(c)
            need(a["Cookie"]!=b["Cookie"],"sessions not distinct")
            need((await c.post("/mcp/mcp",headers=a,json={})).status_code==401,"viewer cookie accepted as MCP")
            expired={"Cookie":"stars_browser_session="+issue_session(UI,ttl=-1)}
            need((await c.get("/api/status",headers=expired)).status_code==401,"expired session accepted")
            need((await c.post("/api/manual",headers={**a,"Origin":"https://wrong.invalid"},
                               json={"action":"secure_take"})).status_code==403,"cross-origin write accepted")
            need((await c.post("/api/manual",headers={"Cookie":a["Cookie"]},
                               json={"action":"secure_take"})).status_code==403,"missing CSRF accepted")
            # Fresh store must remain private before an authenticated secure release.
            await mcp_check(True)
            r=await c.post("/api/manual",headers=a,json={"action":"release"})
            need(r.status_code==409,"fresh store allowed ordinary release")
            r=await c.post("/api/manual",headers=a,json={"action":"secure_take"})
            need(r.status_code==200,"initial secure take failed")
            r=await c.post("/api/manual",headers=a,json={"action":"secure_release"})
            need(r.status_code==200 and r.json().get("privacy_active") is False,"initial secure release failed")
            await mcp_check(False)
            r=await c.post("/api/manual",headers=a,json={"action":"secure_take"})
            need(r.status_code==200 and r.json().get("privacy_active") is True,"privacy latch not engaged")
            need((await c.post("/api/manual",headers=b,json={"action":"secure_take"})).status_code==409,"second viewer stole lease")
            need((await c.get("/api/screenshot",headers=b)).status_code==409,"second viewer obtained screenshot")
            need((await c.get("/api/snapshot",headers=b)).status_code==409,"second viewer obtained snapshot")
            r=await c.get("/api/status",headers=b)
            need(r.status_code==200 and r.json().get("privacy_active") is True and "tabs" not in r.json(),
                 "private status not redacted")
            picture=await c.get("/api/screenshot",headers=a)
            need(picture.status_code==200 and picture.content.startswith(bytes.fromhex("ffd8")),"owner JPEG capture")
            need((await c.post("/api/command",headers=a,json={"op":"tab_new"})).status_code==409,
                 "unmarked private input accepted")
            await tab_stress(c, a, proc)
            await five_tab_stress(c, a)
            await mcp_check(True)
            # Restart the actual service process, keeping only synthetic tmpfs state.
            # This is NOT a container/host cold boot or a production restore.
            stop(proc)
            proc=start()
            await ready(c,proc)
            await mcp_check(True)
            r=await c.get("/api/status",headers=a)
            need(r.status_code==200 and r.json().get("privacy_active") is True and
                 r.json().get("manual_owned") is False,"privacy did not survive service restart")
            r=await c.post("/api/manual",headers=a,json={"action":"secure_take"})
            need(r.status_code==200,"secure reacquisition failed")
            r=await c.post("/api/manual",headers=a,json={"action":"secure_release"})
            need(r.status_code==200 and r.json().get("privacy_active") is False,"secure release failed")
            await mcp_check(False)
            # Ordinary intervention is independent of the credential-entry latch.
            await request_intervention()
            await mcp_check(True)
            r=await c.get("/api/status",headers=a)
            need(r.status_code==200 and r.json().get("intervention_active") is True and
                 r.json().get("manual_owned") is False and "tabs" not in r.json(),
                 "requested intervention did not redact status")
            stop(proc)
            proc=start()
            await ready(c,proc)
            await mcp_check(True)
            r=await c.get("/api/status",headers=a)
            need(r.status_code==200 and r.json().get("intervention_active") is True and
                 r.json().get("manual_owned") is False,"intervention lost across restart")
            r=await c.post("/api/manual",headers=a,json={"action":"release"})
            need(r.status_code==409,"unowned intervention release accepted")
            r=await c.post("/api/manual",headers=a,json={"action":"take"})
            need(r.status_code==200 and r.json().get("manual_owned") is True,
                 "intervention reacquisition failed")
            r=await c.post("/api/manual",headers=b,json={"action":"release"})
            need(r.status_code==409,"second viewer released intervention")
            r=await c.post("/api/manual",headers=a,json={"action":"release"})
            need(r.status_code==200 and r.json().get("privacy_active") is False,
                 "intervention release failed")
            await mcp_check(False)
        print("STARS_RUNTIME_PROBE_OK")
    finally:
        stop(proc)

asyncio.run(asyncio.wait_for(main(),timeout=240))
'''

def runtime_acceptance(tag, expected):
    """Healthy-baseline acceptance; unchanged existing entry point."""
    preflight(tag,expected)
    return runtime_acceptance_isolated(tag, expected)


def runtime_acceptance_isolated(tag, expected):
    """Disposable integration probes, not independent release approval."""
    seccomp=ROOT/"security/seccomp_profile.json"
    guard=ROOT/"security/startup_guard.py"
    protected(seccomp,private=False)
    protected(guard,private=False)
    pins=re.findall(r"(?m)^SECCOMP = '([0-9a-f]{64})'$",guard.read_text())
    need(len(pins)==1 and digest(seccomp)==pins[0],"Seccomp does not match installed guard")
    candidate=image(tag)
    need(candidate["Id"]==expected,"Candidate changed")
    need(candidate["Config"]["User"]=="10001:10001" and not candidate["Config"].get("Volumes"),
         "Unsafe candidate image metadata")
    for mode in ("headless","graphical"):
        name="stars-browser-accept-"+uuid.uuid4().hex
        cmd=("docker","run","--rm","--pull=never","--network","none","--read-only",
             "--user","10001:10001","--cap-drop","ALL","--security-opt","no-new-privileges:true",
             "--security-opt","seccomp="+str(seccomp),"--init","--pids-limit","256",
             "--memory","1536m","--cpus","1.25","--shm-size","256m",
             "--env","STARS_BROWSER_CHROMIUM_SANDBOX=1","--env","STARS_BROWSER_RENDER_MODE="+mode,
             "--env","STARS_BROWSER_UNATTENDED_AI=0","--env","STARS_BROWSER_PROFILE_ROLE=shared",
             "--tmpfs","/tmp:size=192m,mode=1777,nosuid,nodev",
             "--tmpfs","/data/profile:size=128m,uid=10001,gid=10001,mode=0700,nosuid,nodev",
             "--tmpfs","/data/passkeys:size=16m,uid=10001,gid=10001,mode=0700,nosuid,nodev",
             "--tmpfs","/home/browser/.cache:size=64m,uid=10001,gid=10001,mode=0700,nosuid,nodev",
             "--name",name,"--entrypoint","python",expected,"-c",RUNTIME_PROBE)
        print("Testing exact image, "+mode+" mode (isolated)...",flush=True)
        try:
            result=run(*cmd,timeout=300)
            need("STARS_RUNTIME_PROBE_OK" in result.splitlines(),"Runtime probe did not report success")
        except BaseException:
            try: run("docker","rm","-f",name,timeout=20)
            except Stop: print("Probe cleanup not confirmed: "+name)
            raise
        print("PASS: "+mode+" auth, viewer isolation, all 20 content-tool privacy denials, control metadata, service restart, release.",flush=True)
    need(image(tag)["Id"]==expected,"Candidate tag changed during acceptance")
    print("NOT RUN: host egress negatives, physical passkeys, full concurrency/expiry suite, cold boot, restore, external acceptance.")
    print("NOT APPROVED: these exact-image observations require independent review; no release gates are promoted automatically.")


def prepare_draft(version, tag, expected):
    """Record exact-image observations without asserting independent evidence."""
    protected(ROOT,True,private=False)
    protected(ROOT/"security",True,private=False)
    try: APPROVALS.mkdir(mode=0o700)
    except FileExistsError: pass
    protected(APPROVALS,True)
    path=APPROVALS/(version+".json")
    need(not os.path.lexists(path),"Existing plan; will not overwrite")
    need(not os.path.lexists(pending_path()),"Pending cutover journal")
    current=container()
    candidate=image(tag)
    need(candidate["Id"]==expected,"Candidate changed")
    revision=(candidate["Config"].get("Labels") or {}).get("org.opencontainers.image.revision","")
    need(isinstance(revision,str) and REV.fullmatch(revision),"Candidate revision missing")
    old_tag=current["Config"]["Image"]
    old_image=current["Image"]
    need(TAG.fullmatch(old_tag) and DIGEST.fullmatch(old_image) and old_image!=expected,
         "Invalid current release or already installed")
    fields={}
    for file,key in ((ROOT/"compose.yaml","compose_sha256"),
                     (ROOT/"security/startup_guard.py","guard_sha256"),
                     (ROOT/"security/seccomp_profile.json","seccomp_sha256"),
                     (ROOT/".env","env_sha256")):
        protected(file,private=(key=="env_sha256"))
        fields[key]=digest(file)
    p=dict(old_tag=old_tag,old_image=old_image,new_tag=tag,new_image=expected,
           revision=revision,direction="upgrade",approved=False,
           gates={k:"not_run" for k in REQUIRED},
           created_at=dt.datetime.now(dt.timezone.utc).isoformat(),
           observations={"smoke":"passed","isolated_http_mcp_privacy":"passed",
                         "render_modes":["headless","graphical"],
                         "restart_scope":"service-process only",
                         "independent_review":"pending"},
           **fields)
    # No expiry, evidence reference or recovery checksum is invented.
    p["gates"]["exact_artifact_runtime"]="blocked"
    p["gates"]["privacy_restart"]="blocked"
    p["gates"]["negative_auth"]="blocked"
    fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"w") as out:
        json.dump(p,out,sort_keys=True,indent=2)
        out.flush()
        os.fsync(out.fileno())
    fsync_directory(APPROVALS)
    print("Created unapproved protected draft: "+str(path))
    return path


def prepare_only(version, expected):
    """Qualify and create an unapproved draft; never enter cutover."""
    need(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-rc[1-9][0-9]*)?",version),"Invalid release version")
    need(DIGEST.fullmatch(expected),"Expected reviewed image digest required")
    tag="stars-cloud-browser:"+version+"-local"
    need(not os.path.lexists(pending_path()),"Pending cutover journal; resolve through reviewed recovery")
    need(not os.path.lexists(APPROVALS/(version+".json")),"Existing plan; will not overwrite")
    smoke(tag,expected)
    runtime_acceptance(tag,expected)
    return prepare_draft(version,tag,expected)


def upgrade(version, expected):
    """Operator entry point: tests and existing protected approval, never bypass."""
    need(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-rc[0-9]+)?",version),"Invalid release version")
    tag="stars-cloud-browser:"+version+"-local"
    need(DIGEST.fullmatch(expected),"Expected reviewed image digest required")
    need(not os.path.lexists(pending_path()),"Pending cutover journal; resolve through reviewed recovery")
    smoke(tag,expected)
    runtime_acceptance(tag,expected)
    path=APPROVALS/(version+".json")
    if not os.path.lexists(path):
        prepare_draft(version,tag,expected)
        print("BLOCKED: independent release evidence, matching configuration checkpoint and protected approval plan required.")
        print("No production change made. Required plan: "+str(path))
        return False
    p=read_record(path)
    need(p.get("new_tag")==tag and p.get("new_image")==expected,"Approval does not match requested candidate")
    if not status(path): return False
    cutover(path)
    return True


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
    if backup_verification_deferred(p):
        print("Backup verification: owner-deferred; no verified data-restore claim.")
    print("Plan fields complete; live preflight, pinned configuration checkpoint and confirmation still required.")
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

def verify_checkpoint_entries(folder, entries, expected):
    """Check pinned configuration files; never infer a verified data restore."""
    need(isinstance(entries, dict) and all(entries.get(k) == v for k, v in expected.items()),
         "Recovery configuration does not match approval")
    for name, value in expected.items():
        need(SHA.fullmatch(value), "Invalid checkpoint configuration hash")
        path = folder/name
        protected(path)
        need(path.stat().st_size > 0 and digest(path) == value,
             "Recovery configuration file empty or changed")


def checkpoint(p):
    folder=ROOT/"backups"/p["checkpoint_id"]
    protected(ROOT/"backups", True)
    protected(folder,True)
    manifest=folder/"release-checkpoint.json"
    protected(manifest)
    need(digest(manifest)==p["checkpoint_sha256"],"Recovery checkpoint manifest mismatch")
    data=json.loads(manifest.read_text(),object_pairs_hook=unique_keys)
    need(data.get("image")==p["old_image"],"Wrong recovery image")
    if backup_verification_deferred(p):
        need(data.get("kind") in ("complete-recovery", "configuration-only"),
             "Missing matching configuration checkpoint")
        verify_checkpoint_entries(folder, data.get("files", {}), {
            "compose.yaml": p["compose_sha256"],
            "startup_guard.py": p["guard_sha256"],
            "seccomp_profile.json": p["seccomp_sha256"],
        })
        print("NOTICE: independent data-backup verification owner-deferred; restore not verified.")
        return folder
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
            "backup_verification":p.get("backup_verification","required"),
            "backup_risk_accepted":p.get("backup_risk_accepted",False),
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
    r=subs.add_parser("accept",help="Isolated exact-image runtime integration tests"); r.add_argument("--tag",required=True); r.add_argument("--image-id",required=True)
    o=subs.add_parser("prepare-only",help="Qualify and create an unapproved draft; never cut over"); o.add_argument("version"); o.add_argument("--image-id",required=True)
    u=subs.add_parser("upgrade",help="Run smoke and acceptance, then use an independently approved plan if present"); u.add_argument("version"); u.add_argument("--image-id",required=True)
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
        elif a.mode=="accept": runtime_acceptance(a.tag,a.image_id)
        elif a.mode=="prepare-only": prepare_only(a.version,a.image_id)
        elif a.mode=="upgrade":
            if not upgrade(a.version,a.image_id): raise SystemExit(2)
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
