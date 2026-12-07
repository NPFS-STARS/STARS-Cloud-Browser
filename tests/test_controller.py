import pytest
from browser_control.browser import BrowserController

@pytest.mark.asyncio
async def test_reject_oversized_text_before_page_access():
    browser=BrowserController()
    with pytest.raises(ValueError):await browser.type_text('x'*5001)

@pytest.mark.asyncio
async def test_reject_unsupported_key_before_page_access():
    browser=BrowserController()
    with pytest.raises(ValueError):await browser.press('ControlOrMeta+Shift+J')

@pytest.mark.asyncio
async def test_reject_bad_scroll_before_page_access():
    browser=BrowserController()
    with pytest.raises(ValueError):await browser.scroll(1601)


def test_mcp_write_requires_bounded_grant():
    b=BrowserController()
    with pytest.raises(PermissionError): b.require_mcp_write()
    with pytest.raises(ValueError): b.allow_mcp_write(3600)
    b.allow_mcp_write(300)
    b.require_mcp_write()
    assert 0 < b.mcp_grant_remaining() <= 300
    b.allow_mcp_write(0)
    with pytest.raises(PermissionError): b.require_mcp_write()


@pytest.mark.asyncio
@pytest.mark.parametrize("observed,reason,accepted", [
    (True,"Page.goto: Download is starting",True),
    (False,"Page.goto: Download is starting",False),
    (True,"Page.goto: net::ERR_FAILED",False),
])
async def test_attachment_navigation_requires_observed_download(monkeypatch, observed, reason, accepted):
    from playwright.async_api import Error
    from browser_control import browser as module
    monkeypatch.setattr(module,"validate_target",lambda _: None)
    class Page:
        url="https://example.org/"
        listener=None
        def on(self,event,fn):
            assert event=="download"
            self.listener=fn
        def remove_listener(self,event,fn):
            assert self.listener is fn
            self.listener=None
        async def goto(self,*args,**kwargs):
            if observed: self.listener(object())
            raise Error(reason)
        async def title(self): return "Original"
    page=Page()
    b=BrowserController()
    b.context=type("Context",(),{"pages":[page]})()
    if accepted:
        result=await b.navigate("https://example.com/download")
        assert result=={"url":page.url,"title":"Original","download_started":True}
    else:
        with pytest.raises(Error):
            await b.navigate("https://example.com/download")
    assert page.listener is None
