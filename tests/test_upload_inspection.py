"""Synthetic owner approval, integrity, expiry and preview regressions."""
import base64
import io
import time

import pytest
from starlette.datastructures import UploadFile
from PIL import Image
from browser_control.transfers import TransferStore, FILE_TTL
from browser_control.upload_inspect import preview_image, MAX_OUTPUT

def fixture_image(fmt="PNG", size=(80, 60)):
    out = io.BytesIO()
    Image.new("RGB", size, "blue").save(out, format=fmt)
    return out.getvalue()

async def stage(store, data):
    return (await store.upload(UploadFile(io.BytesIO(data), filename="fixture.png")))["id"]

@pytest.mark.asyncio
async def test_one_use_owner_approval_and_epoch(tmp_path):
    store = TransferStore(tmp_path)
    data = fixture_image()
    ident = await stage(store, data)
    with pytest.raises(PermissionError):
        await store.take_inspection(ident, 7)
    await store.approve_inspection(ident, 7, True)
    with pytest.raises(PermissionError):
        await store.take_inspection(ident, 8)
    payload, digest = await store.take_inspection(ident, 7)
    assert payload == data
    await store.confirm_inspection_record(ident, digest)
    with pytest.raises(PermissionError):
        await store.take_inspection(ident, 7)
    await store.close()

@pytest.mark.asyncio
async def test_revocation_expiry_and_removal(tmp_path):
    store = TransferStore(tmp_path)
    ident = await stage(store, fixture_image())
    await store.approve_inspection(ident, 0, True)
    await store.revoke_inspections()
    with pytest.raises(PermissionError):
        await store.take_inspection(ident, 0)
    await store.approve_inspection(ident, 0, True)
    rec = await store.get(ident)
    rec.inspection_until = time.monotonic() - 1
    with pytest.raises(PermissionError):
        await store.take_inspection(ident, 0)
    await store.approve_inspection(ident, 0, True)
    rec.created = time.time() - FILE_TTL - 1
    with pytest.raises(ValueError):
        await store.take_inspection(ident, 0)
    ident = await stage(store, fixture_image())
    await store.approve_inspection(ident, 0, True)
    await store.remove(ident)
    with pytest.raises(ValueError):
        await store.take_inspection(ident, 0)

@pytest.mark.asyncio
async def test_nonowner_and_integrity_denied(tmp_path):
    store = TransferStore(tmp_path)
    data = fixture_image()
    rec = await store.upload_bytes("fixture.png", base64.b64encode(data).decode())
    with pytest.raises(ValueError):
        await store.approve_inspection(rec["id"], 0, True)
    ident = await stage(store, data)
    await store.approve_inspection(ident, 0, True)
    (await store.get(ident)).path.write_bytes(b"x" * len(data))
    with pytest.raises(ValueError, match="integrity"):
        await store.take_inspection(ident, 0)
    with pytest.raises(PermissionError):
        await store.take_inspection(ident, 0)

@pytest.mark.asyncio
@pytest.mark.parametrize("fmt", ["JPEG", "PNG"])
async def test_preview_is_bounded_and_reencoded(fmt):
    result = await preview_image(fixture_image(fmt, (1400, 900)))
    assert len(result) <= MAX_OUTPUT
    with Image.open(io.BytesIO(result)) as image:
        assert image.format == "JPEG"
        assert max(image.size) <= 1024
        assert not image.getexif()
        image.load()

@pytest.mark.asyncio
async def test_invalid_and_oversized_preview_rejected():
    for data in (b"not an image", b"\xff\xd8invalid", b"x" * (8 * 1024 * 1024 + 1)):
        with pytest.raises(ValueError):
            await preview_image(data)
