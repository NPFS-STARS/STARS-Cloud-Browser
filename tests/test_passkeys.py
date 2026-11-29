"""Passkey trust-boundary regression tests; no live credentials or browser required."""
import os
import base64
import hashlib
import json
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from fastapi import HTTPException, FastAPI, Request
from fastapi.testclient import TestClient
from fastapi.responses import JSONResponse
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import hashes
import cbor2
from browser_control import passkeys as p
from browser_control.security import issue_session, verify_session

class PasskeyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"STARS_BROWSER_PASSKEY_DB": self.tmp.name+"/keys.db",
            "STARS_BROWSER_UI_SECRET":"test-only-"+"x"*50,
            "STARS_BROWSER_ALLOWED_HOST":"test.example.ts.net",
            "STARS_BROWSER_PUBLIC_ORIGIN":"https://test.example.ts.net:10000"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.addCleanup(self.tmp.cleanup)
        p.pending.clear()
        self.addCleanup(p.pending.clear)

    def request(self, cookies=None, headers=None):
        return SimpleNamespace(cookies=cookies or {}, headers=headers or {}, method="POST")

    def test_exact_origin(self):
        good={"origin":"https://test.example.ts.net:10000","host":"test.example.ts.net:10000","x-stars-browser-ui":"1"}
        p.check_origin(self.request(headers=good))
        for field,value in (("origin","https://wrong.example"),("host","localhost"),("x-stars-browser-ui","0")):
            with self.subTest(field=field), self.assertRaises(HTTPException):
                p.check_origin(self.request(headers={**good,field:value}))

    def test_duplicate_consumption(self):
        p.pending["token"]=("login",b"nonce",time.monotonic()+60,"")
        req=self.request({p.COOKIE:"token"})
        self.assertEqual(p.consume("login",req),b"nonce")
        with self.assertRaisesRegex(HTTPException,"already consumed"):
            p.consume("login",req)

    def test_expired_challenge(self):
        p.pending["token"]=("login",b"nonce",time.monotonic()-1,"")
        with self.assertRaisesRegex(HTTPException,"Expired"):
            p.consume("login",self.request({p.COOKIE:"token"}))
        self.assertNotIn("token",p.pending)

    def test_registration_bound_to_recovery_session(self):
        p.pending["token"]=("register",b"nonce",time.monotonic()+60,p.binding("original"))
        with self.assertRaisesRegex(HTTPException,"scope mismatch"):
            p.consume("register",self.request({p.COOKIE:"token","stars_browser_session":"other"}))

    def test_persistent_store_and_revocation(self):
        with p.db() as conn:
            conn.execute("INSERT INTO credentials VALUES (?,?,?,?)",(b"id",b"key",0,"tag"))
        self.assertTrue(p.active_tag("tag"))
        session=issue_session(p.secret(),credential_tag="tag")
        manual=issue_session(p.secret())
        self.assertTrue(verify_session(session,p.secret()))
        with p.db() as conn:
            conn.execute("DELETE FROM credentials")
        self.assertFalse(verify_session(session,p.secret()))
        self.assertTrue(verify_session(manual,p.secret()))

    def test_recovery_consumption_persistent(self):
        session=issue_session(p.secret())
        stamp=str(int(time.time())+240)
        req=self.request({"stars_browser_session":session,p.RECOVERY:stamp+":"+p.recovery_signature(stamp,session)},
          {"x-stars-browser-ui":"1","origin":"https://test.example.ts.net:10000","host":"test.example.ts.net:10000"})
        recovery=p.require_recovery(req)
        with p.db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            p.consume_recovery(conn,recovery)
        with self.assertRaisesRegex(HTTPException,"already consumed"):
            p.require_recovery(req)

    def test_real_webauthn_signed_ceremony(self):
        app=FastAPI()
        app.include_router(p.router)
        base="https://test.example.ts.net:10000"
        headers={"Origin":base,"X-Stars-Browser-UI":"1"}
        @app.get("/test-session")
        def test_session():
            response=JSONResponse({"ok":True})
            session=issue_session(p.secret())
            response.set_cookie("stars_browser_session",session,secure=True,httponly=True)
            p.set_recovery_cookie(response,session)
            return response
        @app.get("/test-protected")
        def protected(request: Request):
            from browser_control.security import require_ui
            require_ui(request)
            return {"ok":True}
        def enc(value):
            return base64.urlsafe_b64encode(value).rstrip(b"=").decode()
        def client_data(kind,challenge,origin=base,cross=False):
            return json.dumps({"type":kind,"challenge":challenge,"origin":origin,"crossOrigin":cross},separators=(",",":")).encode()
        key=ec.generate_private_key(ec.SECP256R1())
        nums=key.public_key().public_numbers()
        cose=cbor2.dumps({1:2,3:-7,-1:1,-2:nums.x.to_bytes(32,"big"),-3:nums.y.to_bytes(32,"big")})
        cid=os.urandom(32)
        rp_hash=hashlib.sha256(b"test.example.ts.net").digest()
        common={"id":enc(cid),"rawId":enc(cid),"type":"public-key","clientExtensionResults":{}}
        with TestClient(app,base_url=base) as client:
            self.assertEqual(client.post("/passkeys/register/options",headers=headers).status_code,401)
            self.assertEqual(client.post("/passkeys/login/options",headers=headers).status_code,404)
            client.get("/test-session")
            options=client.post("/passkeys/register/options",headers=headers)
            self.assertEqual(options.status_code,200,options.text)
            data=client_data("webauthn.create",options.json()["challenge"])
            authdata=rp_hash+bytes([0x45])+(0).to_bytes(4,"big")+bytes(16)+len(cid).to_bytes(2,"big")+cid+cose
            att=cbor2.dumps({"fmt":"none","attStmt":{},"authData":authdata})
            registration={**common,"response":{"clientDataJSON":enc(data),"attestationObject":enc(att),"transports":["internal"]}}
            result=client.post("/passkeys/register/finish",headers=headers,json=registration)
            self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(client.post("/passkeys/register/options",headers=headers).status_code,403)
            client.cookies.clear()
            def assertion(counter,flags=5,wrong_origin=False,cross=False,bad_sig=False):
                options=client.post("/passkeys/login/options",headers=headers)
                self.assertEqual(options.status_code,200,options.text)
                data=client_data("webauthn.get",options.json()["challenge"],"https://wrong.example" if wrong_origin else base,cross)
                auth=rp_hash+bytes([flags])+counter.to_bytes(4,"big")
                signature=key.sign(auth+hashlib.sha256(data).digest(),ec.ECDSA(hashes.SHA256()))
                if bad_sig: signature=signature[:-1]+bytes([signature[-1]^1])
                return {**common,"response":{"clientDataJSON":enc(data),"authenticatorData":enc(auth),"signature":enc(signature),"userHandle":None}}
            for kwargs in ({"flags":1},{"wrong_origin":True},{"cross":True},{"bad_sig":True}):
                self.assertEqual(client.post("/passkeys/login/finish",headers=headers,json=assertion(1,**kwargs)).status_code,401)
                self.assertEqual(client.get("/test-protected").status_code,401)
            valid=assertion(1)
            result=client.post("/passkeys/login/finish",headers=headers,json=valid)
            self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(client.get("/test-protected").status_code,200)
            self.assertEqual(client.post("/passkeys/login/finish",headers=headers,json=valid).status_code,400)
            self.assertEqual(client.post("/passkeys/login/finish",headers=headers,json=assertion(1)).status_code,401)
            passkey_session=client.cookies.get("stars_browser_session")
            self.assertEqual(client.post("/passkeys/revoke",headers=headers).status_code,403)
            client.cookies.clear()
            client.get("/test-session")
            self.assertEqual(client.post("/passkeys/revoke",headers=headers).status_code,200)
            client.cookies.clear()
            client.cookies.set("stars_browser_session",passkey_session)
            self.assertEqual(client.get("/test-protected").status_code,401)
            self.assertEqual(client.post("/passkeys/login/options",headers=headers).status_code,404)

    def test_no_recovery_cookie_denied(self):
        req=self.request({"stars_browser_session":issue_session(p.secret())},
          {"x-stars-browser-ui":"1","origin":"https://test.example.ts.net:10000","host":"test.example.ts.net:10000"})
        with self.assertRaisesRegex(HTTPException,"Fresh manual"):
            p.require_recovery(req)

if __name__ == "__main__":
    unittest.main()
