import copy
import datetime as dt
import json
import pytest
from scripts import transaction_closeout as t
from test_offline_release import fixture, approval, NEW
g, o = t.g, t.o


def setup_history(monkeypatch, tmp_path):
    p, plan, current, calls, fault, extras, put = fixture(monkeypatch,tmp_path,"stopped")
    o.stage(plan)
    ap = approval(p, plan, put)
    o.activate(ap)
    current["c"]["State"].update(Running=False,Status="exited",StartedAt="2026-01-01T00:00:00Z")
    # Historical permission is deliberately expired.
    historical = json.loads(ap.read_text())
    historical["expires_at"] = (dt.datetime.now(dt.timezone.utc)-dt.timedelta(hours=1)).isoformat()
    put(ap,json.dumps(historical))
    observed = t.observe(ap)
    review = {"schema":1,"approved":True,"direction":"record-interrupted-disposition",
              "observation_sha256":o.fingerprint(observed),"external_acceptance":"unverified",
              "expires_at":(dt.datetime.now(dt.timezone.utc)+dt.timedelta(hours=1)).isoformat(),
              "reviewer":"synthetic independent reviewer","evidence_ref":"fixture",
              "recovery_evidence_ref":"fixture","scheduler_evidence_ref":"fixture",
              "ingress_evidence_ref":"fixture"}
    rp = put(ap.with_name("review.json"),json.dumps(review))
    monkeypatch.setattr("builtins.input",lambda _:observed["journal_sha256"])
    return ap,rp,current,observed,review,put


@pytest.mark.parametrize("drift",["journal","configuration","boundary","checkpoint","container","running"])
def test_exact_history_drift_refused(monkeypatch,tmp_path,drift):
    ap,rp,current,observed,review,put=setup_history(monkeypatch,tmp_path)
    if drift=="journal":
        j=json.loads(g.pending_path().read_text());j["phase"]="failure-stopped";put(g.pending_path(),json.dumps(j))
    elif drift=="configuration":
        put(g.ROOT/"compose.yaml","changed")
    elif drift=="boundary":
        current["c"]["Config"]["Env"].append("changed=1")
    elif drift=="checkpoint":
        put(g.ROOT/"backups/fixture/release-checkpoint.json","changed")
    elif drift=="container":
        current["c"]["Id"]="3"*64
    else:
        current["c"]["State"]["Running"]=True
    with pytest.raises(g.Stop):
        t.record_disposition(ap,rp)
    assert g.pending_path().exists() and not t.receipt_path(observed).exists()


@pytest.mark.parametrize("change",[{"approved":False},{"external_acceptance":"passed"},
                                     {"observation_sha256":"0"*64},{"recovery_evidence_ref":""}])
def test_review_must_be_specific(monkeypatch,tmp_path,change):
    ap,rp,current,observed,review,put=setup_history(monkeypatch,tmp_path)
    put(rp,json.dumps({**review,**change}))
    with pytest.raises(g.Stop):
        t.record_disposition(ap,rp)
    assert not t.receipt_path(observed).exists()


def test_expired_review_refused(monkeypatch,tmp_path):
    ap,rp,current,observed,review,put=setup_history(monkeypatch,tmp_path)
    review["expires_at"]=(dt.datetime.now(dt.timezone.utc)-dt.timedelta(seconds=1)).isoformat()
    put(rp,json.dumps(review))
    with pytest.raises(g.Stop,match="expired"):
        t.record_disposition(ap,rp)


def setup_finalization(monkeypatch,tmp_path):
    ap,rp,current,observed,review,put=setup_history(monkeypatch,tmp_path)
    assert t.record_disposition(ap,rp)
    final={**review,"direction":"retire-interrupted-transaction",
           "journal_sha256":observed["journal_sha256"],
           "history_sha256":g.digest(t.receipt_path(observed)),
           "external_acceptance":"unverified","successor_approved":False,
           "scheduler_state":"disabled","ingress_state":"quiesced"}
    fp=put(ap.with_name("finalize.json"),json.dumps(final))
    return ap,fp,current,observed,final,put


@pytest.mark.parametrize("change",[
    {"approved":False},{"direction":"record-interrupted-disposition"},
    {"history_sha256":"0"*64},{"external_acceptance":"passed"},
    {"successor_approved":True},{"scheduler_state":"enabled"},
    {"ingress_state":"published"},{"recovery_evidence_ref":""},
])
def test_finalization_refuses_wrong_authorization(monkeypatch,tmp_path,change):
    ap,fp,current,observed,final,put=setup_finalization(monkeypatch,tmp_path)
    put(fp,json.dumps({**final,**change}))
    with pytest.raises(g.Stop):
        t.finalize(ap,fp)
    assert g.pending_path().exists()


@pytest.mark.parametrize("drift",["boundary","configuration","checkpoint","journal","receipt","expired"])
def test_finalization_refuses_drift(monkeypatch,tmp_path,drift):
    ap,fp,current,observed,final,put=setup_finalization(monkeypatch,tmp_path)
    if drift=="boundary":
        current["c"]["Config"]["Env"].append("changed=1")
    elif drift=="configuration":
        put(g.ROOT/"compose.yaml","changed")
    elif drift=="checkpoint":
        put(g.ROOT/"backups/fixture/release-checkpoint.json","changed")
    elif drift=="journal":
        j=json.loads(g.pending_path().read_text());j["phase"]="failure-stopped";put(g.pending_path(),json.dumps(j))
    elif drift=="receipt":
        h=t.receipt_path(observed);put(h,h.read_text()+" ")
    else:
        final["expires_at"]=(dt.datetime.now(dt.timezone.utc)-dt.timedelta(seconds=1)).isoformat()
        put(fp,json.dumps(final))
    with pytest.raises(g.Stop):
        t.finalize(ap,fp)
    assert g.pending_path().exists()


def setup_running_closeout(monkeypatch,tmp_path):
    from test_offline_release import fixture, approval
    p,plan,current,calls,fault,extras,put=fixture(monkeypatch,tmp_path,"stopped")
    o.stage(plan)
    ap=approval(p,plan,put)
    o.activate(ap)
    c=current["c"]
    c["State"].update(StartedAt=(dt.datetime.now(dt.timezone.utc)-dt.timedelta(hours=25)).isoformat(),
                      OOMKilled=False)
    c["RestartCount"]=0
    hold=put(g.APPROVALS/"successor-startup.hold.json",json.dumps({
        "schema":1,"kind":"successor-acceptance-hold","successor_approved":False,
        "journal_sha256":"f"*64,"history_sha256":"e"*64}))
    wrapper=put(g.ROOT/"security/scheduled_startup.py","# synthetic reviewed wrapper")
    original=g.run
    def runner(*args,**kw):
        if args[:2]==("docker","exec"):
            assert args==("docker","exec",c["Id"],"cat","/proc/self/attr/current")
            return "docker-default (enforce)"
        return original(*args,**kw)
    monkeypatch.setattr(g,"run",runner)
    obs=t.observe_running(ap)
    review={"schema":1,"approved":True,"direction":"finalize-running-candidate",
            "journal_sha256":obs["journal_sha256"],"hold_sha256":obs["hold_sha256"],
            "activation_plan_sha256":g.digest(ap),"observation_sha256":o.fingerprint(obs),
            "external_acceptance":"passed","scheduler_state":"disabled",
            "ingress_state":"private-tailnet-verified","stable_production":False,
            "reboot_acceptance":"pending","backup_verification":obs["backup_verification"],
            "reviewer":"synthetic independent reviewer",
            "expires_at":(dt.datetime.now(dt.timezone.utc)+dt.timedelta(hours=1)).isoformat(),
            "gates":{name:{"status":"passed","evidence_ref":"synthetic fixture"}
                     for name in t.RUNNING_GATES}}
    rp=put(g.APPROVALS/"running-review.json",json.dumps(review))
    monkeypatch.setattr("builtins.input",lambda _:obs["journal_sha256"])
    return ap,rp,review,obs,current,hold,wrapper,put,calls


def test_running_closeout_preserves_history_and_never_restarts(monkeypatch,tmp_path):
    ap,rp,review,obs,current,hold,wrapper,put,calls=setup_running_closeout(monkeypatch,tmp_path)
    j=g.pending_path();raw=j.read_bytes();hr=hold.read_bytes()
    initial=list(calls)
    assert t.finalize_running(ap,rp) is True
    archive=g.APPROVALS/("accepted-journal-"+obs["journal_sha256"]+".json")
    held=g.APPROVALS/("accepted-hold-"+obs["hold_sha256"]+".json")
    auth=g.APPROVALS/("running-closeout-"+obs["journal_sha256"]+"-"+g.digest(rp)+".json")
    assert archive.read_bytes()==raw and held.read_bytes()==hr
    assert not j.exists() and not hold.exists()
    assert json.loads(auth.read_bytes())["stable_production"] is False
    assert json.loads(auth.read_bytes())["reboot_acceptance"]=="pending"
    assert current["c"]["State"]["Running"]
    assert current["c"]["HostConfig"]["RestartPolicy"]["Name"]=="no"
    assert not any(x[:2] in (("docker","start"),("docker","stop")) for x in calls[len(initial):])
    assert t.finalize_running(ap,rp) is False


@pytest.mark.parametrize("drift",["uptime","container","boundary","config","checkpoint","hold","journal",
                                    "scheduler_wrapper","unhealthy","oom","restart","expired",
                                    "missing_gate","unverified_phone","claimed_stable","scheduler_enabled",
                                    "approval","cancellation"])
def test_running_closeout_rejects_incomplete_or_changed_evidence(monkeypatch,tmp_path,drift):
    ap,rp,review,obs,current,hold,wrapper,put,calls=setup_running_closeout(monkeypatch,tmp_path)
    c=current["c"]
    if drift=="uptime":c["State"]["StartedAt"]=dt.datetime.now(dt.timezone.utc).isoformat()
    if drift=="container":c["Id"]="3"*64
    if drift=="boundary":c["Config"]["Env"].append("changed=1")
    if drift=="config":put(g.ROOT/".env","changed")
    if drift=="checkpoint":put(g.ROOT/"backups/fixture/release-checkpoint.json","changed")
    if drift=="hold":put(hold,hold.read_text()+" ")
    if drift=="journal":put(g.pending_path(),g.pending_path().read_text()+" ")
    if drift=="scheduler_wrapper":put(wrapper,"changed")
    if drift=="unhealthy":c["State"]["Health"]["Status"]="unhealthy"
    if drift=="oom":c["State"]["OOMKilled"]=True
    if drift=="restart":c["RestartCount"]=1
    if drift=="expired":review["expires_at"]=(dt.datetime.now(dt.timezone.utc)-dt.timedelta(seconds=1)).isoformat()
    if drift=="missing_gate":del review["gates"]["live_mcp"]
    if drift=="unverified_phone":review["gates"]["physical_passkey"]["status"]="unverified"
    if drift=="claimed_stable":review["stable_production"]=True
    if drift=="scheduler_enabled":review["scheduler_state"]="enabled"
    if drift=="approval":review["approved"]=False
    if drift=="cancellation":monkeypatch.setattr("builtins.input",lambda _:"cancel")
    put(rp,json.dumps(review))
    before=g.pending_path().read_bytes(),hold.read_bytes()
    with pytest.raises(g.Stop):
        t.finalize_running(ap,rp)
    assert (g.pending_path().read_bytes(),hold.read_bytes())==before
    assert not list(g.APPROVALS.glob("accepted-journal-*.json"))


def test_running_closeout_interrupted_after_pending_retirement(monkeypatch,tmp_path):
    ap,rp,review,obs,current,hold,wrapper,put,calls=setup_running_closeout(monkeypatch,tmp_path)
    j=g.pending_path();raw=j.read_bytes();hr=hold.read_bytes()
    original=g.fsync_directory
    fault={"armed":True}
    def sync(path):
        original(path)
        if fault["armed"] and not j.exists() and hold.exists():
            fault["armed"]=False
            raise OSError("synthetic interruption")
    monkeypatch.setattr(g,"fsync_directory",sync)
    with pytest.raises(OSError,match="synthetic interruption"):
        t.finalize_running(ap,rp)
    assert not j.exists() and hold.read_bytes()==hr
    archive=g.APPROVALS/("accepted-journal-"+obs["journal_sha256"]+".json")
    assert archive.read_bytes()==raw
    assert t.finalize_running(ap,rp) is True
    assert not hold.exists() and not j.exists()


def test_running_closeout_refuses_conflicting_archive(monkeypatch,tmp_path):
    ap,rp,review,obs,current,hold,wrapper,put,calls=setup_running_closeout(monkeypatch,tmp_path)
    raw=g.pending_path().read_bytes()
    archive=put(g.APPROVALS/("accepted-journal-"+obs["journal_sha256"]+".json"),"conflict")
    with pytest.raises(g.Stop,match="Conflicting historical receipt"):
        t.finalize_running(ap,rp)
    assert g.pending_path().read_bytes()==raw and hold.exists()
    assert archive.read_text()=="conflict"


def test_running_closeout_rejects_foreign_running_volume_consumer(monkeypatch,tmp_path):
    ap,rp,review,obs,current,hold,wrapper,put,calls=setup_running_closeout(monkeypatch,tmp_path)
    original=g.run
    def runner(*args,**kw):
        if args[:3]==("docker","ps","--no-trunc"):
            return current["c"]["Id"]+"\n"+"9"*64+"\n"
        return original(*args,**kw)
    monkeypatch.setattr(g,"run",runner)
    raw=g.pending_path().read_bytes()
    with pytest.raises(g.Stop,match="Running volume consumer mismatch"):
        t.finalize_running(ap,rp)
    assert g.pending_path().read_bytes()==raw and hold.exists()
    assert not list(g.APPROVALS.glob("accepted-journal-*.json"))


def setup_pre_reboot(monkeypatch,tmp_path):
    ap,rp,review,obs,current,hold,wrapper,put,calls=setup_running_closeout(monkeypatch,tmp_path)
    current["c"]["State"]["StartedAt"]=(dt.datetime.now(dt.timezone.utc)-dt.timedelta(minutes=2)).isoformat()
    with pytest.raises(g.Stop,match="24-hour"):
        t.observe_running(ap)
    obs=t.observe_running(ap,pre_reboot=True)
    review.update(direction="prepare-reboot-qualification",
                  qualification_order="reboot-then-stability",stability_24h="pending",
                  observation_sha256=o.fingerprint(obs))
    review["gates"]["stability_24h"]={"status":"pending","evidence_ref":"synthetic post-reboot plan"}
    put(rp,json.dumps(review))
    return ap,rp,review,obs,current,hold,wrapper,put,calls


def test_pre_reboot_closeout_never_claims_stability_or_reboot_pass(monkeypatch,tmp_path):
    ap,rp,review,obs,current,hold,wrapper,put,calls=setup_pre_reboot(monkeypatch,tmp_path)
    raw=g.pending_path().read_bytes()
    assert t.finalize_running(ap,rp,pre_reboot=True)
    auth=g.APPROVALS/("running-closeout-"+obs["journal_sha256"]+"-"+g.digest(rp)+".json")
    receipt=json.loads(auth.read_bytes())
    assert receipt["stability_24h"]==receipt["reboot_acceptance"]=="pending"
    assert receipt["stable_production"] is False
    assert receipt["qualification_order"]=="reboot-then-stability"
    assert (g.APPROVALS/("accepted-journal-"+obs["journal_sha256"]+".json")).read_bytes()==raw
    assert not g.pending_path().exists() and not hold.exists()
    assert current["c"]["State"]["Running"] and current["c"]["HostConfig"]["RestartPolicy"]["Name"]=="no"
    assert t.finalize_running(ap,rp,pre_reboot=True) is False


@pytest.mark.parametrize("drift",["wrong_direction","passkey_pending","mcp_pending","fake_stability",
                                    "fake_reboot","fake_production","wrong_order","expired","scheduler_enabled"])
def test_pre_reboot_refuses_missing_security_evidence_or_false_claims(monkeypatch,tmp_path,drift):
    ap,rp,review,obs,current,hold,wrapper,put,calls=setup_pre_reboot(monkeypatch,tmp_path)
    if drift=="wrong_direction":review["direction"]="finalize-running-candidate"
    if drift=="passkey_pending":review["gates"]["physical_passkey"]["status"]="pending"
    if drift=="mcp_pending":review["gates"]["live_mcp"]["status"]="pending"
    if drift=="fake_stability":review["gates"]["stability_24h"]["status"]="passed"
    if drift=="fake_reboot":review["reboot_acceptance"]="passed"
    if drift=="fake_production":review["stable_production"]=True
    if drift=="wrong_order":review["qualification_order"]="stability-then-reboot"
    if drift=="expired":review["expires_at"]=(dt.datetime.now(dt.timezone.utc)-dt.timedelta(seconds=1)).isoformat()
    if drift=="scheduler_enabled":review["scheduler_state"]="enabled"
    put(rp,json.dumps(review))
    before=g.pending_path().read_bytes(),hold.read_bytes()
    with pytest.raises(g.Stop):
        t.finalize_running(ap,rp,pre_reboot=True)
    assert (g.pending_path().read_bytes(),hold.read_bytes())==before
    assert not list(g.APPROVALS.glob("accepted-journal-*.json"))
