"""Session-bound manual control lease; serializes MCP mutations and handoff."""
import asyncio
import hashlib
import hmac
import time
from functools import wraps

class ManualControl:
    TTL = 90
    def __init__(self):
        self.lock = asyncio.Lock()
        self.owner = None
        self.until = 0.0

    def _digest(self, session):
        return hashlib.sha256(session.encode()).digest()

    def active(self):
        return self.owner is not None and time.monotonic() < self.until

    def owns(self, session):
        return self.active() and hmac.compare_digest(self.owner, self._digest(session))

    async def change(self, session, action):
        if not session or action not in ("take", "renew", "release"):
            raise ValueError("Invalid manual control request")
        async with self.lock:
            if self.active() and not self.owns(session):
                raise PermissionError("Another viewer holds manual control")
            if action == "renew" and not self.owns(session):
                raise PermissionError("Manual control expired; take control again")
            if action == "release":
                self.owner = None
                self.until = 0.0
            else:
                self.owner = self._digest(session)
                self.until = time.monotonic() + self.TTL
            return self.status(session)

    def status(self, session=""):
        return {"manual_active": self.active(), "manual_owned": self.owns(session),
                "manual_remaining": max(0, int(self.until-time.monotonic())) if self.active() else 0}

    def mcp_mutation(self, fn):
        @wraps(fn)
        async def guarded(*args, **kwargs):
            if self.active():
                raise PermissionError("Manual viewer has control; wait for release")
            async with self.lock:
                if self.active():
                    raise PermissionError("Manual viewer has control; wait for release")
                return await fn(*args, **kwargs)
        return guarded
