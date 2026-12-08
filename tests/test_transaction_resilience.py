import base64
import json
import pytest
from scripts import transaction_closeout as t
from test_transaction_integrity import setup_history
g=t.g


def test_exact_history_and_idempotent_receipt(monkeypatch,tmp_path):
    ap,rp,current,observed,review,put=setup_history(monkeypatch,tmp_path)
    original=g.pending_path().read_bytes()
    assert t.record_disposition(ap,rp) is True
    path=t.receipt_path(observed)
    data=path.read_bytes()
    receipt=json.loads(data)
    assert base64.b64decode(receipt["historical_journal_base64"])==original
    assert t.record_disposition(ap,rp) is False
    assert path.read_bytes()==data and g.pending_path().read_bytes()==original


def test_interruption_before_publication_keeps_pending(monkeypatch,tmp_path):
    ap,rp,current,observed,review,put=setup_history(monkeypatch,tmp_path)
    original=g.pending_path().read_bytes()
    def interrupt(*args,**kwargs):
        raise KeyboardInterrupt
    monkeypatch.setattr(t.os,"link",interrupt)
    with pytest.raises(KeyboardInterrupt):
        t.record_disposition(ap,rp)
    assert g.pending_path().read_bytes()==original
    assert not t.receipt_path(observed).exists()


def test_interruption_after_publication_keeps_history(monkeypatch,tmp_path):
    ap,rp,current,observed,review,put=setup_history(monkeypatch,tmp_path)
    original=g.pending_path().read_bytes()
    sync=g.fsync_directory
    count=0
    def interrupt(path):
        nonlocal count
        sync(path)
        count+=1
        if count==1:
            raise KeyboardInterrupt
    monkeypatch.setattr(g,"fsync_directory",interrupt)
    with pytest.raises(KeyboardInterrupt):
        t.record_disposition(ap,rp)
    assert g.pending_path().read_bytes()==original
    assert base64.b64decode(json.loads(t.receipt_path(observed).read_bytes())["historical_journal_base64"])==original
    monkeypatch.setattr(g,"fsync_directory",sync)
    assert t.record_disposition(ap,rp) is False


def test_conflicting_receipt_never_overwritten(monkeypatch,tmp_path):
    ap,rp,current,observed,review,put=setup_history(monkeypatch,tmp_path)
    path=put(t.receipt_path(observed),"different history")
    with pytest.raises(g.Stop,match="Conflicting"):
        t.record_disposition(ap,rp)
    assert path.read_text()=="different history"
