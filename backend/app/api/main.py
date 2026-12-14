"""The FastAPI application.

Wave 6: the first routes beyond health exist, because there is now an
authentication flow, a registry-driven contract and a synthetic dataset
behind them. No placeholder endpoint is created to make the route
inventory look fuller than the application is - every route here is
backed by working code and an executing test.
"""
from __future__ import annotations

import logging
import os
from datetime import timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.api.deps import AppContainer
from app.api.https_required import HttpsRequiredMiddleware
from app.api.security_headers import SecurityHeadersMiddleware
from app.api.v1 import (
    admin_routes,
    attachment_routes,
    auth_routes,
    catalogue_routes,
    retrieval_routes,
)
from app.auth.pg_sessions import PostgresSessionStore
from app.auth.pg_store import PostgresUserStore
from app.auth.rate_limit import DEFAULT_POLICY, LoginRateLimiter
from app.auth.service import AuditSink, AuthService, PostgresAuditSink
from app.auth.sessions import InMemorySessionStore, SessionManager
from app.auth.store import InMemoryUserStore, development_users
from app.contract.envelope import CONTRACT_VERSION, ok
from app.core.health import frontend_build_probe, liveness, readiness
from app.core.logging import configure_logging
from app.core.settings import Settings, get_settings
from app.errors.handlers import CorrelationMiddleware, register_exception_handlers
from app.export.jobs import ExportJobManager

#: Served at /app. The BUILT React application (ADR-005: React + TypeScript +
#: Vite, TanStack Table + TanStack Virtual), produced by
#: `cd frontend && npm run build` into `frontend/dist`.
#:
#: Why the built output and not the source: Vite's dev server injects inline
#: script for hot reload, which the page's Content-Security-Policy refuses
#: (`script-src 'self'`, no 'unsafe-inline'). The build emits external module
#: files, so the strict policy holds in the shipped artefact.
#: There is exactly ONE frontend and exactly one place it is served from.
#:
#: This was a two-branch expression that fell back to the pre-React vanilla
#: application in `frontend/src` when no build was present. That fallback is
#: deleted along with the vanilla tree (ADR-050 Part F), because a silent
#: fallback cannot be distinguished from a successful build: during the
#: migration the server quietly served the OLD application for a full round
#: of verification, and nothing reported that the build it was asked for was
#: missing. A missing build is now visible - the mount is skipped and
#: `/app` answers 404 - rather than being papered over with a different
#: application that happens to work.
_FRONTEND_ROOT = Path(__file__).resolve().parents[3] / "frontend"
FRONTEND_DIR = _FRONTEND_ROOT / "dist"

_LOG = logging.getLogger(__name__)


def _api_only_deployment() -> bool:
    """True when this process is deliberately deployed WITHOUT a frontend.

    Opt-in and explicit. A deployment that simply forgot to run the Vite
    build must not look identical to one that chose to serve the API
    alone - that equivalence is the defect owner section 4 exists to
    remove.
    """
    return os.environ.get("API_ONLY_DEPLOYMENT", "").strip().lower() in {
        "1", "true", "yes", "on",
    }


def build_container(settings: Settings, pool: Any = None) -> AppContainer:
    """Assemble the application's long-lived objects.

    THE USER STORE IS POSTGRESQL-BACKED WHENEVER A POOL EXISTS.

    It was `development_users()` unconditionally, and the consequence was
    measured on the live server 2026-12-06: deactivating the analyst
    through `POST /admin/users/<id>/activation` returned 200 and that
    account then signed in with 200. The admin API wrote
    `sap_auth.user_account`; authentication read an in-memory dict. Every
    administrative control was writing to a table the request path never
    consulted.

    So the store follows the pool. With no pool the in-memory development
    users remain - the contract, authentication and catalogue suites must
    stay runnable without PostgreSQL, and a route that finds no pool
    already refuses with DATABASE_UNAVAILABLE rather than pretending.

    Database-backed sessions survive worker reloads and share revocation
    across workers. The no-database test and development app keeps its
    in-memory store.
    """
    sec = settings.security
    manager = SessionManager(
        PostgresSessionStore(pool) if pool is not None else InMemorySessionStore(),
        idle_timeout=timedelta(minutes=sec.session_idle_timeout_min),
        absolute_timeout=timedelta(hours=sec.session_absolute_timeout_h),
    )
    # Production-like with no pool gets an EMPTY store, never the
    # development accounts: their password is in source control
    # (`store.DEV_PASSWORD`), so falling back to them would publish a
    # working administrator login on a server that lost its database.
    # Nobody can sign in; /health/ready and the logs say why.
    if pool is not None:
        users: Any = PostgresUserStore(pool)
    elif settings.environment.is_production_like:
        _LOG.critical(
            "NO DATABASE in %s: sign-in is disabled (no user store). "
            "Development accounts are never loaded outside development.",
            settings.environment.value,
        )
        users = InMemoryUserStore([])
    else:
        users = development_users()
    auth = AuthService(
        users=users,
        sessions=manager,
        limiter=LoginRateLimiter(DEFAULT_POLICY),
        audit=PostgresAuditSink(pool) if pool is not None else AuditSink(),
    )
    return AppContainer(
        settings=settings,
        auth=auth,
        pool=pool,
        export_jobs=ExportJobManager(),
    )


def create_app(settings: Settings | None = None, pool: Any = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings)

    app = FastAPI(
        title=settings.app_name,
        version=CONTRACT_VERSION,
        # Disabling /docs alone is not enough: Swagger UI is only a
        # renderer of /openapi.json, and leaving the schema served
        # publishes every route, parameter name and response shape.
        docs_url=None if settings.environment.is_production_like else "/docs",
        openapi_url=None if settings.environment.is_production_like else "/openapi.json",
        redoc_url=None,
    )
    app.add_middleware(CorrelationMiddleware)
    if settings.security.require_tls:
        # Inside SecurityHeadersMiddleware, so a refusal carries the
        # standard headers too.
        app.add_middleware(HttpsRequiredMiddleware)
    # Outermost, so error responses and static files carry the headers too.
    app.add_middleware(SecurityHeadersMiddleware)
    register_exception_handlers(app)
    app.state.container = build_container(settings, pool=pool)

    @app.get("/health/live", tags=["health"])
    def live() -> dict:
        return liveness().to_public_dict()

    @app.get("/health/ready", tags=["health"])
    def ready() -> dict:
        # Readiness answers "can this process SERVE?", so for a full-stack
        # deployment a missing React build is a FAIL, not a warning: the
        # application's only user interface is absent. Liveness is
        # deliberately untouched - the process is healthy, and an
        # orchestrator must not restart it over a build artefact.
        return readiness(
            settings,
            frontend_probe=(
                None if _api_only_deployment()
                else frontend_build_probe(FRONTEND_DIR)
            ),
        ).to_public_dict()

    @app.get(f"{settings.api_prefix}/meta", tags=["meta"])
    def meta() -> dict:
        return {
            "name": settings.app_name,
            "environment": settings.environment.value,
            "api_prefix": settings.api_prefix,
            "contract_version": CONTRACT_VERSION,
        }

    @app.get(f"{settings.api_prefix}/contract", tags=["meta"])
    def contract() -> dict:
        """The contract version the frontend asserts on startup.

        Turning drift into a loud refusal is the whole point: a frontend
        built against 1.x must not silently mis-parse a 2.x response.
        """
        return ok({"version": CONTRACT_VERSION})

    for router in (
        auth_routes.router,
        catalogue_routes.router,
        retrieval_routes.router,
        attachment_routes.router,
        # Administrator only (revision 0064): create user, reset password,
        # activate/deactivate, and the activity log. Every route re-reads
        # the caller's role from the database.
        admin_routes.router,
    ):
        app.include_router(router, prefix=settings.api_prefix)

    # The frontend is served by the API so there is one origin, which is
    # what makes a SameSite session cookie workable without CORS.
    if (FRONTEND_DIR / "index.html").is_file():
        app.mount(
            "/app",
            StaticFiles(directory=str(FRONTEND_DIR), html=True),
            name="frontend",
        )
        _LOG.info("frontend mounted at /app from %s", FRONTEND_DIR)
    elif _api_only_deployment():
        _LOG.info(
            "API_ONLY_DEPLOYMENT set - no frontend is served; /app is "
            "absent by configuration"
        )
    else:
        # Loud, and at ERROR: a full-stack deployment whose UI is missing
        # is broken even though every API route answers. Readiness fails
        # too, so this cannot be a log line nobody reads.
        _LOG.error(
            "FRONTEND BUILD MISSING: no index.html at %s - /app will answer "
            "404 and /health/ready will FAIL. Run `cd frontend && "
            "npm run build`, or set API_ONLY_DEPLOYMENT=true if this process "
            "is intended to serve the API alone.",
            FRONTEND_DIR,
        )

    return app


def _pool_if_configured() -> Any:
    """Build a connection pool when a database is configured.

    Returns None rather than raising: the health endpoints and the whole
    contract surface must stay testable without PostgreSQL running.
    """
    if os.environ.get("DB_DISABLED", "").lower() in {"1", "true", "yes"}:
        return None
    production_like = os.environ.get("APP_ENV", "local").strip().lower() in {
        "staging", "production",
    }
    try:
        from psycopg_pool import ConnectionPool

        from app.db.session import pool_kwargs

        settings = get_settings()
        return ConnectionPool(open=True, **pool_kwargs(settings.database))
    except Exception:  # pragma: no cover - absent driver or database
        # In production a server that cannot even build its pool must not
        # start looking healthy; elsewhere tests run without PostgreSQL.
        if production_like:
            raise
        return None


app = create_app(pool=_pool_if_configured())
