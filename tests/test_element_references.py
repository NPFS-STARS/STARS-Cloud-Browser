import time
import pytest
from browser_control.browser import BrowserController


class Handle:
    def __init__(self,attached=True):self.attached=attached;self.disposed=False
    async def evaluate(self,expr):return self.attached
    async def dispose(self):self.disposed=True


@pytest.mark.asyncio
async def test_reference_identity_expiry_epoch_and_cleanup():
    b=BrowserController()
    page=type("Page",(),{"url":"https://example.com/"})()
    handle=Handle()
    b.element_refs["ref:fixture"]=(page,page.url,4,handle,time.monotonic()+120)
    assert await b._referenced_element("ref:fixture",page,4) is handle
    for candidate,epoch in ((object(),4),(page,3),(page,None)):
        with pytest.raises(ValueError,match="Stale"):
            await b._referenced_element("ref:fixture",candidate,epoch)
    handle.attached=False
    with pytest.raises(ValueError,match="Stale"):
        await b._referenced_element("ref:fixture",page,4)
    await b._clear_element_refs()
    assert handle.disposed and not b.element_refs
