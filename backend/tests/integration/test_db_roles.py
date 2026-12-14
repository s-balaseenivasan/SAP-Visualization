"""Database role isolation and RLS enforcement (requirement 5, 6).

Integration tests against the retained sap_bench database. Skipped
automatically when psql or the database is unavailable, so the unit
suite stays runnable anywhere.
"""
from __future__ import annotations

import os
import shutil
import subprocess

import pytest

PSQL = os.environ.get("PSQL_BIN", r"C:\Program Files\PostgreSQL\18\bin\psql.exe")
HOST, DB, SUPER = "127.0.0.1", "sap_bench", "postgres"


def _psql(sql: str, user: str = SUPER) -> subprocess.CompletedProcess:
    return subprocess.run(
        [PSQL, "-h", HOST, "-U", user, "-d", DB, "-At", "-c", sql],
        capture_output=True, text=True, timeout=60,
    )


def _rows(sql: str, user: str = SUPER) -> list[str]:
    """Result rows only.

    psql echoes a status line ("SET") for each non-query statement, so a
    scoped query returns e.g. "SET
SET
0". Strip those command tags
    rather than the data.
    """
    out = _psql(sql, user)
    tags = {"SET", "BEGIN", "COMMIT", "ROLLBACK", "RESET"}
    return [ln for ln in out.stdout.splitlines() if ln.strip() and ln.strip() not in tags]


def _available() -> bool:
    if not (os.path.exists(PSQL) or shutil.which("psql")):
        return False
    try:
        return _psql("select 1").returncode == 0
    except Exception:
        return False


pytestmark = [
    pytest.mark.integration,
    pytest.mark.database,
    pytest.mark.security,
    pytest.mark.skipif(
    not _available(), reason="sap_bench PostgreSQL not reachable"
),
]


@pytest.fixture(scope="module", autouse=True)
def fixture_table():
    _psql("""
        DROP TABLE IF EXISTS rls_it;
        CREATE TABLE rls_it AS
          SELECT bukrs, 'ECC-PRD'::text AS source_system, belnr, dmshb
          FROM fi_line_item_flat LIMIT 5000;
        UPDATE rls_it SET bukrs='1885'
          WHERE ctid IN (SELECT ctid FROM rls_it LIMIT 300);
        ALTER TABLE rls_it ENABLE ROW LEVEL SECURITY;
        ALTER TABLE rls_it FORCE  ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS p_company ON rls_it;
        CREATE POLICY p_company ON rls_it FOR SELECT
          TO sap_app, sap_reporting, sap_worker
          USING (bukrs = ANY (sap_config.current_company_codes())
             AND source_system = ANY (sap_config.current_source_systems()));
        DROP ROLE IF EXISTS it_app; CREATE ROLE it_app LOGIN IN ROLE sap_app;
        DROP ROLE IF EXISTS it_rpt; CREATE ROLE it_rpt LOGIN IN ROLE sap_reporting;
        GRANT USAGE ON SCHEMA public, sap_config TO it_app, it_rpt;
        GRANT SELECT ON rls_it TO it_app, it_rpt;
        SELECT sap_config.apply_role_guards('it_app','app');
        SELECT sap_config.apply_role_guards('it_rpt','reporting');
    """)
    yield
    _psql("DROP TABLE IF EXISTS rls_it; DROP ROLE IF EXISTS it_app; DROP ROLE IF EXISTS it_rpt;")


SCOPE = "set app.company_codes='6400'; set app.source_systems='ECC-PRD'; "


@pytest.mark.rls
class TestRlsFailClosed:
    def test_no_scope_set_yields_zero_rows(self):
        out = _psql("select count(*) from rls_it", user="it_app")
        assert out.stdout.strip() == "0", "RLS must fail CLOSED, not open"

    def test_scoped_session_sees_only_its_company(self):
        assert _rows(SCOPE + "select distinct bukrs from rls_it", "it_app") == ["6400"]

    def test_cross_company_read_returns_nothing(self):
        assert _rows(SCOPE + "select count(*) from rls_it where bukrs='1885'", "it_app") == ["0"]

    def test_wrong_source_system_yields_zero(self):
        assert _rows("set app.company_codes='6400'; set app.source_systems='OTHER'; "
                     "select count(*) from rls_it", "it_app") == ["0"]

    def test_superuser_sees_both_companies(self):
        r = _psql("select count(distinct bukrs) from rls_it")
        assert r.stdout.strip() == "2"


class TestLeastPrivilege:
    def test_app_role_cannot_write_historical_data(self):
        r = _psql(SCOPE + "update rls_it set dmshb=0", user="it_app")
        assert r.returncode != 0 and "permission denied" in r.stderr.lower()

    def test_app_role_cannot_create_objects(self):
        r = _psql("create table it_evil(x int)", user="it_app")
        assert r.returncode != 0

    def test_app_role_cannot_disable_rls(self):
        r = _psql("alter table rls_it disable row level security", user="it_app")
        assert r.returncode != 0 and "must be owner" in r.stderr.lower()

    def test_app_role_cannot_drop_policy(self):
        r = _psql("drop policy p_company on rls_it", user="it_app")
        assert r.returncode != 0

    def test_reporting_role_is_read_only(self):
        r = _psql("create temp table it_t as select 1", user="it_rpt")
        assert r.returncode != 0 and "read-only" in r.stderr.lower()

    def test_no_sap_role_bypasses_rls(self):
        r = _psql("select count(*) from pg_roles "
                  "where rolname like 'sap_%' and rolbypassrls")
        assert r.stdout.strip() == "0"


@pytest.mark.rls
class TestRoleGuards:
    def test_reporting_login_role_has_statement_timeout(self):
        r = _psql("show statement_timeout", user="it_rpt")
        assert r.stdout.strip() == "1min"

    def test_reporting_login_role_is_read_only(self):
        r = _psql("show default_transaction_read_only", user="it_rpt")
        assert r.stdout.strip() == "on"

    def test_app_login_role_has_statement_timeout(self):
        r = _psql("show statement_timeout", user="it_app")
        assert r.stdout.strip() == "30s"

    def test_guards_rejected_for_unknown_role(self):
        r = _psql("select sap_config.apply_role_guards('no_such_role','app')")
        assert r.returncode != 0

    def test_guards_rejected_for_unknown_kind(self):
        r = _psql("select sap_config.apply_role_guards('it_app','bogus')")
        assert r.returncode != 0


class TestSelectionConfigConstraints:
    def test_injection_shaped_identifier_rejected(self):
        r = _psql("insert into sap_config.tcode_selection_config "
                  "(t_code,dataset_id,supported_modes,default_mode,business_date_field) "
                  "values ('IT1','X',ARRAY['A']::char(1)[],'A','budat; DROP TABLE x--')")
        assert r.returncode != 0

    def test_default_mode_must_be_supported(self):
        r = _psql("insert into sap_config.tcode_selection_config "
                  "(t_code,dataset_id,supported_modes,default_mode,business_date_field) "
                  "values ('IT2','X',ARRAY['A']::char(1)[],'C','budat')")
        assert r.returncode != 0

    def test_mode_b_requires_fiscal_fields(self):
        r = _psql("insert into sap_config.tcode_selection_config "
                  "(t_code,dataset_id,supported_modes,default_mode) "
                  "values ('IT3','X',ARRAY['B']::char(1)[],'B')")
        assert r.returncode != 0
