"""Staging entry point for the API behind Cloudflare Pages."""
import os
from hmac import compare_digest

from starlette.datastructures import Headers
from starlette.responses import Response

from .main import app as wabel


origin_key = os.environ["ORIGIN_KEY"].encode("ascii")
if len(origin_key) < 32:
    raise RuntimeError("Set ORIGIN_KEY to a random secret of at least 32 characters.")


async def app(scope, receive, send):
    if scope["type"] == "http":
        headers = Headers(scope=scope)
        supplied = headers.get("x-wabel-origin-key", "").encode("latin-1")
        health_probe = scope["method"] in {"GET", "HEAD"} and scope["path"] == "/api/v1/health/live"
        if not health_probe and not compare_digest(supplied, origin_key):
            await Response(status_code=403, headers={"Cache-Control": "no-store"})(scope, receive, send)
            return
        if not health_probe:
            # The authenticated Pages Function accepts HTTPS and also uses TLS to Render.
            # Render terminates TLS before Uvicorn receives the CBOR upload.
            scope = {**scope, "scheme": "https"}
            if client_ip := headers.get("x-wabel-client-ip"):
                scope["client"] = (client_ip, 0)
    elif scope["type"] == "websocket":
        await send({"type": "websocket.close", "code": 1008})
        return
    await wabel(scope, receive, send)
