import pytest
from browser_control import maintenance


def test_frame_dedup_and_heartbeat():
    frames=maintenance.FrameDeduplicator()
    assert frames.should_send(b"a",1)
    assert not frames.should_send(b"a",2)
    assert frames.should_send(b"b",3)
    assert not frames.should_send(b"b",7)
    assert frames.should_send(b"b",8)
    assert maintenance.FrameDeduplicator().should_send(b"b",8)


def test_numeric_resources_and_warning(tmp_path):
    (tmp_path/"memory.current").write_text("90")
    (tmp_path/"memory.max").write_text("100")
    (tmp_path/"pids.current").write_text("5")
    (tmp_path/"pids.max").write_text("max")
    d=maintenance.resource_usage(tmp_path)
    assert d["memory_warning"] and not d["pids_warning"]
    assert d["pids_max"] is None
    (tmp_path/"memory.current").write_text("not a number")
    assert maintenance.resource_usage(tmp_path)["memory_current"] is None


def test_explicit_bookmark_persistence_and_bounds(tmp_path,monkeypatch):
    tmp_path.chmod(0o700)
    monkeypatch.setenv("STARS_BROWSER_PASSKEY_DB",str(tmp_path/"credentials.sqlite3"))
    assert maintenance.bookmarks()==[]
    url="https://example.org/page"
    assert maintenance.save_bookmark(url+"?private=not-persisted#fragment","Example")==[{"url":url,"title":"Example"}]
    assert maintenance.bookmarks()==[{"url":url,"title":"Example"}]
    with pytest.raises(ValueError): maintenance.save_bookmark("not a website","Bad")
    for i in range(31): maintenance.save_bookmark("https://example.org/"+str(i),"Example")
    with pytest.raises(ValueError,match="limit"):
        maintenance.save_bookmark("https://example.org/extra","Extra")
    assert len(maintenance.remove_bookmark(url))==31


@pytest.mark.asyncio
async def test_recovery_pause_requires_lock_and_retains_secure_latch(tmp_path,monkeypatch):
    from browser_control.manual_control import ManualControl
    from browser_control.privacy import PrivacyLatch
    tmp_path.chmod(0o700)
    monkeypatch.setenv("STARS_BROWSER_PASSKEY_DB",str(tmp_path/"credentials.sqlite3"))
    secure, intervention=PrivacyLatch(),PrivacyLatch("intervention_mode")
    secure.set(False)
    intervention.set(False)
    m=ManualControl(secure,intervention)
    await m.change("owner","secure_take")
    with pytest.raises(RuntimeError):m.pause_for_recovery_locked()
    async with m.lock:
        m.pause_for_recovery_locked()
    assert secure.active() and intervention.active()
    assert m.owner is None and not m.active()
    with pytest.raises(PermissionError): await m.change("owner","secure_release",scrub=None)


def test_metrics_bounded_and_copy(monkeypatch):
    m=maintenance.OperationMetrics()
    monkeypatch.setattr(maintenance.time,"monotonic",lambda:10)
    m.record("navigate",9,True)
    m.record("navigate",8,False)
    row=m.summary()["navigate"]
    assert row["count"]==2 and row["failures"]==1 and row["last_ms"]==2000
    row["count"]=0
    assert m.summary()["navigate"]["count"]==2
    with pytest.raises(ValueError):m.record("arbitrary",0,True)


def test_checkpoint_limits_and_persistence(tmp_path,monkeypatch):
    from browser_control import checkpoints
    tmp_path.chmod(0o700)
    monkeypatch.setenv("STARS_BROWSER_PASSKEY_DB",str(tmp_path/"credentials.sqlite3"))
    assert checkpoints.list_saved()==[]
    rows=checkpoints.save("Research",["https://example.org/article?q=private#anchor","https://example.org/article"])
    assert rows[0]["urls"]==["https://example.org/article"]
    assert checkpoints.list_saved()==rows
    for invalid in ("http://127.0.0.1","https://user:password@example.org/","file:///tmp/private"):
        with pytest.raises(ValueError):checkpoints.save("Bad",[invalid])
    for n in range(7):checkpoints.save(str(n),["https://example.org/"])
    with pytest.raises(ValueError,match="limit"):checkpoints.save("Extra",["https://example.org/"])
    assert len(checkpoints.remove(rows[0]["id"]))==7


def test_memory_trend_is_bounded_and_advisory():
    trend=maintenance.MemoryTrend()
    for n in range(10):trend.observe(100*1024*1024)
    assert trend.summary()["growth_bytes"] is None
    for n in range(10):trend.observe(250*1024*1024)
    assert trend.summary()["growth_warning"]
    for n in range(200):trend.observe(250*1024*1024)
    assert trend.summary()["samples"]==120 and not trend.summary()["growth_warning"]


def test_pressure_tiers_and_release_diagnostics(tmp_path):
    for name,value in (("memory.current","75"),("memory.max","100"),("pids.current","96"),("pids.max","100")):
        (tmp_path/name).write_text(value)
    result=maintenance.resource_usage(tmp_path)
    assert result["memory_pressure"]=="elevated" and not result["memory_warning"]
    assert result["pids_pressure"]=="critical" and result["pids_warning"]
    release=maintenance.release_diagnostics("fixture")
    assert release["application_contract_revision"]==2
    assert release["application_version"]=="fixture"
    assert "mcp" in release["dependencies"]
