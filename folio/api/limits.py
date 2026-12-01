"""Request body cap for POST /uploads*, enforced while the body streams in (pure ASGI, so nothing is buffered first).
nginx has the same cap in front (`client_max_body_size`); this is the second wall for traffic that skips nginx."""
from __future__ import annotations

import json

from folio.uploads import config

SLACK = 64 * 1024          # multipart framing and the form fields


class BodyLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST" or not scope["path"].startswith("/uploads"):
            return await self.app(scope, receive, send)
        limit = config.max_bytes() + SLACK
        declared = dict(scope["headers"]).get(b"content-length")
        if declared and declared.isdigit() and int(declared) > limit:
            return await self._too_large(send)
        seen, over, started = 0, False, False

        async def counted():
            nonlocal seen, over
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > limit:
                    over = True
                    return {"type": "http.disconnect"}      # stop the parser; we answer 413 below
            return msg

        async def watch(msg):
            nonlocal started
            started = started or msg["type"] == "http.response.start"
            await send(msg)

        try:
            await self.app(scope, counted, watch)
        except Exception:
            if over and not started:
                return await self._too_large(send)
            raise
        if over and not started:
            await self._too_large(send)

    @staticmethod
    async def _too_large(send):
        mb = config.max_bytes() // (1024 * 1024)
        body = json.dumps({"detail": f"That upload is too large. The limit is {mb} MB per file."}).encode()
        await send({"type": "http.response.start", "status": 413,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})
