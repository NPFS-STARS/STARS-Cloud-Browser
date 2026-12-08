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


def test_finalization_preserves_exact_archive_and_is_idempotent(monkeypatch,tmp_path):
    from test_transaction_integrity import setup_finalization
    ap,fp,current,observed,final,put=setup_finalization(monkeypatch,tmp_path)
    raw=g.pending_path().read_bytes()
    archive,auth,hold=t.finalization_paths(observed["journal_sha256"],g.digest(fp))
    assert t.finalize(ap,fp) is True
    assert not g.pending_path().exists()
    assert archive.read_bytes()==raw
    assert hold.exists() and auth.exists()
    before={p:p.read_bytes() for p in (archive,auth,hold,t.receipt_path(observed))}
    assert t.finalize(ap,fp) is False
    assert all(p.read_bytes()==data for p,data in before.items())
    put(g.pending_path(),json.dumps({"schema":1,"phase":"new-transaction"}))
    with pytest.raises(g.Stop):
        t.finalize(ap,fp)
    assert json.loads(g.pending_path().read_bytes())["phase"]=="new-transaction"


@pytest.mark.parametrize("point",["before_archive","before_retire","after_retire"])
def test_interrupted_finalization_can_resume(monkeypatch,tmp_path,point):
    from test_transaction_integrity import setup_finalization
    ap,fp,current,observed,final,put=setup_finalization(monkeypatch,tmp_path)
    raw=g.pending_path().read_bytes()
    archive,auth,hold=t.finalization_paths(observed["journal_sha256"],g.digest(fp))
    original_link=t.os.link
    original_unlink=t.Path.unlink
    def link(src,dst,*args,**kwargs):
        if point=="before_archive" and dst==archive:
            raise KeyboardInterrupt
        return original_link(src,dst,*args,**kwargs)
    def unlink(path,*args,**kwargs):
        if path==g.pending_path() and point=="before_retire":
            raise KeyboardInterrupt
        result=original_unlink(path,*args,**kwargs)
        if path==g.pending_path() and point=="after_retire":
            raise KeyboardInterrupt
        return result
    monkeypatch.setattr(t.os,"link",link)
    monkeypatch.setattr(t.Path,"unlink",unlink)
    with pytest.raises(KeyboardInterrupt):
        t.finalize(ap,fp)
    assert hold.exists()
    assert g.pending_path().exists() or archive.read_bytes()==raw
    monkeypatch.setattr(t.os,"link",original_link)
    monkeypatch.setattr(t.Path,"unlink",original_unlink)
    assert t.finalize(ap,fp)==(point!="after_retire")
    assert archive.read_bytes()==raw and not g.pending_path().exists()


def test_finalization_refuses_conflicting_archive(monkeypatch,tmp_path):
    from test_transaction_integrity import setup_finalization
    ap,fp,current,observed,final,put=setup_finalization(monkeypatch,tmp_path)
    archive,auth,hold=t.finalization_paths(observed["journal_sha256"],g.digest(fp))
    put(archive,"wrong archived bytes")
    with pytest.raises(g.Stop,match="Archived journal differs"):
        t.finalize(ap,fp)
    assert archive.read_text()=="wrong archived bytes" and g.pending_path().exists()


def test_interrupted_retirement_can_use_fresh_independent_approval(monkeypatch,tmp_path):
    import datetime as dt
    from test_transaction_integrity import setup_finalization
    ap,fp,current,observed,final,put=setup_finalization(monkeypatch,tmp_path)
    raw=g.pending_path().read_bytes()
    archive,first_auth,hold=t.finalization_paths(observed["journal_sha256"],g.digest(fp))
    original=t.Path.unlink
    def interrupt(path,*a,**kw):
        if path==g.pending_path():
            raise KeyboardInterrupt
        return original(path,*a,**kw)
    monkeypatch.setattr(t.Path,"unlink",interrupt)
    with pytest.raises(KeyboardInterrupt):
        t.finalize(ap,fp)
    first=first_auth.read_bytes()
    assert g.pending_path().read_bytes()==raw and archive.read_bytes()==raw
    assert archive.stat().st_ino!=g.pending_path().stat().st_ino
    monkeypatch.setattr(t.Path,"unlink",original)
    renewed={**final,"expires_at":(dt.datetime.now(dt.timezone.utc)+dt.timedelta(hours=2)).isoformat(),
             "evidence_ref":"fresh independent review"}
    second=put(fp.with_name("renewed-finalize.json"),json.dumps(renewed))
    assert t.finalize(ap,second) is True
    assert first_auth.read_bytes()==first and archive.read_bytes()==raw and hold.exists()
    assert not g.pending_path().exists()
