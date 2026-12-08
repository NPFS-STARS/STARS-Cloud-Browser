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
