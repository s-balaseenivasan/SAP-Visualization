"""Refuse plain-HTTP requests where `security.require_tls` is set.

`require_tls` is validated true for every production-like environment
(`Settings._production_hardening`), but until 2026-12-10 nothing READ it:
the setting existed and no request path enforced it. In production the
session cookie is `Secure`, so over plain HTTP a browser silently drops it
and sign-in appears to fail for no stated reason - and the password itself
would cross the network in clear text.

Behaviour, deliberately narrow:

* a request whose ASGI scheme is not `https` gets **400** with a JSON body
  naming the cause. It is NOT redirected: a redirect must echo the request's
  Host header back, and the HTTP->HTTPS redirect belongs to the reverse
  proxy that terminates TLS;
* `/health/*` is exempt, because load balancers and service managers probe
  liveness over plain HTTP on the private side of the proxy;
* every HTTPS response carries `Strict-Transport-Security`.

Behind a TLS-terminating proxy, run uvicorn with `--proxy-headers
--forwarded-allow-ips=<proxy address>` so the scheme reflects the client's
connection; otherwise every request looks like HTTP and is refused, which is
the safe failure.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any, Final

HSTS: Final = (b"strict-transport-security", b"max-age=31536000; includeSubDomains")
EXEMPT_PREFIXES: Final = ("/health/",)

_BODY: Final = json.dumps({
    "type": "about:blank",
    "title": "HTTPS required",
    "status": 400,
    "code": "SEC_TLS_REQUIRED",
    "detail": "This application is served over HTTPS only. Use the https:// address.",
    "retryable": False,
}).encode("utf-8")


class HttpsRequiredMiddleware:
    """Pure-ASGI: refuse non-HTTPS requests, add HSTS to HTTPS ones."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict, receive: Callable, send: Callable) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        path = str(scope.get("path", ""))
        if scope.get("scheme") == "https":
            async def send_with_hsts(message: dict) -> None:
                if message["type"] == "http.response.start":
                    message.setdefault("headers", []).append(HSTS)
                await send(message)

            await self.app(scope, receive, send_with_hsts)
            return
        if path.startswith(EXEMPT_PREFIXES):
            await self.app(scope, receive, send)
            return
        await send({
            "type": "http.response.start",
            "status": 400,
            "headers": [
                (b"content-type", b"application/problem+json"),
                (b"content-length", str(len(_BODY)).encode("ascii")),
            ],
        })
        await send({"type": "http.response.body", "body": _BODY})
