"""Owner-configured unattended policy, separate from viewer and MCP authentication."""
import pytest
from browser_control import ai_policy as p
from browser_control.browser import BrowserController

@pytest.fixture
def policy(monkeypatch,tmp_path):
    monkeypatch.setenv("STARS_BROWSER_PASSKEY_DB",str(tmp_path/"auth.sqlite3"))
    monkeypatch.setattr(p,"_runtime_revoked",False)
    monkeypatch.delenv("STARS_BROWSER_UNATTENDED_AI",raising=False)
    yield

def test_default_locked(policy):
    b=BrowserController()
    with pytest.raises(PermissionError): b.require_mcp_write()
    with pytest.raises(ValueError): b.allow_mcp_write(-1)
    b.allow_mcp_write(300)
    b.require_mcp_write()
    b.allow_mcp_write(0)
    with pytest.raises(PermissionError): b.require_mcp_write()

def test_unattended_and_persistent_revocation(policy,monkeypatch):
    monkeypatch.setenv("STARS_BROWSER_UNATTENDED_AI","1")
    b=BrowserController()
    b.require_mcp_write()
    b.allow_mcp_write(0)
    with pytest.raises(PermissionError): b.require_mcp_write()
    monkeypatch.setattr(p,"_runtime_revoked",False) # simulate restart
    with pytest.raises(PermissionError): BrowserController().require_mcp_write()
    b.allow_mcp_write(300)
    b.require_mcp_write()
    assert not p.unattended()
    b.allow_mcp_write(-1)
    assert p.unattended()
    BrowserController().require_mcp_write()
    monkeypatch.setenv("STARS_BROWSER_UNATTENDED_AI","0")
    with pytest.raises(PermissionError): BrowserController().require_mcp_write()

def test_missing_store_fails_closed(policy,monkeypatch,tmp_path):
    monkeypatch.setenv("STARS_BROWSER_UNATTENDED_AI","1")
    monkeypatch.setenv("STARS_BROWSER_PASSKEY_DB",str(tmp_path/"missing"/"auth.db"))
    with pytest.raises(PermissionError): BrowserController().require_mcp_write()
