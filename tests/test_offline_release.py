"""Offline release tests: temporary protected fixtures, fake Docker, no host mutation."""
import contextlib
import copy
import datetime as dt
import json
import os
import stat
import pytest
from scripts import offline_release as o
from scripts import release_guard as g

OLD="sha256:"+"a"*64
NEW="sha256:"+"b"*64
OT="stars-cloud-browser:old"
NT="stars-cloud-browser:new"
def fixture(monkeypatch,tmp_path,baseline):
    root=tmp_path/"root";root.mkdir()
    security=root/"security";security.mkdir()
    approvals=security/"release-approvals";approvals.mkdir(mode=0o700)
    monkeypatch.setattr(g,"ROOT",root);monkeypatch.setattr(g,"APPROVALS",approvals)
    monkeypatch.setattr(o,"lock",contextlib.nullcontext)
    def protect(path,directory=False,private=True):
        st=path.lstat()
        g.need(not path.is_symlink() and not st.st_mode & (0o077 if private else 0o022),"Unprotected fixture")
        g.need(stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode),"Wrong fixture type")
    monkeypatch.setattr(g,"protected",protect)
    def put(path,data,mode=0o600):
        path.write_text(data);path.chmod(mode);return path
    sec=put(security/"seccomp_profile.json",'{"defaultAction":"SCMP_ACT_ERRNO"}')
    fw=put(security/"firewall.py","# synthetic firewall fixture")
    env=put(root/".env","SYNTHETIC=1")
    def compose(tag,pid):return "services:\n  browser:\n    image: "+tag+"\n    restart: 'no'\n    pids_limit: "+str(pid)+"\n"
    def guard(tag,image):return "IMAGE = '"+image+"'\nSECCOMP = '"+g.digest(sec)+"'\ninspect('"+tag+"')\n"
    co=put(root/"compose.yaml",compose(OT,160) if baseline=="stopped" else compose(NT,256))
    gu=put(security/"startup_guard.py",guard(OT,OLD) if baseline=="stopped" else guard(NT,NEW))
    def container(tag,image,pid,running=False):
        return {"Id":("1" if image==OLD else "2")*64,"Image":image,"AppArmorProfile":"docker-default",
            "Config":{"Image":tag,"User":"10001:10001","Env":["SYNTHETIC=1"],"Healthcheck":{"Test":["CMD","fixture"]},
                      "Labels":{"com.docker.compose.project":"stars-cloud-browser","com.docker.compose.service":"browser",
                                "com.docker.compose.project.config_files":str(root/"compose.yaml"),
                                "com.docker.compose.project.working_dir":str(root)}},
            "HostConfig":{"ReadonlyRootfs":True,"Privileged":False,"CapAdd":None,"RestartPolicy":{"Name":"no"},
                          "PortBindings":{"8811/tcp":[{"HostIp":"127.0.0.1","HostPort":"8811"}]},
                          "CapDrop":["ALL"],"SecurityOpt":["no-new-privileges:true","seccomp="+sec.read_text()],
                          "NetworkMode":g.NETWORK,"IpcMode":"private","Memory":1610612736 if baseline=="absent" else 1258291200,"PidsLimit":pid,
                          "NanoCpus":1250000000,"ShmSize":268435456,"Init":True,"CgroupnsMode":"private",
                          "Runtime":"runc","PidMode":"","UsernsMode":""},
            "NetworkSettings":{"Networks":{g.NETWORK:{}}},
            "Mounts":[{"Type":"volume","Name":name,"Source":"/fixture/"+name,"Destination":dest,"RW":True} for name,dest in g.VOLUMES],
            "State":{"Running":running,"Status":"running" if running else "exited","Health":{"Status":"healthy"}}}
    current={"c":container(OT,OLD,160) if baseline=="stopped" else None}
    p=dict(schema=1,baseline=baseline,direction="offline-upgrade" if baseline=="stopped" else "fresh-install",
           old_tag=OT if baseline=="stopped" else None,old_image=OLD if baseline=="stopped" else None,
           old_pid_limit=160 if baseline=="stopped" else None,
           old_boundary_sha256=o.boundary_hash(current["c"]) if baseline=="stopped" else None,
           new_tag=NT,new_image=NEW,revision="c"*40,approved=True,activation_approved=False,
           target_boundary_sha256=None,expires_at=(dt.datetime.now(dt.timezone.utc)+dt.timedelta(hours=1)).isoformat(),
           gates={k:"passed" for k in g.REQUIRED},evidence_ref="synthetic stage evidence",
           checkpoint_id="fixture",target_compose_sha256=o.fingerprint("unused"),
           target_guard_sha256=o.fingerprint("unused"))
    import hashlib
    p["target_compose_sha256"]=hashlib.sha256(compose(NT,256).encode()).hexdigest()
    p["target_guard_sha256"]=hashlib.sha256(guard(NT,NEW).encode()).hexdigest()
    for name,key in o.CONFIGS.items():p[key]=g.digest(root/name)
    backups=root/"backups";backups.mkdir(mode=0o700)
    folder=backups/"fixture";folder.mkdir(mode=0o700)
    files={"compose.yaml":co,"startup_guard.py":gu,"seccomp_profile.json":sec,"firewall.py":fw}
    for name,path in files.items():put(folder/name,path.read_text())
    for name in ("restore-evidence.json","rollback-evidence.json","absence-evidence.json")+(("auth-backup","profile-backup","source-backup") if baseline=="stopped" else ()):
        put(folder/name,"synthetic evidence only")
    man=put(folder/"release-checkpoint.json",json.dumps({"kind":"complete-recovery" if baseline=="stopped" else "preinstall-recovery",
            "baseline":baseline,"image":p["old_image"],"cutover_eligible":True,"independent_review_pending":False,
            "files":{f.name:g.digest(f) for f in folder.iterdir()}}))
    p["checkpoint_sha256"]=g.digest(man)
    plan=put(approvals/"stage.json",json.dumps(p))
    calls=[]; fault={}; extras={"names":set(),"volumes":set(),"networks":set()}
    def runner(*args,**kwargs):
        calls.append(args)
        if fault.get("command") and args[:len(fault["command"])]==fault["command"]:
            if fault.get("once"):fault.clear()
            raise g.Stop("injected command failure")
        c=current["c"];exists=c is not None
        if args[:3]==("docker","ps","-a"):
            if any(a.startswith("volume=") for a in args):return g.NAME+"\n" if exists else ""
            return "\n".join(({g.NAME} if exists else set())|extras["names"])
        if args[:2]==("docker","ps"):return c["Id"]+"\n" if exists and c["State"]["Running"] else ""
        if args[:3]==("docker","volume","ls"):return "\n".join((o.VOLUME_NAMES if exists else set())|extras["volumes"])
        if args[:3]==("docker","network","ls"):return "\n".join(({g.NETWORK} if exists else set())|extras["networks"])
        if args[:3]==("docker","compose","config"):
            if args[-1]=="--services":return "browser\n"
            if args[-1]=="--images":return (NT if NT in co.read_text() else OT)+"\n"
            return ""
        if args[:3]==("docker","compose","create"):
            assert "--no-build" in args and args[args.index("--pull")+1]=="never"
            current["c"]=container(NT,NEW,256)
            current["c"]["State"]["Status"]="created"
            if "stop_grace_period: 55s" in co.read_text():
                current["c"]["Config"]["StopTimeout"]=55
            if "mem_limit: 1536m" in co.read_text():
                current["c"]["HostConfig"]["Memory"]=1610612736
            if fault.get("boundary"):current["c"]["Config"]["Env"]=["SYNTHETIC=2"]
            return ""
        if args[:2]==("docker","start"):
            assert c["Id"]==args[2]
            c["State"].update(Running=True,Status="running")
            return ""
        if args[:2]==("docker","stop"):
            assert c["Id"]==args[2]
            c["State"].update(Running=False,Status="exited")
            return ""
        if args[:2]==("python3","security/firewall.py"):return ""
        pytest.fail("Unexpected operation "+str(args[:3]))
    def inspect(*args):
        if args[:2]==("network","inspect"):
            return {"Name":g.NETWORK,"Driver":"bridge","EnableIPv6":False,"Labels":{"com.docker.compose.project":"stars-cloud-browser"},
                    "IPAM":{"Config":[{"Subnet":"172.30.251.0/28"}]},"Containers":{}}
        if args[:2]==("volume","inspect"):return {"Name":args[2],"Driver":"local","Options":None,"Labels":{"com.docker.compose.project":"stars-cloud-browser"}}
        pytest.fail("Unexpected inspect")
    def get_container():
        if current["c"] is None:raise g.Stop("Container absent")
        return copy.deepcopy(current["c"])
    monkeypatch.setattr(g,"container",get_container)
    monkeypatch.setattr(g,"inspect",inspect)
    monkeypatch.setattr(g,"image",lambda tag:{"Id":OLD if tag==OT else NEW,"Config":{"User":"10001:10001","Labels":{"org.opencontainers.image.revision":p["revision"]}}})
    monkeypatch.setattr(g,"run",runner)
    monkeypatch.setattr(g,"healthy",lambda:bool(current["c"] and current["c"]["State"]["Running"]))
    monkeypatch.setattr("builtins.input",lambda prompt:NEW)
    return p,plan,current,calls,fault,extras,put

def approval(p,plan,put,**kwargs):
    rec=json.loads(g.pending_path().read_text())
    a={**p,"activation_approved":True,"activation_evidence_ref":"synthetic independent review",
       "target_boundary_sha256":rec["staged_boundary_sha256"],**kwargs}
    return put(plan.with_name("activate.json"),json.dumps(a))

@pytest.mark.parametrize("baseline",["stopped","absent"])
def test_stage_activate_and_shared_journal(monkeypatch,tmp_path,baseline):
    p,plan,current,calls,fault,extras,put=fixture(monkeypatch,tmp_path,baseline)
    assert o.preflight(p) is not None if baseline=="stopped" else o.preflight(p) is None
    o.stage(plan)
    c=current["c"]; assert o.stopped(c) and c["Image"]==NEW and c["HostConfig"]["PidsLimit"]==256
    assert not any(x[:2]==("docker","start") for x in calls)
    assert json.loads(g.pending_path().read_text())["phase"]=="offline-staged-awaiting-activation"
    with pytest.raises(g.Stop,match="Pending cutover"):o.stage(plan)
    with pytest.raises(g.Stop):o.activate(plan)
    a=approval(p,plan,put)
    o.activate(a)
    assert current["c"]["State"]["Running"]
    assert json.loads(g.pending_path().read_text())["phase"]=="local-checks-passed-external-acceptance-pending"
    assert calls.index(("python3","security/firewall.py","--check"))<calls.index(("docker","start",c["Id"]))
    with pytest.raises(g.Stop,match="No matching"):o.activate(a)

@pytest.mark.parametrize("resource",["names","volumes","networks"])
def test_fresh_does_not_adopt_orphaned_resources(monkeypatch,tmp_path,resource):
    p,plan,current,calls,fault,extras,put=fixture(monkeypatch,tmp_path,"absent")
    extras[resource].add("foreign-or-leftover")
    with pytest.raises(g.Stop,match="existing resources"):o.stage(plan)
    assert not g.pending_path().exists() and not any(x[:3]==("docker","compose","create") for x in calls)

def test_docker_failure_not_absence(monkeypatch,tmp_path):
    p,plan,current,calls,fault,extras,put=fixture(monkeypatch,tmp_path,"absent")
    fault["command"]=("docker","volume","ls")
    with pytest.raises(g.Stop,match="injected"):o.stage(plan)
    assert not g.pending_path().exists()

def test_stopped_rejects_running_or_wrong_boundary(monkeypatch,tmp_path):
    p,plan,current,calls,fault,extras,put=fixture(monkeypatch,tmp_path,"stopped")
    current["c"]["State"]["Running"]=True
    with pytest.raises(g.Stop,match="not stopped"):o.stage(plan)
    current["c"]["State"]["Running"]=False
    current["c"]["Config"]["Env"]=["SYNTHETIC=2"]
    with pytest.raises(g.Stop,match="boundary changed"):o.stage(plan)
    assert not g.pending_path().exists()

@pytest.mark.parametrize("baseline",["stopped","absent"])
def test_stage_failure_preserves_journal(monkeypatch,tmp_path,baseline):
    p,plan,current,calls,fault,extras,put=fixture(monkeypatch,tmp_path,baseline)
    fault.update(command=("docker","compose","create"),once=True)
    with pytest.raises(g.Stop,match="injected"):o.stage(plan)
    assert json.loads(g.pending_path().read_text())["phase"]=="failure-stopped"
    assert not any(x[:2]==("docker","start") for x in calls)

def test_stopped_only_pid_change(monkeypatch,tmp_path):
    p,plan,current,calls,fault,extras,put=fixture(monkeypatch,tmp_path,"stopped")
    fault["boundary"]=True
    with pytest.raises(g.Stop,match="Non-PID boundary"):o.stage(plan)
    assert json.loads(g.pending_path().read_text())["phase"]=="failure-stopped"

def test_stage_no_approval_or_incomplete_recovery(monkeypatch,tmp_path):
    p,plan,current,calls,fault,extras,put=fixture(monkeypatch,tmp_path,"absent")
    p["approved"]=False;put(plan,json.dumps(p))
    with pytest.raises(g.Stop,match="No offline stage"):o.stage(plan)
    p["approved"]=True
    m=g.ROOT/"backups/fixture/release-checkpoint.json"
    data=json.loads(m.read_text());data["cutover_eligible"]=False;put(m,json.dumps(data))
    p["checkpoint_sha256"]=g.digest(m);put(plan,json.dumps(p))
    with pytest.raises(g.Stop,match="Independent recovery"):o.stage(plan)
    assert not g.pending_path().exists()

@pytest.mark.parametrize("change",["config","container","boundary","plan"])
def test_activation_rejects_drift_before_start(monkeypatch,tmp_path,change):
    p,plan,current,calls,fault,extras,put=fixture(monkeypatch,tmp_path,"absent")
    o.stage(plan);a=approval(p,plan,put)
    if change=="config":put(g.ROOT/".env","SYNTHETIC=2")
    if change=="container":current["c"]["Id"]="3"*64
    if change=="boundary":current["c"]["Config"]["Env"]=["SYNTHETIC=2"]
    if change=="plan":a=approval(p,plan,put,evidence_ref="changed stage scope")
    with pytest.raises(g.Stop):o.activate(a)
    assert not any(x[:2]==("docker","start") for x in calls)
    assert json.loads(g.pending_path().read_text())["phase"]=="offline-staged-awaiting-activation"

def test_activation_failure_after_start_stops_exact_candidate(monkeypatch,tmp_path):
    p,plan,current,calls,fault,extras,put=fixture(monkeypatch,tmp_path,"absent")
    o.stage(plan);a=approval(p,plan,put)
    original=g.run
    def runner(*args,**kw):
        out=original(*args,**kw)
        if args[:2]==("docker","start"):current["c"]["Config"]["Env"]=["SYNTHETIC=changed"]
        return out
    monkeypatch.setattr(g,"run",runner)
    with pytest.raises(g.Stop,match="Running boundary"):o.activate(a)
    assert ("docker","stop","2"*64) in calls
    assert o.stopped(current["c"])
    assert json.loads(g.pending_path().read_text())["phase"]=="failure-stopped"

def test_legacy_helper_does_not_accept_offline_plan(monkeypatch,tmp_path):
    p,plan,*_=fixture(monkeypatch,tmp_path,"stopped")
    with pytest.raises(g.Stop):g.validate_plan(p)

def test_interruption_during_stage_preserves_journal(monkeypatch,tmp_path):
    p,plan,current,calls,fault,extras,put=fixture(monkeypatch,tmp_path,"stopped")
    original=g.write_atomic
    def write(path,content):
        if path==g.ROOT/"security/startup_guard.py":raise KeyboardInterrupt()
        return original(path,content)
    monkeypatch.setattr(g,"write_atomic",write)
    with pytest.raises(KeyboardInterrupt):o.stage(plan)
    assert json.loads(g.pending_path().read_text())["phase"]=="failure-stopped"
    assert not any(x[:2]==("docker","start") for x in calls)


@pytest.mark.parametrize("baseline",["stopped","absent"])
def test_draft_is_unapproved_exclusive_and_does_not_create(monkeypatch,tmp_path,baseline):
    p,plan,current,calls,fault,extras,put=fixture(monkeypatch,tmp_path,baseline)
    draft=plan.with_name("draft.json")
    o.prepare_draft(draft,baseline,NT,NEW,"fixture")
    d=json.loads(draft.read_text())
    assert d["approved"] is False and d["activation_approved"] is False
    assert d["baseline"]==baseline and d["new_image"]==NEW
    assert d["target_compose_sha256"]==p["target_compose_sha256"]
    assert d["target_guard_sha256"]==p["target_guard_sha256"]
    assert set(d["gates"].values())=={"not_run"}
    assert draft.stat().st_mode & 0o077==0
    with pytest.raises(g.Stop,match="Existing draft"):o.prepare_draft(draft,baseline,NT,NEW,"fixture")
    assert not g.pending_path().exists()
    assert not any(x[:3]==("docker","compose","create") or x[:2]==("docker","start") for x in calls)

def test_bad_checkpoint_bytes_rejected(monkeypatch,tmp_path):
    p,plan,current,calls,fault,extras,put=fixture(monkeypatch,tmp_path,"stopped")
    put(g.ROOT/"backups/fixture/auth-backup","altered")
    with pytest.raises(g.Stop):o.stage(plan)
    assert not g.pending_path().exists()

def test_activation_start_failure_does_not_clear_journal(monkeypatch,tmp_path):
    p,plan,current,calls,fault,extras,put=fixture(monkeypatch,tmp_path,"absent")
    o.stage(plan);a=approval(p,plan,put)
    fault.update(command=("docker","start"),once=True)
    with pytest.raises(g.Stop,match="injected"):o.activate(a)
    assert o.stopped(current["c"])
    assert json.loads(g.pending_path().read_text())["phase"]=="failure-stopped"


@pytest.mark.parametrize("baseline",["stopped","absent"])
def test_owner_deferred_backup_preserves_stage_and_activation_checks(monkeypatch,tmp_path,baseline):
    p,plan,current,calls,fault,extras,put=fixture(monkeypatch,tmp_path,baseline)
    folder=g.ROOT/"backups/fixture"
    m=folder/"release-checkpoint.json"
    data=json.loads(m.read_text())
    data.update(cutover_eligible=False,independent_review_pending=True)
    for name in ("restore-evidence.json","rollback-evidence.json","auth-backup","profile-backup","source-backup"):
        (folder/name).unlink(missing_ok=True)
        data["files"].pop(name,None)
    if baseline=="stopped":
        data["kind"]="configuration-only"
    put(m,json.dumps(data))
    p.update(checkpoint_sha256=g.digest(m),backup_verification="owner_deferred",
             backup_risk_accepted=True,backup_risk_reason="Synthetic explicit owner decision")
    put(plan,json.dumps(p))
    assert o.checkpoint(p)==folder
    for gate in g.REQUIRED:
        q=copy.deepcopy(p);q["gates"][gate]="blocked"
        with pytest.raises(g.Stop,match="incomplete"):
            o.validate(q,"stage")
    o.stage(plan)
    rec=json.loads(g.pending_path().read_text())
    assert rec["backup_verification"]=="owner_deferred"
    assert rec["backup_risk_accepted"] is True
    assert o.stopped(current["c"])
    (folder/"firewall.py").write_text("changed")
    with pytest.raises(g.Stop,match="changed"):
        o.activate(approval(p,plan,put))
    assert not current["c"]["State"]["Running"]


def test_owner_deferred_backup_does_not_allow_unapproved_stage(monkeypatch,tmp_path):
    p,plan,current,calls,fault,extras,put=fixture(monkeypatch,tmp_path,"stopped")
    p.update(backup_verification="owner_deferred",backup_risk_accepted=True,
             backup_risk_reason="Synthetic explicit owner decision",approved=False)
    put(plan,json.dumps(p))
    with pytest.raises(g.Stop,match="No offline stage"):
        o.stage(plan)
    assert not g.pending_path().exists()


def test_legacy_passkey_requires_exact_identity_and_exclusive_attachment(monkeypatch,tmp_path):
    p,plan,current,calls,fault,extras,put=fixture(monkeypatch,tmp_path,"stopped")
    original=g.inspect
    legacy={"Name":o.PASSKEY_VOLUME,"Driver":"local","Scope":"local",
            "CreatedAt":"2026-01-01T00:00:00Z","Mountpoint":"/fixture/passkeys",
            "Labels":None,"Options":None}
    def inspect(*args):
        return copy.deepcopy(legacy) if args==("volume","inspect",o.PASSKEY_VOLUME) else original(*args)
    monkeypatch.setattr(g,"inspect",inspect)
    with pytest.raises(g.Stop,match="volume ownership"):
        o.verify_resources(current["c"],p)
    p["legacy_passkey_volume_sha256"]=o.passkey_fingerprint(legacy)
    o.verify_resources(current["c"],p)
    legacy["CreatedAt"]="2026-01-02T00:00:00Z"
    with pytest.raises(g.Stop,match="identity changed"):
        o.verify_resources(current["c"],p)
    legacy["CreatedAt"]="2026-01-01T00:00:00Z"
    original_run=g.run
    monkeypatch.setattr(g,"run",lambda *a,**k: "foreign-browser" if "volume="+o.PASSKEY_VOLUME in a else original_run(*a,**k))
    with pytest.raises(g.Stop,match="Foreign persistent"):
        o.verify_resources(current["c"],p)


def test_legacy_render_and_graphical_boundary_are_exact(monkeypatch,tmp_path):
    p,plan,current,calls,fault,extras,put=fixture(monkeypatch,tmp_path,"stopped")
    co=g.ROOT/"compose.yaml"
    put(co,co.read_text()+'    environment:\n      STARS_BROWSER_PROFILE: /data/profile\nvolumes:\n  browser-passkeys:\n')
    p.update(legacy_passkey_volume_sha256="a"*64,graphical_shared=True)
    compose,guard=o.target_texts(p)
    assert "external: true\n    name: "+o.PASSKEY_VOLUME in compose
    assert 'STARS_BROWSER_RENDER_MODE: "graphical"' in compose
    expected=copy.deepcopy(current["c"])
    expected["HostConfig"]["PidsLimit"]=256
    expected["Config"]["Env"]+=["STARS_BROWSER_RENDER_MODE=graphical","STARS_BROWSER_PROFILE_ROLE=shared"]
    assert o.expected_boundary(current["c"],p)==o.boundary_hash(expected)
    expected["Config"]["Env"]+=["UNAPPROVED=1"]
    assert o.expected_boundary(current["c"],p)!=o.boundary_hash(expected)
    q=copy.deepcopy(p);q["baseline"]="absent";q["direction"]="fresh-install"
    with pytest.raises(g.Stop,match="Invalid legacy"):
        o.validate(q)


def test_created_apparmor_is_expected_not_running_enforcement(monkeypatch,tmp_path):
    p,plan,current,calls,fault,extras,put=fixture(monkeypatch,tmp_path,"stopped")
    c=copy.deepcopy(current["c"])
    expected=o.boundary_hash(c)
    c["State"].update(Status="created",StartedAt="0001-01-01T00:00:00Z")
    c["RestartCount"]=0;c["AppArmorProfile"]=""
    original=g.run
    monkeypatch.setattr(g,"run",lambda *a,**k: '["name=apparmor"]' if a[:2]==("docker","info") else original(*a,**k))
    with pytest.raises(g.Stop,match="AppArmor"):
        o.containment(c)
    o.containment(c,allow_pending=True)
    assert o.staged_boundary_hash(c)==expected
    c["State"].update(Status="running",Running=True)
    with pytest.raises(g.Stop,match="AppArmor"):
        o.containment(c,allow_pending=True)
    c["State"].update(Status="created",Running=False)
    c["AppArmorProfile"]="unconfined"
    with pytest.raises(g.Stop,match="AppArmor"):
        o.containment(c,allow_pending=True)
    c["AppArmorProfile"]=""
    monkeypatch.setattr(g,"run",lambda *a,**k: '[]')
    with pytest.raises(g.Stop,match="AppArmor"):
        o.containment(c,allow_pending=True)


def test_recover_exact_never_started_failed_stage(monkeypatch,tmp_path):
    p,plan,current,calls,fault,extras,put=fixture(monkeypatch,tmp_path,"stopped")
    o.stage(plan)
    c=current["c"]; c["State"].update(Status="created",StartedAt="0001-01-01T00:00:00Z")
    c["RestartCount"]=0;c["AppArmorProfile"]=""
    original=g.run
    monkeypatch.setattr(g,"run",lambda *a,**k: '["name=apparmor"]' if a[:2]==("docker","info") else original(*a,**k))
    record=json.loads(g.pending_path().read_text())
    record.pop("candidate_id");record.pop("staged_boundary_sha256")
    record["phase"]="failure-stopped";put(g.pending_path(),json.dumps(record))
    recovery={"schema":1,"approved":True,"direction":"recover-never-started-stage",
              "expires_at":p["expires_at"],"plan_identity":o.core_hash(p),
              "journal_sha256":g.digest(g.pending_path()),"candidate_id":c["Id"],
              "evidence_ref":"synthetic reviewed recovery"}
    rp=put(plan.with_name("recover.json"),json.dumps(recovery))
    before=len(calls)
    c["Config"]["Env"].append("BAD=1")
    with pytest.raises(g.Stop,match="original approved boundary"):
        o.recover_stage(plan,rp)
    c["Config"]["Env"].pop()
    o.recover_stage(plan,rp)
    recovered=json.loads(g.pending_path().read_text())
    assert recovered["recovered_from_phase"]=="failure-stopped"
    assert recovered["prior_journal_sha256"]==recovery["journal_sha256"]
    assert recovered["phase"]=="offline-staged-awaiting-activation"
    assert not any(a[:2]==("docker","start") or a[:3]==("docker","compose","create") for a in calls[before:])
    assert not current["c"]["State"]["Running"]
    with pytest.raises(g.Stop):
        o.recover_stage(plan,rp)


def test_explicit_memory_migration_boundary(monkeypatch,tmp_path):
    p,plan,current,calls,fault,extras,put=fixture(monkeypatch,tmp_path,"stopped")
    p["memory_upgrade_from_mib"]=1200
    o.validate(p)
    old=current["c"]
    expected=o.expected_boundary(old,p)
    changed=copy.deepcopy(old)
    changed["HostConfig"]["Memory"]=1610612736
    changed["HostConfig"]["PidsLimit"]=256
    assert expected==o.boundary_hash(changed)
    assert old["HostConfig"]["Memory"]==1258291200
    p["memory_upgrade_from_mib"]=1536
    with pytest.raises(g.Stop,match="Old memory ceiling changed"):o.expected_boundary(old,p)
    p["memory_upgrade_from_mib"]=2048
    with pytest.raises(g.Stop,match="Invalid memory migration"):o.validate(p)


def test_stop_grace_migration_is_explicit_and_checked(monkeypatch,tmp_path):
    p,plan,current,calls,fault,extras,put=fixture(monkeypatch,tmp_path,"stopped")
    co=g.ROOT/"compose.yaml"
    original=co.read_text()
    p["stop_timeout_from"]=None
    o.validate(p)
    target,guard=o.target_texts(p)
    assert target.count("stop_grace_period: 55s")==1
    p["target_compose_sha256"]=g.digest(put(tmp_path/"target-compose",target))
    assert o.render(p)[0]==target
    put(co,original+"    stop_grace_period: 90s\n")
    with pytest.raises(g.Stop,match="Unexpected existing stop grace"):
        o.target_texts(p)
    put(co,original)
    p["stop_timeout_from"]=20
    with pytest.raises(g.Stop,match="Invalid stop grace"):
        o.validate(p)
    p["stop_timeout_from"]=None
    current["c"]["Config"]["StopTimeout"]=10
    with pytest.raises(g.Stop,match="Old stop grace period changed"):
        o.preflight(p)
    current["c"]["Config"].pop("StopTimeout")
    put(plan,json.dumps(p))
    o.stage(plan)
    assert current["c"]["Config"]["StopTimeout"]==55
    assert current["c"]["State"]["Running"] is False
    current["c"]["Config"]["StopTimeout"]=10
    with pytest.raises(g.Stop,match="Wrong candidate stop grace period"):
        o.staged_candidate(p)


def test_legacy_passkey_repeat_upgrade_preserves_exact_declaration(monkeypatch,tmp_path):
    p,plan,current,calls,fault,extras,put=fixture(monkeypatch,tmp_path,"stopped")
    co=g.ROOT/"compose.yaml"
    declaration="  browser-passkeys:\n    external: true\n    name: "+o.PASSKEY_VOLUME+"\n"
    prior=co.read_text().replace("pids_limit: 160","pids_limit: 256")
    prior+="    mem_limit: 1200m\n    environment:\n      STARS_BROWSER_PROFILE: /data/profile\n"
    prior+='      STARS_BROWSER_RENDER_MODE: "graphical"\n      STARS_BROWSER_PROFILE_ROLE: "shared"\n'
    prior+="volumes:\n  browser-profile:\n"+declaration
    put(co,prior)
    p.update(old_pid_limit=256,legacy_passkey_volume_sha256="a"*64,
             memory_upgrade_from_mib=1200,stop_timeout_from=None)
    compose,guard=o.target_texts(p)
    expected=prior.replace(OT,NT).replace("mem_limit: 1200m","mem_limit: 1536m")
    expected=expected.replace("    restart: 'no'\n","    restart: 'no'\n    stop_grace_period: 55s\n")
    assert compose==expected
    assert compose.count(declaration)==1
    assert o.preserve_legacy_passkey_declaration(compose)==compose


def test_legacy_passkey_initial_adoption_preserves_other_volumes():
    before="services:\n  browser:\n    image: fixture\nvolumes:\n  browser-passkeys:\n\n  browser-profile:\n"
    after=before.replace("  browser-passkeys:\n","  browser-passkeys:\n    external: true\n    name: "+o.PASSKEY_VOLUME+"\n")
    assert o.preserve_legacy_passkey_declaration(before)==after
    assert o.preserve_legacy_passkey_declaration(after)==after


@pytest.mark.parametrize("declaration",[
    "  browser-passkeys: {}\n",
    "  browser-passkeys:\n    external: false\n    name: "+o.PASSKEY_VOLUME+"\n",
    "  browser-passkeys:\n    external: true\n    name: foreign-volume\n",
    "  browser-passkeys:\n    external: true\n",
    "  browser-passkeys:\n    external: true\n    name: "+o.PASSKEY_VOLUME+"\n    external: true\n",
    "  browser-passkeys:\n    external: true\n    name: "+o.PASSKEY_VOLUME+"\n    driver: local\n",
    "  browser-passkeys:\n  browser-passkeys:\n",
    '  browser-passkeys:\n  "browser-passkeys":\n',
    "  browser-passkeys:\n    <<: *foreign\n",
])
def test_legacy_passkey_conflicting_declarations_rejected(declaration):
    with pytest.raises(g.Stop,match="legacy passkey declaration|Legacy passkey declaration"):
        o.preserve_legacy_passkey_declaration("volumes:\n"+declaration)


def test_legacy_passkey_wrong_section_rejected():
    with pytest.raises(g.Stop,match="Legacy passkey declaration"):
        o.preserve_legacy_passkey_declaration("services:\n  browser-passkeys:\nvolumes:\n  browser-profile:\n")
    with pytest.raises(g.Stop,match="volumes section"):
        o.preserve_legacy_passkey_declaration("volumes:\n  browser-passkeys:\nvolumes:\n  browser-profile:\n")


def failed_retry_fixture(monkeypatch,tmp_path):
    p,plan,current,calls,fault,extras,put=fixture(monkeypatch,tmp_path,"stopped")
    o.stage(plan)
    a=approval(p,plan,put)
    monkeypatch.setattr(o.time,"sleep",lambda _:None)
    monkeypatch.setattr(g,"healthy",lambda:False)
    with pytest.raises(g.Stop,match="Candidate health timeout"):
        o.activate(a)
    c=current["c"]
    c["State"].update(StartedAt="2026-01-01T00:00:00Z",OOMKilled=False,Health={"Status":"unhealthy"})
    j=g.pending_path()
    raw=j.read_bytes()
    rec=json.loads(raw)
    assert rec["phase"]=="failure-stopped"
    hold=put(g.APPROVALS/"successor-startup.hold.json",json.dumps({
        "kind":"successor-acceptance-hold","successor_approved":False}))
    remed=put(g.APPROVALS/"synthetic-remediation.json",json.dumps({"synthetic":True}))
    review={"schema":1,"approved":True,"direction":"retry-failed-activation",
            "expires_at":(dt.datetime.now(dt.timezone.utc)+dt.timedelta(hours=1)).isoformat(),
            "external_acceptance":"unverified","scheduler_state":"disabled","ingress_state":"quiesced",
            "reviewer":"synthetic independent reviewer","evidence_ref":"fixture",
            "recovery_evidence_ref":"fixture","scheduler_evidence_ref":"fixture","ingress_evidence_ref":"fixture",
            "activation_plan_sha256":g.digest(a),"journal_sha256":g.digest(j),
            "candidate_id":c["Id"],"target_boundary_sha256":rec["staged_boundary_sha256"],
            "checkpoint_sha256":p["checkpoint_sha256"],"hold_sha256":g.digest(hold),
            "remediation_evidence_name":remed.name,"remediation_evidence_sha256":g.digest(remed)}
    rp=put(g.APPROVALS/"retry.json",json.dumps(review))
    archive=g.APPROVALS/("failed-activation-"+g.digest(j)+".json")
    original=g.run
    def runner(*args,**kw):
        if args[:2]==("docker","exec"):
            assert args==("docker","exec",c["Id"],"cat","/proc/self/attr/current")
            calls.append(args)
            return "docker-default (enforce)"
        out=original(*args,**kw)
        if args[:2]==("docker","start"):
            c["State"]["Health"]["Status"]="healthy"
        return out
    monkeypatch.setattr(g,"run",runner)
    monkeypatch.setattr(g,"healthy",lambda:bool(c["State"]["Running"]))
    return a,rp,review,c,calls,put,raw,archive,hold,remed


def test_failed_retry_archives_exact_failure_and_verifies_runtime(monkeypatch,tmp_path):
    a,rp,review,c,calls,put,raw,archive,hold,remed=failed_retry_fixture(monkeypatch,tmp_path)
    o.retry_activation(a,rp)
    assert archive.read_bytes()==raw
    rec=json.loads(g.pending_path().read_text())
    assert rec["prior_failed_journal_sha256"]==review["journal_sha256"]
    assert rec["retry_approval_sha256"]==g.digest(rp)
    assert rec["phase"]=="local-checks-passed-external-acceptance-pending"
    assert c["State"]["Running"] and hold.is_file()
    assert sum(x[:2]==("docker","start") for x in calls)==2
    assert sum(x[:2]==("docker","exec") for x in calls)==1
    with pytest.raises(g.Stop):o.retry_activation(a,rp)
    assert sum(x[:2]==("docker","start") for x in calls)==2
    assert archive.read_bytes()==raw


@pytest.mark.parametrize("drift",["approval","expired","journal","hold","remediation","config","identity",
                                  "boundary","running","healthy","never_started","oom","archive"])
def test_failed_retry_refuses_drift_before_start(monkeypatch,tmp_path,drift):
    a,rp,review,c,calls,put,raw,archive,hold,remed=failed_retry_fixture(monkeypatch,tmp_path)
    if drift=="approval":review["approved"]=False;put(rp,json.dumps(review))
    if drift=="expired":review["expires_at"]=(dt.datetime.now(dt.timezone.utc)-dt.timedelta(seconds=1)).isoformat();put(rp,json.dumps(review))
    if drift=="journal":put(g.pending_path(),raw.decode()+" ")
    if drift=="hold":put(hold,"{}")
    if drift=="remediation":put(remed,"{}")
    if drift=="config":put(g.ROOT/".env","SYNTHETIC=changed")
    if drift=="identity":c["Id"]="3"*64
    if drift=="boundary":c["Config"]["Env"]=["SYNTHETIC=changed"]
    if drift=="running":c["State"]["Running"]=True;c["State"]["Status"]="running"
    if drift=="healthy":c["State"]["Health"]["Status"]="healthy"
    if drift=="never_started":c["State"]["StartedAt"]="0001-01-01T00:00:00Z"
    if drift=="oom":c["State"]["OOMKilled"]=True
    if drift=="archive":put(archive,"conflicting archive")
    previous=g.pending_path().read_bytes()
    with pytest.raises(g.Stop):o.retry_activation(a,rp)
    assert g.pending_path().read_bytes()==previous
    assert sum(x[:2]==("docker","start") for x in calls)==1


def test_failed_retry_cancellation_preserves_pending(monkeypatch,tmp_path):
    a,rp,review,c,calls,put,raw,archive,hold,remed=failed_retry_fixture(monkeypatch,tmp_path)
    monkeypatch.setattr("builtins.input",lambda _: "cancel")
    with pytest.raises(g.Stop,match="Cancelled"):o.retry_activation(a,rp)
    assert g.pending_path().read_bytes()==raw and not archive.exists()
    assert sum(x[:2]==("docker","start") for x in calls)==1


def test_failed_retry_second_failure_requires_fresh_review(monkeypatch,tmp_path):
    a,rp,review,c,calls,put,raw,archive,hold,remed=failed_retry_fixture(monkeypatch,tmp_path)
    monkeypatch.setattr(g,"healthy",lambda:False)
    with pytest.raises(g.Stop,match="Candidate health timeout"):o.retry_activation(a,rp)
    assert archive.read_bytes()==raw and not c["State"]["Running"]
    rec=json.loads(g.pending_path().read_text())
    assert rec["phase"]=="failure-stopped" and rec["prior_failed_journal_sha256"]==review["journal_sha256"]
    with pytest.raises(g.Stop):o.retry_activation(a,rp)
    assert sum(x[:2]==("docker","start") for x in calls)==2
