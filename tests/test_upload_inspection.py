"""Shared staged file integrity and high-resolution preview regressions."""
import base64
import io
import time

import pytest
from starlette.datastructures import UploadFile
from PIL import Image
from browser_control.transfers import TransferStore, FILE_TTL
from browser_control.upload_inspect import preview_image, MAX_INPUT, MAX_OUTPUT

def fixture_image(fmt="PNG", size=(80, 60)):
    out = io.BytesIO()
    Image.new("RGB", size, "blue").save(out, format=fmt)
    return out.getvalue()

async def stage(store, data):
    return (await store.upload(UploadFile(io.BytesIO(data), filename="fixture.png")))["id"]

@pytest.mark.asyncio
async def test_repeat_inspection_and_original_bytes(tmp_path):
    store = TransferStore(tmp_path)
    data = fixture_image()
    ident = await stage(store, data)
    payload, digest = await store.inspect_bytes(ident)
    assert payload == data
    assert await store.inspect_bytes(ident) == (payload, digest)
    await store.confirm_inspection_record(ident, digest)
    await store.close()

@pytest.mark.asyncio
async def test_expiry_and_removal(tmp_path):
    store = TransferStore(tmp_path)
    ident = await stage(store, fixture_image())
    (await store.get(ident)).created = time.time() - FILE_TTL - 1
    with pytest.raises(ValueError):
        await store.inspect_bytes(ident)
    ident = await stage(store, fixture_image())
    await store.remove(ident)
    with pytest.raises(ValueError):
        await store.inspect_bytes(ident)

@pytest.mark.asyncio
async def test_ai_staged_and_integrity(tmp_path):
    store = TransferStore(tmp_path)
    data = fixture_image()
    rec = await store.upload_bytes("fixture.png", base64.b64encode(data).decode())
    assert (await store.inspect_bytes(rec["id"]))[0] == data
    ident = await stage(store, data)
    (await store.get(ident)).path.write_bytes(b"x" * len(data))
    with pytest.raises(ValueError, match="integrity"):
        await store.inspect_bytes(ident)

@pytest.mark.asyncio
@pytest.mark.parametrize("fmt,size", [("JPEG",(8160,6120)),("PNG",(1400,900)),("PNG",(8160,6120)),("PNG",(8000,8000))])
async def test_preview_is_bounded_and_reencoded(fmt,size):
    result = await preview_image(fixture_image(fmt,size))
    assert len(result) <= MAX_OUTPUT
    with Image.open(io.BytesIO(result)) as image:
        assert image.format == "JPEG"
        assert max(image.size) <= 2048
        assert not image.getexif()
        image.load()

@pytest.mark.asyncio
async def test_invalid_and_oversized_preview_rejected():
    for data in (b"not an image", b"\xff\xd8invalid", b"x" * (MAX_INPUT + 1)):
        with pytest.raises(ValueError):
            await preview_image(data)

@pytest.mark.asyncio
async def test_full_resolution_alpha_png():
    out = io.BytesIO()
    with Image.new("RGBA", (8000, 8000), (0, 0, 255, 150)) as fixture:
        fixture.save(out, format="PNG")
    result = await preview_image(out.getvalue())
    assert len(result) <= MAX_OUTPUT
    with Image.open(io.BytesIO(result)) as image:
        assert image.size == (2048, 2048)
        image.load()
