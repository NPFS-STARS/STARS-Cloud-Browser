"""Offline integration tests. Run only against the disposable candidate."""
import base64
import http.client
import os
import socket
import time

HOST = os.environ.get("STARS_TEST_HOST", "127.0.0.1:8812")
PORT = int(os.environ.get("STARS_TEST_PORT", "8080"))
ORIGIN = "http://" + HOST
AUTH = "Basic " + base64.b64encode(("owner:" + os.environ["STARS_TEST_PASSWORD"]).encode()).decode()

def get(path, auth=None, extra=None):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=5)
    headers = {"Host": HOST}
    if auth:
        headers["Authorization"] = auth
    headers.update(extra or {})
    try:
        c.request("GET", path, headers=headers)
        response = c.getresponse()
        return response.status, response.read()
    finally:
        c.close()

def websocket(auth, origin):
    s = socket.create_connection(("127.0.0.1", PORT), timeout=10)
    try:
        key = base64.b64encode(os.urandom(16)).decode()
        auth_header = "" if auth is None else "Authorization: " + auth + "\r\n"
        request = (
            "GET /websockify HTTP/1.1\r\nHost: " + HOST + "\r\n"
            "Connection: Upgrade\r\nUpgrade: websocket\r\n"
            "Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: " + key + "\r\n"
            "Sec-WebSocket-Protocol: binary\r\nOrigin: " + origin + "\r\n"
            + auth_header + "\r\n"
        )
        s.sendall(request.encode("ascii"))
        f = s.makefile("rb")
        status = int(f.readline().split()[1])
        while f.readline() not in (b"\r\n", b""):
            pass
        if status == 101:
            hdr = f.read(2)
            assert len(hdr) == 2 and hdr[0] & 15 == 2, hdr
            size = hdr[1] & 127
            assert size < 126, size
            payload = f.read(size)
            assert payload.startswith(b"RFB "), payload
        return status
    finally:
        s.close()

def main():
    last = None
    for _ in range(45):
        try:
            last = get("/")[0]
            if last == 401:
                break
        except (OSError, http.client.HTTPException) as exc:
            last = type(exc).__name__
        time.sleep(1)
    else:
        raise RuntimeError(f"Gateway did not become ready; last probe={last}")
    assert get("/")[0] == 401
    assert get("/vnc.html", "Basic eA==")[0] == 401
    assert get("/vnc.html", AUTH)[0] == 200
    status, page = get("/", AUTH)
    assert status == 200 and b"Open desktop" in page
    assert get("/stars-personal.css")[0] == 401
    assert get("/stars-personal.css", AUTH)[0] == 200
    assert get("/vnc.html", AUTH, {"Host": "unapproved.example"})[0] == 421
    assert get("/mcp", AUTH)[0] == 404
    assert websocket(None, ORIGIN) == 401
    assert websocket(AUTH, "https://unapproved.example") == 403
    assert websocket(AUTH, ORIGIN) == 101
    print("PASS: HTTP auth, host and origin denial, no MCP, real RFB greeting over authenticated WebSocket")

if __name__ == "__main__":
    main()
