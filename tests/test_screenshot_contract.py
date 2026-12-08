"""Prevent MCP schema regression: screenshot MUST return base64 str, not Image."""
import asyncio
import base64
from browser_control import service


def test_browser_screenshot_returns_base64_string(monkeypatch, tmp_path):
    from browser_control.privacy import PrivacyLatch
    tmp_path.chmod(0o700)
    monkeypatch.setenv('STARS_BROWSER_PASSKEY_DB', str(tmp_path/'credentials.sqlite3'))
    privacy, intervention = PrivacyLatch(), PrivacyLatch('intervention_mode')
    privacy.set(False)
    intervention.set(False)
    monkeypatch.setattr(service.manual, 'privacy', privacy)
    monkeypatch.setattr(service.manual, 'intervention', intervention)
    fixture = bytes([0x89, 0x50, 0x4e, 0x47, 13, 10, 26, 10]) + b"fakepng"
    async def fake_capture():
        return fixture

    monkeypatch.setattr(service.controller, "screenshot", fake_capture)
    async def invoke():
        return await service.mcp._tool_manager.get_tool("browser_screenshot").fn()

    result = asyncio.run(invoke())
    assert isinstance(result, str)
    assert base64.b64decode(result, validate=True) == fixture


def test_capture_retry_is_specific_bounded_and_same_page():
    import pytest
    from playwright.async_api import Error
    from browser_control.browser import BrowserController
    class Page:
        url="about:blank"
        def __init__(self, error, always=False, changed=False):
            self.error=error
            self.always=always
            self.changed=changed
            self.calls=[]
        def is_closed(self):return False
        async def screenshot(self,**kwargs):
            self.calls.append(kwargs)
            if len(self.calls)==1 or self.always:
                if self.changed:self.url="https://example.org/"
                raise Error(self.error)
            return b"\xff\xd8fixture"
    transient="Protocol error (Page.captureScreenshot): Unable to capture screenshot"
    async def invoke(page):
        b=BrowserController()
        b.context=type("Context",(),{"pages":[page]})()
        return await b.screenshot("jpeg")
    page=Page(transient)
    assert asyncio.run(invoke(page)).startswith(b"\xff\xd8")
    assert len(page.calls)==2 and page.calls[1]["timeout"]==2000
    for page,expected in ((Page(transient,always=True),2),(Page("Other failure"),1),(Page(transient,changed=True),1)):
        with pytest.raises(Error):asyncio.run(invoke(page))
        assert len(page.calls)==expected
