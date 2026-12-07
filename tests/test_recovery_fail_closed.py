"""Security regression for absent persisted state and interrupted upload.

Uses actual DB and transfer implementations; disposable local fixtures only.
"""
import asyncio
import sqlite3
import pytest
from browser_control.privacy import PrivacyLatch
from browser_control.manual_control import ManualControl
from browser_control.transfers import TransferStore


@pytest.fixture
def state_path(tmp_path, monkeypatch):
    tmp_path.chmod(0o700)
    path = tmp_path / "credentials.sqlite3"
    monkeypatch.setenv("STARS_BROWSER_PASSKEY_DB", str(path))
    return path


@pytest.mark.parametrize("table", ["privacy_mode", "intervention_mode"])
@pytest.mark.parametrize("loss", ["fresh", "database", "table", "row"])
def test_missing_latch_is_protected(state_path, table, loss):
    latch = PrivacyLatch(table)
    if loss != "fresh":
        latch.set(False)
        assert not latch.active()
        if loss == "database":
            state_path.unlink()
        else:
            with sqlite3.connect(state_path) as conn:
                conn.execute(f"DROP TABLE {table}" if loss == "table" else f"DELETE FROM {table}")
    assert latch.active()
    assert PrivacyLatch(table).active()


@pytest.mark.asyncio
@pytest.mark.parametrize("loss", ["fresh", "database"])
async def test_fresh_or_lost_store_requires_secure_release(state_path, loss):
    secure, intervention = PrivacyLatch(), PrivacyLatch("intervention_mode")
    if loss == "database":
        secure.set(False)
        intervention.set(False)
        state_path.unlink()
    manual = ManualControl(PrivacyLatch(), PrivacyLatch("intervention_mode"))
    assert manual.secure_private() and manual.intervention_active()
    @manual.mcp_read
    async def read():
        return "fixture"
    with pytest.raises(PermissionError):
        await read()
    with pytest.raises(PermissionError):
        await manual.change("owner", "take")
    with pytest.raises(PermissionError):
        await manual.change("owner", "release")
    await manual.change("owner", "secure_take")
    async def scrub_failed():
        raise RuntimeError("synthetic failure")
    with pytest.raises(RuntimeError):
        await manual.change("owner", "secure_release", scrub_failed)
    assert manual.private()
    async def scrub():
        pass
    with pytest.raises(PermissionError):
        await manual.change("other", "secure_release", scrub)
    await manual.change("owner", "secure_release", scrub)
    assert await read() == "fixture"
    reopened = ManualControl(PrivacyLatch(), PrivacyLatch("intervention_mode"))
    assert not reopened.private()


@pytest.mark.asyncio
async def test_repeated_cancelled_upload_cleans_and_releases_capacity(tmp_path):
    store = TransferStore(tmp_path)
    class Upload:
        filename = "fixture.bin"
        def __init__(self):
            self.entered = asyncio.Event()
            self.reads = 0
            self.closed = False
        async def read(self, n):
            self.reads += 1
            if self.reads == 1:
                return b"partial"
            self.entered.set()
            await asyncio.Event().wait()
        async def close(self):
            self.closed = True
    for _ in range(20):
        f = Upload()
        task = asyncio.create_task(store.upload(f))
        await asyncio.wait_for(f.entered.wait(), timeout=2)
        assert any(tmp_path.iterdir())
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert f.closed
        assert await store.list() == []
        assert list(tmp_path.iterdir()) == []
        assert not store.lock.locked()
    result = await store.upload_bytes("ok.txt", "b2s=")
    assert result["size"] == 2
    await store.close()
    assert list(tmp_path.iterdir()) == []
