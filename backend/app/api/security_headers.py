"""Security response headers for every HTTP response (frontend and API).

`frontend/index.html` carries the Content-Security-Policy as a `<meta>` tag,
and states the gap itself: `frame-ancestors` is IGNORED when delivered via
`<meta>`, so until this middleware existed the application - admin screens
included - could be framed by any origin (clickjacking). Measured
2026-12-08: `HEAD /app/` answered with no CSP, no X-Frame-Options, no
X-Content-Type-Options and no Referrer-Policy.

The CSP here is the meta policy PLUS `frame-ancestors 'none'`. Keep the two
in step: `test_security_headers.py` asserts every directive of the meta tag
is present in the header, so a directive added to one and not the other
fails a test instead of silently diverging.

A header a route has already set is never overwritten: the attachment
download sets its own `X-Content-Type-Options`, and a route that knows
better than a global default must win.

Swagger UI (`/docs`, development only - it is disabled when production-like)
loads its script from a CDN with an inline bootstrap, which this policy
refuses by design; it gets the framing and sniffing headers but not the
CSP, rather than loosening the policy for the whole application.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any, Final

CONTENT_SECURITY_POLICY: Final = (
    "default-src 'self'; script-src 'self'; style-src 'self'; "
    "img-src 'self' data: blob:; connect-src 'self'; form-action 'none'; "
    "base-uri 'none'; object-src 'none'; frame-src 'self' blob:; "
    "frame-ancestors 'none'"
)

#: Sent on every response. `X-Frame-Options` is the legacy twin of
#: `frame-ancestors`, for user agents that predate CSP level 2.
BASE_HEADERS: Final[tuple[tuple[str, str], ...]] = (
    ("x-frame-options", "DENY"),
    ("x-content-type-options", "nosniff"),
    ("referrer-policy", "no-referrer"),
    ("cross-origin-opener-policy", "same-origin"),
)

_CSP_EXEMPT_PREFIXES: Final = ("/docs",)

#: Every API response carries confidential archive data or session state, so
#: none may be kept in the browser's disk cache or the back/forward cache.
#: Before this, only problem documents and the attachment route set it, so a
#: successful `GET /catalogue`, `/auth/me` or `/reports/.../document` carried
#: no caching instruction at all. The static `/app/` assets are deliberately
#: NOT covered: they hold no data, and caching them is harmless.
_NO_STORE_PREFIXES: Final = ("/api/",)
NO_STORE: Final = ("cache-control", "no-store")


class SecurityHeadersMiddleware:
    """Pure-ASGI middleware: adds the headers unless the route set them."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict, receive: Callable, send: Callable) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        path = str(scope.get("path", ""))
        wanted = list(BASE_HEADERS)
        if not path.startswith(_CSP_EXEMPT_PREFIXES):
            wanted.append(("content-security-policy", CONTENT_SECURITY_POLICY))
        if path.startswith(_NO_STORE_PREFIXES):
            wanted.append(NO_STORE)

        async def send_with_headers(message: dict) -> None:
            if message["type"] == "http.response.start":
                hdrs = message.setdefault("headers", [])
                present = {bytes(k).decode("latin-1").lower() for k, _ in hdrs}
                for name, value in wanted:
                    if name not in present:
                        hdrs.append((name.encode("latin-1"), value.encode("latin-1")))
            await send(message)

        await self.app(scope, receive, send_with_headers)
