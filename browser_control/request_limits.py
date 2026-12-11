"""Bound request bodies before framework form or JSON parsing."""
import asyncio

from starlette.responses import JSONResponse

from .transfers import MAX_FILE_BYTES

DEFAULT_BODY_BYTES = 1024 * 1024
UPLOAD_BODY_BYTES = MAX_FILE_BYTES + 256 * 1024
MAX_BODY_REQUESTS = 4


class BoundedRequestBody:
    """Bound aggregate request buffering and time spent receiving a body.

    GET/SSE streams and the existing authentication checks are unchanged.
    Limits are deliberately independent of client Content-Length.
    """
    def __init__(self, app):
        self.app = app
        self.active = 0
        self.upload_active = False

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") not in {"POST", "PUT", "PATCH", "DELETE"}:
            return await self.app(scope, receive, send)

        path = scope.get("path", "")
        upload = path == "/api/files/upload"
        login = path == "/login"
        limit = UPLOAD_BODY_BYTES if upload else 1024 if login else DEFAULT_BODY_BYTES
        status = 400 if login else 413

        async def reject(code, message):
            await JSONResponse({"error": message}, status_code=code)(scope, receive, send)

        lengths = [v for k, v in scope.get("headers", []) if k.lower() == b"content-length"]
        if lengths:
            value = lengths[0]
            if len(lengths) != 1 or not value.isdigit() or len(value) > 12:
                return await reject(400, "Invalid request length")
            if int(value) > limit:
                return await reject(status, "Request body too large")

        if self.active >= MAX_BODY_REQUESTS or (upload and self.upload_active):
            return await reject(503, "Request capacity reached")

        self.active += 1
        if upload:
            self.upload_active = True
        try:
            body = bytearray()
            try:
                async with asyncio.timeout(180 if upload else 30):
                    while True:
                        message = await receive()
                        if message["type"] == "http.disconnect":
                            return
                        if message["type"] != "http.request":
                            return await reject(400, "Invalid request body")
                        chunk = message.get("body", b"")
                        if len(chunk) > limit - len(body):
                            return await reject(status, "Request body too large")
                        body.extend(chunk)
                        if not message.get("more_body", False):
                            break
            except TimeoutError:
                return await reject(408, "Request body timeout")

            delivered = False

            async def replay():
                nonlocal delivered
                if not delivered:
                    delivered = True
                    data = bytes(body)
                    body.clear()
                    return {"type": "http.request", "body": data, "more_body": False}
                return await receive()

            return await self.app(scope, replay, send)
        finally:
            self.active -= 1
            if upload:
                self.upload_active = False
