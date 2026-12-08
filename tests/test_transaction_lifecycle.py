import json
import os
import pytest
from scripts import transaction_closeout as t
from test_transaction_integrity import setup_history
from security import scheduled_startup as s
g,o=t.g,t.o


def test_receipt_cannot_approve_successor(monkeypatch,tmp_path):
    ap,rp,current,observed,review,put=setup_history(monkeypatch,tmp_path)
    assert t.record_disposition(ap,rp)
    receipt=json.loads(t.receipt_path(observed).read_bytes())
    assert receipt["observation"]["external_acceptance"]=="unverified"
    assert receipt["observation"]["successor_approved"] is False
    assert receipt["pending_journal_retired"] is False
    with pytest.raises(g.Stop,match="Pending cutover journal"):
        o.preflight(json.loads(ap.read_text()))


def test_scheduled_start_inhibited_by_pending_and_lock(monkeypatch,tmp_path):
    import fcntl
    root=tmp_path/"root";root.mkdir(mode=0o700)
    security=root/"security";security.mkdir(mode=0o700)
    a=security/"release-approvals";a.mkdir(mode=0o700)
    guard=security/"startup_guard.py";guard.write_text("# synthetic")
    calls=[]
    # Keep actual filesystem modes and lock behavior; only model root ownership
    # on disposable non-root CI runners.
    monkeypatch.setattr(s,"root_owned",lambda info:info.st_uid==os.geteuid())
    monkeypatch.setattr(s.subprocess,"run",lambda *args,**kw:calls.append(args))
    p=a/"cutover.pending.json";p.write_text("{}")
    assert s.guarded_tick(root) is False and not calls
    p.unlink()
    fd=os.open(a/"cutover.lock",os.O_RDWR)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        assert s.guarded_tick(root) is False and not calls
    finally:
        os.close(fd)
    assert s.guarded_tick(root) is True and len(calls)==1


def test_scheduler_refuses_unprotected_approval_directory(monkeypatch,tmp_path):
    root=tmp_path/"root";root.mkdir(mode=0o700)
    security=root/"security";security.mkdir(mode=0o700)
    a=security/"release-approvals";a.mkdir(mode=0o755)
    monkeypatch.setattr(s,"root_owned",lambda info:info.st_uid==os.geteuid())
    with pytest.raises(RuntimeError,match="Unprotected startup directory"):
        s.guarded_tick(root)
