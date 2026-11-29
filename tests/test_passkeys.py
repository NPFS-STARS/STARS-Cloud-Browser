"""Passkey trust-boundary regression tests; no live credentials or browser required."""
import os
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from fastapi import HTTPException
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

    def test_no_recovery_cookie_denied(self):
        req=self.request({"stars_browser_session":issue_session(p.secret())},
          {"x-stars-browser-ui":"1","origin":"https://test.example.ts.net:10000","host":"test.example.ts.net:10000"})
        with self.assertRaisesRegex(HTTPException,"Fresh manual"):
            p.require_recovery(req)

if __name__ == "__main__":
    unittest.main()
