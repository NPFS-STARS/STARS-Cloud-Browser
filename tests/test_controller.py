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


@pytest.mark.asyncio
async def test_bare_domain_is_normalized_before_backend_and_navigation(monkeypatch):
    from browser_control import browser as module
    checked=[]
    monkeypatch.setattr(module,"validate_target",lambda url: checked.append(("validate",url)))
    class Page:
        url="about:blank"
        viewport_size={"width":1280,"height":800}
        def on(self,*args): pass
        def remove_listener(self,*args): pass
        async def goto(self,url,**kwargs): self.url=url
        async def title(self): return "Example"
    b=BrowserController()
    b.context=type("Context",(),{"pages":[Page()]})()
    b.backend=type("Backend",(),{"check_url":lambda self,url:checked.append(("backend",url))})()
    result=await b.navigate(" example.com/path?q=one ")
    assert result["url"]=="https://example.com/path?q=one"
    assert checked==[("backend",result["url"]),("validate",result["url"])]


@pytest.mark.asyncio
async def test_close_tab_refreshes_active_viewport_mode():
    class Page:
        def __init__(self,context,size):
            self.context=context
            self.viewport_size=size
        async def close(self): self.context.pages.remove(self)
    b=BrowserController()
    b.context=type("Context",(),{})()
    b.context.pages=[Page(b.context,{"width":1280,"height":800}),Page(b.context,{"width":390,"height":844})]
    b.selected=1
    b.view_mode="compact"
    assert await b.tab_close()==0
    assert b.view_mode=="desktop"


@pytest.mark.asyncio
async def test_tab_labels_are_bounded_and_follow_page_identity():
    class Page:
        url="about:blank"
        async def title(self):return "Fixture"
    b=BrowserController()
    a,c=Page(),Page()
    b.context=type("Context",(),{"pages":[a,c]})()
    await b.tab_rename("Research")
    b.selected=1
    await b.tab_rename("Second")
    b.context.pages=[c]
    b.selected=0
    assert (await b._tabs())[0]["label"]=="Second"
    assert a not in b.tab_labels
    for bad in ("x"*61,"line\nbreak"):
        with pytest.raises(ValueError):await b.tab_rename(bad)
    await b.tab_rename("")
    assert "label" not in (await b._tabs())[0]


def test_network_error_classification_redacts_raw_messages():
    from browser_control.navigation_errors import classify
    for err,code in (("ERR_NAME_NOT_RESOLVED","dns_failure"),("ERR_CERT_DATE_INVALID","tls_certificate"),("ERR_CONNECTION_REFUSED","connection_refused"),("ERR_UNKNOWN","browser_operation_failed")):
        observed,detail=classify(RuntimeError("Page.goto: net::"+err+" at https://example.org/private?secret=x"))
        assert observed==code and "secret" not in detail


@pytest.mark.asyncio
async def test_stop_attempts_cleanup_after_context_failure():
    b=BrowserController()
    calls=[]
    class Context:
        async def close(self):
            calls.append("context")
            raise RuntimeError("synthetic close failure")
    class Driver:
        async def stop(self):calls.append("driver")
    class Transfers:
        async def close(self):calls.append("transfers")
    b.context=Context()
    b.playwright=Driver()
    b.transfers=Transfers()
    with pytest.raises(RuntimeError,match="synthetic"):await b.stop()
    assert calls==["context","driver","transfers"] and not b.ready()


def test_receipt_does_not_claim_website_effect():
    from browser_control.service import operation_receipt
    result=operation_receipt({"tab":1})
    assert result["tab"]==1 and result["receipt"]["outcome"]=="completed"
    assert not result["receipt"]["automatic_replay"]
    assert "not proof" in result["receipt"]["scope"]


@pytest.mark.asyncio
async def test_preview_revision_changes_on_viewport_and_rejects_old_capture():
    b=BrowserController()
    class Page:
        url="about:blank"
        viewport_size={"width":1280,"height":800}
        async def set_viewport_size(self,dims):self.viewport_size=dims
        async def screenshot(self,**kwargs):return b"fixture"
    b.context=type("Context",(),{"pages":[Page()]})()
    old=b.preview_revision
    assert await b.screenshot("jpeg",revision=old)==b"fixture"
    await b.viewport("compact")
    assert b.preview_revision!=old
    with pytest.raises(ValueError,match="refresh"):
        await b.screenshot("jpeg",revision=old)
    with pytest.raises(ValueError,match="refresh"):
        await b.click(x=5,y=5,revision=old)


def test_graphical_shutdown_pipe_avoids_wrapper_reserved_fd():
    import os
    from browser_control.entrypoint import shutdown_pipe
    reader,writer=shutdown_pipe()
    try:
        assert reader>=10 and not os.get_inheritable(reader)
        os.write(writer,b"x")
        assert os.read(reader,1)==b"x"
    finally:
        os.close(reader)
        os.close(writer)
