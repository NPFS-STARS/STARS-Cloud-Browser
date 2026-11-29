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
        assert calls.index(("python3","security/firewall.py","--check")) < calls.index(("python3","security/startup_guard.py"))
    else:
        with pytest.raises(g.Stop):g.cutover(trust/"synthetic.json")
        assert calls[-1]==("docker","compose","stop","browser")
        assert not current["State"]["Running"]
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
