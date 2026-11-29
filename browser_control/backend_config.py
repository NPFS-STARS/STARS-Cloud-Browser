"""Operator-selected backend and exact-origin network containment.

Graphical rendering is for UI compatibility, not authentication-policy bypass.
An isolated deployment must use its own profile volume and exact HTTPS origins.
"""
import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit
from .security import UnsafeURL

def https_origin(value):
    try:
        p = urlsplit(value)
        port = p.port
        if p.scheme != "https" or not p.hostname or p.username or p.password or port not in (None, 443):
            raise ValueError
        if p.hostname.endswith(".") or not re.fullmatch(r"[a-z0-9.-]+", p.hostname):
            raise ValueError
        return "https://" + p.hostname
    except (ValueError, TypeError):
        raise UnsafeURL("Only exact public HTTPS origins are supported") from None

@dataclass(frozen=True)
class BackendConfig:
    profile: Path
    graphical: bool
    origins: frozenset
    isolated: bool
    human_only: bool = False

    @classmethod
    def from_environment(cls):
        mode = os.environ.get("STARS_BROWSER_RENDER_MODE", "headless")
        role = os.environ.get("STARS_BROWSER_PROFILE_ROLE", "shared")
        if mode not in ("headless", "graphical") or role not in ("shared", "isolated", "human"):
            raise RuntimeError("Invalid browser backend configuration")
        profile = Path(os.environ.get("STARS_BROWSER_PROFILE", "/data/profile"))
        if not profile.is_absolute() or profile.is_symlink():
            raise RuntimeError("Invalid profile path")
        if mode == "graphical" and not re.fullmatch(r":\d+(?:\.\d+)?", os.environ.get("DISPLAY", "")):
            raise RuntimeError("Graphical backend requires a local X display")
        origins = set()
        for raw in os.environ.get("STARS_BROWSER_ALLOWED_ORIGINS", "").split(","):
            raw = raw.strip()
            if not raw:
                continue
            if raw != https_origin(raw):
                raise RuntimeError("Allowed origins must be canonical HTTPS origins without paths")
            origins.add(raw)
        if role in ("isolated", "human") and not origins:
            raise RuntimeError("Isolated profile requires an explicit origin allowlist")
        return cls(profile, mode == "graphical", frozenset(origins), role != "shared", role == "human")

    def check_url(self, url):
        if self.origins and https_origin(url) not in self.origins:
            raise UnsafeURL("Destination outside operator-approved origin allowlist")
