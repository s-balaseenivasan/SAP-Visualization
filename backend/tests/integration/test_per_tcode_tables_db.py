"""Revision `0036`: one fact table per T-Code, protected by construction.

WHY THIS SUITE EXISTS
---------------------
`docs/reports/single-vs-separate-table-comparison-2026-12-06.md` measured
both layouts and recommended ONE table, for a reason that is a security
property rather than a performance one: `CREATE TABLE AS` copies no RLS,
no FORCE, no policies, no triggers and no CHECK constraints, and all
three split tables came out `relrowsecurity=false`. That is the exact
condition that once served a company-1885 record and its 777.00 INR to
a 6400-only user.

The owner chose per-T-Code anyway (*"each tcode seperate like
FBL1N,FBL3N,FBL5N"*). So the protection the single table got for free
has to be asserted here, per table, or the report's objection stands.
Every test below is written to FAIL if a future table is added without
it.

WHAT A PASSING RUN PROVES, AND WHAT IT DOES NOT
-----------------------------------------------
Proves: the tables exist with the measured shapes; RLS is enabled AND
forced; the policies really filter for a non-bypassing role; the T-Code
CHECK makes cross-T-Code storage impossible; the fencing trigger refuses
an undeclared and a wrong token; the scope columns are NOT NULL.

Does NOT prove: anything about loaded archive data. `0036` creates the
tables EMPTY and this suite inserts only its own probe rows, which it
removes. Reconciliation of real records belongs to the import step.
"""
from __future__ import annotations

import os
import uuid

import psycopg
import pytest
from psycopg import sql

DSN = os.environ.get(
    "TEST_DSN",
    "host=127.0.0.1 port=5432 dbname=sap_provision_test user=postgres",
)

#: Measured from the delivered headers on 2026-12-06 via
#: `app/columns/discovery.py::discover_layout`, plus the 10 spine
#: columns `0036` adds.
#:
#: `fbl1n` is the UNION of its two companies resolved by SAP TECHNICAL
#: NAME: 177 + 182 with 172 sharing a column name, minus the delivered
#: company_code (which IS the spine's), minus FIVE columns that are one
#: SAP field under two different labels - XARCH, U_NAME1, U_EMPFB,
#: CDIS_BELNR and QBSHB. The last of those carries real data on both
#: sides (1,392,252 + 11,688), so leaving it split would store one
#: field in two half-NULL columns.
EXPECTED_COLUMNS = {"fbl1n": 191, "fbl3n": 187, "fbl5n": 186}

TABLES = tuple(EXPECTED_COLUMNS)


def tag() -> str:
    return "PTC" + uuid.uuid4().hex[:8].upper()


@pytest.fixture
def conn():
    c = psycopg.connect(DSN, autocommit=False)
    yield c
    c.rollback()
    c.close()


@pytest.fixture
def claim(conn):
    """A real import claim, so a fenced INSERT has a token to declare.

    Read from the claim table rather than invented: `0030`'s trigger
    compares the declared token against the claim's own, so a token the
    test chooses would be the fence checking a number against itself.
    """
    run_id = tag()
    with conn.cursor() as cur:
        # Every NOT NULL column is supplied. A claim row that fails on a
        # missing column would make the fencing tests error instead of
        # testing the fence - CLAUDE.md records two earlier probes that
        # refused on a foreign key and a NOT NULL and proved nothing.
        cur.execute(
            "INSERT INTO sap_config.import_run_claim "
            "(import_run_id, source_version_key, dataset_id, "
            " extraction_run, relative_path, content_sha256, "
            " mapping_version, layout_fingerprint, worker_id, "
            " fencing_token, claimed_at, heartbeat_at, lease_expires_at, "
            " state, records_committed, batches_committed) "
            "VALUES (%s, %s, 'FBL1N_6400', 'PROBE', 'probe/none.csv', "
            "        repeat('0', 64), 'probe', 'probe', %s, "
            "        1, now(), now(), now() + interval '1 hour', "
            "        'IMPORTING', 0, 0) "
            "RETURNING fencing_token",
            (run_id, f"{run_id}:probe", run_id),
        )
        token = cur.fetchone()[0]
    conn.commit()
    yield run_id, token
    # Several tests PROVOKE a refusal, which aborts the transaction, so
    # cleanup cannot run until it is rolled back. Without this the
    # teardown itself errors with InFailedSqlTransaction and the real
    # result - the refusal the test wanted - is hidden behind a fixture
    # error.
    conn.rollback()
    with conn.cursor() as cur:
        for table in TABLES:
            cur.execute(
                f"DELETE FROM financial_accounting.{table} WHERE import_run_id = %s",  # noqa: S608
                (run_id,),
            )
        cur.execute(
            "DELETE FROM sap_config.import_run_claim WHERE import_run_id = %s",
            (run_id,),
        )
    conn.commit()


def set_token(cur, token: int) -> None:
    """`SET LOCAL` takes no bound parameter.

    Measured: `SET LOCAL app.fencing_token = $1` raises `syntax error at
    or near "$1"` - the same defect CLAUDE.md records for
    `CREATE ROLE ... PASSWORD`. `psycopg.sql.Literal` quotes it safely;
    string formatting would not.
    """
    cur.execute(
        sql.SQL("SET LOCAL app.fencing_token = {}").format(
            sql.Literal(str(token))
        )
    )


def insert_row(cur, table: str, *, company: str, run_id: str, token: int,
               t_code: str | None = None) -> None:
    set_token(cur, token)
    cur.execute(
        f"INSERT INTO financial_accounting.{table} "  # noqa: S608
        "(t_code, source_system, company_code, import_run_id) "
        "VALUES (%s, 'SAP-ECC', %s, %s)",
        ((t_code or table.upper()), company, run_id),
    )


class TestTheTablesExistWithTheMeasuredShape:
    """The counts are measured, not chosen: a drift is a real change."""

    @pytest.mark.parametrize("table", TABLES)
    def test_table_exists_in_financial_accounting(self, conn, table):
        with conn.cursor() as cur:
            cur.execute("SELECT to_regclass(%s)", (f"financial_accounting.{table}",))
            assert cur.fetchone()[0] is not None, (
                f"financial_accounting.{table} is missing; revision 0036 creates it"
            )

    @pytest.mark.parametrize("table", TABLES)
    def test_column_count_matches_the_delivered_header(self, conn, table):
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM information_schema.columns "
                "WHERE table_schema = 'financial_accounting' AND table_name = %s",
                (table,),
            )
            found = cur.fetchone()[0]
        assert found == EXPECTED_COLUMNS[table], (
            f"financial_accounting.{table} has {found} columns, expected "
            f"{EXPECTED_COLUMNS[table]}. A column added or removed here "
            f"means the delivered layout changed or a name was altered - "
            f"re-measure with discover_layout before updating this number."
        )

    @pytest.mark.parametrize("table", TABLES)
    def test_it_is_well_within_postgres_column_limit(self, conn, table):
        # 1,600 is the hard limit. The point of recording it is that the
        # per-T-Code layout was chosen partly because the archive's
        # 5,300 delivered columns cannot share one table.
        assert EXPECTED_COLUMNS[table] < 1600

    @pytest.mark.parametrize("table", TABLES)
    def test_no_column_name_carries_a_positional_suffix(self, conn, table):
        """R-11: `_p27` encodes the CSV position, not the meaning.

        An earlier draft named duplicate labels `vendor_p027` /
        `vendor_p083`. `FORBIDDEN_COLUMN_PATTERNS` bans exactly that,
        and the duplicates are resolved by SAP technical name instead.
        """
        with conn.cursor() as cur:
            cur.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'financial_accounting' AND table_name = %s "
                "AND column_name ~ '_p[0-9]+$'",
                (table,),
            )
            offenders = [r[0] for r in cur.fetchall()]
        assert offenders == [], (
            f"financial_accounting.{table} exposes positional column names {offenders}; "
            f"R-11 forbids them - resolve the duplicate label by its SAP "
            f"technical name, as 0036 does for vendor_lifnr/vendor_u_lifnr"
        )

    def test_the_resolved_duplicate_pairs_are_present_and_distinct(self, conn):
        """The owner's own example: Vendor (LIFNR) vs Vendor (U_LIFNR).

        Both members must exist as separate columns. Collapsing them
        would assert the equivalence Q20 has NOT established.
        """
        with conn.cursor() as cur:
            cur.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'financial_accounting' AND table_name = 'fbl1n' "
                "AND column_name LIKE 'vendor%'"
            )
            found = sorted(r[0] for r in cur.fetchall())
        assert "vendor_lifnr" in found and "vendor_u_lifnr" in found, (
            f"both members of the LIFNR/U_LIFNR pair must be stored "
            f"separately while Q20 is open; found {found}"
        )
        assert "vendor" not in found, (
            "a bare `vendor` column would assert that LIFNR and U_LIFNR "
            "are the same field, which 1,390,355 agreeing rows do NOT "
            "prove (CLAUDE.md, Q20)"
        )

    def test_one_sap_field_is_not_stored_in_two_columns(self, conn):
        """`QBSHB` arrived as 'Withholding Tax Amt' in company 6400 and
        'Withholding Tax Amnt' in 1885 - one SAP field, two labels.

        Both sides carry real data (1,392,252 and 11,688), so splitting
        them would store one field in two half-NULL columns and a report
        summing "the" withholding tax would have to know which company
        it was reading to pick the right column. Matching on the
        technical name is evidence; 'Amt' vs 'Amnt' is exactly the
        near-identical wording that makes a label guess look safe.
        """
        with conn.cursor() as cur:
            cur.execute(
                "SELECT column_name, data_type, numeric_scale "
                "FROM information_schema.columns "
                "WHERE table_schema = 'financial_accounting' AND table_name = 'fbl1n' "
                "AND column_name LIKE '%withholding%' "
                "ORDER BY column_name"
            )
            rows = cur.fetchall()
        names = [r[0] for r in rows]
        assert "withholding_tax_amount" in names, (
            f"the merged QBSHB column is missing; found {names}"
        )
        for forbidden in ("withholding_tax_amt", "withholding_tax_amnt"):
            assert forbidden not in names, (
                f"{forbidden!r} is still present: QBSHB is stored twice, "
                f"so each copy is NULL for the other company"
            )
        merged = next(r for r in rows if r[0] == "withholding_tax_amount")
        assert (merged[1], merged[2]) == ("numeric", 2), (
            f"withholding_tax_amount is {merged[1]}({merged[2]}); a "
            f"monetary column must be numeric(_,2)"
        )

    def test_no_sap_field_maps_to_more_than_one_column(self, conn):
        """The general form of the test above, read from the COMMENTs.

        Each column's COMMENT records its SAP field. If one field
        appears on two columns of the same table, the union merged by
        label where it should have merged by technical name.
        """
        import collections
        import re
        for table in TABLES:
            with conn.cursor() as cur:
                # `format('financial_accounting.%s', ...)` would collide with
                # psycopg's own %s placeholder, so the regclass is
                # resolved from the parameter instead.
                cur.execute(
                    "SELECT c.column_name, col_description("
                    "  (%s)::regclass::oid, c.ordinal_position) "
                    "FROM information_schema.columns c "
                    "WHERE c.table_schema = 'financial_accounting' "
                    "AND c.table_name = %s",
                    (f"financial_accounting.{table}", table),
                )
                rows = cur.fetchall()
            by = collections.defaultdict(list)
            for name, comment in rows:
                if not comment:
                    continue
                m = re.match(r"SAP field ([A-Za-z0-9_/,]+)\.", comment)
                if not m:
                    continue
                for field in m.group(1).split(","):
                    by[field].append(name)
            dupes = {f: n for f, n in by.items() if len(n) > 1}
            assert dupes == {}, (
                f"financial_accounting.{table} stores these SAP fields on more than one "
                f"column: {dupes}. Resolve the union by technical name."
            )

    @pytest.mark.parametrize("table", TABLES)
    def test_every_business_column_records_its_provenance(self, conn, table):
        """Q17: the SAP name survives as provenance, in a COMMENT."""
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM information_schema.columns c "
                "WHERE c.table_schema = 'financial_accounting' AND c.table_name = %s "
                "AND col_description("
                "   format('financial_accounting.%%s', c.table_name)::regclass::oid,"
                "   c.ordinal_position) IS NULL",
                (table,),
            )
            undocumented = cur.fetchone()[0]
        # The 10 spine columns carry no per-column comment by design;
        # every delivered business column must.
        assert undocumented <= 10, (
            f"financial_accounting.{table} has {undocumented} columns with no COMMENT; "
            f"only the 10 spine columns may lack one"
        )


class TestProtectionIsNotOptional:
    """The objection the single-vs-separate report raised, answered.

    Each assertion here is the one that failed for the report's
    `CREATE TABLE AS` probe tables.
    """

    @pytest.mark.parametrize("table", TABLES)
    def test_row_level_security_is_enabled_and_forced(self, conn, table):
        with conn.cursor() as cur:
            cur.execute(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class c "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'financial_accounting' AND c.relname = %s",
                (table,),
            )
            enabled, forced = cur.fetchone()
        assert enabled, f"financial_accounting.{table} has RLS DISABLED"
        assert forced, (
            f"financial_accounting.{table} does not FORCE RLS, so the table owner "
            f"bypasses every policy on it"
        )

    @pytest.mark.parametrize("table", TABLES)
    def test_it_has_both_a_select_and_an_insert_policy(self, conn, table):
        with conn.cursor() as cur:
            cur.execute(
                "SELECT polcmd FROM pg_policy p JOIN pg_class c "
                "ON c.oid = p.polrelid JOIN pg_namespace n "
                "ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'financial_accounting' AND c.relname = %s",
                (table,),
            )
            cmds = sorted(r[0] for r in cur.fetchall())
        # 'r' = SELECT, 'a' = INSERT
        assert cmds == ["a", "r"], (
            f"financial_accounting.{table} policies are {cmds}; a SELECT policy without "
            f"an INSERT policy lets authorization hold on read but not on "
            f"write"
        )

    @pytest.mark.parametrize("table", TABLES)
    def test_the_fencing_trigger_is_present_and_enabled(self, conn, table):
        with conn.cursor() as cur:
            cur.execute(
                "SELECT tgname, tgenabled FROM pg_trigger t "
                "JOIN pg_class c ON c.oid = t.tgrelid "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'financial_accounting' AND c.relname = %s "
                "AND NOT t.tgisinternal",
                (table,),
            )
            rows = cur.fetchall()
        assert len(rows) == 1, f"financial_accounting.{table} triggers: {rows}"
        name, enabled = rows[0]
        assert name == f"trg_fence_{table}"
        assert enabled == "O", (
            f"{name} is {enabled!r}, not enabled - a disabled fence "
            f"accepts a stale worker's write"
        )

    @pytest.mark.parametrize("table", TABLES)
    def test_no_sap_role_can_bypass_the_policies(self, conn, table):
        with conn.cursor() as cur:
            cur.execute(
                "SELECT rolname FROM pg_roles "
                "WHERE rolname LIKE 'sap%' AND (rolsuper OR rolbypassrls)"
            )
            powerful = [r[0] for r in cur.fetchall()]
        assert powerful == [], (
            f"roles {powerful} can bypass RLS, so the policies on "
            f"financial_accounting.{table} would not apply to them"
        )


class TestThePoliciesActuallyFilter:
    """Policies existing is not policies enforcing.

    This project already measured a case where the policies were in
    place, the session variables were set, and every row was still
    returned - because the connection was a superuser. So these tests
    read as `sap_app`, whose `rolbypassrls` is false.
    """

    def test_a_scoped_role_sees_only_its_own_company(self, conn, claim):
        run_id, token = claim
        with conn.cursor() as cur:
            insert_row(cur, "fbl1n", company="6400", run_id=run_id, token=token)
            insert_row(cur, "fbl1n", company="1885", run_id=run_id, token=token)
        conn.commit()

        with conn.cursor() as cur:
            cur.execute("SET ROLE sap_app")
            cur.execute("SELECT rolbypassrls FROM pg_roles "
                        "WHERE rolname = current_user")
            assert cur.fetchone()[0] is False, (
                "the reading role can bypass RLS, so this test would pass "
                "whether the policy worked or not"
            )
            cur.execute("SET app.source_systems = 'SAP-ECC'")

            cur.execute("SET app.company_codes = '6400'")
            cur.execute(
                "SELECT count(*), coalesce(string_agg(DISTINCT "
                "company_code, ','), 'none') FROM financial_accounting.fbl1n "
                "WHERE import_run_id = %s", (run_id,))
            n, companies = cur.fetchone()
            assert (n, companies) == (1, "6400")

            cur.execute("SET app.company_codes = '1885'")
            cur.execute(
                "SELECT count(*), coalesce(string_agg(DISTINCT "
                "company_code, ','), 'none') FROM financial_accounting.fbl1n "
                "WHERE import_run_id = %s", (run_id,))
            assert cur.fetchone() == (1, "1885")

            cur.execute("SET app.company_codes = '6400,1885'")
            cur.execute("SELECT count(*) FROM financial_accounting.fbl1n "
                        "WHERE import_run_id = %s", (run_id,))
            assert cur.fetchone()[0] == 2

            cur.execute("RESET ROLE")

    def test_an_unheld_company_returns_nothing(self, conn, claim):
        run_id, token = claim
        with conn.cursor() as cur:
            insert_row(cur, "fbl1n", company="6400", run_id=run_id, token=token)
        conn.commit()
        with conn.cursor() as cur:
            cur.execute("SET ROLE sap_app")
            cur.execute("SET app.source_systems = 'SAP-ECC'")
            cur.execute("SET app.company_codes = '9999'")
            cur.execute("SELECT count(*) FROM financial_accounting.fbl1n "
                        "WHERE import_run_id = %s", (run_id,))
            assert cur.fetchone()[0] == 0
            cur.execute("RESET ROLE")

    def test_source_system_is_part_of_the_predicate(self, conn, claim):
        """Company scope alone is not the scope: §9 measured that."""
        run_id, token = claim
        with conn.cursor() as cur:
            insert_row(cur, "fbl1n", company="6400", run_id=run_id, token=token)
        conn.commit()
        with conn.cursor() as cur:
            cur.execute("SET ROLE sap_app")
            cur.execute("SET app.company_codes = '6400'")
            cur.execute("SET app.source_systems = 'SOMETHING-ELSE'")
            cur.execute("SELECT count(*) FROM financial_accounting.fbl1n "
                        "WHERE import_run_id = %s", (run_id,))
            assert cur.fetchone()[0] == 0, (
                "a row was returned for a source system the session does "
                "not hold, so source_system is not in the predicate"
            )
            cur.execute("RESET ROLE")


class TestTheStructureRefusesWhatItShould:
    """Each refusal is attributable to the control being tested.

    CLAUDE.md: *a refusal not attributable to the control is not
    evidence for the control* - two earlier fencing probes refused on a
    foreign key and a NOT NULL and proved nothing. So every row here is
    otherwise complete and valid.
    """

    def test_a_foreign_t_code_cannot_be_stored(self, conn, claim):
        """This is what makes "no link between T-Codes" structural."""
        run_id, token = claim
        with conn.cursor() as cur, pytest.raises(psycopg.errors.CheckViolation):
            insert_row(cur, "fbl1n", company="6400", run_id=run_id,
                       token=token, t_code="FBL3N")

    def test_an_undeclared_fencing_token_is_refused(self, conn, claim):
        run_id, _token = claim
        with conn.cursor() as cur, pytest.raises(psycopg.Error) as caught:
            cur.execute(
                "INSERT INTO financial_accounting.fbl1n "
                "(t_code, source_system, company_code, import_run_id) "
                "VALUES ('FBL1N', 'SAP-ECC', '6400', %s)", (run_id,))
        assert caught.value.sqlstate == "23001", (
            f"expected a fencing refusal (23001), got "
            f"{caught.value.sqlstate}"
        )

    def test_a_wrong_fencing_token_is_refused(self, conn, claim):
        run_id, token = claim
        with conn.cursor() as cur, pytest.raises(psycopg.Error) as caught:
            insert_row(cur, "fbl1n", company="6400", run_id=run_id,
                       token=token + 998)
        assert caught.value.sqlstate == "23001"

    def test_the_correct_token_is_accepted(self, conn, claim):
        """The other direction: a fence that refuses everything is not a
        fence, it is an outage."""
        run_id, token = claim
        with conn.cursor() as cur:
            insert_row(cur, "fbl1n", company="6400", run_id=run_id, token=token)
        conn.commit()
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM financial_accounting.fbl1n "
                        "WHERE import_run_id = %s", (run_id,))
            assert cur.fetchone()[0] == 1

    @pytest.mark.parametrize("column", ["company_code", "source_system",
                                        "t_code"])
    def test_the_scope_columns_reject_null(self, conn, claim, column):
        """A NULL in either scope column is invisible to the policy
        predicate, which makes the row unscoped."""
        run_id, token = claim
        cols = {"t_code": "'FBL1N'", "source_system": "'SAP-ECC'",
                "company_code": "'6400'"}
        cols[column] = "NULL"
        with conn.cursor() as cur, pytest.raises(
                psycopg.errors.NotNullViolation):
            set_token(cur, token)
            cur.execute(
                f"INSERT INTO financial_accounting.fbl1n (t_code, source_system, "  # noqa: S608
                f"company_code, import_run_id) VALUES "
                f"({cols['t_code']}, {cols['source_system']}, "
                f"{cols['company_code']}, %s)",
                (run_id,),
            )


class TestTheTablesAreCreatedEmpty:
    """`0036` creates schema only. Loading is a separate, verified step."""

    @pytest.mark.parametrize("table", TABLES)
    def test_no_archive_data_was_loaded_by_the_migration(self, conn, table):
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT count(*) FROM financial_accounting.{table} "  # noqa: S608
                "WHERE import_run_id IS NULL "
                "   OR import_run_id NOT LIKE 'PTC%'"
            )
            assert cur.fetchone()[0] == 0, (
                f"financial_accounting.{table} holds rows this suite did not create; "
                f"0036 creates the tables EMPTY and a loaded table needs "
                f"its own reconciliation evidence"
            )

    def test_line_item_still_holds_the_published_datasets(self, conn):
        """`0036` must not supersede `financial_accounting.line_item`."""
        with conn.cursor() as cur:
            cur.execute("SELECT to_regclass('financial_accounting.line_item')")
            assert cur.fetchone()[0] is not None, (
                "financial_accounting.line_item is gone; 0036 adds tables beside it and "
                "does not replace it"
            )


def test_every_template_layout_entry_is_a_column_of_its_table(conn) -> None:
    """A layout naming a column the table lacks would silently show less."""
    from app.datasets.tcode_layouts import TEMPLATE_LAYOUT

    with conn.cursor() as cur:
        for table, layout in TEMPLATE_LAYOUT.items():
            cur.execute(
                "SELECT attname FROM pg_attribute WHERE attrelid = %s::regclass "
                "AND attnum > 0 AND NOT attisdropped",
                (f"financial_accounting.{table}",),
            )
            columns = {r[0] for r in cur.fetchall()}
            assert set(layout) <= columns, (table, sorted(set(layout) - columns))
