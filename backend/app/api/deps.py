"""Request-scoped dependencies: the current user, CSRF, and the clock.

Everything the routes need is assembled here once, so a route cannot
accidentally skip authentication by forgetting a decorator. `current_user`
is a dependency, and a route without it has no user object at all - the
failure mode is a missing name, not a silent anonymous request.

The application container is held on `app.state`, not in a module global.
A module global is shared between tests and leaks session state from one
test into the next; `app.state` is rebuilt with each `create_app()`.
"""
from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from fastapi import Request

from app.auth.models import UserAccount
from app.auth.service import AuthService
from app.auth.sessions import Session
from app.core.settings import Settings
from app.errors.taxonomy import AppError, Category
from app.export.jobs import ExportJobManager

#: Name of the CSRF cookie and the header that must echo it.
CSRF_COOKIE = "sap_csrf"
CSRF_HEADER = "X-CSRF-Token"

#: Methods that change state and therefore require a CSRF token.
_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def utcnow() -> datetime:
    """The clock, at the EDGE only. Domain logic takes `now` as an argument."""
    return datetime.now(UTC)


@dataclass
class AppContainer:
    """Everything a request may need, built once per application."""

    settings: Settings
    auth: AuthService
    #: psycopg connection pool, or None when no database is configured.
    #: Optional on purpose: the contract, authentication and catalogue
    #: surfaces must stay testable without PostgreSQL running, and a
    #: retrieval route that finds it None refuses with DATABASE_UNAVAILABLE
    #: rather than pretending to have queried something.
    pool: Any = None
    export_jobs: ExportJobManager = field(default_factory=ExportJobManager)


def container(request: Request) -> AppContainer:
    c = getattr(request.app.state, "container", None)
    if c is None:  # pragma: no cover - a misconfigured app cannot serve
        raise AppError(
            Category.CONFIGURATION_ERROR,
            context={"reason": "application container missing"},
        )
    return c


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def verify_csrf(request: Request) -> None:
    """Double-submit cookie check on every state-changing request.

    The session cookie is SameSite=Lax, which already blocks cross-site
    POSTs from a plain form, but Lax is a browser behaviour and not a
    guarantee for every client. The token check is independent of it.

    `secrets.compare_digest` rather than `==`: a timing-variable
    comparison of a secret is the kind of thing that is free to get right
    and awkward to retrofit.
    """
    if request.method not in _UNSAFE_METHODS:
        return
    cookie = request.cookies.get(CSRF_COOKIE)
    header = request.headers.get(CSRF_HEADER)
    if not cookie or not header or not secrets.compare_digest(cookie, header):
        raise AppError(
            Category.AUTHENTICATION_REQUIRED,
            context={"reason": "csrf_token_missing_or_mismatched"},
        )


@dataclass(frozen=True)
class Authenticated:
    user: UserAccount
    session: Session


def current_user(request: Request) -> Authenticated:
    """Resolve the session cookie to an account, or refuse.

    Refuses with AUTHENTICATION_REQUIRED when no cookie is present and
    lets SESSION_EXPIRED through when one is present but stale: the
    frontend shows a different message for each, and collapsing them
    would make a timed-out user think their password stopped working.
    """
    c = container(request)
    cookie_name = c.settings.security.session_cookie_name
    session_id = request.cookies.get(cookie_name)
    if not session_id:
        raise AppError(
            Category.AUTHENTICATION_REQUIRED,
            context={"reason": "no_session_cookie"},
        )
    user, session = c.auth.authenticate_session(session_id, utcnow())
    return Authenticated(user=user, session=session)


def client_ip(request: Request) -> str:
    """The client address for rate limiting.

    Deliberately NOT trusting `X-Forwarded-For`: a client can set it
    freely, so honouring it would let one attacker present an unlimited
    number of distinct source addresses and defeat the per-IP limit
    entirely. When a real reverse proxy is in front of this, the proxy's
    verified header is read here after the proxy is configured, not
    before.
    """
    if request.client is None:  # pragma: no cover - ASGI always sets it
        return "unknown"
    return request.client.host
