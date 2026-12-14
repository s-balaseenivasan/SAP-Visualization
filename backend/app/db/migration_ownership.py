"""Which migration system OWNS which database object.

Owner instruction 2026-12-05 Phase A, Wave A1: "Use Alembic as the
authoritative database schema migration mechanism. Retain bootstrap SQL
only for legitimate cluster-level prerequisites. Prevent legacy migration
execution from silently overwriting objects managed by Alembic."

WHY THIS MODULE EXISTS

The project carried TWO migration systems that wrote the same objects:

* ``backend/alembic/versions/*.py`` - Alembic, checksum-protected by
  ``sap_config.migration_checksum``, verified by ``migrate_cli verify``.
* ``db/migrations/V*.sql`` - a legacy SQL set applied directly by
  ``tests/integration/test_provisioning.py``, outside the checksum system
  and invisible to ``verify``.

Measured 2026-12-05 by extracting every ``CREATE``/``GRANT``/``REVOKE``
target from both sets: **16 duplicate object definitions and 17 shared
privilege targets**. The legacy set duplicated **8 of the 8 functions, 3
of the 3 views, 1 policy and 2 schemas** it defines - essentially its
entire content.

That is not a tidiness problem. ``CREATE OR REPLACE`` means whichever
system runs last wins, silently. R-52 reopened for ``sap_worker`` exactly
this way: the legacy copy of ``revoke_partition_access`` omitted
``sap_worker``, and every provisioning-test run overwrote the corrected
Alembic definition. The function still returned the partition count, so
it reported success while revoking nothing.

The two sets are byte-identical **today** only because they were
synchronised by hand on 2026-12-05. Nothing structural kept them in step,
and nothing would stop the next edit diverging again - which is why the
agreement is enforced here by a test rather than trusted.

WHAT THIS MODULE DOES NOT DO

It does not delete or rewrite the historical SQL files; the owner
instruction forbids that, and they are the record of how the database was
first built. It declares the *authority* for each object and provides the
checks that make a silent overwrite impossible to commit unnoticed.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Final


class Authority(str, Enum):
    """Which system is allowed to define an object."""

    #: Alembic owns it. The legacy SQL must not redefine it.
    ALEMBIC = "alembic"
    #: A cluster-level prerequisite that must exist BEFORE Alembic can
    #: run at all, so it cannot itself be an Alembic migration.
    BOOTSTRAP = "bootstrap"


#: Cluster-level prerequisites: the only things legacy SQL may legitimately
#: create, because Alembic cannot create them from inside the database it
#: is migrating.
#:
#: * LOGIN/GROUP ROLES are cluster-wide, not per-database. A role must
#:   exist before a migration can grant to it.
#: * The DATABASE itself, obviously.
#:
#: Everything else - schemas, tables, functions, views, policies, grants
#: on objects - belongs to Alembic.
BOOTSTRAP_OBJECTS: Final[frozenset[str]] = frozenset({
    "sap_migration", "sap_app", "sap_worker", "sap_reporting",
})

#: Objects Alembic owns outright. A legacy file that contains a
#: `CREATE [OR REPLACE]` for any of these is a Wave A1 violation.
#:
#: Measured from the audit rather than typed from memory: these are the
#: names that appeared in BOTH sets.
ALEMBIC_OWNED_FUNCTIONS: Final[tuple[str, ...]] = (
    "sap_config.apply_fact_rls",
    "sap_config.apply_fact_rls_recursive",
    "sap_config.apply_role_guards",
    "sap_config.current_company_codes",
    "sap_config.current_source_systems",
    "sap_config.enforce_view_security_invoker",
    "sap_config.revoke_matview_exposure",
    "sap_config.revoke_partition_access",
)

ALEMBIC_OWNED_VIEWS: Final[tuple[str, ...]] = (
    "sap_config.v_matview_exposure",
    "sap_config.v_rls_coverage",
    "sap_config.v_security_posture",
)

ALEMBIC_OWNED_POLICIES: Final[tuple[str, ...]] = (
    "p_company_source",
)

#: Schemas: created by Alembic 0001. The legacy V001 also creates two of
#: them, which is harmless for `IF NOT EXISTS` but still duplicate
#: ownership, because the GRANTS that follow are not idempotent in the
#: same way.
ALEMBIC_OWNED_SCHEMAS: Final[tuple[str, ...]] = (
    "sap_config", "sap_audit", "sap_etl",
)


@dataclass(frozen=True)
class OwnershipViolation:
    """A legacy file defining something Alembic owns."""

    object_name: str
    object_kind: str
    legacy_file: str
    detail: str

    def __str__(self) -> str:
        return (
            f"{self.legacy_file} defines {self.object_kind} "
            f"{self.object_name!r}, which Alembic owns: {self.detail}"
        )


def alembic_owned() -> frozenset[str]:
    """Every object name Alembic owns, lower-cased for comparison."""
    return frozenset(
        name.lower()
        for group in (
            ALEMBIC_OWNED_FUNCTIONS,
            ALEMBIC_OWNED_VIEWS,
            ALEMBIC_OWNED_POLICIES,
            ALEMBIC_OWNED_SCHEMAS,
        )
        for name in group
    )


def authority_for(object_name: str) -> Authority:
    """Which system may define `object_name`."""
    lowered = object_name.lower()
    if lowered in BOOTSTRAP_OBJECTS:
        return Authority.BOOTSTRAP
    return Authority.ALEMBIC


#: The SQL guard prepended to legacy files so they cannot run against a
#: database Alembic already manages.
#:
#: Fail-closed and explicit: the legacy set predates the checksum system,
#: so a database carrying `sap_config.alembic_version` is by definition
#: past the point where legacy SQL is the authority. Re-running it there
#: would overwrite Alembic-owned objects with whatever the file happens to
#: say - the R-52 mechanism exactly.
LEGACY_EXECUTION_GUARD: Final[str] = """\
-- ==========================================================
-- WAVE A1 GUARD - do not remove.
--
-- This file belongs to the LEGACY SQL migration set, which is no longer
-- the authority for anything but cluster-level prerequisites. Alembic
-- (backend/alembic/versions/) owns the schema.
--
-- Running this file against an Alembic-managed database would redefine
-- Alembic-owned functions, views and policies with whatever this file
-- says, silently, because CREATE OR REPLACE has no conflict detection.
-- That is how R-52 reopened for sap_worker on 2026-12-05.
--
-- So: refuse, loudly, if this database is Alembic-managed.
-- ==========================================================
DO $wave_a1$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.tables
         WHERE table_schema = 'sap_config'
           AND table_name   = 'alembic_version'
    ) THEN
        RAISE EXCEPTION
            'WAVE_A1_LEGACY_MIGRATION_REFUSED: this database is managed by '
            'Alembic (sap_config.alembic_version exists). Legacy SQL in '
            'db/migrations/ must not redefine Alembic-owned objects. Use '
            '"python -m alembic upgrade head" instead. To provision a NEW '
            'empty cluster, run this file before any Alembic migration.';
    END IF;
END
$wave_a1$;
"""
