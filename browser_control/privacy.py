"""Durable human-only privacy latch. No credentials or website data stored."""
import logging
import sqlite3
from .passkeys import db

log = logging.getLogger("stars.privacy")
class PrivacyLatch:
    def __init__(self, table="privacy_mode"):
        if table not in ("privacy_mode", "intervention_mode"):
            raise ValueError("Unknown privacy latch")
        self.table = table
        self.failed = False

    def active(self):
        if self.failed:
            return True
        try:
            with db() as conn:
                conn.execute(f"CREATE TABLE IF NOT EXISTS {self.table} (id INTEGER PRIMARY KEY CHECK(id=1), active INTEGER NOT NULL CHECK(active IN (0,1)))")
                row = conn.execute(f"SELECT active FROM {self.table} WHERE id=1").fetchone()
                # Missing or invalid persisted state is not an authorization to resume AI.
                # A fresh store requires the authenticated owner's explicit secure release.
                return row is None or row[0] != 0
        except (OSError, sqlite3.Error, RuntimeError):
            self.failed = True
            log.error("Privacy state unavailable; AI access denied")
            return True

    def set(self, active):
        try:
            with db() as conn:
                conn.execute(f"CREATE TABLE IF NOT EXISTS {self.table} (id INTEGER PRIMARY KEY CHECK(id=1), active INTEGER NOT NULL CHECK(active IN (0,1)))")
                conn.execute(f"INSERT INTO {self.table} VALUES(1,?) ON CONFLICT(id) DO UPDATE SET active=excluded.active", (int(active),))
            self.failed = False
        except (OSError, sqlite3.Error, RuntimeError):
            self.failed = True
            log.error("Privacy state write failed; AI access denied")
            raise PermissionError("Privacy state unavailable; access remains paused") from None
        log.info("Human-only privacy mode %s", "enabled" if active else "explicitly ended")
