"""Offline-tested external OAuth authorization transaction primitive.

Not a login relay. Does not import browser cookies, handle Google credentials,
exchange tokens, or expose any route. A registered external-browser OAuth client
and independently reviewed callback/token custody are required before integration.
"""
import base64
import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass, field
from urllib.parse import urlencode, urlsplit

GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
SCOPES = frozenset({
    "https://www.googleapis.com/auth/drive.metadata.readonly",
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/gmail.readonly",
})

@dataclass(frozen=True)
class Pending:
    owner: bytes = field(repr=False)
    verifier: str = field(repr=False)
    expires: float
    redirect: str
    scopes: tuple

class ExternalOAuth:
    TTL = 300
    LIMIT = 8

    def __init__(self, client_id, redirect_uri):
        p = urlsplit(redirect_uri)
        if (not client_id or p.scheme != "https" or not p.hostname or
            p.username or p.password or p.query or p.fragment or not p.path.startswith("/") or
            p.hostname.endswith(".ts.net") or p.port not in (None,443)):
            raise ValueError("Registered HTTPS OAuth callback required")
        self.client_id = client_id
        self.redirect = redirect_uri
        self.pending = {}

    def begin(self, session, scopes):
        if not session or not scopes or isinstance(scopes, str) or not set(scopes) <= SCOPES:
            raise ValueError("Explicit supported read-only scopes required")
        now = time.monotonic()
        self.pending = {k:v for k,v in self.pending.items() if v.expires > now}
        if len(self.pending) >= self.LIMIT:
            raise ValueError("Too many pending authorizations")
        state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        requested = tuple(sorted(set(scopes)))
        self.pending[state] = Pending(hashlib.sha256(session.encode()).digest(), verifier, now+self.TTL, self.redirect, requested)
        params = {"client_id":self.client_id,"redirect_uri":self.redirect,"response_type":"code",
                  "scope":" ".join(requested),"state":state,"code_challenge":challenge,
                  "code_challenge_method":"S256","access_type":"online"}
        return GOOGLE_AUTH+"?"+urlencode(params)

    def consume(self, session, state, redirect_uri):
        if not session or not state:
            raise ValueError("Authorization transaction unavailable")
        record = self.pending.get(state)
        if (record is None or record.expires <= time.monotonic() or redirect_uri != self.redirect or
            not hmac.compare_digest(record.owner, hashlib.sha256(session.encode()).digest())):
            raise ValueError("Authorization transaction unavailable")
        del self.pending[state]
        return record
