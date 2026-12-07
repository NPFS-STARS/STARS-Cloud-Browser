"""No production access: exercise exact release helper using temporary files and fake Docker."""
import copy
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import pytest
from scripts import release_guard as g

OLD="sha256:"+"a"*64
NEW="sha256:"+"b"*64
def sha(b): return hashlib.sha256(b).hexdigest()

def pid_only(before, expected_old, expected_new):
    if sha(before)!=expected_old: raise ValueError("unexpected baseline")
    after,n=re.subn(rb"(?m)^(\s*pids_limit:[ \t]*)160([ \t]*\r?)$",rb"\g<1>256\2",before)
    if n!=1 or sha(after)!=expected_new: raise ValueError("unexpected migration bytes")
    return after

@pytest.mark.parametrize("suffix",[b"\n",b"\r\n"])
def test_pid_only_exact_roundtrip(suffix):
    old=suffix.join([b"services:",b"  browser:",b"    pids_limit: 160",b"    mem_limit: 1200m",b"    read_only: true",b""])
    new=old.replace(b"pids_limit: 160",b"pids_limit: 256")
    assert pid_only(old,sha(old),sha(new))==new
    assert new.replace(b"pids_limit: 256",b"pids_limit: 160")==old

@pytest.mark.parametrize("bad",[b"",b"pids_limit: 160\npids_limit: 160\n",b"pids_limit: 256\n",b"pids_limit: 160 # comment\n"])
def test_pid_only_rejects_ambiguous_or_unexpected(bad):
    with pytest.raises(ValueError):pid_only(bad,sha(bad),sha(bad))

def test_pid_only_rejects_tampering():
    old=b"pids_limit: 160\n"
    with pytest.raises(ValueError):pid_only(old,"0"*64,sha(old))
    with pytest.raises(ValueError):pid_only(old,sha(old),"0"*64)

def test_stopped_legacy_baseline_blocks_current_preflight(monkeypatch,tmp_path):
    monkeypatch.setattr(g,"ROOT",tmp_path)
    monkeypatch.setattr(g,"image",lambda tag:{"Id":NEW})
    monkeypatch.setattr(g,"container",lambda:{"State":{"Running":False}})
    monkeypatch.setattr(g,"run",lambda *a,**k:pytest.fail("Unexpected host operation"))
    with pytest.raises(g.Stop,match="Existing browser is not healthy"):
        g.preflight("stars-cloud-browser:new",NEW)

def fixture(monkeypatch,tmp_path,failure,hard_interrupt=False):
    root=tmp_path/"root"; root.mkdir()
    security=root/"security"; security.mkdir()
    trust=security/"release-approvals";trust.mkdir(mode=0o700)
    compose=root/"compose.yaml"
    compose.write_text("services:\n  browser:\n    image: stars-cloud-browser:old\n    pids_limit: 256\n")
    guard=security/"startup_guard.py"
    guard.write_text("IMAGE = '"+OLD+"'\ninspect('stars-cloud-browser:old')\n")
    sec=security/"seccomp_profile.json";sec.write_text("{}")
    env=root/".env";env.write_text("synthetic only")
    originals={f:f.read_bytes() for f in (compose,guard,sec,env)}
    p=dict(old_tag="stars-cloud-browser:old",new_tag="stars-cloud-browser:new",
      old_image=OLD,new_image=NEW,revision="c"*40,direction="upgrade",approved=True,
      expires_at=(dt.datetime.now(dt.timezone.utc)+dt.timedelta(hours=1)).isoformat(),
      gates={k:"passed" for k in g.REQUIRED},checkpoint_sha256="0"*64,
      checkpoint_id="fixture",evidence_ref="synthetic-only",
      compose_sha256=g.digest(compose),guard_sha256=g.digest(guard),
      seccomp_sha256=g.digest(sec),env_sha256=g.digest(env))
    current={"Image":OLD,"State":{"Running":True,"Health":{"Status":"healthy"}}}
    calls=[]; triggered=[]
    def trip(phase):
        if failure==phase and not triggered:
            triggered.append(phase)
            if hard_interrupt: raise KeyboardInterrupt("synthetic interruption")
            raise g.Stop("injected "+phase)
    def runner(*args,**kw):
        calls.append(args)
        if args[:3]==("docker","compose","stop"):
            trip("stop")
            if failure=="stop_unverified": raise g.Stop("stop unavailable")
            current["State"]["Running"]=False
        if args[:3]==("docker","compose","config"):trip("compose_validation")
        if args[:3]==("docker","compose","create"):
            trip("create")
            current["Image"]=NEW
        if args==("python3","security/firewall.py","--check"):
            trip("firewall")
        if args==("python3","security/startup_guard.py"):
            trip("startup")
            current["State"]["Running"]=True
        return ""
    real_write=g.write_atomic
    def write(f,c):
        if f==compose:trip("compose_write")
        if f==guard:trip("guard_write")
        real_write(f,c)
    monkeypatch.setattr(g,"ROOT",root);monkeypatch.setattr(g,"APPROVALS",trust)
    monkeypatch.setattr(g,"read_plan",lambda path:copy.deepcopy(p))
    monkeypatch.setattr(g,"preflight",lambda *a:copy.deepcopy(current))
    monkeypatch.setattr(g,"image",lambda tag:{"Id":OLD if tag==p["old_tag"] else NEW,"Config":{"Labels":{"org.opencontainers.image.revision":p["revision"]}}})
    monkeypatch.setattr(g,"container",lambda:copy.deepcopy(current))
    monkeypatch.setattr(g,"verify_baseline",lambda c:None)
    monkeypatch.setattr(g,"boundary",lambda c: "drift" if failure=="boundary" and c["Image"]==NEW else "same")
    monkeypatch.setattr(g,"protected",lambda *a,**k:None)
    monkeypatch.setattr(g,"checkpoint",lambda p:root)
    monkeypatch.setattr(g,"exclusive_profile",lambda c:trip("volume"))
    monkeypatch.setattr(g,"write_atomic",write)
    monkeypatch.setattr(g,"run",runner)
    monkeypatch.setattr(g,"healthy",lambda:True)
    monkeypatch.setattr("builtins.input",lambda prompt:NEW)
    return p,current,calls,originals,trust

@pytest.mark.parametrize("failure",["stop","volume","compose_write","guard_write","compose_validation","create","boundary","firewall","startup"])
@pytest.mark.parametrize("interrupt",[False,True])
def test_cutover_fail_closed(monkeypatch,tmp_path,failure,interrupt):
    if failure=="boundary" and interrupt:pytest.skip("boundary mismatch raises Stop")
    p,current,calls,originals,trust=fixture(monkeypatch,tmp_path,failure,interrupt)
    with pytest.raises((g.Stop,KeyboardInterrupt)):g.cutover(trust/"synthetic.json")
    assert not current["State"]["Running"]
    assert json.loads(g.pending_path().read_text())["phase"]=="failure-stopped"
    assert originals[g.ROOT/".env"]==(g.ROOT/".env").read_bytes()
    assert originals[g.ROOT/"security/seccomp_profile.json"]==(g.ROOT/"security/seccomp_profile.json").read_bytes()
    before=len(calls)
    with pytest.raises(g.Stop,match="Pending cutover journal"):g.cutover(trust/"synthetic.json")
    assert len(calls)==before
    # Model only: verify preserved exact configuration bytes can be restored.
    # Not an automatic production rollback, not a protected-state restore.
    for f,data in originals.items(): f.write_bytes(data)
    assert all(f.read_bytes()==data for f,data in originals.items())

def test_unverified_stop_stays_blocked(monkeypatch,tmp_path):
    p,current,calls,originals,trust=fixture(monkeypatch,tmp_path,"stop_unverified")
    with pytest.raises(g.Stop):g.cutover(trust/"synthetic.json")
    assert json.loads(g.pending_path().read_text())["phase"]=="failure-stop-unverified"
    assert current["State"]["Running"]
    assert ("python3","security/startup_guard.py") not in calls

def test_post_confirmation_configuration_change_blocks_before_journal(monkeypatch,tmp_path):
    p,current,calls,originals,trust=fixture(monkeypatch,tmp_path,"none")
    def confirm(prompt):
        (g.ROOT/".env").write_text("synthetic drift")
        return NEW
    monkeypatch.setattr("builtins.input",confirm)
    with pytest.raises(g.Stop,match="Private configuration changed"):g.cutover(trust/"synthetic.json")
    assert not calls and not g.pending_path().exists()

def test_hard_crash_journal_blocks_next_attempt(monkeypatch,tmp_path):
    p,current,calls,originals,trust=fixture(monkeypatch,tmp_path,"none")
    # Simulate process loss at durable journal boundaries, not actual SIGKILL on a host.
    r=g.begin_journal(p)
    for phase in ("old-stopped","pins-written","candidate-created-stopped","startup-intent"):
        r=g.advance_journal(r,phase)
        with pytest.raises(g.Stop,match="Pending cutover journal"):g.cutover(trust/"synthetic.json")
    assert not calls
