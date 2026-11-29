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
    return PrivacyLatch()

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
