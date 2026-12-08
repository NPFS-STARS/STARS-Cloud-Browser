"""Release helper tests: all production calls mocked; no Docker or host mutation."""
import datetime as dt
from pathlib import Path
import copy
import json
import pytest
from scripts import release_guard as g

OLD="sha256:"+"a"*64
NEW="sha256:"+"b"*64

def plan():
    return dict(old_tag="stars-cloud-browser:old",new_tag="stars-cloud-browser:new",
        old_image=OLD,new_image=NEW,revision="c"*40,
        gates={k:"passed" for k in g.REQUIRED},approved=True,direction="upgrade",
        expires_at=(dt.datetime.now(dt.timezone.utc)+dt.timedelta(hours=1)).isoformat(),
        compose_sha256="d"*64,guard_sha256="e"*64,seccomp_sha256="f"*64,
        env_sha256="1"*64,checkpoint_sha256="0"*64,checkpoint_id="fixture",evidence_ref="synthetic-only")

@pytest.mark.parametrize("gate",g.REQUIRED)
def test_every_gate_required(gate):
    p=plan()
    p["gates"][gate]="blocked"
    with pytest.raises(g.Stop,match="incomplete"): g.validate_plan(p)

def test_stale_approval_and_duplicate_pin():
    p=plan(); g.validate_plan(p)
    p["expires_at"]="2000-01-01T00:00:00+00:00"
    with pytest.raises(g.Stop,match="expired"): g.validate_plan(p)
    p=plan()
    compose="services:\n  browser:\n    image: "+p["old_tag"]+"\n"
    guard="IMAGE = '"+OLD+"'\ninspect('"+p["old_tag"]+"')\n"
    a,b=g.render(p,compose,guard)
    assert p["new_tag"] in a and p["new_tag"] in b and NEW in b
    with pytest.raises(g.Stop): g.render(p,compose+compose,guard)
    with pytest.raises(g.Stop): g.render(p,compose,guard+guard)

def test_preflight_digest_mismatch_stops_before_container(monkeypatch):
    monkeypatch.setattr(g,"image",lambda tag: {"Id":OLD})
    monkeypatch.setattr(g,"container",lambda: pytest.fail("Must stop before inspection"))
    with pytest.raises(g.Stop,match="digest mismatch"): g.preflight("stars-cloud-browser:new",NEW)

def test_missing_independent_plan_cannot_mutate(monkeypatch):
    def deny(path): raise g.Stop("No approved plan")
    monkeypatch.setattr(g,"read_plan",deny)
    monkeypatch.setattr(g,"run",lambda *a,**k:pytest.fail("Unexpected host operation"))
    with pytest.raises(g.Stop,match="No approved plan"): g.cutover(Path("unapproved.json"))

@pytest.mark.parametrize("failure",["none","boundary","guard"])
def test_mocked_cutover_sequence(monkeypatch,tmp_path,failure):
    p=plan()
    root=tmp_path/"root";root.mkdir()
    security=root/"security";security.mkdir()
    trust=security/"release-approvals";trust.mkdir()
    compose=root/"compose.yaml";compose.write_text("services:\n  browser:\n    image: "+p["old_tag"]+"\n")
    guard=security/"startup_guard.py";guard.write_text("IMAGE = '"+OLD+"'\ninspect('"+p["old_tag"]+"')\n")
    sec=security/"seccomp_profile.json";sec.write_text("{}")
    (root/".env").write_text("synthetic fixture")
    p["env_sha256"]=g.digest(root/".env")
    for f,k in [(compose,"compose_sha256"),(guard,"guard_sha256"),(sec,"seccomp_sha256")]:
        p[k]=g.digest(f)
    calls=[]
    current={"Image":OLD,"State":{"Running":True,"Health":{"Status":"healthy"}}}
    def runner(*args,**kw):
        calls.append(args)
        if args[:3]==("docker","compose","stop"): current["State"]["Running"]=False
        if args[:3]==("docker","compose","create"): current["Image"]=NEW
        if args==("python3","security/startup_guard.py"):
            if failure=="guard": raise g.Stop("guard failed")
            current["State"]["Running"]=True
        return ""
    monkeypatch.setattr(g,"ROOT",root);monkeypatch.setattr(g,"APPROVALS",trust)
    monkeypatch.setattr(g,"read_plan",lambda path:p)
    monkeypatch.setattr(g,"preflight",lambda *a:copy.deepcopy(current))
    monkeypatch.setattr(g,"image",lambda tag:{"Id":OLD if tag==p["old_tag"] else NEW,"Config":{"Labels":{"org.opencontainers.image.revision":p["revision"]}}})
    monkeypatch.setattr(g,"container",lambda:copy.deepcopy(current))
    monkeypatch.setattr(g,"verify_baseline",lambda c:None)
    monkeypatch.setattr(g,"boundary",lambda c:"bad" if failure=="boundary" and c["Image"]==NEW else "same")
    monkeypatch.setattr(g,"protected",lambda *a,**k:None)
    monkeypatch.setattr(g,"checkpoint",lambda p:root)
    monkeypatch.setattr(g,"exclusive_profile",lambda c:None)
    monkeypatch.setattr(g,"write_atomic",lambda f,c:f.write_text(c))
    monkeypatch.setattr(g,"run",runner)
    monkeypatch.setattr(g,"healthy",lambda:True)
    monkeypatch.setattr("builtins.input",lambda prompt:NEW)
    if failure=="none":
        g.cutover(trust/"synthetic.json")
        assert current["State"]["Running"]
        assert json.loads((trust/"cutover.pending.json").read_text())["phase"]=="local-checks-passed-external-acceptance-pending"
        assert calls.index(("python3","security/firewall.py","--check")) < calls.index(("python3","security/startup_guard.py"))
    else:
        with pytest.raises(g.Stop):g.cutover(trust/"synthetic.json")
        assert calls[-1]==("docker","compose","stop","browser")
        assert not current["State"]["Running"]
        assert json.loads((trust/"cutover.pending.json").read_text())["phase"]=="failure-stopped"
        if failure=="boundary":assert ("python3","security/startup_guard.py") not in calls

def test_unsigned_protected_plan_and_blocked_runtime_gate(monkeypatch,tmp_path):
    root=tmp_path/"root"; root.mkdir()
    security=root/"security"; security.mkdir()
    approvals=security/"release-approvals"; approvals.mkdir()
    file=approvals/"plan.json"
    p=plan()
    file.write_text(json.dumps(p))
    checked=[]
    monkeypatch.setattr(g,"ROOT",root)
    monkeypatch.setattr(g,"APPROVALS",approvals)
    monkeypatch.setattr(g,"protected",lambda path,*a,**k:checked.append(path))
    monkeypatch.setattr(g,"run",lambda *a,**k:pytest.fail("Unexpected subprocess"))
    assert g.read_plan(file)==p
    assert checked==[root,security,approvals,file]
    p["gates"]["exact_artifact_runtime"]="blocked"
    file.write_text(json.dumps(p))
    with pytest.raises(g.Stop,match="incomplete"):
        g.read_plan(file)
    with pytest.raises(g.Stop,match="protected release-approvals"):
        g.read_plan(tmp_path/"untrusted.json")

def smoke_fixture(monkeypatch,tmp_path):
    root=tmp_path/"root";root.mkdir()
    security=root/"security";security.mkdir()
    sec=security/"seccomp_profile.json";sec.write_text("{}")
    (security/"startup_guard.py").write_text("SECCOMP = '"+g.digest(sec)+"'\n")
    monkeypatch.setattr(g,"ROOT",root)
    monkeypatch.setattr(g,"protected",lambda *a,**k:None)
    monkeypatch.setattr(g,"preflight",lambda *a:None)
    monkeypatch.setattr(g,"image",lambda tag:{"Id":NEW,"Config":{"User":"10001:10001"}})
    return root

def test_smoke_only_runs_offline_exact_image_diagnostics(monkeypatch,tmp_path,capsys):
    smoke_fixture(monkeypatch,tmp_path)
    calls=[]
    def runner(*args,**kw):
        calls.append(args)
        if args[-1]=="--version":return "Chromium 156"
        if args[-1]=="browser_control.diag":return "STARS_BROWSER_CHROMIUM_SMOKE_OK\n"
        return ""
    monkeypatch.setattr(g,"run",runner)
    g.smoke("stars-cloud-browser:new",NEW)
    assert len(calls)==3
    for cmd in calls:
        assert cmd[:2]==("docker","run") and NEW in cmd
        assert cmd[cmd.index("--network")+1]=="none"
        assert "--read-only" in cmd and "--pull=never" in cmd
        assert "--env-file" not in cmd and "--volume" not in cmd and "-v" not in cmd and "--publish" not in cmd
        assert "STARS_BROWSER_UNATTENDED_AI=0" in cmd
    assert "NOT APPROVED" in capsys.readouterr().out

def test_smoke_failure_cleans_own_probe_only(monkeypatch,tmp_path):
    smoke_fixture(monkeypatch,tmp_path)
    calls=[]
    def runner(*args,**kw):
        calls.append(args)
        if args[:2]==("docker","run"):raise g.Stop("probe failed")
        return ""
    monkeypatch.setattr(g,"run",runner)
    with pytest.raises(g.Stop,match="probe failed"):
        g.smoke("stars-cloud-browser:new",NEW)
    assert calls[1]==("docker","rm","-f",calls[0][calls[0].index("--name")+1])
    assert calls[1][-1].startswith("stars-browser-smoke-")

def test_smoke_rejects_seccomp_change_before_docker(monkeypatch,tmp_path):
    root=smoke_fixture(monkeypatch,tmp_path)
    (root/"security/seccomp_profile.json").write_text("changed")
    monkeypatch.setattr(g,"run",lambda *a,**k:pytest.fail("Unexpected probe"))
    with pytest.raises(g.Stop,match="Seccomp"):
        g.smoke("stars-cloud-browser:new",NEW)

def test_status_explains_missing_and_blocked_gates(monkeypatch,capsys):
    p=plan()
    p["gates"]["exact_artifact_runtime"]="blocked"
    del p["gates"]["negative_auth"]
    monkeypatch.setattr(g,"read_record",lambda path:p)
    assert g.status(Path("synthetic.json")) is False
    output=capsys.readouterr().out
    assert "exact_artifact_runtime: blocked" in output
    assert "negative_auth: missing" in output
    assert "NOT READY" in output

def test_config_checkpoint_is_not_full_backup(monkeypatch,tmp_path,capsys):
    root=tmp_path/"root";root.mkdir()
    (root/"security").mkdir();(root/"backups").mkdir()
    (root/"compose.yaml").write_text("synthetic")
    (root/"security/startup_guard.py").write_text("synthetic")
    (root/"security/seccomp_profile.json").write_text("{}")
    (root/".env").write_text("not copied")
    monkeypatch.setattr(g,"ROOT",root)
    monkeypatch.setattr(g,"protected",lambda *a,**k:None)
    monkeypatch.setattr(g,"preflight",lambda *a:{"Image":OLD})
    g.config_checkpoint("stars-cloud-browser:new",NEW,"fixture")
    folder=root/"backups/fixture"
    data=json.loads((folder/"config-checkpoint.json").read_text())
    assert data["kind"]=="configuration-only"
    assert data["image"]==OLD
    assert set(data["files"])=={"compose.yaml","startup_guard.py","seccomp_profile.json"}
    assert not (folder/"release-checkpoint.json").exists()
    assert not (folder/".env").exists()
    assert "INCOMPLETE" in capsys.readouterr().out
    with pytest.raises(FileExistsError):
        g.config_checkpoint("stars-cloud-browser:new",NEW,"fixture")
    with pytest.raises(g.Stop,match="Invalid checkpoint"):
        g.config_checkpoint("stars-cloud-browser:new",NEW,"../outside")

def reference_container():
    return {"Config":{"User":"10001:10001","Labels":{
        "com.docker.compose.project":"stars-cloud-browser",
        "com.docker.compose.service":"browser",
        "com.docker.compose.project.config_files":str(g.ROOT/"compose.yaml"),
        "com.docker.compose.project.working_dir":str(g.ROOT)}},
        "HostConfig":{"ReadonlyRootfs":True,"Privileged":False,"CapAdd":None,
          "RestartPolicy":{"Name":"no"},"PortBindings":{"8811/tcp":[{"HostIp":"127.0.0.1","HostPort":"8811"}]},
          "CapDrop":["ALL"],"SecurityOpt":["no-new-privileges:true",'seccomp={"defaultAction":"SCMP_ACT_ERRNO"}'],
          "NetworkMode":g.NETWORK,"IpcMode":"private","Memory":1258291200,
          "PidsLimit":256,"NanoCpus":1250000000,"ShmSize":268435456},
        "NetworkSettings":{"Networks":{g.NETWORK:{}}},
        "Mounts":[{"Type":"volume","Name":name,"Destination":dest,"RW":True} for name,dest in g.VOLUMES]}

@pytest.mark.parametrize("field,value",[
    ("Privileged",True),("CapAdd",["SYS_ADMIN"]),("Memory",0),("Memory",1610612737),("PidsLimit",0),("PidsLimit",257),("PidsLimit",-1),
    ("NanoCpus",0),("NetworkMode","host"),("PidMode","host"),("IpcMode","host"),
    ("PublishAllPorts",True),("SecurityOpt",["no-new-privileges:true","seccomp=unconfined"]),
    ("Devices",[{"PathOnHost":"/dev/sda"}]),("DeviceRequests",[{}])])
def test_baseline_rejects_unsafe_settings(field,value):
    c=reference_container()
    g.verify_baseline(c)
    c["HostConfig"][field]=value
    with pytest.raises(g.Stop):g.verify_baseline(c)

def test_baseline_rejects_extra_mount_and_network():
    c=reference_container()
    c["Mounts"].append({"Type":"bind","Destination":"/var/run/docker.sock","RW":True})
    with pytest.raises(g.Stop,match="storage"):g.verify_baseline(c)
    c=reference_container()
    c["NetworkSettings"]["Networks"]["extra"]={}
    with pytest.raises(g.Stop,match="network"):g.verify_baseline(c)

def test_duplicate_json_keys_rejected():
    with pytest.raises(g.Stop,match="Duplicate"):
        json.loads('{"approved":false,"approved":true}',object_pairs_hook=g.unique_keys)

def test_pending_journal_prevents_new_cutover(monkeypatch,tmp_path):
    monkeypatch.setattr(g,"APPROVALS",tmp_path)
    monkeypatch.setattr(g,"read_plan",lambda path:plan())
    (tmp_path/"cutover.pending.json").write_text("{}")
    monkeypatch.setattr(g,"preflight",lambda *a:pytest.fail("Unresolved cutover must block before preflight"))
    with pytest.raises(g.Stop,match="Pending cutover journal"):g.cutover(tmp_path/"plan.json")

def test_journal_intent_is_exclusive_and_durable(monkeypatch,tmp_path,capsys):
    monkeypatch.setattr(g,"APPROVALS",tmp_path)
    monkeypatch.setattr(g,"protected",lambda *a,**k:None)
    p=plan()
    r=g.begin_journal(p)
    assert json.loads(g.pending_path().read_text())["phase"]=="maintenance-intent"
    assert g.pending_path().stat().st_mode & 0o077==0
    with pytest.raises(FileExistsError):g.begin_journal(p)
    g.advance_journal(r,"startup-intent")
    assert json.loads(g.pending_path().read_text())["phase"]=="startup-intent"
    g.journal_status()
    assert "startup-intent" in capsys.readouterr().out

def test_subprocess_does_not_inherit_docker_overrides(monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setenv("DOCKER_HOST","tcp://bad.example:2375")
    monkeypatch.setenv("COMPOSE_FILE","/tmp/wrong.yaml")
    def runner(args,**kw):
        assert kw["env"]["DOCKER_HOST"]=="unix:///var/run/docker.sock"
        assert kw["env"]["COMPOSE_FILE"]=="/opt/stars-cloud-browser/compose.yaml"
        assert "HTTP_PROXY" not in kw["env"]
        return SimpleNamespace(stdout="")
    monkeypatch.setattr(g.subprocess,"run",runner)
    g.run("docker","version")

def test_doctor_inventory_never_approves_or_selects(monkeypatch,tmp_path,capsys):
    from types import SimpleNamespace
    monkeypatch.setattr(g,"ROOT",tmp_path)
    monkeypatch.setattr(g,"APPROVALS",tmp_path/"approvals")
    monkeypatch.setattr(g,"container",lambda:{"Config":{"Image":"stars-cloud-browser:old"},"Image":OLD,"State":{"Running":True}})
    monkeypatch.setattr(g.shutil,"disk_usage",lambda path:SimpleNamespace(free=4*1024**3))
    def runner(*args,**kwargs):
        assert args[:3]==("docker","image","ls")
        return "stars-cloud-browser:new "+NEW+"\nstars-cloud-browser:new "+NEW+"\ninvalid secret-like text"
    monkeypatch.setattr(g,"run",runner)
    assert g.doctor() is True
    output=capsys.readouterr().out
    assert output.count("stars-cloud-browser:new")==1
    assert "secret-like" not in output
    assert "Full runtime acceptance" in output
    g.APPROVALS.mkdir()
    (g.APPROVALS/"cutover.pending.json").write_text("{}")
    assert g.doctor() is False
    assert "BLOCKED" in capsys.readouterr().out

def test_step_reports_safe_failure_and_success(capsys):
    assert g.check_step("Fixture",lambda:123)==123
    assert "PASS: Fixture" in capsys.readouterr().out
    def fail():
        raise OSError("secret-like raw error")
    with pytest.raises(OSError):
        g.check_step("Fixture",fail)
    output=capsys.readouterr().out
    assert "FAIL: Fixture" in output and "secret-like" not in output

@pytest.mark.parametrize("error,expected",[
    (g.subprocess.TimeoutExpired(["docker"],1),"Timed out"),
    (g.subprocess.CalledProcessError(7,["docker"],stderr="private"),"exit 7")])
def test_safe_command_errors(monkeypatch,error,expected):
    def runner(*args,**kwargs):
        raise error
    monkeypatch.setattr(g.subprocess,"run",runner)
    with pytest.raises(g.Stop,match=expected) as exc:
        g.run("docker","inspect","private")
    assert "private" not in str(exc.value)


def test_owner_deferred_backup_policy_requires_explicit_acceptance_and_preserves_gates():
    p=plan()
    p["backup_verification"]="owner_deferred"
    with pytest.raises(g.Stop,match="Explicit backup risk"):
        g.validate_plan(p)
    p.update(backup_risk_accepted=True,backup_risk_reason="Synthetic owner decision")
    g.validate_plan(p)
    for gate in g.REQUIRED:
        q=copy.deepcopy(p)
        q["gates"][gate]="blocked"
        with pytest.raises(g.Stop,match="incomplete"):
            g.validate_plan(q)


def test_owner_deferred_backup_requires_matching_config_not_verified_data(monkeypatch,tmp_path):
    p=plan()
    monkeypatch.setattr(g,"ROOT",tmp_path)
    monkeypatch.setattr(g,"protected",lambda *a,**k:None)
    folder=tmp_path/"backups"/"fixture"
    folder.mkdir(parents=True)
    for name,key in (("compose.yaml","compose_sha256"),("startup_guard.py","guard_sha256"),
                     ("seccomp_profile.json","seccomp_sha256")):
        f=folder/name
        f.write_text(name)
        p[key]=g.digest(f)
    m=folder/"release-checkpoint.json"
    m.write_text(json.dumps({"kind":"configuration-only","image":OLD,"files":{
        f.name:g.digest(f) for f in folder.iterdir()}}))
    p["checkpoint_sha256"]=g.digest(m)
    with pytest.raises(g.Stop,match="complete recovery"):
        g.checkpoint(p)
    p.update(backup_verification="owner_deferred",backup_risk_accepted=True,
             backup_risk_reason="Synthetic explicit acceptance")
    assert g.checkpoint(p)==folder
    (folder/"compose.yaml").write_text("changed")
    with pytest.raises(g.Stop,match="changed"):
        g.checkpoint(p)
