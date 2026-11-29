"""Explicit operator-configured unattended MCP access; fail closed on state errors."""
import logging
import os
import sqlite3

from .passkeys import db

log = logging.getLogger("stars.ai_policy")
_runtime_revoked = False

def configured():
    return os.environ.get("STARS_BROWSER_UNATTENDED_AI", "0") == "1"

def unattended():
    if not configured() or _runtime_revoked:
        return False
    try:
        with db() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS ai_policy (id INTEGER PRIMARY KEY CHECK(id=1), revoked INTEGER NOT NULL CHECK(revoked IN (0,1)))")
            row = conn.execute("SELECT revoked FROM ai_policy WHERE id=1").fetchone()
            return row is not None and row[0] == 0
    except (OSError, sqlite3.Error, RuntimeError):
        log.error("Unattended AI denied: policy store unavailable")
        return False

def set_revoked(revoked):
    global _runtime_revoked
    if revoked:
        _runtime_revoked = True
    if not configured():
        if not revoked:
            raise ValueError("Unattended AI is not enabled by the VPS operator")
        return
    with db() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS ai_policy (id INTEGER PRIMARY KEY CHECK(id=1), revoked INTEGER NOT NULL CHECK(revoked IN (0,1)))")
        conn.execute("INSERT INTO ai_policy VALUES (1,?) ON CONFLICT(id) DO UPDATE SET revoked=excluded.revoked", (int(revoked),))
    _runtime_revoked = revoked
    log.warning("Owner %s unattended MCP browser access", "revoked" if revoked else "enabled")
