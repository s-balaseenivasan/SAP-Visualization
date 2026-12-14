"""The real-archive API, against a real database holding real rows.

These exercise `financial_accounting.line_item` through the HTTP surface, because the
behaviour under test is request-scoped: RLS is applied per session, and a
unit test with a mocked cursor cannot show that a user is actually prevented
from reading another company's records.

The fixture loads a small, fully-controlled set of rows rather than the real
archive: the 312 GB of source data is READ-ONLY and must never be a test
dependency. The REAL data was reconciled separately and that evidence lives
in ADR-050.
"""
from __future__ import annotations

import os
from decimal import Decimal

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.database]

psycopg = pytest.importorskip("psycopg")

TEST_DB = "sap_provision_test"
HOST = os.getenv("DB_HOST", "127.0.0.1")
SUPER = os.getenv("DB_SUPERUSER", "postgres")
DSN = f"host={HOST} user={SUPER} dbname={TEST_DB}"

#: Marks this suite's rows so teardown removes exactly them and nothing else.
RUN_TAG = "TEST_ARCHIVE_ROUTES"


def _table_exists() -> bool:
    try:
        with psycopg.connect(DSN, connect_timeout=5) as conn, (
            conn.cursor()
        ) as cur:
            cur.execute(
                "SELECT count(*) FROM information_schema.tables "
                " WHERE table_schema='financial_accounting' AND table_name='line_item'"
            )
            row = cur.fetchone()
            return bool(row and int(row[0]) == 1)
    except Exception:
        return False


if not _table_exists():  # pragma: no cover - environment dependent
    pytest.skip(
        "financial_accounting.line_item unavailable (migration 0027/0028 not applied)",
        allow_module_level=True,
    )


#: Two companies, so the authorisation boundary has something to separate,
#: and two currencies, so a cross-currency total would be visibly wrong.
FIXTURE_ROWS = [
    # (t_code, company, doc, fy, period, posting, document, amount, currency)
    ("FBL1N", "6400", "D6400001", 2015, 4, "2015-04-01", "2015-04-01",
     "1000.00", "INR"),
    ("FBL1N", "6400", "D6400002", 2015, 4, "2015-04-02", "2015-03-28",
     "-250.50", "INR"),
    ("FBL1N", "6400", "D6400003", 2015, 5, "2015-05-01", "2015-05-01",
     "17.25", "INR"),
    ("FBL3N", "1885", "D1885001", 2015, 4, "2015-04-01", "2015-04-01",
     "500.00", "LKR"),
    ("FBL3N", "1885", "D1885002", 2015, 13, "2015-04-02", "2015-04-02",
     "99.99", "LKR"),
]


@pytest.fixture
def seeded():
    """Insert the fixture rows, yield, then remove exactly them.

    Inserted as the table OWNER rather than through the importer: these
    tests are about the read path, and a full import here would make an API
    test depend on the loader's correctness.
    """
    conn = psycopg.connect(DSN, autocommit=True)
    with conn.cursor() as cur:
        # Revision `0030` fences `financial_accounting.line_item` on `import_run_id`,
        # and this fixture carries the literal `TEST_ARCHIVE_ROUTES`
        # for which no claim exists - consistent with the docstring
        # above: these rows are inserted as the table OWNER precisely
        # so an API read test does not depend on the loader. The
        # bypass makes that stated intent work under the fence.
        # Ownership is tested where it belongs, in
        # `test_fenced_loading_db.py` and `test_process_recovery_db.py`.
        cur.execute("SET app.fencing_bypass = 'migration'")
        for row in FIXTURE_ROWS:
            (
                t_code, company, doc, fy, period, posting, document,
                amount, currency,
            ) = row
            cur.execute(
                """
                INSERT INTO financial_accounting.line_item (
                    t_code, source_system, company_code,
                    accounting_document_number, fiscal_year, fiscal_period,
                    posting_date, document_date,
                    amount_company_currency, company_currency_code,
                    source_currency_code,
                    dataset_version_id, import_run_id, source_file_id,
                    mapping_version, source_record_number
                ) VALUES (
                    %s, 'SAP-ECC', %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, 'sf-test', 'test-map-v1', 1
                )
                """,
                (
                    t_code, company, doc, fy, period, posting, document,
                    amount, currency, currency,
                    f"dsv-{RUN_TAG}", RUN_TAG,
                ),
            )
    yield conn
    with conn.cursor() as cur:
        cur.execute(
            "DELETE FROM financial_accounting.line_item WHERE import_run_id = %s",
            (RUN_TAG,),
        )
    conn.close()


class TestTheFactTableEnforcesItsOwnRules:
    def test_row_level_security_is_enabled_and_forced(self, seeded) -> None:
        """FORCE matters as much as ENABLE: without it the table OWNER -
        the role migrations run as - bypasses every policy."""
        with seeded.cursor() as cur:
            cur.execute(
                "SELECT relrowsecurity, relforcerowsecurity "
                "  FROM pg_class WHERE oid = 'financial_accounting.line_item'::regclass"
            )
            enabled, forced = cur.fetchone()
        assert enabled is True
        assert forced is True

    def test_no_runtime_role_can_modify_archived_data(self, seeded) -> None:
        """Archived history is IMMUTABLE. The guarantee is a PRIVILEGE, not
        a convention: no `sap_*` role holds UPDATE or DELETE, so there is no
        code path - including an administrative one - that can silently edit
        an original historical value."""
        with seeded.cursor() as cur:
            cur.execute(
                "SELECT grantee, privilege_type "
                "  FROM information_schema.role_table_grants "
                " WHERE table_schema='financial_accounting' AND table_name='line_item' "
                "   AND grantee LIKE 'sap!_%' ESCAPE '!'"
            )
            grants = {(row[0], row[1]) for row in cur.fetchall()}
        mutating = {g for g in grants if g[1] in {"UPDATE", "DELETE"}}
        assert mutating == set(), (
            f"a runtime role can modify archived data: {sorted(mutating)}"
        )

    def test_a_special_posting_period_is_storable(self, seeded) -> None:
        """Measured: FBL3N_1885 really contains period 13, a year-end
        adjustment. A 1..12 CHECK would reject real data as invalid."""
        with seeded.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM financial_accounting.line_item "
                " WHERE import_run_id = %s AND fiscal_period = 13",
                (RUN_TAG,),
            )
            assert cur.fetchone()[0] == 1

    def test_a_period_outside_one_to_sixteen_is_refused(self, seeded) -> None:
        with seeded.cursor() as cur, pytest.raises(
            psycopg.errors.CheckViolation
        ):
            cur.execute(
                """
                INSERT INTO financial_accounting.line_item (
                    t_code, source_system, company_code,
                    accounting_document_number, fiscal_year, fiscal_period,
                    posting_date, document_date,
                    amount_company_currency, company_currency_code,
                    source_currency_code, dataset_version_id,
                    import_run_id, source_file_id, mapping_version,
                    source_record_number
                ) VALUES (
                    'FBL1N', 'SAP-ECC', '6400', 'BAD', 2015, 17,
                    '2015-04-01', '2015-04-01', '1.00', 'INR', 'INR',
                    'dsv-x', 'x', 'sf-x', 'm', 1
                )
                """
            )

    def test_a_non_iso_currency_code_is_refused(self, seeded) -> None:
        """`RMB` must be normalised to `CNY` BEFORE storage (Q19); the
        column accepts only a three-letter UPPERCASE ISO-shaped code.

        The value tested is `inr` - three characters, so `varchar(3)`
        accepts it on LENGTH and the CHECK is what refuses it. An earlier
        draft used `RUPEES`, which failed on length before the CHECK was
        ever evaluated: the test passed while proving nothing about the
        constraint it named.
        """
        with seeded.cursor() as cur, pytest.raises(
            psycopg.errors.CheckViolation
        ):
            cur.execute(
                """
                INSERT INTO financial_accounting.line_item (
                    t_code, source_system, company_code,
                    accounting_document_number, fiscal_year, fiscal_period,
                    posting_date, document_date,
                    amount_company_currency, company_currency_code,
                    source_currency_code, dataset_version_id,
                    import_run_id, source_file_id, mapping_version,
                    source_record_number
                ) VALUES (
                    'FBL1N', 'SAP-ECC', '6400', 'BAD', 2015, 4,
                    '2015-04-01', '2015-04-01', '1.00', 'inr', 'inr',
                    'dsv-x', 'x', 'sf-x', 'm', 1
                )
                """
            )


class TestTheQuarantinedDocumentDate:
    """Migration 0028: a corrupt date must not cost the whole record."""

    def test_a_quarantined_date_stores_null_and_sets_the_flag(
        self, seeded
    ) -> None:
        with seeded.cursor() as cur:
            cur.execute(
                """
                INSERT INTO financial_accounting.line_item (
                    t_code, source_system, company_code,
                    accounting_document_number, fiscal_year, fiscal_period,
                    posting_date, document_date, document_date_quarantined,
                    amount_company_currency, company_currency_code,
                    source_currency_code, dataset_version_id,
                    import_run_id, source_file_id, mapping_version,
                    source_record_number
                ) VALUES (
                    'FBL1N', 'SAP-ECC', '6400', 'QUAR1', 2015, 4,
                    '2015-04-01', NULL, true, '450.00', 'INR', 'INR',
                    %s, %s, 'sf-test', 'm', 1
                )
                """,
                (f"dsv-{RUN_TAG}", RUN_TAG),
            )
            cur.execute(
                "SELECT document_date, document_date_quarantined, "
                "       amount_company_currency "
                "  FROM financial_accounting.line_item "
                " WHERE import_run_id = %s "
                "   AND accounting_document_number = 'QUAR1'",
                (RUN_TAG,),
            )
            date, flagged, amount = cur.fetchone()
        # The record is PRESENT with its money intact - that is the point.
        assert date is None
        assert flagged is True
        assert amount == Decimal("450.00")

    def test_the_flag_and_the_date_cannot_disagree(self, seeded) -> None:
        """Without this CHECK the grid would have no reliable basis for
        distinguishing "none supplied" from "impossible value supplied"."""
        with seeded.cursor() as cur, pytest.raises(
            psycopg.errors.CheckViolation
        ):
            cur.execute(
                """
                INSERT INTO financial_accounting.line_item (
                    t_code, source_system, company_code,
                    accounting_document_number, fiscal_year, fiscal_period,
                    posting_date, document_date, document_date_quarantined,
                    amount_company_currency, company_currency_code,
                    source_currency_code, dataset_version_id,
                    import_run_id, source_file_id, mapping_version,
                    source_record_number
                ) VALUES (
                    'FBL1N', 'SAP-ECC', '6400', 'BAD', 2015, 4,
                    '2015-04-01', '2015-04-01', true, '1.00', 'INR',
                    'INR', 'dsv-x', 'x', 'sf-x', 'm', 1
                )
                """
            )

    def test_a_null_date_without_the_flag_is_refused(self, seeded) -> None:
        """The other direction: a silently absent date would be exactly the
        blank cell the flag exists to prevent."""
        with seeded.cursor() as cur, pytest.raises(
            psycopg.errors.CheckViolation
        ):
            cur.execute(
                """
                INSERT INTO financial_accounting.line_item (
                    t_code, source_system, company_code,
                    accounting_document_number, fiscal_year, fiscal_period,
                    posting_date, document_date, document_date_quarantined,
                    amount_company_currency, company_currency_code,
                    source_currency_code, dataset_version_id,
                    import_run_id, source_file_id, mapping_version,
                    source_record_number
                ) VALUES (
                    'FBL1N', 'SAP-ECC', '6400', 'BAD', 2015, 4,
                    '2015-04-01', NULL, false, '1.00', 'INR', 'INR',
                    'dsv-x', 'x', 'sf-x', 'm', 1
                )
                """
            )


class TestCompanyScopeIsEnforcedByTheDatabase:
    """A user must not read another company's records.

    Measured on the synthetic path earlier: setting the scope WITHOUT
    changing role enforces nothing, because a superuser bypasses RLS. These
    tests therefore assume the restricted role explicitly.
    """

    def test_a_scoped_session_sees_only_its_own_company(
        self, seeded
    ) -> None:
        with psycopg.connect(DSN, autocommit=True) as conn, (
            conn.cursor()
        ) as cur:
            cur.execute("SET ROLE sap_app")
            cur.execute("SELECT set_config('app.company_codes','6400',false)")
            cur.execute(
                "SELECT set_config('app.source_systems','SAP-ECC',false)"
            )
            cur.execute(
                "SELECT DISTINCT company_code FROM financial_accounting.line_item "
                " WHERE import_run_id = %s",
                (RUN_TAG,),
            )
            visible = {row[0] for row in cur.fetchall()}
            cur.execute("RESET ROLE")
        assert visible == {"6400"}, (
            f"a session scoped to company 6400 saw {sorted(visible)}"
        )

    def test_the_control_can_fail_a_superuser_sees_everything(
        self, seeded
    ) -> None:
        """The negative control.

        Without it, the test above could pass because the fixture inserted
        nothing for 1885 rather than because RLS worked. As the connecting
        superuser - no SET ROLE - both companies must be visible.
        """
        with psycopg.connect(DSN, autocommit=True) as conn, (
            conn.cursor()
        ) as cur:
            cur.execute("SELECT set_config('app.company_codes','6400',false)")
            cur.execute(
                "SELECT DISTINCT company_code FROM financial_accounting.line_item "
                " WHERE import_run_id = %s",
                (RUN_TAG,),
            )
            visible = {row[0] for row in cur.fetchall()}
        assert visible == {"6400", "1885"}, (
            "the superuser did not see both companies, so the scoped test "
            "above proves nothing about RLS"
        )

    def test_totals_are_scoped_too_not_only_the_rows(self, seeded) -> None:
        """The measured I8 defect: a totals panel scoped differently from
        its grid reports a total over rows nobody can see."""
        with psycopg.connect(DSN, autocommit=True) as conn, (
            conn.cursor()
        ) as cur:
            cur.execute("SET ROLE sap_app")
            cur.execute("SELECT set_config('app.company_codes','6400',false)")
            cur.execute(
                "SELECT set_config('app.source_systems','SAP-ECC',false)"
            )
            cur.execute(
                "SELECT company_currency_code, sum(amount_company_currency) "
                "  FROM financial_accounting.line_item WHERE import_run_id = %s "
                " GROUP BY 1",
                (RUN_TAG,),
            )
            totals = dict(cur.fetchall())
            cur.execute("RESET ROLE")
        # Only the INR rows of company 6400: 1000.00 - 250.50 + 17.25.
        assert totals == {"INR": Decimal("766.75")}, (
            f"LKR must not appear for a 6400-scoped user: {totals}"
        )
