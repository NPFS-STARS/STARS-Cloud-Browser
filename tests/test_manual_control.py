import asyncio
import pytest
from browser_control.manual_control import ManualControl

@pytest.mark.asyncio
async def test_takeover_blocks_mutations_and_release_restores():
    m=ManualControl()
    calls=[]
    @m.mcp_mutation
    async def operation(): calls.append("ai")
    await operation()
    assert (await m.change("owner","take"))["manual_owned"]
    with pytest.raises(PermissionError): await operation()
    with pytest.raises(PermissionError): await m.change("other","release")
    with pytest.raises(PermissionError): await m.change("other","take")
    assert (await m.change("owner","renew"))["manual_owned"]
    await m.change("owner","release")
    await operation()
    assert calls==["ai","ai"]

@pytest.mark.asyncio
async def test_handoff_waits_for_inflight_ai():
    m=ManualControl()
    entered=asyncio.Event()
    finish=asyncio.Event()
    @m.mcp_mutation
    async def operation():
        entered.set()
        await finish.wait()
    task=asyncio.create_task(operation())
    await entered.wait()
    handoff=asyncio.create_task(m.change("owner","take"))
    await asyncio.sleep(0)
    assert not handoff.done()
    finish.set()
    await task
    assert (await handoff)["manual_owned"]

@pytest.mark.asyncio
async def test_expiry_keeps_ai_paused_and_denies_renewal():
    m=ManualControl()
    await m.change("owner","take")
    m.until=0
    assert not m.active()
    with pytest.raises(PermissionError): await m.change("owner","renew")
    @m.mcp_mutation
    async def op(): return True
    with pytest.raises(PermissionError): await op()
    await m.change('owner','take')
    await m.change('owner','release')
    assert await op()
