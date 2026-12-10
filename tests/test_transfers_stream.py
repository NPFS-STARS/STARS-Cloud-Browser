"""New transfer and streaming behavior; no Chromium or real network required."""
import asyncio
import base64
import importlib
import io
import os
import sys
import types
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from starlette.datastructures import UploadFile

from browser_control.browser import BrowserController
from browser_control.transfers import MAX_FILE_BYTES, TransferStore, safe_name


@pytest.mark.asyncio
async def test_upload_website_attach_and_explicit_remove(tmp_path):
    store = TransferStore(tmp_path / 'staging')
    file = UploadFile(io.BytesIO(b'hello-world'), filename='../../escape.txt')
    record = await store.upload(file)
    assert record['name'] == 'escape.txt'
    assert record['size'] == 11
    assert (tmp_path / 'staging' / record['id']).read_bytes() == b'hello-world'
    assert not (tmp_path / 'escape.txt').exists()
    assert (tmp_path / 'staging').stat().st_mode & 0o777 == 0o700

    class FileInput:
        async def set_input_files(self, path, **kwargs):
            assert Path(path).read_bytes() == b'hello-world'
            self.received = path

    class Locator:
        def __init__(self): self.first = FileInput()

    class Page:
        url = 'https://example.org/upload'
        def __init__(self): self.loc = Locator()
        def locator(self, selector):
            assert selector == 'input[type=file]'
            return self.loc

    browser = BrowserController()
    browser.transfers = store
    page = Page()
    browser.context = types.SimpleNamespace(pages=[page])
    assert await browser.attach_file(record['id']) == page.url
    assert page.loc.first.received
    await store.remove(record['id'])
    assert await store.list() == []
    assert not (tmp_path / 'staging' / record['id']).exists()


@pytest.mark.asyncio
async def test_upload_limits_and_empty_files(tmp_path):
    store = TransferStore(tmp_path)
    empty = await store.upload(UploadFile(io.BytesIO(b''), filename='empty.txt'))
    assert empty['size'] == 0
    with pytest.raises(ValueError, match='16 MiB'):
        await store.upload(UploadFile(io.BytesIO(b'x' * (MAX_FILE_BYTES + 1)), filename='big.bin'))
    assert [r['name'] for r in await store.list()] == ['empty.txt']
    assert not (tmp_path / 'big.bin').exists()


@pytest.mark.asyncio
async def test_download_sanitized_and_mcp_chunk(tmp_path):
    store = TransferStore(tmp_path)

    class Download:
        suggested_filename = '..\\reports/../../answer.csv'
        async def save_as(self, path): Path(path).write_bytes(b'a,b\n1,2\n')

    await store.add_download(Download())
    rows = await store.list()
    assert len(rows) == 1 and rows[0]['name'] == 'answer.csv'
    assert rows[0]['direction'] == 'download'
    chunk = await store.read_chunk(rows[0]['id'])
    assert base64.b64decode(chunk['data_base64']) == b'a,b\n1,2\n'
    assert chunk['eof'] and chunk['next_offset'] == 8
    with pytest.raises(ValueError): await store.get('../' + rows[0]['id'])
    await store.close()
    assert await store.list() == []


@pytest.mark.asyncio
async def test_oversized_download_is_not_advertised(tmp_path):
    store = TransferStore(tmp_path)
    class Download:
        suggested_filename = 'huge.bin'
        async def save_as(self, path): Path(path).write_bytes(b'x' * (MAX_FILE_BYTES + 1))
    await store.add_download(Download())
    rows = await store.list()
    assert rows[0]['state'] == 'failed'
    assert not rows[0]['path'] if 'path' in rows[0] else True
    with pytest.raises(ValueError): await store.get(rows[0]['id'])


@pytest.mark.asyncio
async def test_mcp_small_file_and_chunk_bounds(tmp_path):
    store = TransferStore(tmp_path)
    record = await store.upload_bytes('tiny.txt', base64.b64encode(b'hi').decode())
    assert record['size'] == 2
    with pytest.raises(ValueError, match='256 KiB'):
        await store.upload_bytes('huge.txt', base64.b64encode(b'a' * (256 * 1024 + 1)).decode())
    with pytest.raises(ValueError): await store.upload_bytes('bad.txt', '!!!!')
    with pytest.raises(ValueError): await store.read_chunk(record['id'])


def test_filename_never_becomes_path():
    assert safe_name('../etc/passwd') == 'passwd'
    assert safe_name('..\\my-private.txt') == 'my-private.txt'
    assert safe_name('') == 'file'
    assert '/' not in safe_name('x/y')


@pytest.fixture
def service_module(monkeypatch, tmp_path):
    # Source-only endpoint test: MCP isn't installed in this runner. Replace
    # only the MCP registration adapter with a simple collector, exercising
    # actual FastAPI endpoints / authorization checks unchanged.
    class FakeMCP:
        def __init__(self, *args, **kwargs):
            self.tools = {}
            @asynccontextmanager
            async def run():
                yield
            self.session_manager = types.SimpleNamespace(run=run)
        def tool(self, *, structured_output=None):
            def register(fn):
                self.tools[fn.__name__] = fn
                return fn
            return register
        def streamable_http_app(self): return FastAPI()

    mcp = types.ModuleType('mcp')
    server = types.ModuleType('mcp.server')
    fastmcp = types.ModuleType('mcp.server.fastmcp')
    fastmcp.FastMCP = FakeMCP
    monkeypatch.setitem(sys.modules, 'mcp', mcp)
    monkeypatch.setitem(sys.modules, 'mcp.server', server)
    monkeypatch.setitem(sys.modules, 'mcp.server.fastmcp', fastmcp)
    sys.modules.pop('browser_control.service', None)
    module = importlib.import_module('browser_control.service')
    module.controller.transfers = TransferStore(tmp_path / 'api')
    tmp_path.chmod(0o700)
    monkeypatch.setenv('STARS_BROWSER_PASSKEY_DB', str(tmp_path/'credentials.sqlite3'))
    module.manual.privacy.set(False)
    module.manual.intervention.set(False)  # Explicit synthetic session setup.
    monkeypatch.setenv('STARS_BROWSER_UI_SECRET', 's' * 48)
    monkeypatch.setenv('STARS_BROWSER_MCP_TOKEN', 'm' * 48)
    monkeypatch.setenv('STARS_BROWSER_ALLOWED_HOST', 'private.ts.net')
    yield module
    sys.modules.pop('browser_control.service', None)


@pytest.mark.asyncio
async def test_service_upload_download_auth_and_file_scope(service_module):
    from browser_control.security import issue_session
    app = service_module.app
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url='https://private.ts.net') as client:
        assert (await client.get('/api/files')).status_code == 401
        assert (await client.get('/api/live')).status_code == 401
        client.cookies.set('stars_browser_session', issue_session('s' * 48))
        assert (await client.post('/api/files/upload', files={'file': ('doc.txt', b'hello')})).status_code == 403
        res = await client.post('/api/files/upload', files={'file': ('doc.txt', b'hello')},
                                headers={'X-STARS-BROWSER-UI': '1', 'Origin': 'https://private.ts.net'})
        assert res.status_code == 200, res.text
        ident = res.json()['id']
        listing = await client.get('/api/files')
        assert listing.json()[0]['name'] == 'doc.txt'
        assert (await client.get(f'/api/files/{ident}')).status_code == 404  # No download of upload staging
        assert (await client.delete(f'/api/files/{ident}', headers={'X-STARS-BROWSER-UI':'1'})).status_code == 200
        assert (await client.get('/api/files')).json() == []
        assert (await client.get('/api/live?fps=99')).status_code == 400
        assert (await client.get('/api/files', headers={'Host': 'public.example'})).status_code == 421


@pytest.mark.asyncio
async def test_stream_emits_changed_jpeg_frames_suppresses_duplicates_and_releases_gate(service_module):
    calls = 0
    class Request:
        from browser_control.security import issue_session
        cookies = {'stars_browser_session': issue_session('s' * 48)}
        method = 'GET'
        async def is_disconnected(self):
            nonlocal calls
            calls += 1
            return calls > 3
    class Browser:
        async def screenshot(self, fmt):
            assert fmt == 'jpeg'
            return b'\xff\xd8frame' + (b'2' if calls == 3 else b'1') + b'\xff\xd9'

    original = service_module.controller.screenshot
    service_module.controller.screenshot = Browser().screenshot
    try:
        response = await service_module.live_view(Request(), fps=3)
        frames = [frame async for frame in response.body_iterator]
        assert len(frames) == 2
        assert b'frame1' in frames[0] and b'frame2' in frames[1]
        assert calls == 4
        assert all(b'Content-Type: image/jpeg' in chunk and b'--starsframe' in chunk for chunk in frames)
        assert not service_module.stream_gate.locked()
    finally:
        service_module.controller.screenshot = original


@pytest.mark.asyncio
async def test_mcp_transfer_requires_expiring_grant(service_module):
    import base64
    browser = service_module.controller
    tools = service_module.mcp.tools
    with pytest.raises(PermissionError):
        await tools['browser_upload_small']('x.txt', base64.b64encode(b'x').decode())
    browser.allow_mcp_write(300)
    rec = await tools['browser_upload_small']('x.txt', base64.b64encode(b'x').decode())
    assert rec['size'] == 1
    browser.allow_mcp_write(0)
    with pytest.raises(PermissionError):
        await tools['browser_attach_file'](rec['id'])
    with pytest.raises(PermissionError):
        await tools['browser_download_chunk'](rec['id'])


@pytest.mark.asyncio
async def test_mcp_upload_chunks_order_size_and_finalize(tmp_path):
    store = TransferStore(tmp_path)
    rec = await store.begin_upload('../quarterly.csv')
    assert rec['state'] == 'pending'
    await store.append_upload(rec['id'], 0, base64.b64encode(b'first').decode())
    with pytest.raises(ValueError, match='offset'):
        await store.append_upload(rec['id'], 0, base64.b64encode(b'again').decode())
    await store.append_upload(rec['id'], 5, base64.b64encode(b'last').decode())
    done = await store.finish_upload(rec['id'])
    assert done['state'] == 'ready' and done['size'] == 9
    assert (tmp_path / rec['id']).read_bytes() == b'firstlast'
    with pytest.raises(ValueError):
        await store.append_upload(rec['id'], 9, base64.b64encode(b'oops').decode())


@pytest.mark.asyncio
async def test_abandoned_mcp_upload_can_be_cancelled(tmp_path):
    store = TransferStore(tmp_path)
    rec = await store.begin_upload('unused.bin')
    await store.remove(rec['id'])
    assert await store.list() == []
    assert not (tmp_path / rec['id']).exists()


@pytest.mark.asyncio
async def test_new_mcp_chunk_tools_all_grant_gated(service_module):
    browser = service_module.controller
    tools = service_module.mcp.tools
    for name, args in [
        ('browser_upload_begin', ('a.txt',)),
        ('browser_upload_append', ('f' * 32, 0, '')),
        ('browser_upload_finish', ('f' * 32,)),
        ('browser_download_chunk', ('f' * 32,)),
        ('browser_remove_file', ('f' * 32,)),
    ]:
        with pytest.raises(PermissionError):
            await tools[name](*args)
    browser.allow_mcp_write(300)
    record = await tools['browser_upload_begin']('file.txt')
    await tools['browser_upload_append'](record['id'], 0, base64.b64encode(b'data').decode())
    record = await tools['browser_upload_finish'](record['id'])
    assert record['size'] == 4


@pytest.mark.asyncio
async def test_manual_challenge_exchange_and_passkey_enrollment(service_module,monkeypatch,tmp_path):
    import re
    from browser_control import pairing as pairing_module
    from browser_control.passkeys import RECOVERY
    root=tmp_path/"pairing"
    monkeypatch.setattr(pairing_module,"PAIR_ROOT",root)
    monkeypatch.setattr(service_module,"pairing",pairing_module.PairingStore())
    monkeypatch.setenv("STARS_BROWSER_PASSKEY_DB",str(tmp_path/"credentials.db"))
    monkeypatch.setenv("STARS_BROWSER_PUBLIC_ORIGIN","https://private.ts.net")
    headers={"Origin":"https://private.ts.net","X-Stars-Browser-UI":"1"}
    transport=httpx.ASGITransport(app=service_module.app)
    async with httpx.AsyncClient(transport=transport,base_url="https://private.ts.net") as owner, httpx.AsyncClient(transport=transport,base_url="https://private.ts.net") as other:
        res=await owner.post("/pair/request",headers=headers)
        assert res.status_code==303
        pending=await owner.get("/pair/finish")
        assert pending.status_code==200
        code=re.search(r">([0-9A-F]{10})</strong>",pending.text).group(1)
        assert (await other.get("/pair/finish")).status_code==410
        assert (await owner.get("/api/files")).status_code==401
        marker=root/("approved-"+code)
        marker.touch(mode=0o600)
        assert (await other.get("/pair/finish")).status_code==410
        approved=await owner.get("/pair/finish")
        assert approved.status_code==303
        assert not marker.exists()
        assert owner.cookies.get(RECOVERY)
        assert (await owner.get("/")).status_code==200
        assert (await owner.post("/passkeys/register/options",headers=headers)).status_code==200
        assert (await owner.get("/pair/finish")).status_code==410
        assert (await other.get("/api/files")).status_code==401

@pytest.mark.asyncio
async def test_unattended_policy_does_not_authenticate_mcp_or_viewer(service_module,monkeypatch,tmp_path):
    from browser_control import ai_policy
    from browser_control.security import issue_session
    monkeypatch.setenv("STARS_BROWSER_UNATTENDED_AI","1")
    monkeypatch.setenv("STARS_BROWSER_PASSKEY_DB",str(tmp_path/"credentials.db"))
    monkeypatch.setattr(ai_policy,"_runtime_revoked",False)
    ai_policy.set_revoked(False)
    service_module.manual.privacy.set(False)
    service_module.manual.intervention.set(False)
    transport=httpx.ASGITransport(app=service_module.app)
    async with httpx.AsyncClient(transport=transport,base_url="https://private.ts.net") as client:
        assert (await client.get("/api/files")).status_code==401
        assert (await client.post("/mcp/mcp")).status_code==401
        client.cookies.set("stars_browser_session",issue_session("s"*48))
        assert (await client.post("/mcp/mcp")).status_code==401
        assert (await client.get("/api/files")).status_code==200
        client.cookies.clear()
        assert (await client.get("/api/files",headers={"Authorization":"Bearer "+"m"*48})).status_code==401
        service_module.controller.require_mcp_write()


@pytest.mark.asyncio
async def test_download_timeout_cancels_and_removes_partial_copy(tmp_path, monkeypatch):
    from browser_control import transfers
    monkeypatch.setattr(transfers, "DOWNLOAD_TIMEOUT", 0.01)
    store = TransferStore(tmp_path)
    class Download:
        suggested_filename = "slow.bin"
        cancelled = False
        async def save_as(self, path):
            Path(path).write_bytes(b"partial")
            await asyncio.Event().wait()
        async def cancel(self):
            self.cancelled = True
    download = Download()
    await store.add_download(download)
    assert download.cancelled
    assert (await store.list())[0]["state"] == "failed"
    assert list(tmp_path.iterdir()) == []


@pytest.mark.asyncio
async def test_download_digest_and_opt_in_compression(tmp_path):
    import gzip,hashlib,base64
    data=b"synthetic text row\n"*1000
    class Download:
        suggested_filename="fixture.txt"
        async def save_as(self,path):
            from pathlib import Path
            Path(path).write_bytes(data)
    store=TransferStore(tmp_path/"digest")
    await store.add_download(Download())
    row=(await store.list())[0]
    assert row["sha256"]==hashlib.sha256(data).hexdigest()
    plain=await store.read_chunk(row["id"])
    assert plain["encoding"]=="identity" and base64.b64decode(plain["data_base64"])==data
    packed=await store.read_chunk(row["id"],offset=7,compress=True)
    assert packed["encoding"]=="gzip" and gzip.decompress(base64.b64decode(packed["data_base64"]))==data[7:]
    assert packed["chunk_sha256"]==hashlib.sha256(data[7:]).hexdigest()
    assert packed["file_sha256"]==row["sha256"] and packed["next_offset"]==len(data)
    await store.close()


@pytest.mark.asyncio
async def test_interrupted_upload_response_resend_and_finish(tmp_path):
    import hashlib
    store=TransferStore(tmp_path)
    start=await store.begin_upload("fixture.txt")
    ident=start["id"]
    encode=lambda data:base64.b64encode(data).decode()
    first=await store.append_upload(ident,0,encode(b"first"))
    assert first["size"]==5
    assert (await store.append_upload(ident,0,encode(b"first")))["size"]==5
    with pytest.raises(ValueError,match="resend"):
        await store.append_upload(ident,0,encode(b"wrong"))
    with pytest.raises(ValueError,match="offset"):
        await store.append_upload(ident,4,encode(b"overlap"))
    assert (await store.append_upload(ident,5,encode(b"last")))["size"]==9
    final=await store.finish_upload(ident)
    assert final["sha256"]==hashlib.sha256(b"firstlast").hexdigest()
    assert await store.finish_upload(ident)==final
    assert (tmp_path/ident).read_bytes()==b"firstlast"
    await store.close()
    with pytest.raises(ValueError):await store.finish_upload(ident)


@pytest.mark.asyncio
async def test_retired_transfer_store_cannot_accept_late_work(tmp_path):
    store = TransferStore(tmp_path)
    started = asyncio.Event()
    class Fixture:
        suggested_filename = "fixture.txt"
        async def save_as(self, path):
            Path(path).write_bytes(b"fixture")
            started.set()
            await asyncio.Event().wait()
    store.observe_download(Fixture())
    await asyncio.wait_for(started.wait(), timeout=2)
    await store.close()
    assert not store.accepting and not store.tasks and not store.records
    store.observe_download(Fixture())
    assert not store.tasks
    with pytest.raises(ValueError, match="closed"):
        await store.begin_upload("late.txt")
    assert not list(tmp_path.iterdir())
    replacement=TransferStore(tmp_path)
    assert (await replacement.begin_upload("new.txt"))["state"]=="pending"
    await replacement.close()


@pytest.mark.asyncio
async def test_download_task_count_is_bounded(tmp_path):
    from browser_control.transfers import MAX_FILES
    store=TransferStore(tmp_path)
    class Download:
        suggested_filename="fixture.bin"
        async def save_as(self,path):await asyncio.Event().wait()
    for _ in range(MAX_FILES+4):store.observe_download(Download())
    assert len(store.tasks)==MAX_FILES
    await store.close()
    assert not store.tasks and not store.records


@pytest.mark.asyncio
async def test_owner_upload_inspection_requires_ui_and_one_use(service_module, monkeypatch):
    from browser_control.security import issue_session
    from browser_control import upload_inspect
    monkeypatch.setenv("STARS_BROWSER_UPLOAD_INSPECTION", "1")
    browser = service_module.controller
    tools = service_module.mcp.tools
    async def mock_preview(raw):
        assert raw == b"synthetic image fixture"
        return b"\xff\xd8synthetic preview\xff\xd9"
    monkeypatch.setattr(upload_inspect, "preview_image", mock_preview)
    transport = httpx.ASGITransport(app=service_module.app)
    headers = {"X-STARS-BROWSER-UI": "1", "Origin": "https://private.ts.net"}
    async with httpx.AsyncClient(transport=transport, base_url="https://private.ts.net") as client:
        client.cookies.set("stars_browser_session", issue_session("s" * 48))
        res = await client.post("/api/files/upload", files={"file": ("fixture.png", b"synthetic image fixture")}, headers=headers)
        assert res.status_code == 200
        ident = res.json()["id"]
        path = f"/api/files/{ident}/inspection"
        browser.allow_mcp_write(300)
        with pytest.raises(PermissionError):
            await tools["browser_inspect_upload"](ident, output="base64")
        assert (await client.post(path, json={"allow": True})).status_code == 403
        assert (await client.post(path, json={"allow": True}, headers=headers)).status_code == 200
        result = await tools["browser_inspect_upload"](ident, output="base64")
        assert base64.b64decode(result["data_base64"]) == b"\xff\xd8synthetic preview\xff\xd9"
        with pytest.raises(PermissionError):
            await tools["browser_inspect_upload"](ident, output="base64")
        assert (await client.post(path, json={"allow": True}, headers=headers)).status_code == 200
        assert (await client.post("/api/grant", json={"seconds": 300}, headers=headers)).status_code == 200
        with pytest.raises(PermissionError):
            await tools["browser_inspect_upload"](ident, output="base64")
