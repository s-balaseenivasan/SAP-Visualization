"""The one response envelope every successful API response uses.

Owner instruction 2026-12-05 section 5: "Maintain one versioned API
contract." That is only true if every endpoint answers in the same shape,
so the frontend has one parser and one error path rather than one per
route.

Errors do NOT use this envelope. They use RFC 9457 `application/problem+json`
via `app.errors.problem`, which already exists and is already tested. Two
shapes, chosen by HTTP status: `2xx` -> envelope, `4xx/5xx` -> problem.
Mixing a success envelope with an error payload ("ok": false) is how a
frontend ends up ignoring status codes.

The envelope deliberately carries `meta` even when empty, so a caller never
has to branch on its presence.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

#: Bumped only for a BREAKING change. Additive fields do not bump it.
#: The frontend asserts this value on startup, which is what turns
#: "contract drift" from a silent runtime bug into a loud refusal.
CONTRACT_VERSION: str = "1.0.0"


@dataclass(frozen=True)
class Envelope:
    """`{"data": ..., "meta": {...}}` - the only success shape."""

    data: Any
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"data": self.data, "meta": self.meta}


def ok(data: Any, **meta: Any) -> dict[str, Any]:
    """Build a success body.

    `meta` is keyword-only sugar so a route reads
    `ok(rows, pagination=..., completeness=...)` rather than assembling a
    dict literal at every call site and spelling a key differently once.
    """
    return Envelope(data=data, meta=dict(meta)).to_dict()
