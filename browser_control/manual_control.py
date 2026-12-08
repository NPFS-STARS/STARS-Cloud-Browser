"""Exclusive, durable human handoff for the shared AI browser."""
import asyncio
import hashlib
import hmac
import time
from functools import wraps

class ManualControl:
    TTL = 90

    def __init__(self, privacy=None, intervention=None):
        self.lock = asyncio.Lock()
        self.owner = None
        self.until = 0.0
        self.epoch = 0
        self.privacy = privacy
        self.intervention = intervention
        # In-memory fallback is for isolated unit tests; production supplies a durable latch.
        self._pending = False

    def secure_private(self):
        return self.privacy is not None and self.privacy.active()

    def intervention_active(self):
        return self.intervention.active() if self.intervention is not None else self._pending

    def _set_intervention(self, active):
        if self.intervention is not None:
            self.intervention.set(active)
        else:
            self._pending = active

    def private(self):
        return self.secure_private() or self.intervention_active()

    def _digest(self, session):
        return hashlib.sha256(session.encode()).digest()

    def active(self):
        return self.owner is not None and time.monotonic() < self.until

    def owns(self, session):
        return self.active() and hmac.compare_digest(self.owner, self._digest(session))

    def control_state(self):
        # Safe for MCP during privacy: no URL, page, title, files, session, identity or input.
        return {"ai_paused": self.private() or self.active(),
                "human_intervention_requested": self.intervention_active() and not self.secure_private(),
                "manual_active": self.active()}

    def pause_for_recovery_locked(self):
        """Caller owns manual.lock; durable intervention before recovery."""
        if not self.lock.locked():
            raise RuntimeError("Recovery requires the manual lock")
        self._set_intervention(True)
        self.owner = None
        self.until = 0.0
        self.epoch += 1

    async def request_human(self):
        async with self.lock:
            if not self.private() and not self.active():
                self._set_intervention(True)
                self.epoch += 1
            return self.control_state()

    async def change(self, session, action, scrub=None, authorize=None):
        if not session or action not in ("take", "renew", "release", "secure_take", "secure_release"):
            raise ValueError("Invalid manual control request")
        async with self.lock:
            if authorize is not None:
                authorize()
            if self.active() and not self.owns(session):
                raise PermissionError("Another viewer holds manual control")
            secure = self.secure_private()
            if action in ("renew", "release", "secure_release") and not self.owns(session):
                raise PermissionError("Manual control expired; take control again")
            if action == "take":
                if secure:
                    raise PermissionError("Privacy mode remains active; choose Secure sign-in")
                self._set_intervention(True)
            if action == "release":
                if secure:
                    raise PermissionError("Privacy mode requires explicit secure release")
                if not self.intervention_active():
                    raise PermissionError("No intervention to release")
                if authorize is not None:
                    authorize()
                # Explicit owner-approved continuation of a non-sensitive, permitted task.
                self._set_intervention(False)
            if action == "secure_take":
                if self.privacy is None:
                    raise PermissionError("Privacy mode unavailable")
                self.privacy.set(True)
            if action == "secure_release":
                if not secure or scrub is None:
                    raise PermissionError("Reacquire secure control before ending privacy")
                await scrub()
                if authorize is not None:
                    authorize()
                # Keep the stronger latch set until both cleanup and intervention reset succeed.
                self._set_intervention(False)
                self.privacy.set(False)
            if action in ("release", "secure_release"):
                self.owner = None
                self.until = 0.0
            else:
                self.owner = self._digest(session)
                self.until = time.monotonic() + self.TTL
            self.epoch += 1
            return self.status(session)

    def status(self, session=""):
        return {"manual_active": self.active(), "manual_owned": self.owns(session),
                "manual_remaining": max(0, int(self.until-time.monotonic())) if self.active() else 0,
                "privacy_active": self.private(), "secure_active": self.secure_private(),
                "intervention_active": self.intervention_active()}

    def check_viewer(self, session):
        if (self.private() or self.active()) and not self.owns(session):
            raise PermissionError("Human control is private; take control to continue")

    def _guard(self, fn, mutation):
        @wraps(fn)
        async def guarded(*args, **kwargs):
            if self.private() or self.active():
                raise PermissionError("Human-only privacy mode; AI access paused")
            async with self.lock:
                if self.private() or self.active():
                    raise PermissionError("Human-only privacy mode; AI access paused")
                return await fn(*args, **kwargs)
        return guarded

    def mcp_mutation(self, fn):
        return self._guard(fn, True)

    def mcp_read(self, fn):
        return self._guard(fn, False)
