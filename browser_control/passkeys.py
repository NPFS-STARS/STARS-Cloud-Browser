"""Viewer-only passkeys. Manual recovery remains independent."""
import hashlib
import hmac
import json
import logging
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from webauthn import (generate_registration_options, generate_authentication_options,
    verify_registration_response, verify_authentication_response, options_to_json, base64url_to_bytes)
from webauthn.helpers.structs import (AuthenticatorSelectionCriteria, AuthenticatorAttachment,
    ResidentKeyRequirement, UserVerificationRequirement, PublicKeyCredentialDescriptor)
from .security import require_ui, issue_session

router = APIRouter()
log = logging.getLogger("stars.passkeys")
pending = {}
COOKIE = "stars_passkey_challenge"
RECOVERY = "stars_passkey_recovery"
TTL = 120
STATIC = Path(__file__).parent / "static"
HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"}

def reject(status, reason):
    log.warning("passkey rejected: %s", reason)
    raise HTTPException(status, reason)

def secret():
    return os.environ.get("STARS_BROWSER_UI_SECRET", "")

def origin():
    host = os.environ["STARS_BROWSER_ALLOWED_HOST"].lower()
    value = os.environ.get("STARS_BROWSER_PUBLIC_ORIGIN", "https://" + host + ":10000")
    p = urlsplit(value)
    if p.scheme != "https" or p.hostname != host or p.username or p.password or p.path or p.query or p.fragment:
        raise RuntimeError("Invalid passkey origin")
    return value, host

def check_origin(request):
    expected, _ = origin()
    if request.headers.get("origin") != expected or request.headers.get("host") != expected[8:] or request.headers.get("x-stars-browser-ui") != "1":
        reject(403, "Origin rejected")

@contextmanager
def db():
    path = Path(os.environ.get("STARS_BROWSER_PASSKEY_DB", "/data/passkeys/credentials.sqlite3"))
    if not path.parent.is_dir() or path.parent.is_symlink() or path.parent.stat().st_uid != os.getuid() or path.parent.stat().st_mode & 0o077:
        raise RuntimeError("Passkey store unavailable")
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    os.close(fd)
    if path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077:
        raise RuntimeError("Unsafe credential store permissions")
    conn = sqlite3.connect(path, timeout=5)
    try:
        conn.execute("PRAGMA synchronous=FULL")
        conn.execute("CREATE TABLE IF NOT EXISTS credentials (id BLOB PRIMARY KEY, public_key BLOB NOT NULL, counter INTEGER NOT NULL, tag TEXT UNIQUE NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS used_recovery (digest TEXT PRIMARY KEY, expiry INTEGER NOT NULL)")
        conn.commit()
        with conn:
            yield conn
    finally:
        conn.close()

def active_tag(tag):
    try:
        with db() as conn:
            return conn.execute("SELECT 1 FROM credentials WHERE tag=?", (tag,)).fetchone() is not None
    except (OSError, sqlite3.Error, RuntimeError):
        log.error("Passkey store unavailable during session verification")
        return False

def binding(session):
    return hashlib.sha256(session.encode()).hexdigest()

def recovery_signature(stamp, session):
    return hmac.new(secret().encode(), ("passkey-recovery:" + stamp + ":" + binding(session)).encode(), hashlib.sha256).hexdigest()

def set_recovery_cookie(response, session):
    stamp = str(int(time.time()) + 300)
    response.set_cookie(RECOVERY, stamp + ":" + recovery_signature(stamp, session), secure=True, httponly=True, samesite="strict", max_age=300, path="/passkeys")

def require_recovery(request):
    require_ui(request)
    session = request.cookies.get("stars_browser_session", "")
    if "." in session:
        reject(403, "Manual recovery sign-in required")
    try:
        stamp, sig = request.cookies.get(RECOVERY, "").split(":", 1)
        if not (time.time() < int(stamp) <= time.time() + 301 and hmac.compare_digest(sig, recovery_signature(stamp, request.cookies.get("stars_browser_session", "")))):
            raise ValueError
    except ValueError:
        reject(403, "Fresh manual recovery sign-in required")
    digest = binding(session)
    with db() as conn:
        if conn.execute("SELECT 1 FROM used_recovery WHERE digest=?", (digest,)).fetchone():
            reject(409, "Recovery authorization already consumed")
    return digest, int(stamp)

def consume_recovery(conn, recovery):
    digest, expiry = recovery
    conn.execute("DELETE FROM used_recovery WHERE expiry <= ?", (int(time.time()),))
    if expiry <= time.time():
        reject(403, "Recovery authorization expired")
    try:
        conn.execute("INSERT INTO used_recovery VALUES (?,?)", (digest, expiry))
    except sqlite3.IntegrityError:
        reject(409, "Recovery authorization already consumed")

def start(kind, opts, request):
    now = time.monotonic()
    for token, item in list(pending.items()):
        if item[2] <= now:
            pending.pop(token, None)
    pending.pop(request.cookies.get(COOKIE, ""), None)
    if len(pending) >= 64:
        reject(429, "Too many pending challenges")
    token = secrets.token_urlsafe(32)
    pending[token] = (kind, opts.challenge, now + TTL, binding(request.cookies.get("stars_browser_session", "")) if kind == "register" else "")
    response = JSONResponse(json.loads(options_to_json(opts)), headers=HEADERS)
    response.set_cookie(COOKIE, token, secure=True, httponly=True, samesite="strict", max_age=TTL, path="/passkeys")
    return response

def consume(kind, request):
    item = pending.pop(request.cookies.get(COOKIE, ""), None)
    if item is None:
        reject(400, "Unknown or already consumed challenge")
    actual, challenge, expiry, session = item
    if expiry <= time.monotonic():
        reject(400, "Expired challenge")
    if actual != kind or (kind == "register" and session != binding(request.cookies.get("stars_browser_session", ""))):
        reject(403, "Challenge scope mismatch")
    return challenge

def reject_cross_origin(obj):
    client = json.loads(base64url_to_bytes(obj["response"]["clientDataJSON"]))
    if client.get("crossOrigin", False) is not False or "topOrigin" in client:
        raise ValueError("Cross-origin ceremony")

async def payload(request):
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 32768:
            reject(413, "Response too large")
    try:
        obj = json.loads(raw)
        if not isinstance(obj, dict):
            raise ValueError
        return obj
    except (ValueError, UnicodeError):
        reject(400, "Malformed response")

@router.get("/passkeys/client.js")
def client():
    return FileResponse(STATIC / "passkeys.js", media_type="text/javascript", headers=HEADERS)

@router.get("/passkeys/setup")
def setup(request: Request):
    require_ui(request)
    return HTMLResponse("""<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>STARS passkeys</title></head><body><h2>Device passkeys</h2><p>Enroll or revoke after fresh manual pairing or access-secret sign-in. Device verification stays local.</p><button id="register-passkey">Enroll this device</button><button id="revoke-passkeys">Revoke all passkeys</button><p id="passkey-status" role="status"></p><a href="/">Return to viewer</a> · <a href="/pair">Manual recovery</a><script src="/passkeys/client.js" defer></script></body></html>""", headers=HEADERS)

@router.post("/passkeys/register/options")
async def reg_options(request: Request):
    check_origin(request)
    require_recovery(request)
    _, rp = origin()
    with db() as conn:
        ids = [r[0] for r in conn.execute("SELECT id FROM credentials")]
    if len(ids) >= 16:
        reject(409, "Credential limit reached")
    opts = generate_registration_options(rp_id=rp, rp_name="STARS Cloud Browser",
        user_id=hashlib.sha256(("stars-viewer:" + rp).encode()).digest(), user_name="viewer",
        user_display_name="STARS Viewer", timeout=TTL*1000,
        authenticator_selection=AuthenticatorSelectionCriteria(authenticator_attachment=AuthenticatorAttachment.PLATFORM,
            resident_key=ResidentKeyRequirement.REQUIRED, user_verification=UserVerificationRequirement.REQUIRED),
        exclude_credentials=[PublicKeyCredentialDescriptor(id=x) for x in ids])
    return start("register", opts, request)

@router.post("/passkeys/register/finish")
async def reg_finish(request: Request):
    check_origin(request)
    obj = await payload(request)
    recovery = require_recovery(request)
    challenge = consume("register", request)
    expected, rp = origin()
    try:
        reject_cross_origin(obj)
        result = verify_registration_response(credential=obj, expected_challenge=challenge, expected_rp_id=rp,
            expected_origin=expected, require_user_verification=True)
    except Exception:
        reject(401, "Registration verification failed")
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        consume_recovery(conn, recovery)
        if conn.execute("SELECT COUNT(*) FROM credentials").fetchone()[0] >= 16:
            reject(409, "Credential limit reached")
        try:
            conn.execute("INSERT INTO credentials VALUES (?,?,?,?)", (result.credential_id, result.credential_public_key,
                result.sign_count, secrets.token_hex(16)))
        except sqlite3.IntegrityError:
            reject(409, "Credential already enrolled")
    log.info("passkey enrolled")
    response = JSONResponse({"ok": True}, headers=HEADERS)
    response.delete_cookie(RECOVERY, path="/passkeys", secure=True, httponly=True, samesite="strict")
    return response

@router.post("/passkeys/login/options")
async def login_options(request: Request):
    check_origin(request)
    _, rp = origin()
    with db() as conn:
        if not conn.execute("SELECT 1 FROM credentials LIMIT 1").fetchone():
            reject(404, "No passkey enrolled")
    return start("login", generate_authentication_options(rp_id=rp,
        user_verification=UserVerificationRequirement.REQUIRED, timeout=TTL*1000), request)

@router.post("/passkeys/login/finish")
async def login_finish(request: Request):
    check_origin(request)
    obj = await payload(request)
    challenge = consume("login", request)
    expected, rp = origin()
    try:
        cid = base64url_to_bytes(obj["rawId"])
    except Exception:
        reject(400, "Malformed credential ID")
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT public_key,counter,tag FROM credentials WHERE id=?", (cid,)).fetchone()
        if row is None:
            reject(401, "Unknown or revoked credential")
        try:
            reject_cross_origin(obj)
            result = verify_authentication_response(credential=obj, expected_challenge=challenge,
                expected_rp_id=rp, expected_origin=expected, credential_public_key=row[0],
                credential_current_sign_count=row[1], require_user_verification=True)
            if result.credential_id != cid:
                raise ValueError
        except Exception:
            reject(401, "Assertion verification failed")
        conn.execute("UPDATE credentials SET counter=? WHERE id=?", (result.new_sign_count, cid))
    response = JSONResponse({"ok": True}, headers=HEADERS)
    response.set_cookie("stars_browser_session", issue_session(secret(), credential_tag=row[2]), secure=True,
        httponly=True, samesite="strict", max_age=28800, path="/")
    log.info("passkey login verified")
    return response

@router.post("/passkeys/revoke")
async def revoke(request: Request):
    check_origin(request)
    recovery = require_recovery(request)
    with db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        consume_recovery(conn, recovery)
        conn.execute("DELETE FROM credentials")
    pending.clear()
    response = JSONResponse({"ok": True}, headers=HEADERS)
    response.delete_cookie(RECOVERY, path="/passkeys", secure=True, httponly=True, samesite="strict")
    log.info("all passkeys revoked by recovery-authorized viewer")
    return response
