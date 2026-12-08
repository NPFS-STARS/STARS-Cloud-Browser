"""Bounded diagnostics, explicit shared bookmarks and per-stream frame deduplication."""
from __future__ import annotations
import hashlib
import time
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from .passkeys import db
from .security import normalize_address, validate_target

STARTED = time.monotonic()
MAX_BOOKMARKS = 32


def resource_usage(root: Path = Path("/sys/fs/cgroup")) -> dict:
    """Only fixed numeric container-local cgroup metrics; no host access."""
    result = {}
    for filename in ("memory.current", "memory.max", "pids.current", "pids.max"):
        try:
            raw = (root / filename).read_text().strip()
            result[filename.replace(".", "_")] = int(raw) if raw.isdecimal() else None
        except (OSError, ValueError):
            result[filename.replace(".", "_")] = None
    for prefix in ("memory", "pids"):
        used, limit = result[prefix+"_current"], result[prefix+"_max"]
        result[prefix+"_warning"] = bool(used is not None and limit and used >= limit * 0.85)
        result[prefix+"_pressure"] = ("unknown" if used is None or not limit else
            "critical" if used >= limit*0.95 else "warning" if used >= limit*0.85 else
            "elevated" if used >= limit*0.70 else "normal")
    return result


class FrameDeduplicator:
    """No image retention: compare only digests within one authorized stream."""
    def __init__(self, heartbeat=5):
        self.heartbeat = heartbeat
        self.last_digest = None
        self.last_sent = 0.0

    def should_send(self, picture: bytes, now: float) -> bool:
        digest = hashlib.sha256(picture).digest()
        if digest == self.last_digest and now - self.last_sent < self.heartbeat:
            return False
        self.last_digest = digest
        self.last_sent = now
        return True


def _bookmarks(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS shared_bookmarks (url TEXT PRIMARY KEY, title TEXT NOT NULL)")
    return [{"url": url, "title": title}
            for url, title in conn.execute("SELECT url,title FROM shared_bookmarks ORDER BY title,url LIMIT ?", (MAX_BOOKMARKS,))]


def bookmarks() -> list[dict]:
    with db() as conn:
        return _bookmarks(conn)


def save_bookmark(address: str, title: str) -> list[dict]:
    # Explicit save only. Strip query/fragment to avoid persisting session links.
    url = validate_target(normalize_address(address), resolve=False)
    parsed = urlsplit(url)
    url = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))
    label = " ".join(title.split())[:100] or parsed.hostname
    with db() as conn:
        existing = _bookmarks(conn)
        if len(existing) >= MAX_BOOKMARKS and not any(item["url"] == url for item in existing):
            raise ValueError("Bookmark limit reached; remove one first")
        conn.execute("INSERT INTO shared_bookmarks(url,title) VALUES (?,?) ON CONFLICT(url) DO UPDATE SET title=excluded.title", (url,label))
        return _bookmarks(conn)


def remove_bookmark(url: str) -> list[dict]:
    with db() as conn:
        _bookmarks(conn)
        conn.execute("DELETE FROM shared_bookmarks WHERE url=?", (url,))
        return _bookmarks(conn)


def diagnostics(ready: bool, mode: str, last_mcp: float | None) -> dict:
    now = time.monotonic()
    return {"browser_ready": ready, "render_mode": mode,
            "uptime_seconds": int(now-STARTED),
            "last_authenticated_mcp_seconds": None if last_mcp is None else max(0,int(now-last_mcp)),
            "tunnel_connection": "not_measured_by_browser",
            **resource_usage()}


class OperationMetrics:
    """Fixed-key, bounded process-local counters; no page data or identifiers."""
    KEYS = ("navigate","preview","recovery")
    def __init__(self):
        self.rows = {key: {"count":0,"failures":0,"last_ms":None,"mean_ms":None} for key in self.KEYS}

    def record(self, key, started, success):
        if key not in self.rows:
            raise ValueError("Unknown metric")
        row=self.rows[key]
        elapsed=max(0,min(120000,round((time.monotonic()-started)*1000)))
        row["count"]+=1
        row["failures"]+=int(not success)
        row["last_ms"]=elapsed
        mean=row["mean_ms"]
        row["mean_ms"]=elapsed if mean is None else round(mean*0.875+elapsed*0.125)

    def summary(self):
        return {key:dict(row) for key,row in self.rows.items()}


class MemoryTrend:
    """Bounded process-local cgroup samples; advisory growth, not a leak verdict."""
    def __init__(self):
        from collections import deque
        self.samples=deque(maxlen=120)

    def observe(self, used):
        if type(used) is int and used>=0:
            self.samples.append(used)

    def summary(self):
        values=list(self.samples)
        # Compare means of the earliest/latest 10 samples after at least
        # ten minutes of observations. Browser workload is not normalized.
        growth=None
        if len(values)>=20:
            growth=(sum(values[-10:])-sum(values[:10]))//10
        return {"samples":len(values),"interval_seconds":30,
                "growth_bytes":growth,"growth_warning":growth is not None and growth>=128*1024*1024,
                "scope":"advisory container memory trend, not proof of a leak"}


def release_diagnostics(version):
    from importlib.metadata import version as installed, PackageNotFoundError
    versions={}
    for name in ("mcp","playwright","fastapi","uvicorn","pypdf"):
        try:
            versions[name]=installed(name)
        except PackageNotFoundError:
            versions[name]=None
    return {"application_version":version,"application_contract_revision":2,
            "dependencies":versions,"protocol_negotiation":"installed MCP SDK initialize handshake",
            "qualification":"external artifact evidence required; runtime version alone is not qualification"}
