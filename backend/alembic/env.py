"""Alembic environment.

Responsibilities beyond stock Alembic:
  * Build the URL from Settings - never from alembic.ini (no secrets in VCS).
  * Refuse protected database targets (sap_bench, postgres).
  * Serialise concurrent migration runs with an advisory lock.
  * Install the Wave 1.2 redaction filter so no DSN reaches a log.
  * Run as sap_migration, the role the runtime never holds.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

from sqlalchemy import create_engine, pool, text

from alembic import context

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.core.logging import configure_logging  # noqa: E402
from app.core.settings import ConfigurationError, load_settings  # noqa: E402

config = context.config
log = logging.getLogger("alembic.env")

# Databases a migration must never touch without an explicit override.
PROTECTED_DATABASES = {"sap_bench", "postgres", "template0", "template1"}

# One lock id for the whole migration history; any value works provided
# every runner uses the same one.
MIGRATION_LOCK_ID = 8_472_001


class MigrationTargetError(RuntimeError):
    """Raised when the migration target is unsafe or misconfigured."""


def _settings():
    try:
        return load_settings()
    except ConfigurationError as exc:
        raise MigrationTargetError(f"configuration invalid: {exc}") from exc


def _resolve_url() -> tuple[str, str]:
    """Return (sqlalchemy_url, database_name). Password never logged."""
    override = config.get_main_option("sqlalchemy.url", None)
    if override:
        raise MigrationTargetError(
            "sqlalchemy.url must not be set in alembic.ini; "
            "the URL is built from Settings so credentials stay out of VCS"
        )

    s = _settings()
    db = s.database

    # x-arguments allow a deliberate, explicit target override for tests:
    #   alembic -x db=sap_provision_test upgrade head
    xargs = context.get_x_argument(as_dictionary=True)
    dbname = xargs.get("db", db.database)
    allow_protected = xargs.get("allow_protected", "").lower() in {"1", "true", "yes"}

    if dbname in PROTECTED_DATABASES and not allow_protected:
        raise MigrationTargetError(
            f"refusing to migrate protected database {dbname!r}. "
            f"Pass -x allow_protected=true only with explicit approval."
        )

    pw = db.password.reveal() if db.password is not None else ""
    userinfo = db.username + (f":{pw}" if pw else "")
    url = (
        f"postgresql+psycopg://{userinfo}@{db.host}:{db.port}/{dbname}"
        f"?sslmode={db.sslmode}&application_name=alembic-{s.environment.value}"
    )
    return url, dbname


def _preflight(conn, dbname: str) -> None:
    """Validate the target before any DDL runs."""
    who = conn.execute(text("select current_user, current_database()")).one()
    log.info("migration preflight: user=%s database=%s", who[0], who[1])

    if who[1] != dbname:
        raise MigrationTargetError(
            f"connected to {who[1]!r} but expected {dbname!r}"
        )

    # The four group roles must exist: they are cluster bootstrap, not
    # Alembic's responsibility, and grants in revision 0001 depend on them.
    missing = conn.execute(text("""
        SELECT string_agg(r, ', ')
        FROM unnest(ARRAY['sap_migration','sap_app','sap_worker','sap_reporting']) AS r
        WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r)
    """)).scalar()
    if missing:
        raise MigrationTargetError(
            f"missing cluster roles: {missing}. "
            f"Run db/bootstrap/00_roles.sql as a superuser first."
        )


def _record_checksums(conn) -> None:
    """Record a SHA-256 per applied revision file (immutability guard).

    Alembic records only which version_num is current; it does not notice
    that the file behind an applied revision has changed. Storing the hash
    makes an amendment detectable.
    """
    import hashlib

    versions = Path(__file__).resolve().parent / "versions"
    if not versions.is_dir():
        return

    exists = conn.execute(text("""
        SELECT 1 FROM information_schema.tables
        WHERE table_schema = 'sap_config' AND table_name = 'migration_checksum'
    """)).first()
    if not exists:
        return  # revision 0007 not yet applied

    applied = {
        r[0] for r in conn.execute(text(
            "SELECT version_num FROM sap_config.alembic_version")).all()
    }
    if not applied:
        return

    # Record every revision file at or below the current head. Walking the
    # script directory keeps this independent of Alembic internals.
    #
    # ⚠ "AT OR BELOW THE HEAD" WAS DOCUMENTED BUT NOT ENFORCED. Measured
    # 2026-12-07: a no-op `downgrade 0049` on a database at 0049 recorded
    # the hash of an UNAPPLIED `0050` whose upgrade had just failed, so the
    # guard then held a checksum for a revision the database never ran -
    # and a later fix to that file would read as an amendment of an applied
    # migration. Revision ids are zero-padded and ordered, so a string
    # comparison against the applied head is exact.
    head = max(applied)
    for path in sorted(versions.glob("*.py")):
        rev = path.name.split("_", 1)[0]
        if rev > head:
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        conn.execute(text("""
            INSERT INTO sap_config.migration_checksum (revision, filename, sha256)
            VALUES (:rev, :fn, :sha)
            ON CONFLICT (revision) DO NOTHING
        """), {"rev": rev, "fn": path.name, "sha": digest})
    conn.commit()


def run_migrations_offline() -> None:
    url, dbname = _resolve_url()
    context.configure(
        url=url, target_metadata=None, literal_binds=False,
        dialect_opts={"paramstyle": "named"},
        version_table="alembic_version", version_table_schema="sap_config",
        include_schemas=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    url, dbname = _resolve_url()
    engine = create_engine(url, poolclass=pool.NullPool, future=True)

    with engine.connect() as connection:
        _preflight(connection, dbname)

        # Serialise concurrent runs. A session-level advisory lock is
        # released automatically if the process dies, so a crashed
        # migration cannot leave the history permanently locked.
        got = connection.execute(
            text("SELECT pg_try_advisory_lock(:k)"), {"k": MIGRATION_LOCK_ID}
        ).scalar()
        if not got:
            raise MigrationTargetError(
                "another migration is already running against this database "
                "(advisory lock held)"
            )
        try:
            connection.execute(text("CREATE SCHEMA IF NOT EXISTS sap_config"))
            connection.commit()

            context.configure(
                connection=connection,
                target_metadata=None,
                version_table="alembic_version",
                version_table_schema="sap_config",
                include_schemas=True,
                transaction_per_migration=True,
            )
            with context.begin_transaction():
                context.run_migrations()

            _record_checksums(connection)
        finally:
            connection.execute(
                text("SELECT pg_advisory_unlock(:k)"), {"k": MIGRATION_LOCK_ID}
            )
            connection.commit()


# Install redaction-aware logging before anything can emit a DSN.
try:
    configure_logging(_settings())
except Exception:  # configuration errors surface later with better context
    logging.basicConfig(level=logging.WARNING)

if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
