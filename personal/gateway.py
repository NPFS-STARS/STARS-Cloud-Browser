"""Dedicated human viewer; no browser profile, MCP, or automation API."""
import os
import re
import signal
import subprocess
import time
from pathlib import Path
from urllib.parse import urlsplit

AUTH = Path("/run/secrets/personal_auth")
SOCKET = Path("/run/stars-personal/rfb.sock")

def validate_origin(value):
    # HTTP is permitted solely for an SSH-forwarded offline staging viewer.
    if value in ("http://127.0.0.1:8812", "http://127.0.0.1:8813"):
        return value.split("://", 1)[1]
    p = urlsplit(value)
    if (p.scheme != "https" or p.username or p.password or p.path or p.query or p.fragment
            or not re.fullmatch(r"[a-z0-9.-]+\.ts\.net", p.hostname or "")
            or p.port not in (None, 443, 10001, 10002) or value != "https://" + p.netloc):
        raise ValueError("Require an exact Tailnet HTTPS origin or the offline loopback origin")
    if p.netloc not in (p.hostname, p.hostname + ":443", p.hostname + ":10001", p.hostname + ":10002"):
        raise ValueError("Invalid canonical host")
    return p.netloc

def validate_auth(text):
    # One independently provisioned bcrypt credential. No default secret.
    lines = text.splitlines()
    if len(lines) != 1 or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}:\$2[aby]\$(1[2-5])\$[./A-Za-z0-9]{53}", lines[0]):
        raise ValueError("Require one bcrypt htpasswd entry, cost 12-15")

def main():
    origin = os.environ["STARS_PERSONAL_ORIGIN"]
    host = validate_origin(origin)
    validate_auth(AUTH.read_text(encoding="utf-8"))
    template = Path("/opt/stars-personal/nginx.conf.in").read_text()
    conf = Path("/tmp/stars-nginx.conf")
    ingress = os.environ.get("STARS_PERSONAL_UNIX_INGRESS", "0")
    if ingress not in ("0", "1"):
        raise ValueError("Invalid ingress mode")
    listener = ""
    if ingress == "1":
        directory = Path("/run/stars-personal-ingress")
        if not directory.is_dir() or directory.is_symlink() or directory.stat().st_uid != os.getuid() or directory.stat().st_mode & 0o077:
            raise RuntimeError("Unsafe dedicated ingress directory")
        if (directory / "http.sock").exists():
            raise RuntimeError("Existing ingress socket; stop and review ownership before cleanup")
        listener = "listen unix:/run/stars-personal-ingress/http.sock;"
    conf.write_text(template.replace("@ORIGIN@", origin).replace("@HOST@", host).replace("@UNIX_LISTENER@", listener))
    for _ in range(100):
        if SOCKET.is_socket():
            break
        time.sleep(.2)
    else:
        raise RuntimeError("Desktop socket did not become ready")
    subprocess.run(["nginx", "-t", "-c", str(conf)], check=True)
    children = []
    def stop(*_):
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        children.append(subprocess.Popen(["/usr/bin/websockify", "--unix-target", str(SOCKET), "127.0.0.1:6080"]))
        children.append(subprocess.Popen(["nginx", "-c", str(conf), "-g", "daemon off;"]))
        while all(p.poll() is None for p in children):
            time.sleep(.25)
        raise RuntimeError("Viewer component exited")
    finally:
        for p in children:
            if p.poll() is None:
                p.terminate()
        for p in children:
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()

if __name__ == "__main__":
    main()
