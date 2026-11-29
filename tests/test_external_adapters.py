import asyncio
import json
import struct
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs,urlsplit
import pytest
import httpx
from browser_control.external_oauth import ExternalOAuth
from browser_control.google_api import GoogleReadOnly, AccessGrant

DRIVE="https://www.googleapis.com/auth/drive.metadata.readonly"

@pytest.mark.asyncio
async def test_scoped_google_exchange_and_api_mock():
    tx=ExternalOAuth("test-client","https://example.org/callback")
    url=tx.begin("owner",[DRIVE])
    state=parse_qs(urlsplit(url).query)["state"][0]
    record=tx.consume("owner",state,tx.redirect)
    assert record.verifier not in repr(record)
    async def provider(req):
        if req.url.host=="oauth2.googleapis.com":
            assert req.url.path=="/token" and req.method=="POST"
            data=parse_qs(req.content.decode())
            assert data["code_verifier"]==[record.verifier]
            assert data["redirect_uri"]==[tx.redirect]
            return httpx.Response(200,json={"access_token":"synthetic-token","token_type":"Bearer","expires_in":3600,"scope":DRIVE})
        assert req.url.host=="www.googleapis.com" and req.url.path=="/drive/v3/files"
        assert req.headers["Authorization"]=="Bearer synthetic-token"
        assert req.method=="GET"
        return httpx.Response(200,json={"files":[{"id":"test","name":"fixture"}]})
    api=GoogleReadOnly(httpx.MockTransport(provider))
    grant=await api.exchange("test-client","synthetic-secret","synthetic-code",record)
    assert "synthetic-token" not in repr(grant)
    assert (await api.read(grant,"drive_metadata"))["files"][0]["id"]=="test"
    with pytest.raises(PermissionError):
        await api.read(grant,"gmail_labels")
    with pytest.raises(ValueError):
        await api.read(grant,"https://example.org")
    with pytest.raises(PermissionError):
        await api.read(AccessGrant("test",grant.scopes,time.monotonic()-1),"drive_metadata")

@pytest.mark.asyncio
async def test_provider_redirect_and_scope_escalation_denied():
    tx=ExternalOAuth("test","https://example.org/callback")
    state=parse_qs(urlsplit(tx.begin("owner",[DRIVE])).query)["state"][0]
    record=tx.consume("owner",state,tx.redirect)
    api=GoogleReadOnly(httpx.MockTransport(lambda req:httpx.Response(302,headers={"Location":"https://example.org"})))
    with pytest.raises(ValueError):
        await api.exchange("test","synthetic-secret","code",record)
    api=GoogleReadOnly(httpx.MockTransport(lambda req:httpx.Response(200,json={"access_token":"test","token_type":"Bearer","expires_in":3600,"scope":"https://www.googleapis.com/auth/drive"})))
    with pytest.raises(ValueError,match="Unexpected provider scopes"):
        await api.exchange("test","synthetic-secret","code",record)

def test_native_preview_framing_and_no_remote_connection():
    host=Path(__file__).parents[1]/"extensions/native_host.py"
    def invoke(message):
        payload=json.dumps(message).encode()
        result=subprocess.run([sys.executable,str(host)],input=struct.pack("=I",len(payload))+payload,capture_output=True,check=True,timeout=5)
        length=struct.unpack("=I",result.stdout[:4])[0]
        assert len(result.stdout)==4+length
        return json.loads(result.stdout[4:])
    assert invoke({"op":"preview","origin":"https://example.org"})=={"accepted":True,"connected":False,"origin":"https://example.org"}
    for message in [{"op":"click","origin":"https://example.org"},{"op":"preview","origin":"https://example.org/private"},{"op":"preview","origin":"https://user@example.org"},{"op":"preview","origin":"https://example.org","token":"never"}]:
        assert invoke(message)=={"accepted":False,"connected":False}
    assert not subprocess.run([sys.executable,str(host)],input=struct.pack("=I",4097),capture_output=True,check=True,timeout=5).stdout
