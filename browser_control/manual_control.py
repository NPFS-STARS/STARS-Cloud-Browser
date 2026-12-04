"""Session-bound manual lease and persistent human-only privacy boundary."""
import asyncio
import hashlib
import hmac
import time
from functools import wraps

class ManualControl:
    TTL = 90
    def __init__(self, privacy=None):
        self.lock = asyncio.Lock()
        self.owner = None
        self.until = 0.0
        self.privacy = privacy

    def private(self):
        return self.privacy is not None and self.privacy.active()

    def _digest(self, session):
        return hashlib.sha256(session.encode()).digest()

    def active(self):
        return self.owner is not None and time.monotonic() < self.until

    def owns(self, session):
        return self.active() and hmac.compare_digest(self.owner, self._digest(session))

    async def change(self, session, action, scrub=None, authorize=None):
        if not session or action not in ("take", "renew", "release", "secure_take", "secure_release"):
            raise ValueError("Invalid manual control request")
        async with self.lock:
            if authorize is not None:
                authorize()
            if self.active() and not self.owns(session):
                raise PermissionError("Another viewer holds manual control")
            private = self.private()
            if action == "renew" and not self.owns(session):
                raise PermissionError("Manual control expired; take control again")
            if action == "take" and private:
                raise PermissionError("Privacy mode remains active; choose Secure sign-in")
            if action == "release" and private:
                raise PermissionError("Privacy mode requires explicit secure release")
            if action == "secure_take":
                if self.privacy is None:
                    raise PermissionError("Privacy mode unavailable")
                self.privacy.set(True)
            if action == "secure_release":
                if not private or not self.owns(session) or scrub is None:
                    raise PermissionError("Reacquire secure control before ending privacy")
                # Do not expose the sensitive page on handoff. Keep cookies;
                # close every tab and create one neutral blank tab first.
                await scrub()
                if authorize is not None:
                    authorize()
                self.privacy.set(False)
            if action in ("release", "secure_release"):
                self.owner = None
                self.until = 0.0
            else:
                self.owner = self._digest(session)
                self.until = time.monotonic() + self.TTL
            return self.status(session)

    def status(self, session=""):
        state = {"manual_active": self.active(), "manual_owned": self.owns(session),
                "manual_remaining": max(0, int(self.until-time.monotonic())) if self.active() else 0}
        if self.privacy is not None:
            state["privacy_active"] = self.private()
        return state

    def check_viewer(self, session):
        if self.private() and not self.owns(session):
            raise PermissionError("Secure sign-in is private; reacquire secure control")

    def _guard(self, fn, mutation):
        @wraps(fn)
        async def guarded(*args, **kwargs):
            if self.private():
                raise PermissionError("Human-only privacy mode; AI access paused")
            if mutation and self.active():
                raise PermissionError("Manual viewer has control; wait for release")
            async with self.lock:
                if self.private():
                    raise PermissionError("Human-only privacy mode; AI access paused")
                if mutation and self.active():
                    raise PermissionError("Manual viewer has control; wait for release")
                return await fn(*args, **kwargs)
        return guarded

    def mcp_mutation(self, fn):
        return self._guard(fn, True)

    def mcp_read(self, fn):
        return self._guard(fn, False)
