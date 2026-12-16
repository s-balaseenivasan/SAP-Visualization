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
    settings: Settings | None = field(default=None, repr=False)


def current_session_user(request: Request) -> Authenticated:
    """Resolve the session cookie to an account, without policy-step gates.

    Used by `/auth/me`, `/auth/logout`, `/auth/change-password`, and `/auth/mfa/*`
    so a user with a pending password-change or MFA step can complete it.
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
    return Authenticated(user=user, session=session, settings=c.settings)


def current_user(request: Request) -> Authenticated:
    """Resolve the session cookie to an account and enforce auth policies."""
    auth = current_session_user(request)
    if not auth.session.mfa_verified:
        raise AppError(
            Category.AUTHORIZATION_DENIED,
            detail="Multi-factor authentication is required before accessing the archive.",
            context={"reason": "mfa_required"},
        )
    if auth.user.must_change_password:
        raise AppError(
            Category.AUTHORIZATION_DENIED,
            detail="Password change is required before accessing the archive.",
            context={"reason": "password_change_required"},
        )
    return auth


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


#: Databases that hold REAL archived SAP records.
PRODUCTION_DATABASES: frozenset[str] = frozenset({"historical_data"})


def serves_real_archive(settings: Settings | None = None) -> bool:
    """True when this process is connected to a real-archive database."""
    from app.core.settings import get_settings

    try:
        resolved = settings if settings is not None else get_settings()
        return resolved.database.database in PRODUCTION_DATABASES
    except Exception:  # pragma: no cover - settings always load in practice
        # Fail CLOSED: an unreadable configuration hides synthetic fixtures.
        return True


def require_authorized_entry(
    auth: Authenticated, key: str, *, settings: Settings | None = None
) -> Any:
    """Resolve one catalogue entry and enforce synthetic-fixture + dataset auth."""
    from app.auth.authorization import (
        authorize_company,
        authorize_dataset,
        authorize_tcode,
    )
    from app.contract.catalogue import CATALOGUE
    from app.datasets.execution_class import ExecutionClass, classify

    entry = CATALOGUE.get(key)
    if entry is None:
        raise AppError(Category.TCODE_DENIED, context={"key": key})
    resolved_settings = settings if settings is not None else auth.settings
    if (
        serves_real_archive(resolved_settings)
        and classify(entry.dataset_id) is ExecutionClass.SYNTHETIC_FIXTURE
    ):
        raise AppError(Category.TCODE_DENIED, context={"key": key})
    authorize_tcode(auth.user, entry.t_code)
    authorize_company(auth.user, entry.company_code)
    authorize_dataset(auth.user, entry.company_code, entry.t_code)
    return entry
