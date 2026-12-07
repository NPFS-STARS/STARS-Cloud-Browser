import asyncio
import os
from urllib.parse import parse_qs,urlsplit
import pytest
from browser_control.privacy import PrivacyLatch
from browser_control.manual_control import ManualControl
from browser_control.external_oauth import ExternalOAuth, SCOPES
from browser_control.backend_config import BackendConfig
from browser_control.security import UnsafeURL

@pytest.fixture
def state(tmp_path, monkeypatch):
    tmp_path.chmod(0o700)
    monkeypatch.setenv("STARS_BROWSER_PASSKEY_DB", str(tmp_path/"credentials.sqlite3"))
    state = PrivacyLatch()
    state.set(False)  # Fixture represents an explicitly released session.
    return state

@pytest.mark.asyncio
async def test_privacy_drains_reads_and_survives_restart(state):
    m=ManualControl(state)
    started, done = asyncio.Event(), asyncio.Event()
    @m.mcp_read
    async def reader():
        started.set()
        await done.wait()
        return "visible"
    t=asyncio.create_task(reader())
    await started.wait()
    handoff=asyncio.create_task(m.change("owner","secure_take"))
    await asyncio.sleep(0)
    assert not handoff.done()
    done.set()
    assert await t=="visible"
    await handoff
    with pytest.raises(PermissionError):
        await reader()
    with pytest.raises(PermissionError):
        m.check_viewer("other")
    with pytest.raises(PermissionError):
        await m.change("owner","release")
    m.until=0
    assert not m.active() and m.private()
    n=ManualControl(PrivacyLatch())
    assert n.private()
    @n.mcp_mutation
    async def mutation(): return True
    with pytest.raises(PermissionError):
        await mutation()
    with pytest.raises(PermissionError):
        await n.change("owner","take")
    await n.change("owner","secure_take")
    async def fail(): raise RuntimeError("scrub failed")
    with pytest.raises(RuntimeError):
        await n.change("owner","secure_release",fail)
    assert n.private()
    async def scrub(): pass
    await n.change("owner","secure_release",scrub)
    assert not PrivacyLatch().active()
    assert await mutation()

def test_privacy_store_failure_is_closed(state, monkeypatch):
    monkeypatch.setenv("STARS_BROWSER_PASSKEY_DB","/no-such-dir/state.db")
    assert state.active()
    with pytest.raises(PermissionError):
        state.set(False)

def test_oauth_state_pkce_owner_expiry_and_replay():
    client=ExternalOAuth("test-client","https://example.org/oauth/callback")
    scope=next(iter(SCOPES))
    url=client.begin("owner",[scope])
    p=urlsplit(url); q=parse_qs(p.query)
    assert p.hostname=="accounts.google.com"
    assert q["code_challenge_method"]==["S256"]
    assert "code_verifier" not in q
    state=q["state"][0]
    with pytest.raises(ValueError):
        client.consume("other",state,client.redirect)
    with pytest.raises(ValueError):
        client.consume("owner",state,"https://example.org/other")
    assert len(client.consume("owner",state,client.redirect).verifier)>=43
    with pytest.raises(ValueError):
        client.consume("owner",state,client.redirect)
    with pytest.raises(ValueError):
        client.begin("owner",["https://www.googleapis.com/auth/drive"])
    with pytest.raises(ValueError):
        ExternalOAuth("test","https://example.ts.net/callback")

def test_origin_configuration(monkeypatch):
    monkeypatch.setenv("STARS_BROWSER_RENDER_MODE","headless")
    monkeypatch.setenv("STARS_BROWSER_PROFILE_ROLE","isolated")
    monkeypatch.delenv("STARS_BROWSER_ALLOWED_ORIGINS",raising=False)
    with pytest.raises(RuntimeError):
        BackendConfig.from_environment()
    monkeypatch.setenv("STARS_BROWSER_ALLOWED_ORIGINS","https://example.org")
    config=BackendConfig.from_environment()
    config.check_url("https://example.org/path")
    for url in ("http://example.org","https://example.org.evil.com","https://evil.com","https://example.org:444","https://user@example.org"):
        with pytest.raises(UnsafeURL):
            config.check_url(url)
    monkeypatch.setenv("STARS_BROWSER_RENDER_MODE","graphical")
    monkeypatch.setenv("DISPLAY","remote.example:0")
    with pytest.raises(RuntimeError):
        BackendConfig.from_environment()
    monkeypatch.setenv("DISPLAY",":99")
    assert BackendConfig.from_environment().graphical

@pytest.mark.asyncio
async def test_real_mcp_dispatch_and_viewer_privacy(state, monkeypatch):
    from browser_control import service
    from browser_control.security import issue_session
    from httpx import AsyncClient, ASGITransport
    monkeypatch.setattr(service.manual,"privacy",state)
    monkeypatch.setattr(service.manual,"owner",None)
    monkeypatch.setattr(service.manual,"until",0)
    monkeypatch.setenv("STARS_BROWSER_UI_SECRET","s"*48)
    monkeypatch.setenv("STARS_BROWSER_MCP_TOKEN","m"*48)
    monkeypatch.setenv("STARS_BROWSER_ALLOWED_HOST","test.example.ts.net")
    monkeypatch.setenv("STARS_BROWSER_PROFILE_ROLE","shared")
    scrubbed=[]
    async def fake_status():
        return {"url":"https://example.org/private","title":"Sensitive title","tabs":[]}
    async def fake_screen(fmt="png"):
        return b"test-frame"
    async def scrub():
        scrubbed.append(True)
    monkeypatch.setattr(service.controller,"status",fake_status)
    monkeypatch.setattr(service.controller,"screenshot",fake_screen)
    monkeypatch.setattr(service.controller,"clear_sensitive_tabs",scrub)
    base="https://test.example.ts.net"
    headers={"Origin":base,"X-Stars-Browser-UI":"1"}
    transport=ASGITransport(app=service.app)
    async with AsyncClient(transport=transport,base_url=base) as owner, AsyncClient(transport=transport,base_url=base) as other:
        assert (await owner.post("/api/manual",headers=headers,json={"action":"secure_take"})).status_code==401
        owner.cookies.set("stars_browser_session",issue_session("s"*48))
        other.cookies.set("stars_browser_session",issue_session("s"*48))
        assert (await owner.post("/api/manual",headers=headers,json={"action":"secure_take"})).json()["privacy_active"]
        assert (await owner.get("/api/status")).json()["title"]=="Sensitive title"
        redacted=(await other.get("/api/status")).json()
        assert redacted["privacy_active"] and "title" not in redacted and "url" not in redacted
        for path in ("/api/screenshot","/api/snapshot","/api/files"):
            assert (await other.get(path)).status_code==409
        assert (await owner.get("/api/screenshot")).content==b"test-frame"
        assert (await other.post("/api/manual",headers=headers,json={"action":"secure_release"})).status_code==409
        assert (await owner.post("/api/manual",headers=headers,json={"action":"release"})).status_code==409
        # Test every actual FastMCP-registered function: guard executes before
        # argument/body execution, including all reads and file operations.
        import inspect
        tools=await service.mcp.list_tools()
        assert len(tools)>=19
        for tool in tools:
            if tool.name in ("browser_control_state", "browser_request_human"):
                safe = await service.mcp._tool_manager.get_tool(tool.name).fn()
                assert safe == {"ai_paused": True, "human_intervention_requested": False, "manual_active": True}
                continue
            fn=service.mcp._tool_manager.get_tool(tool.name).fn
            args={name:None for name,p in inspect.signature(fn).parameters.items() if p.default is inspect.Parameter.empty}
            with pytest.raises(PermissionError,match="Human-only privacy mode"):
                await fn(**args)
        with pytest.raises(Exception,match="Human-only privacy mode"):
            await service.mcp.call_tool("browser_screenshot",{})
        assert (await owner.post("/api/manual",headers=headers,json={"action":"secure_release"})).status_code==200
        assert scrubbed==[True]
        assert not state.active()
        assert await service.mcp._tool_manager.get_tool("browser_screenshot").fn()=="dGVzdC1mcmFtZQ=="
        monkeypatch.setenv("STARS_BROWSER_PROFILE_ROLE","human")
        assert (await owner.post("/mcp/mcp",headers={"Authorization":"Bearer "+"m"*48},json={})).status_code==403
