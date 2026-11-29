"""Durable human-only privacy latch. No credentials or website data stored."""
import logging
import sqlite3
from .passkeys import db

log = logging.getLogger("stars.privacy")
class PrivacyLatch:
    def __init__(self):
        self.failed = False

    def active(self):
        if self.failed:
            return True
        try:
            with db() as conn:
                conn.execute("CREATE TABLE IF NOT EXISTS privacy_mode (id INTEGER PRIMARY KEY CHECK(id=1), active INTEGER NOT NULL CHECK(active IN (0,1)))")
                row = conn.execute("SELECT active FROM privacy_mode WHERE id=1").fetchone()
                return row is not None and row[0] == 1
        except (OSError, sqlite3.Error, RuntimeError):
            self.failed = True
            log.error("Privacy state unavailable; AI access denied")
            return True

    def set(self, active):
        try:
            with db() as conn:
                conn.execute("CREATE TABLE IF NOT EXISTS privacy_mode (id INTEGER PRIMARY KEY CHECK(id=1), active INTEGER NOT NULL CHECK(active IN (0,1)))")
                conn.execute("INSERT INTO privacy_mode VALUES(1,?) ON CONFLICT(id) DO UPDATE SET active=excluded.active", (int(active),))
            self.failed = False
        except (OSError, sqlite3.Error, RuntimeError):
            self.failed = True
            log.error("Privacy state write failed; AI access denied")
            raise PermissionError("Privacy state unavailable; access remains paused") from None
        log.info("Human-only privacy mode %s", "enabled" if active else "explicitly ended")
