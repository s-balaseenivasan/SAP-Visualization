"""Centralised, typed, validated application settings.

Design rules (Wave 1.2):
  * Every setting is typed and validated AT STARTUP. A misconfigured
    service must fail loudly and immediately, never serve wrong data.
  * Secrets are SecretValue, never plain str, so they cannot be logged.
  * Production is held to stricter rules than development (TLS, debug off,
    no default credentials, secrets not sourced from a .env file).
  * Built on plain pydantic v2 - no pydantic-settings dependency.
"""
from __future__ import annotations

import os
from enum import Enum
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from .redaction import redact_mapping
from .secrets import (
    ChainedSecretProvider,
    EnvSecretProvider,
    FileSecretProvider,
    SecretProvider,
    SecretValue,
)


class Environment(str, Enum):
    LOCAL = "local"
    DEV = "dev"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"

    @property
    def is_production_like(self) -> bool:
        return self in (Environment.STAGING, Environment.PRODUCTION)


class ConfigurationError(RuntimeError):
    """Raised at startup when configuration is invalid or unsafe."""


# --------------------------------------------------------------- database ---
class DatabaseRole(str, Enum):
    """Separate least-privilege roles (requirement 5).

    MIGRATION  - DDL only, used by Alembic, never by the running app
    APP        - DML on business schemas, RLS ENFORCED
    WORKER     - ETL/background: bulk load + staging, RLS enforced on reads
    REPORTING  - read-only, RLS enforced, statement timeout, no writes
    """

    MIGRATION = "migration"
    APP = "app"
    WORKER = "worker"
    REPORTING = "reporting"


class DatabaseSettings(BaseModel):
    host: str = "127.0.0.1"
    port: int = Field(default=5432, ge=1, le=65535)
    database: str = "sap_archive"
    role: DatabaseRole = DatabaseRole.APP
    username: str = "sap_app"
    password: SecretValue | None = None

    sslmode: str = "prefer"
    pool_min_size: int = Field(default=2, ge=0, le=100)
    pool_max_size: int = Field(default=10, ge=1, le=500)
    connect_timeout_s: int = Field(default=10, ge=1, le=120)
    statement_timeout_ms: int = Field(default=30_000, ge=0)
    application_name: str = "sap-archive"

    model_config = {"arbitrary_types_allowed": True, "frozen": True}

    @field_validator("sslmode")
    @classmethod
    def _valid_sslmode(cls, v: str) -> str:
        allowed = {"disable", "allow", "prefer", "require",
                   "verify-ca", "verify-full"}
        if v not in allowed:
            raise ValueError(f"sslmode must be one of {sorted(allowed)}, got {v!r}")
        return v

    @model_validator(mode="after")
    def _pool_sane(self) -> DatabaseSettings:
        if self.pool_max_size < self.pool_min_size:
            raise ValueError(
                f"pool_max_size ({self.pool_max_size}) must be >= "
                f"pool_min_size ({self.pool_min_size})"
            )
        return self

    def dsn(self, *, reveal: bool = False) -> str:
        """Build a libpq DSN. Password is masked unless reveal=True."""
        pw = "***REDACTED***"
        if reveal and self.password is not None:
            pw = self.password.reveal()
        parts = [
            f"host={self.host}", f"port={self.port}", f"dbname={self.database}",
            f"user={self.username}", f"sslmode={self.sslmode}",
            f"connect_timeout={self.connect_timeout_s}",
            f"application_name={self.application_name}",
        ]
        if self.password is not None:
            parts.append(f"password={pw}")
        return " ".join(parts)

    def __repr__(self) -> str:
        return f"DatabaseSettings({self.dsn()})"


# ---------------------------------------------------------------- security ---
class SecuritySettings(BaseModel):
    require_tls: bool = True
    session_cookie_name: str = "sap_session"
    session_cookie_secure: bool = True
    session_cookie_httponly: bool = True
    session_cookie_samesite: str = "lax"
    session_idle_timeout_min: int = Field(default=30, ge=1, le=1440)
    session_absolute_timeout_h: int = Field(default=8, ge=1, le=72)

    entra_tenant_id: str | None = None
    entra_client_id: str | None = None
    entra_client_secret: SecretValue | None = None

    local_auth_enabled: bool = False
    local_auth_require_mfa: bool = True

    model_config = {"arbitrary_types_allowed": True, "frozen": True}

    @field_validator("session_cookie_samesite")
    @classmethod
    def _samesite(cls, v: str) -> str:
        if v.lower() not in {"lax", "strict", "none"}:
            raise ValueError("session_cookie_samesite must be lax|strict|none")
        return v.lower()

    @model_validator(mode="after")
    def _mfa_for_local(self) -> SecuritySettings:
        # ADR-018: local credentials bypass tenant conditional access,
        # so MFA is not optional for them.
        if self.local_auth_enabled and not self.local_auth_require_mfa:
            raise ValueError(
                "local_auth_require_mfa cannot be disabled while "
                "local_auth_enabled is true (ADR-018, risk R-47)"
            )
        return self


# --------------------------------------------------------------- observability ---
class LoggingSettings(BaseModel):
    level: str = "INFO"
    json_output: bool = True
    redact_secrets: bool = True
    include_correlation_id: bool = True

    model_config = {"frozen": True}

    @field_validator("level")
    @classmethod
    def _level(cls, v: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        u = v.upper()
        if u not in allowed:
            raise ValueError(f"log level must be one of {sorted(allowed)}")
        return u

    @model_validator(mode="after")
    def _no_disabling_redaction(self) -> LoggingSettings:
        if not self.redact_secrets:
            raise ValueError(
                "redact_secrets cannot be disabled; secrets must never reach logs"
            )
        return self


# ------------------------------------------------------------------- root ---
class Settings(BaseModel):
    environment: Environment
    app_name: str = "SAP Historical Data Platform"
    debug: bool = False
    api_prefix: str = "/api/v1"

    database: DatabaseSettings
    security: SecuritySettings
    logging: LoggingSettings

    query_timeout_ms: int = Field(default=30_000, ge=1_000)
    max_page_size: int = Field(default=1_000, ge=1, le=10_000)
    export_max_sync_rows: int = Field(default=10_000, ge=1)

    #: The read-only archive folder (`Attachments/`) that delivered attachment
    #: files are recorded relative to. `ARCHIVE_DATA_ROOT`; in the LOCAL
    #: environment it defaults to the repository's own `Attachments/` folder
    #: when that exists (falling back to `Data/` otherwise). Unset elsewhere
    #: means attachment files are not served and the endpoint says so, rather
    #: than guessing a location.
    archive_data_root: Path | None = None

    model_config = {"arbitrary_types_allowed": True, "frozen": True}

    @model_validator(mode="after")
    def _production_hardening(self) -> Settings:
        """Stricter invariants for production-like environments."""
        if not self.environment.is_production_like:
            return self
        errors: list[str] = []

        if self.debug:
            errors.append("debug must be false in production-like environments")
        if not self.security.require_tls:
            errors.append("security.require_tls must be true")
        if not self.security.session_cookie_secure:
            errors.append("security.session_cookie_secure must be true")
        if self.database.sslmode not in {"require", "verify-ca", "verify-full"}:
            errors.append(
                f"database.sslmode must be require/verify-ca/verify-full, "
                f"got {self.database.sslmode!r}"
            )
        if self.database.password is None:
            errors.append("database.password is required")
        if self.database.statement_timeout_ms == 0:
            errors.append("database.statement_timeout_ms must be non-zero (invariant I8)")
        if self.logging.level == "DEBUG":
            errors.append("logging.level DEBUG risks leaking payloads")
        if self.security.local_auth_enabled and not self.security.entra_tenant_id:
            errors.append("entra_tenant_id required when local auth is enabled")

        if errors:
            raise ValueError(
                "Production configuration validation failed:\n  - "
                + "\n  - ".join(errors)
            )
        return self

    def safe_dump(self) -> dict[str, Any]:
        """Fully redacted view, safe for logs, health output and diagnostics."""
        raw = self.model_dump(mode="python")
        raw["database"]["password"] = None if self.database.password is None else "set"
        raw["security"]["entra_client_secret"] = (
            None if self.security.entra_client_secret is None else "set"
        )
        raw["database"]["dsn"] = self.database.dsn()
        return redact_mapping(raw)


# ------------------------------------------------------------- construction ---
def _b(v: str | None, default: bool) -> bool:
    if v is None:
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


def _i(v: str | None, default: int) -> int:
    if v is None or v.strip() == "":
        return default
    try:
        return int(v)
    except ValueError as exc:
        raise ConfigurationError(f"expected an integer, got {v!r}") from exc


#: The repository's own archive folders, used as the LOCAL default only.
_REPO_ROOT = Path(__file__).resolve().parents[3]
_REPO_ATTACHMENTS_DIR = _REPO_ROOT / "Attachments"
_REPO_DATA_DIR = _REPO_ROOT / "Data"


def _archive_data_root(v: str | None, env: Environment) -> Path | None:
    if v is not None and v.strip():
        return Path(v.strip())
    if env is Environment.LOCAL:
        if _REPO_ATTACHMENTS_DIR.is_dir():
            return _REPO_ATTACHMENTS_DIR
        if _REPO_DATA_DIR.is_dir():
            return _REPO_DATA_DIR
    return None


def build_secret_provider(env: Environment) -> SecretProvider:
    """Secret source per environment.

    Production prefers a mounted secrets directory (Azure Key Vault via the
    CSI driver / Container Apps secret mounts) over environment variables,
    because env vars leak into crash dumps and child processes.
    """
    providers: list[SecretProvider] = []
    secrets_dir = os.environ.get("SECRETS_DIR")
    if secrets_dir:
        providers.append(FileSecretProvider(secrets_dir))
    providers.append(EnvSecretProvider())
    return ChainedSecretProvider(*providers)


def load_settings(
    env_map: dict[str, str] | None = None,
    *,
    secret_provider: SecretProvider | None = None,
) -> Settings:
    """Load and validate settings. Raises ConfigurationError on any problem."""
    src = dict(os.environ if env_map is None else env_map)

    raw_env = src.get("APP_ENV", "local").strip().lower()
    try:
        environment = Environment(raw_env)
    except ValueError as exc:
        raise ConfigurationError(
            f"APP_ENV must be one of {[e.value for e in Environment]}, got {raw_env!r}"
        ) from exc

    sp = secret_provider or build_secret_provider(environment)

    def secret(name: str) -> SecretValue | None:
        if env_map is not None and name in env_map:
            return SecretValue(env_map[name], "env_map") if env_map[name] else None
        return sp.get(name)

    try:
        db = DatabaseSettings(
            host=src.get("DB_HOST", "127.0.0.1"),
            port=_i(src.get("DB_PORT"), 5432),
            database=src.get("DB_NAME", "sap_archive"),
            role=DatabaseRole(src.get("DB_ROLE", "app")),
            username=src.get("DB_USER", "sap_app"),
            password=secret("DB_PASSWORD"),
            sslmode=src.get("DB_SSLMODE", "require" if environment.is_production_like else "prefer"),
            pool_min_size=_i(src.get("DB_POOL_MIN"), 2),
            pool_max_size=_i(src.get("DB_POOL_MAX"), 10),
            connect_timeout_s=_i(src.get("DB_CONNECT_TIMEOUT_S"), 10),
            statement_timeout_ms=_i(src.get("DB_STATEMENT_TIMEOUT_MS"), 30_000),
            application_name=src.get("DB_APPLICATION_NAME", f"sap-archive-{environment.value}"),
        )
        sec = SecuritySettings(
            require_tls=_b(src.get("REQUIRE_TLS"), environment.is_production_like),
            session_cookie_secure=_b(src.get("SESSION_COOKIE_SECURE"), environment.is_production_like),
            session_idle_timeout_min=_i(src.get("SESSION_IDLE_TIMEOUT_MIN"), 30),
            session_absolute_timeout_h=_i(src.get("SESSION_ABSOLUTE_TIMEOUT_H"), 8),
            entra_tenant_id=src.get("ENTRA_TENANT_ID") or None,
            entra_client_id=src.get("ENTRA_CLIENT_ID") or None,
            entra_client_secret=secret("ENTRA_CLIENT_SECRET"),
            local_auth_enabled=_b(src.get("LOCAL_AUTH_ENABLED"), False),
            local_auth_require_mfa=_b(src.get("LOCAL_AUTH_REQUIRE_MFA"), True),
        )
        log = LoggingSettings(
            level=src.get("LOG_LEVEL", "DEBUG" if environment is Environment.LOCAL else "INFO"),
            json_output=_b(src.get("LOG_JSON"), environment is not Environment.LOCAL),
            redact_secrets=_b(src.get("LOG_REDACT_SECRETS"), True),
        )
        return Settings(
            environment=environment,
            debug=_b(src.get("DEBUG"), environment is Environment.LOCAL),
            api_prefix=src.get("API_PREFIX", "/api/v1"),
            database=db, security=sec, logging=log,
            query_timeout_ms=_i(src.get("QUERY_TIMEOUT_MS"), 30_000),
            max_page_size=_i(src.get("MAX_PAGE_SIZE"), 1_000),
            export_max_sync_rows=_i(src.get("EXPORT_MAX_SYNC_ROWS"), 10_000),
            archive_data_root=_archive_data_root(src.get("ARCHIVE_DATA_ROOT"), environment),
        )
    except ValidationError as exc:
        raise ConfigurationError(f"Invalid configuration:\n{exc}") from exc
    except ValueError as exc:
        raise ConfigurationError(str(exc)) from exc


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()
