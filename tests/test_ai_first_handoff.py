import asyncio
import inspect
import pytest
from browser_control.manual_control import ManualControl
from browser_control.privacy import PrivacyLatch

@pytest.fixture
def latches(tmp_path, monkeypatch):
    tmp_path.chmod(0o700)
    monkeypatch.setenv("STARS_BROWSER_PASSKEY_DB", str(tmp_path/"credentials.sqlite3"))
    states = PrivacyLatch(), PrivacyLatch("intervention_mode")
    for state in states:
        state.set(False)  # Explicitly released synthetic session.
    return states

@pytest.mark.asyncio
async def test_request_pauses_until_explicit_owner_release(latches):
    secure, intervention = latches
    m = ManualControl(secure, intervention)
    calls = []
    @m.mcp_read
    async def read():
        calls.append("read")
        return "page"
    @m.mcp_mutation
    async def mutate():
        calls.append("write")
        return "same tab"
    assert await read() == "page"
    assert await m.request_human() == {
        "ai_paused": True, "human_intervention_requested": True, "manual_active": False}
    for op in (read, mutate):
        with pytest.raises(PermissionError):
            await op()
    with pytest.raises(PermissionError):
        m.check_viewer("owner")
    with pytest.raises(PermissionError):
        await m.change("owner", "release")
    await m.change("owner", "take")
    m.check_viewer("owner")
    with pytest.raises(PermissionError):
        m.check_viewer("other")
    with pytest.raises(PermissionError):
        await m.change("other", "release")
    m.until = 0
    with pytest.raises(PermissionError):
        await m.change("owner", "renew")
    # Both durable latches must be re-opened from the same database.
    restarted = ManualControl(PrivacyLatch(), PrivacyLatch("intervention_mode"))
    assert restarted.control_state()["ai_paused"]
    @restarted.mcp_read
    async def blocked():
        raise AssertionError("Private read escaped")
    with pytest.raises(PermissionError):
        await blocked()
    await restarted.change("owner", "take")
    await restarted.change("owner", "release")
    assert not restarted.private()
    assert await mutate() == "same tab"
    assert calls == ["read", "write"]

@pytest.mark.asyncio
async def test_request_waits_for_inflight_operation(latches):
    m = ManualControl(*latches)
    entered, finish = asyncio.Event(), asyncio.Event()
    @m.mcp_read
    async def read():
        entered.set()
        await finish.wait()
    op = asyncio.create_task(read())
    await entered.wait()
    pending = asyncio.create_task(m.request_human())
    await asyncio.sleep(0)
    assert not pending.done()
    finish.set()
    await op
    assert (await pending)["ai_paused"]

@pytest.mark.asyncio
async def test_secure_escalation_requires_scrub(latches):
    m = ManualControl(*latches)
    await m.request_human()
    await m.change("owner", "take")
    await m.change("owner", "secure_take")
    assert m.secure_private()
    with pytest.raises(PermissionError):
        await m.change("owner", "release")
    async def fail():
        raise RuntimeError("scrub failed")
    with pytest.raises(RuntimeError):
        await m.change("owner", "secure_release", scrub=fail)
    assert m.private()
    called = []
    async def scrub():
        called.append(True)
    await m.change("owner", "secure_release", scrub=scrub)
    assert called == [True]
    assert not m.private()

@pytest.mark.asyncio
async def test_store_failure_denies_release(latches, monkeypatch):
    m = ManualControl(*latches)
    await m.change("owner", "take")
    monkeypatch.setenv("STARS_BROWSER_PASSKEY_DB", "/missing-state-directory/credentials.sqlite3")
    assert m.private()
    with pytest.raises(PermissionError):
        await m.change("owner", "release")
    assert m.private()

@pytest.mark.asyncio
async def test_registered_mcp_and_viewer_boundary(latches, monkeypatch):
    from browser_control import service
    from browser_control.security import issue_session
    from httpx import ASGITransport, AsyncClient
    monkeypatch.setattr(service.manual, "privacy", latches[0])
    monkeypatch.setattr(service.manual, "intervention", latches[1])
    monkeypatch.setattr(service.manual, "owner", None)
    monkeypatch.setattr(service.manual, "until", 0)
    monkeypatch.setenv("STARS_BROWSER_UI_SECRET", "s"*48)
    monkeypatch.setenv("STARS_BROWSER_MCP_TOKEN", "m"*48)
    monkeypatch.setenv("STARS_BROWSER_ALLOWED_HOST", "test.example.ts.net")
    monkeypatch.setenv("STARS_BROWSER_PROFILE_ROLE", "shared")
    async def status():
        return {"title": "Synthetic page", "url": "https://example.org/", "tabs": []}
    async def frame(fmt="png"):
        return b"synthetic"
    monkeypatch.setattr(service.controller, "status", status)
    monkeypatch.setattr(service.controller, "screenshot", frame)
    tool = service.mcp._tool_manager.get_tool
    assert (await tool("browser_request_human").fn())["ai_paused"]
    for item in await service.mcp.list_tools():
        if item.name in ("browser_control_state", "browser_request_human"):
            assert item.outputSchema is not None
            assert set(item.outputSchema["properties"]) == {"ai_paused", "human_intervention_requested", "manual_active"}
            assert set(item.outputSchema["required"]) == {"ai_paused", "human_intervention_requested", "manual_active"}
            assert all(p["type"] == "boolean" for p in item.outputSchema["properties"].values())
            assert set((await tool(item.name).fn()).keys()) == {
                "ai_paused", "human_intervention_requested", "manual_active"}
            continue
        fn = tool(item.name).fn
        args = {n: None for n,p in inspect.signature(fn).parameters.items()
                if p.default is inspect.Parameter.empty}
        with pytest.raises(PermissionError, match="Human-only privacy mode"):
            await fn(**args)
    base = "https://test.example.ts.net"
    headers = {"Origin": base, "X-Stars-Browser-UI": "1"}
    transport = ASGITransport(app=service.app)
    async with AsyncClient(transport=transport, base_url=base) as owner:
        assert (await owner.post("/api/manual", headers=headers, json={"action":"release"})).status_code == 401
        owner.cookies.set("stars_browser_session", issue_session("s"*48))
        redacted = (await owner.get("/api/status")).json()
        assert redacted["intervention_active"] and "url" not in redacted
        assert (await owner.get("/api/screenshot")).status_code == 409
        assert (await owner.post("/api/manual", headers=headers, json={"action":"release"})).status_code == 409
        assert (await owner.post("/api/manual", headers=headers, json={"action":"take"})).status_code == 200
        assert (await owner.get("/api/screenshot")).content == b"synthetic"
        assert (await owner.post("/api/manual", headers=headers, json={"action":"release"})).status_code == 200
        assert (await tool("browser_status").fn())["url"] == "https://example.org/"


@pytest.mark.asyncio
async def test_maintenance_viewer_routes_preserve_privacy(latches,monkeypatch):
    from browser_control import service
    from browser_control.security import issue_session
    from httpx import ASGITransport, AsyncClient
    monkeypatch.setattr(service.manual,"privacy",latches[0])
    monkeypatch.setattr(service.manual,"intervention",latches[1])
    monkeypatch.setattr(service.manual,"owner",None)
    monkeypatch.setattr(service.manual,"until",0)
    monkeypatch.setenv("STARS_BROWSER_UI_SECRET","s"*48)
    monkeypatch.setenv("STARS_BROWSER_ALLOWED_HOST","test.example.ts.net")
    base="https://test.example.ts.net"
    headers={"Origin":base,"X-STARS-BROWSER-UI":"1"}
    transport=ASGITransport(app=service.app)
    async with AsyncClient(transport=transport,base_url=base) as client:
        assert (await client.get("/api/bookmarks")).status_code==401
        assert (await client.get("/api/diagnostics")).status_code==401
        client.cookies.set("stars_browser_session",issue_session("s"*48))
        payload={"action":"save","url":"https://example.org/","title":"Example"}
        assert (await client.post("/api/bookmarks",json=payload)).status_code==403
        assert (await client.post("/api/bookmarks",headers=headers,json=payload)).status_code==200
        assert (await client.get("/api/diagnostics")).status_code==200
        await service.manual.request_human()
        assert (await client.get("/api/bookmarks")).status_code==409
        assert (await client.get("/api/diagnostics")).status_code==409
        with pytest.raises(PermissionError):
            await service.mcp._tool_manager.get_tool("browser_status").fn(details=True)
