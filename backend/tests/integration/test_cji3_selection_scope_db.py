"""Q3 (owner, 2026-12-08): CJI3 visibility follows the PROJECT's company, KSB1's does not change.

Migration 0056 rewrote both policies on `controlling.cost_center_line_item` to scope on
`coalesce(selection_company_code, company_code)`. These tests drive the real RLS path as
`sap_app`, in BOTH directions, and every row they write lives inside ONE transaction that is
rolled back, so the shared test database is left exactly as found (a fixture that leaves rows
behind has already impersonated a security defect in this project).

Mutation-tested 2026-12-08 on `sap_provision_test`, restored by `downgrade 0055 && upgrade head`:
* SELECT policy put back to `company_code` only -> 2 of 7 fail (both CJI3 visibility tests).
* CHECK `cji3_scope_columns` dropped as well -> the three CHECK tests fail too (5 of 7).
Q3 was then split into its own revision (owner, "keep 0056, split Q3"): 0058 returns the
policies to `company_code`, 0059 re-arms Q3. Re-mutated by `downgrade 0058` (Q3 alone reverted,
both policies) -> 3 of 7 fail: both visibility directions AND the write-path test.
The CHECK is a SECURITY control (migration 0057): without it a non-CJI3 row could write a
selection company and change which company can see it.
"""
from __future__ import annotations

import os
import uuid

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.database]

TEST_DB = "sap_provision_test"
DSN = f"host={os.getenv('DB_HOST', '127.0.0.1')} user={os.getenv('DB_SUPERUSER', 'postgres')} dbname={TEST_DB}"
psycopg = pytest.importorskip("psycopg")

TABLE = "controlling.cost_center_line_item"


def _ready() -> bool:
    try:
        with psycopg.connect(DSN, connect_timeout=5) as conn:
            return bool(conn.execute(
                "SELECT count(*) FROM information_schema.columns WHERE table_schema = 'controlling'"
                " AND table_name = 'cost_center_line_item' AND column_name = 'selection_company_code'"
            ).fetchone()[0])
    except Exception:  # noqa: BLE001 - environment probe
        return False


if not _ready():  # pragma: no cover - environment dependent
    pytest.fail(f"{TEST_DB} lacks migration 0056: run `alembic -x db={TEST_DB} upgrade head`",
                pytrace=False)


@pytest.fixture()
def tx():
    """One transaction, always rolled back. Yields (cursor, marker)."""
    conn = psycopg.connect(DSN)
    try:
        cur = conn.cursor()
        # Fixture rows only, never committed: the fence guards worker writes, and these rows
        # are rolled back before the transaction ends (reason recorded, per project rule).
        cur.execute("SET LOCAL app.fencing_bypass = 'migration'")
        yield cur, f"test-q3-{uuid.uuid4().hex[:12]}"
    finally:
        conn.rollback()
        conn.close()


def _insert(cur, marker: str, *, t_code: str, company: str, selection: str | None,
            controlling_area: str | None = "6400") -> None:
    cur.execute(
        f"""INSERT INTO {TABLE} (
              source_system, fiscal_year, posting_date, company_code, line_item_number,
              controlling_document_number, fiscal_period, controlling_area_code,
              source_transaction_currency_code, extraction_system, t_code, dataset_id,
              extraction_run_id, original_source_file, original_source_row_number,
              dataset_version_id, import_run_id, source_file_id, mapping_version,
              source_record_number, selection_company_code)
            VALUES ('SAP-ECC', 2019, '2019-05-01', %s, 1, '1', 8, %s, 'INR', 'TEST', %s, %s,
                    'TEST', 'test.csv', 1, %s, 'TEST', 'TEST', 'TEST', 1, %s)""",
        (company, controlling_area, t_code, f"{t_code}_TEST", marker, selection),
    )


def _visible(cur, marker: str, companies: str) -> list[tuple[str, str, str | None]]:
    cur.execute("SET LOCAL ROLE sap_app")
    cur.execute("SELECT set_config('app.company_codes', %s, true)", (companies,))
    cur.execute("SELECT set_config('app.source_systems', 'SAP-ECC', true)")
    cur.execute(
        f"SELECT t_code, company_code, selection_company_code FROM {TABLE} "
        " WHERE dataset_version_id = %s ORDER BY t_code, company_code", (marker,))
    rows = cur.fetchall()
    cur.execute("RESET ROLE")
    return rows


def test_a_6400_user_sees_other_company_lines_on_6400_projects(tx) -> None:
    cur, m = tx
    _insert(cur, m, t_code="CJI3", company="T834", selection="6400", controlling_area=None)
    _insert(cur, m, t_code="CJI3", company="1885", selection="6400", controlling_area=None)
    assert _visible(cur, m, "6400") == [("CJI3", "1885", "6400"), ("CJI3", "T834", "6400")]


def test_the_rows_own_company_grants_nothing_on_another_companys_project(tx) -> None:
    # The accepted consequence of Q3: a 1885-only user does NOT see 1885 lines on 6400 projects.
    cur, m = tx
    _insert(cur, m, t_code="CJI3", company="1885", selection="6400", controlling_area=None)
    _insert(cur, m, t_code="CJI3", company="T834", selection="6400", controlling_area=None)
    assert _visible(cur, m, "1885") == []
    assert _visible(cur, m, "T834") == []


def test_ksb1_visibility_is_unchanged(tx) -> None:
    cur, m = tx
    _insert(cur, m, t_code="KSB1", company="6400", selection=None)
    _insert(cur, m, t_code="KSB1", company="1885", selection=None, controlling_area="1885")
    assert _visible(cur, m, "6400") == [("KSB1", "6400", None)]
    assert _visible(cur, m, "1885") == [("KSB1", "1885", None)]


def test_a_ksb1_row_cannot_claim_a_selection_company(tx) -> None:
    # Otherwise any non-CJI3 writer could widen its own row's visibility.
    cur, m = tx
    with pytest.raises(psycopg.errors.CheckViolation, match="cji3_scope_columns"):
        _insert(cur, m, t_code="KSB1", company="1885", selection="6400")


def test_a_cji3_row_must_carry_its_selection_company(tx) -> None:
    cur, m = tx
    with pytest.raises(psycopg.errors.CheckViolation, match="cji3_scope_columns"):
        _insert(cur, m, t_code="CJI3", company="6400", selection=None, controlling_area=None)


def test_controlling_area_is_still_required_for_everything_but_cji3(tx) -> None:
    cur, m = tx
    with pytest.raises(psycopg.errors.CheckViolation, match="cji3_scope_columns"):
        _insert(cur, m, t_code="KSB1", company="6400", selection=None, controlling_area=None)


def test_the_write_path_applies_the_same_scope(tx) -> None:
    # A worker scoped to 1885 cannot write a line onto a 6400 project, and vice versa it can.
    cur, m = tx
    cur.execute("GRANT sap_worker TO CURRENT_USER")  # rolled back with the transaction
    cur.execute("SET LOCAL ROLE sap_worker")
    cur.execute("SELECT set_config('app.source_systems', 'SAP-ECC', true)")
    cur.execute("SELECT set_config('app.company_codes', '1885', true)")
    cur.execute("SAVEPOINT s")
    with pytest.raises(psycopg.errors.InsufficientPrivilege, match="row-level security"):
        _insert(cur, m, t_code="CJI3", company="1885", selection="6400", controlling_area=None)
    cur.execute("ROLLBACK TO SAVEPOINT s")
    cur.execute("SELECT set_config('app.company_codes', '6400', true)")
    _insert(cur, m, t_code="CJI3", company="1885", selection="6400", controlling_area=None)


def test_0059_refuses_to_arm_q3_without_the_check() -> None:
    """Q3's policy is only safe with CHECK cji3_scope_columns; 0059 must refuse without it.

    Drives the revision's own upgrade() inside one transaction that is always rolled back.
    """
    import importlib.util
    from pathlib import Path

    sqlalchemy = pytest.importorskip("sqlalchemy")
    from alembic.operations import Operations
    from alembic.runtime.migration import MigrationContext

    path = next((Path(__file__).resolve().parents[2] / "alembic" / "versions").glob("0059_*.py"))
    spec = importlib.util.spec_from_file_location("rev0059", path)
    assert spec is not None and spec.loader is not None
    rev = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rev)

    url = f"postgresql+psycopg://{os.getenv('DB_SUPERUSER', 'postgres')}@{os.getenv('DB_HOST', '127.0.0.1')}/{TEST_DB}"
    engine = sqlalchemy.create_engine(url)
    try:
        with engine.connect() as conn:
            tx = conn.begin()
            try:
                conn.exec_driver_sql(f"ALTER TABLE {TABLE} DROP CONSTRAINT cji3_scope_columns")
                with (Operations.context(MigrationContext.configure(conn)),
                      pytest.raises(RuntimeError, match="cji3_scope_columns is missing")):
                    rev.upgrade()
            finally:
                tx.rollback()
    finally:
        engine.dispose()
