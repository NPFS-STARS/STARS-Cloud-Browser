"""Deterministic concurrency tests, no external browsing or production state."""
import asyncio
import pytest
from browser_control.manual_control import ManualControl
from browser_control.privacy import PrivacyLatch

@pytest.fixture
def latch(tmp_path,monkeypatch):
    tmp_path.chmod(0o700)
    monkeypatch.setenv("STARS_BROWSER_PASSKEY_DB",str(tmp_path/"state.db"))
    state = PrivacyLatch()
    state.set(False)  # Fixture represents an explicitly released session.
    return state

@pytest.mark.asyncio
async def test_handoff_race_stress(latch):
    m=ManualControl(latch)
    for i in range(100):
        entered, drain=asyncio.Event(),asyncio.Event()
        @m.mcp_read
        async def first():
            entered.set()
            await drain.wait()
        @m.mcp_mutation
        async def mutation():
            assert not m.private() and not m.active()
        task=asyncio.create_task(first())
        await entered.wait()
        take=asyncio.create_task(m.change("owner","secure_take"))
        await asyncio.sleep(0)
        waiting=[asyncio.create_task(mutation()) for _ in range(8)]
        await asyncio.sleep(0)
        drain.set()
        await task
        await take
        outcomes=await asyncio.gather(*waiting,return_exceptions=True)
        assert all(isinstance(e,PermissionError) for e in outcomes)
        m.until=0
        assert not m.active() and PrivacyLatch().active()
        await m.change("owner","secure_take")
        async def scrub(): pass
        await m.change("owner","secure_release",scrub)
        assert not m.private()
        await mutation()

@pytest.mark.asyncio
async def test_competing_takeovers(latch):
    m=ManualControl(latch)
    for _ in range(25):
        results=await asyncio.gather(*(m.change(str(i),"secure_take") for i in range(12)),return_exceptions=True)
        assert sum(isinstance(r,dict) for r in results)==1
        winner=next(str(i) for i,r in enumerate(results) if isinstance(r,dict))
        async def scrub(): pass
        await m.change(winner,"secure_release",scrub)

@pytest.mark.asyncio
async def test_expired_session_at_lock_and_after_scrub(latch):
    m=ManualControl(latch)
    valid=True
    def authorize():
        if not valid: raise PermissionError("Session expired")
    async with m.lock:
        t=asyncio.create_task(m.change("owner","secure_take",authorize=authorize))
        await asyncio.sleep(0)
        valid=False
    with pytest.raises(PermissionError,match="expired"):
        await t
    assert not m.private()
    valid=True
    await m.change("owner","secure_take",authorize=authorize)
    async def scrub():
        nonlocal valid
        valid=False
    with pytest.raises(PermissionError,match="expired"):
        await m.change("owner","secure_release",scrub,authorize)
    assert PrivacyLatch().active()

@pytest.mark.asyncio
async def test_cancelled_scrub_never_releases_privacy(latch):
    m=ManualControl(latch)
    await m.change("owner","secure_take")
    entered=asyncio.Event()
    async def scrub():
        entered.set()
        await asyncio.Event().wait()
    t=asyncio.create_task(m.change("owner","secure_release",scrub))
    await entered.wait()
    t.cancel()
    with pytest.raises(asyncio.CancelledError):
        await t
    assert PrivacyLatch().active()
    async def finish(): pass
    await m.change("owner","secure_release",finish)
    assert not m.private()
