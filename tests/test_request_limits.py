"""Exercise bounded request handling before application-level parsing."""
import asyncio

import httpx
import pytest
from fastapi import FastAPI, Request

from browser_control import request_limits


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(request_limits, "DEFAULT_BODY_BYTES", 32)
    monkeypatch.setattr(request_limits, "UPLOAD_BODY_BYTES", 64)
    app = FastAPI()
    app.add_middleware(request_limits.BoundedRequestBody)

    @app.post("/data")
    @app.post("/api/files/upload")
    async def data(request: Request):
        return {"size": len(await request.body())}

    @app.get("/health")
    async def health():
        return {"ok": True}

    return app


@pytest.mark.asyncio
async def test_declared_and_streamed_body_limits(app):
    async def chunks():
        yield b"a" * 20
        yield b"b" * 13

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.post("/data", content=b"x" * 32)).json() == {"size": 32}
        assert (await client.post("/data", content=b"x" * 33)).status_code == 413
        assert (await client.post("/data", content=chunks())).status_code == 413
        assert (await client.post("/api/files/upload", content=b"x" * 64)).json() == {"size": 64}
        assert (await client.post("/api/files/upload", content=b"x" * 65)).status_code == 413
        assert (await client.get("/health")).json() == {"ok": True}


@pytest.mark.asyncio
async def test_concurrent_body_capacity_and_recovery(app, monkeypatch):
    monkeypatch.setattr(request_limits, "MAX_BODY_REQUESTS", 1)
    started = asyncio.Event()
    release = asyncio.Event()

    async def slow():
        started.set()
        await release.wait()
        yield b"ok"

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        task = asyncio.create_task(client.post("/data", content=slow()))
        try:
            await asyncio.wait_for(started.wait(), timeout=2)
            assert (await client.post("/data", content=b"x")).status_code == 503
            assert (await client.get("/health")).status_code == 200
        finally:
            release.set()
            assert (await task).status_code == 200
        assert (await client.post("/data", content=b"x")).status_code == 200
