"""Wave 1.3: schema provisioning, grants, RLS, migration repeatability.

Runs against an explicitly disposable database (sap_provision_test).
NEVER touches sap_bench. Skips cleanly when PostgreSQL is unreachable.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from app.db.migration_safety import EXPECTED_SCHEMAS

PSQL = os.environ.get("PSQL_BIN", r"C:\Program Files\PostgreSQL\18\bin\psql.exe")
HOST, SUPER = "127.0.0.1", "postgres"
TEST_DB = "sap_provision_test"            # disposable by design
PROTECTED = {"sap_bench", "postgres", "template0", "template1"}
MIGRATIONS = Path(__file__).resolve().parents[3] / "db" / "migrations"

# Imported from the single source of truth rather than re-listed here: a
# second copy of the schema inventory went stale the moment revision 0010
# added sap_auth and sap_synthetic.
SCHEMAS = list(EXPECTED_SCHEMAS)
APP_ROLES = ["sap_app", "sap_worker", "sap_reporting"]
TAGS = {"SET", "BEGIN", "COMMIT", "ROLLBACK", "RESET", "REVOKE", "GRANT"}


def _run(sql: str, db: str = TEST_DB, user: str = SUPER):
    assert db not in PROTECTED or db == "postgres", f"refusing to touch {db}"
    return subprocess.run(
        [PSQL, "-h", HOST, "-U", user, "-d", db, "-At", "-c", sql],
        capture_output=True, text=True, timeout=120,
    )


def _rows(sql: str, db: str = TEST_DB, user: str = SUPER) -> list[str]:
    out = _run(sql, db, user)
    return [l for l in out.stdout.splitlines() if l.strip() and l.strip() not in TAGS]


def _one(sql: str, **kw) -> str:
    """Last result row. Raises on command failure.

    An earlier version returned '' on error, which masked a missing role
    as an assertion mismatch instead of reporting the real cause.
    """
    out = _run(sql, **kw)
    if out.returncode != 0:
        raise AssertionError(
            f"psql failed (rc={out.returncode}): {out.stderr.strip()[:300]}")
    rows = [l for l in out.stdout.splitlines() if l.strip() and l.strip() not in TAGS]
    return rows[-1] if rows else ""


def _apply_legacy_sql(db: str = TEST_DB) -> list[tuple[str, int, str]]:
    """Apply the LEGACY SQL set directly. Wave A1: expected to REFUSE.

    Retained, not deleted, because it is how the Wave A1 guard is tested:
    the guard only means something if we can show the legacy set actually
    refuses to run against an Alembic-managed database.
    """
    results = []
    for f in sorted(MIGRATIONS.glob("V*.sql")):
        p = subprocess.run(
            [PSQL, "-h", HOST, "-U", SUPER, "-d", db, "-v", "ON_ERROR_STOP=1",
             "-q", "-f", str(f)],
            capture_output=True, text=True, timeout=300,
        )
        results.append((f.name, p.returncode, p.stderr))
    return results


def _apply_migrations(db: str = TEST_DB) -> list[tuple[str, int]]:
    """Provision via ALEMBIC, the authoritative mechanism (Wave A1).

    This fixture used to apply `db/migrations/V*.sql` directly, and that
    is exactly how R-52 reopened: the legacy copy of
    `revoke_partition_access` omitted `sap_worker`, so every run of this
    module silently overwrote the corrected Alembic definition with a
    security control that reported success while revoking nothing.

    Measured 2026-12-05: the two sets duplicated 16 object definitions
    and 17 privilege targets, and `CREATE OR REPLACE` means last-writer
    wins with no conflict detection.
    """
    env = {
        **os.environ,
        "DB_HOST": "localhost",
        "DB_USER": SUPER,
        "DB_NAME": db,
    }
    p = subprocess.run(
        [sys.executable, "-m", "alembic", "-x", f"db={db}", "upgrade", "head"],
        capture_output=True, text=True, timeout=300,
        cwd=str(Path(__file__).resolve().parents[2]), env=env,
    )
    return [("alembic upgrade head", p.returncode)]


def _available() -> bool:
    try:
        return _run("select 1", db="postgres").returncode == 0
    except Exception:
        return False


pytestmark = [pytest.mark.integration, pytest.mark.database, pytest.mark.security,
              pytest.mark.skipif(not _available(), reason="PostgreSQL not reachable")]


@pytest.fixture(scope="module", autouse=True)
def provisioned():
    assert TEST_DB != "sap_bench"
    _apply_migrations()
    _run("""
        SET ROLE sap_migration;
        CREATE TABLE IF NOT EXISTS financial_accounting.t_fact (
            source_system varchar(10) NOT NULL, bukrs varchar(4) NOT NULL,
            budat date NOT NULL, amt numeric(23,2)) PARTITION BY RANGE (budat);
        CREATE TABLE IF NOT EXISTS financial_accounting.t_fact_2019 PARTITION OF financial_accounting.t_fact
            FOR VALUES FROM ('2019-01-01') TO ('2020-01-01');
        RESET ROLE;
        TRUNCATE financial_accounting.t_fact;
        INSERT INTO financial_accounting.t_fact VALUES
            ('ECC-PRD','6400','2019-05-01',10),
            ('ECC-PRD','1885','2019-06-01',20);
        SELECT sap_config.apply_fact_rls_recursive('financial_accounting','t_fact');
        SELECT sap_config.revoke_partition_access('financial_accounting','t_fact');
        DROP ROLE IF EXISTS pv_app;  CREATE ROLE pv_app  LOGIN INHERIT IN ROLE sap_app;
        DROP ROLE IF EXISTS pv_rpt;  CREATE ROLE pv_rpt  LOGIN INHERIT IN ROLE sap_reporting;
        SELECT sap_config.apply_role_guards('pv_app','app');
        SELECT sap_config.apply_role_guards('pv_rpt','reporting');
    """)
    yield
    # Best-effort cleanup; dependent grants may block the drop, which is
    # harmless for a disposable database.
    _run("REASSIGN OWNED BY pv_app, pv_rpt TO sap_migration")
    _run("DROP OWNED BY pv_app, pv_rpt")
    _run("DROP ROLE IF EXISTS pv_app; DROP ROLE IF EXISTS pv_rpt;")
    # The FIXTURE TABLES too, which this teardown used to leave behind.
    # Measured 2026-12-05: the leftovers made `verify --db
    # sap_provision_test` FAIL with PARTITION_DIRECT_GRANT, because the
    # fixture grants sap_worker direct DML on a child partition to prove
    # the revoke works. A test that leaves its own evidence lying around
    # turns into a false drift finding days later, and the next person
    # has to re-derive that it was never a real defect.
    _run("DROP TABLE IF EXISTS financial_accounting.t_fact CASCADE")


SCOPE = "set app.company_codes='6400'; set app.source_systems='ECC-PRD'; "


# --------------------------------------------------------------- schemas ---
class TestSchemaInventory:
    def test_all_fourteen_schemas_exist(self):
        _names = ", ".join(f"'{n}'" for n in SCHEMAS)
        found = set(_rows(
            f"select nspname from pg_namespace where nspname in ({_names})"))
        assert set(SCHEMAS) <= found, f"missing: {set(SCHEMAS) - found}"

    def test_exactly_the_expected_schemas_exist(self):
        """Set equality, not a hardcoded count - see test_migrations.py.

        A count says "wrong number"; equality says which schema is extra
        or missing, which is the information the failure needs to carry.
        """
        # EXCLUDE the system/other schemas rather than INCLUDE the
        # expected ones: filtering to the expected list would make the
        # "unexpected" half of this assertion unable to ever fire, which
        # is the half that catches an unplanned schema. Revision 0037
        # renamed six schemas off the `sap_` prefix, so a prefix filter
        # is no longer usable either.
        found = set(_rows(
            "select nspname from pg_namespace "
            r"where nspname not like 'pg\_%' and nspname <> 'information_schema' "
            "and nspname <> 'public'"))
        assert found == set(SCHEMAS), (
            f"unexpected: {found - set(SCHEMAS)}, missing: {set(SCHEMAS) - found}"
        )

    @pytest.mark.parametrize("schema", SCHEMAS)
    def test_schema_owned_by_migration_role(self, schema):
        owner = _one(f"select pg_get_userbyid(nspowner) from pg_namespace "
                     f"where nspname='{schema}'")
        assert owner == "sap_migration", f"{schema} owned by {owner}"

    @pytest.mark.parametrize("schema", SCHEMAS)
    def test_app_roles_cannot_create_in_schema(self, schema):
        for role in APP_ROLES:
            if schema == "sap_staging" and role == "sap_worker":
                # DELIBERATE exception (revision 0013). The ETL worker
                # creates its own per-run staging tables here. It is the
                # only role with CREATE, and only in this one schema,
                # which holds no business data - only rows in flight.
                continue
            got = _one(f"select has_schema_privilege('{role}','{schema}','CREATE')")
            assert got == "f", f"{role} has CREATE on {schema}"

    @pytest.mark.parametrize("schema", SCHEMAS)
    def test_app_roles_have_usage(self, schema):
        for role in APP_ROLES:
            if schema == "sap_staging" and role != "sap_worker":
                # The retrieval roles must NOT reach staging: it holds
                # mid-validation, unpublished rows. Asserted positively
                # in test_staging_is_isolated_from_retrieval_roles below,
                # so this is an exception with a counterpart, not a gap.
                continue
            assert _one(f"select has_schema_privilege('{role}','{schema}','USAGE')") == "t"

    def test_staging_is_isolated_from_retrieval_roles(self):
        """The counterpart to the exception above, asserted positively.

        Owner decision 2026-12-05 §13: do not expose partially imported
        data. sap_staging holds rows that have not passed reconciliation
        or publication, so a retrieval role must not be able to read
        them at all.
        """
        for role in ("sap_app", "sap_reporting"):
            for priv in ("USAGE", "CREATE"):
                got = _one(
                    f"select has_schema_privilege('{role}','sap_staging','{priv}')"
                )
                assert got == "f", f"{role} has {priv} on sap_staging"

    def test_only_the_worker_may_create_staging_tables(self):
        assert _one(
            "select has_schema_privilege('sap_worker','sap_staging','CREATE')"
        ) == "t"

    def test_public_has_no_schema_rights(self):
        for schema in SCHEMAS:
            assert _one(f"select has_schema_privilege('public','{schema}','CREATE')") == "f"


# ------------------------------------------------------------ migrations ---
class TestMigrationRepeatability:
    def test_migrations_are_idempotent(self):
        """Alembic to head, twice. The second run must be a clean no-op."""
        for _ in range(2):
            for name, rc in _apply_migrations():
                assert rc == 0, f"{name} failed on repeat run"

    def test_the_database_is_at_the_expected_head(self):
        from app.db.migrate_cli import BASELINE_REVISION

        head = _one("select version_num from sap_config.alembic_version")
        assert head == BASELINE_REVISION, (
            f"database at {head!r}, BASELINE_REVISION is "
            f"{BASELINE_REVISION!r}"
        )


class TestAlembicIsTheSoleSchemaAuthority:
    """Wave A1. Two migration systems wrote the same objects, and the
    legacy set silently won whenever it ran last.

    Measured 2026-12-05 by extracting every CREATE/GRANT/REVOKE target
    from both sets: **16 duplicate object definitions, 17 shared
    privilege targets**. The legacy SQL duplicated 8 of its 8 functions,
    3 of its 3 views, 1 policy and 2 schemas - nearly its whole content.

    R-52 reopened through exactly this path: the legacy copy of
    `revoke_partition_access` omitted `sap_worker`, so every provisioning
    run replaced the corrected definition with one that returned the
    partition count and revoked nothing.
    """

    #: V001 is cluster BOOTSTRAP and must stay runnable: it creates the
    #: group roles, which are cluster-wide and therefore cannot be created
    #: by a migration running inside the database being migrated. It
    #: defines nothing Alembic owns, so it cannot overwrite anything.
    BOOTSTRAP_FILES = {"V001__schemas_and_roles.sql"}

    def test_the_superseded_sql_refuses_to_run_on_an_alembic_database(self):
        """The guard, proven by execution rather than by reading it.

        This is the control that makes the duplication harmless: the
        legacy files still exist (the owner instruction forbids deleting
        them) but they cannot overwrite Alembic-owned objects.
        """
        results = _apply_legacy_sql()
        assert results, "no legacy files were found to test the guard with"
        superseded = [r for r in results if r[0] not in self.BOOTSTRAP_FILES]
        assert superseded, (
            "every legacy file was treated as bootstrap, so this test "
            "would prove nothing about the guard"
        )
        for name, rc, stderr in superseded:
            assert rc != 0, (
                f"{name} SUCCEEDED against an Alembic-managed database; "
                "the Wave A1 guard is not working and this file can "
                "silently overwrite Alembic-owned objects"
            )
            assert "WAVE_A1_LEGACY_MIGRATION_REFUSED" in stderr, (
                f"{name} failed for the WRONG reason, which proves "
                f"nothing about the guard: {stderr.strip()[:200]}"
            )

    def test_the_bootstrap_file_still_runs(self):
        """The other half, and the one that would break provisioning.

        Guarding V001 too would be the easy mistake: it would look
        consistent and would make a brand-new cluster unprovisionable,
        because nothing else creates the four group roles.
        """
        results = {name: (rc, err) for name, rc, err in _apply_legacy_sql()}
        for name in self.BOOTSTRAP_FILES:
            assert name in results, f"{name} was not applied at all"
            rc, err = results[name]
            assert rc == 0, (
                f"the bootstrap file must remain runnable, but {name} "
                f"failed: {err.strip()[:200]}"
            )

    def test_the_bootstrap_file_converges_role_attributes(self):
        """Why V001 must RUN rather than merely not fail.

        A `CREATE ROLE` guarded by `IF NOT EXISTS` leaves a role created
        earlier with the wrong attributes - observed in Wave 1.3, where
        `sap_app` still had INHERIT from its Wave 1.2 creation. So the
        bootstrap re-asserts attributes every time, and this checks the
        result in the catalogue rather than trusting the file.
        """
        rows = _rows(
            "select rolname||':'||rolcanlogin::text||':'||rolinherit::text "
            "from pg_roles where rolname in "
            "('sap_migration','sap_app','sap_worker','sap_reporting') "
            "order by rolname"
        )
        assert len(rows) == 4, rows
        for row in rows:
            assert row.endswith(":false:false"), (
                f"group role must be NOLOGIN NOINHERIT: {row}"
            )

    def test_the_refusal_names_the_correct_remedy(self):
        """A guard that stops you without saying what to do instead gets
        commented out by the next person in a hurry."""
        superseded = [
            r for r in _apply_legacy_sql()
            if r[0] not in self.BOOTSTRAP_FILES
        ]
        for name, _, stderr in superseded:
            assert "alembic upgrade head" in stderr, name
    def test_the_refusal_did_not_change_anything(self):
        """Fail-closed: the guard must abort BEFORE any DDL runs.

        `revoke_partition_access` is the object R-52 turned on, so its
        body is the sharpest thing to check. If the legacy file had
        partially executed, this would now be the legacy (worker-less)
        version.
        """
        # `_one` returns the LAST line only, and a function definition is
        # many lines, so the whole body has to be joined.
        body = chr(10).join(_rows(
            "select pg_get_functiondef(p.oid) from pg_proc p "
            "join pg_namespace n on n.oid = p.pronamespace "
            "where n.nspname='sap_config' "
            "and p.proname='revoke_partition_access'"
        ))
        assert "revoke_partition_access" in body, (
            "the function is missing entirely; the query is wrong, so this "
            "test would pass vacuously"
        )
        assert "sap_worker" in body, (
            "the live function lost sap_worker, so legacy SQL executed "
            "despite the guard"
        )

    def test_no_legacy_file_defines_an_alembic_owned_object(self):
        """Static check, so a NEW legacy file cannot reintroduce this.

        The runtime guard stops execution; this stops the duplication
        being written in the first place, which is the cheaper failure.
        """
        import re

        from app.db.migration_ownership import alembic_owned

        owned = alembic_owned()
        offences = []
        for f in sorted(MIGRATIONS.glob("V*.sql")):
            text = f.read_text(encoding="utf-8", errors="replace")
            for m in re.finditer(
                r"CREATE\s+(?:OR\s+REPLACE\s+)?"
                r"(FUNCTION|VIEW|POLICY)\s+([\w.]+)", text, re.I
            ):
                name = m.group(2).lower()
                if name in owned:
                    offences.append(f"{f.name}: {m.group(1).lower()} {name}")
        assert offences == [], (
            "legacy SQL redefines Alembic-owned objects, which is how "
            f"R-52 reopened: {offences}"
        )

    def test_failed_migration_does_not_record_version(self):
        p = subprocess.run(
            [PSQL, "-h", HOST, "-U", SUPER, "-d", TEST_DB, "-v", "ON_ERROR_STOP=1", "-q",
             "-c", "BEGIN; INSERT INTO sap_config.schema_migration(version,description) "
                   "VALUES ('V999','bad'); SELECT 1/0; COMMIT;"],
            capture_output=True, text=True, timeout=60)
        assert p.returncode != 0
        assert _one("select count(*) from sap_config.schema_migration where version='V999'") == "0"


# --------------------------------------------------------------- grants ---
class TestDefaultPrivileges:
    def test_new_fact_table_is_read_only_for_app(self):
        privs = set(_rows(
            "select privilege_type from information_schema.role_table_grants "
            "where table_schema='financial_accounting' and table_name='t_fact' and grantee='sap_app'"))
        assert privs == {"SELECT"}, privs

    def test_worker_can_write_facts(self):
        privs = set(_rows(
            "select privilege_type from information_schema.role_table_grants "
            "where table_schema='financial_accounting' and table_name='t_fact' and grantee='sap_worker'"))
        assert {"SELECT", "INSERT", "UPDATE", "DELETE"} <= privs

    def test_audit_schema_is_append_only(self):
        _run("SET ROLE sap_migration; CREATE TABLE IF NOT EXISTS sap_audit.t_log("
             "id bigserial primary key, bukrs varchar(4) NOT NULL, "
             "source_system varchar(10) NOT NULL, msg text); RESET ROLE; "
             "SELECT sap_config.apply_fact_rls('sap_audit','t_log');")
        for role in ("sap_app", "sap_worker"):
            privs = set(_rows(
                "select privilege_type from information_schema.role_table_grants "
                f"where table_schema='sap_audit' and table_name='t_log' and grantee='{role}'"))
            assert privs == {"INSERT"}, f"{role} has {privs} on audit (must be INSERT only)"

    def test_reporting_never_gets_write_on_audit(self):
        privs = set(_rows(
            "select privilege_type from information_schema.role_table_grants "
            "where table_schema='sap_audit' and table_name='t_log' and grantee='sap_reporting'"))
        assert not privs


# ------------------------------------------------------------------ RLS ---
@pytest.mark.rls
class TestRlsEnforcement:
    def test_parent_table_scoped(self):
        assert _one(SCOPE + "select count(*) from financial_accounting.t_fact", user="pv_app") == "1"

    def test_fail_closed_without_scope(self):
        assert _one("select count(*) from financial_accounting.t_fact", user="pv_app") == "0"

    def test_cross_company_denied(self):
        assert _one(SCOPE + "select count(*) from financial_accounting.t_fact where bukrs='1885'",
                    user="pv_app") == "0"

    def test_direct_partition_access_revoked(self):
        r = _run(SCOPE + "select count(*) from financial_accounting.t_fact_2019", user="pv_app")
        assert r.returncode != 0 and "permission denied" in r.stderr.lower()

    def test_no_application_role_holds_a_direct_partition_grant(self):
        """R-52 for EVERY role, not just the one that was checked.

        `test_direct_partition_access_revoked` above exercises `pv_app`
        (which inherits `sap_app`) and nothing else. Measured 2026-12-05:
        `sap_provision_test` carried a `revoke_partition_access` body that
        omitted **sap_worker**, so the worker role kept direct SELECT,
        INSERT, UPDATE and DELETE on `financial_accounting.t_fact_2019` while the
        function returned 1 and reported success. Nothing failed, because
        no test looked at sap_worker.

        Asserting over the whole role set is what makes the gap
        impossible: adding a fourth application role cannot quietly skip
        this check.
        """
        rows = _rows(
            "select grantee||':'||privilege_type "
            "from information_schema.role_table_grants "
            "where table_schema='financial_accounting' and table_name='t_fact_2019' "
            "and grantee in ('sap_app','sap_reporting','sap_worker') "
            "order by 1"
        )
        assert rows == [], (
            "direct child-partition grants reopen R-52; access must go "
            f"through the partitioned parent. Found: {rows}"
        )

    def test_the_revoke_function_actually_removes_a_worker_grant(self):
        """The control's EFFECT, not its return value.

        The stale body returned `1` - the count of partitions it looped
        over - whether or not the REVOKE did anything. A control that
        reports success without effect is worse than an absent one,
        because it stops anyone looking. So this test grants, calls, and
        then checks the catalogue.
        """
        _run("SET ROLE sap_migration; "
             "GRANT SELECT, INSERT, UPDATE, DELETE "
             "ON financial_accounting.t_fact_2019 TO sap_worker; RESET ROLE;")
        before = _one(
            "select count(*) from information_schema.role_table_grants "
            "where table_name='t_fact_2019' and grantee='sap_worker'"
        )
        assert before == "4", f"the grant must exist first, got {before}"

        _run("select sap_config.revoke_partition_access('financial_accounting','t_fact')")

        after = _one(
            "select count(*) from information_schema.role_table_grants "
            "where table_name='t_fact_2019' and grantee='sap_worker'"
        )
        assert after == "0", (
            "revoke_partition_access reported success but left "
            f"{after} sap_worker grant(s) on the child partition"
        )

    def test_rls_forced_on_parent_and_partition(self):
        rows = _rows("select relname||':'||relrowsecurity::text||':'||relforcerowsecurity::text "
                     "from pg_class c join pg_namespace n on n.oid=c.relnamespace "
                     "where n.nspname='financial_accounting' and relname like 't_fact%' order by relname")
        assert len(rows) >= 2, f"expected parent + partition, got {rows}"
        for r in rows:
            assert r.endswith(":true:true"), f"RLS not enabled+forced: {r}"

    def test_security_posture_is_clean(self):
        for line in _rows("select finding||'='||count from sap_config.v_security_posture"):
            assert line.endswith("=0"), f"posture violation: {line}"


# ------------------------------------------------- privilege escalation ---
@pytest.mark.rls
class TestPrivilegeEscalation:
    def test_app_cannot_write_facts(self):
        r = _run(SCOPE + "update financial_accounting.t_fact set amt=0", user="pv_app")
        assert r.returncode != 0

    def test_app_cannot_delete_facts(self):
        r = _run(SCOPE + "delete from financial_accounting.t_fact", user="pv_app")
        assert r.returncode != 0

    def test_app_cannot_truncate_facts(self):
        r = _run("truncate financial_accounting.t_fact", user="pv_app")
        assert r.returncode != 0

    def test_app_cannot_create_table(self):
        r = _run("create table financial_accounting.evil(x int)", user="pv_app")
        assert r.returncode != 0

    def test_app_cannot_alter_table(self):
        r = _run("alter table financial_accounting.t_fact add column evil int", user="pv_app")
        assert r.returncode != 0

    def test_app_cannot_drop_table(self):
        r = _run("drop table financial_accounting.t_fact", user="pv_app")
        assert r.returncode != 0

    def test_app_cannot_disable_rls(self):
        r = _run("alter table financial_accounting.t_fact disable row level security", user="pv_app")
        assert r.returncode != 0

    def test_app_cannot_drop_policy(self):
        r = _run("drop policy p_company_source on financial_accounting.t_fact", user="pv_app")
        assert r.returncode != 0

    def test_app_cannot_set_role_to_migration(self):
        r = _run("set role sap_migration", user="pv_app")
        assert r.returncode != 0

    def test_app_cannot_set_role_to_worker(self):
        r = _run("set role sap_worker", user="pv_app")
        assert r.returncode != 0

    def test_reporting_cannot_set_role_to_app(self):
        r = _run("set role sap_app", user="pv_rpt")
        assert r.returncode != 0

    def test_app_cannot_execute_guard_function(self):
        r = _run("select sap_config.apply_role_guards('pv_app','migration')", user="pv_app")
        assert r.returncode != 0

    def test_app_cannot_execute_rls_apply_function(self):
        r = _run("select sap_config.apply_fact_rls('financial_accounting','t_fact')", user="pv_app")
        assert r.returncode != 0

    def test_no_sap_role_can_bypass_rls(self):
        assert _one("select count(*) from pg_roles where rolname like 'sap\\_%' "
                    "and rolbypassrls") == "0"

    def test_group_roles_are_noinherit(self):
        """Group roles must not chain privileges upward to each other."""
        for role in APP_ROLES + ["sap_migration"]:
            got = _one(f"select rolinherit::text from pg_roles where rolname='{role}'")
            assert got == "false", f"{role} has INHERIT; membership could chain"

    def test_no_group_role_is_member_of_another(self):
        """A PERMISSION role must not inherit another's privileges.

        Scoped to the four NOLOGIN permission roles by name, not to
        `sap\\_%`. The broader pattern also matched a LOGIN identity's
        membership of its permission role - which is the architecture
        §2 requires, not an escalation:

            sap_app_login       -> sap_app
            sap_import_login    -> sap_worker
            sap_export_login    -> sap_reporting
            sap_migration_login -> sap_migration

        The hazard this guards against is `sap_app` gaining
        `sap_worker`'s write rights, or `sap_worker` gaining
        `sap_migration`'s DDL. A login that is a member of exactly one
        permission role chains nothing: it has that role's privileges
        and no path to another's. `test_runtime_login_grants_exactly_one_role`
        below pins the "exactly one" half, which is what makes this
        true.
        """
        group_roles = "','".join(APP_ROLES + ["sap_migration"])
        n = _one(
            "select count(*) from pg_auth_members m "
            "join pg_roles r on r.oid=m.roleid "
            "join pg_roles u on u.oid=m.member "
            f"where r.rolname in ('{group_roles}') "
            f"  and u.rolname in ('{group_roles}')"
        )
        assert n == "0", "a sap_ permission role is a member of another"

    def test_runtime_login_grants_exactly_one_role(self):
        """A login identity must hold exactly one permission role.

        This is what makes the test above sufficient. A login that was
        a member of both `sap_app` and `sap_worker` would hold the
        union of their privileges - the request path able to write the
        fact table - without either permission role being a member of
        the other, so the chaining test would not see it.
        """
        rows = _one(
            "select coalesce(string_agg(u.rolname || '->' || "
            "  r.rolname, ',' order by u.rolname, r.rolname), '') "
            "from pg_auth_members m "
            "join pg_roles r on r.oid=m.roleid "
            "join pg_roles u on u.oid=m.member "
            r"where u.rolname like '%\_login'"
        )
        pairs = [p for p in rows.split(",") if p]
        logins = [p.split("->")[0] for p in pairs]
        duplicated = {x for x in logins if logins.count(x) > 1}
        assert not duplicated, (
            f"these login identities hold more than one permission "
            f"role, so they hold the union of their privileges: "
            f"{sorted(duplicated)} (all: {pairs})"
        )


# --------------------------------------------------- session / pool scope ---
@pytest.mark.rls
class TestSessionScopeIsolation:
    def test_scope_does_not_persist_to_a_new_session(self):
        _run(SCOPE + "select 1", user="pv_app")
        assert _one("select count(*) from financial_accounting.t_fact", user="pv_app") == "0"

    def test_reset_clears_scope(self):
        """RESET ALL must clear the scope, returning the session to fail-closed."""
        r = _run(SCOPE + "reset all; select count(*) from financial_accounting.t_fact", user="pv_app")
        rows = [l for l in r.stdout.splitlines() if l.strip() and l.strip() not in TAGS]
        assert rows and rows[-1] == "0", f"scope survived RESET ALL: {rows}"

    def test_scope_payload_is_inert(self):
        _run("select set_config('app.company_codes','6400'';DROP TABLE financial_accounting.t_fact;--',false)")
        assert _one("select count(*) from financial_accounting.t_fact") == "2"

    def test_empty_scope_yields_empty_array(self):
        assert _one("select coalesce(array_length(sap_config.current_company_codes(),1),0)") == "0"
