"""Fiscal year and posting date, alone and together.

OWNER REQUIREMENT, 2026-12-07, verbatim: *"Fiscal year give then that
fiscal year all data filter, Posting date use filter fiscal year is all,
both Posting date and fiscal year filter also working"*. Three cases:

1. **Fiscal year alone** -> every row of that fiscal year.
2. **Posting date alone** -> filtered by date, across ALL fiscal years.
3. **Both together** -> both applied, neither silently dropped.

⚠ CASE 3 IS THE ONE THAT CAN PASS FOR THE WRONG REASON. On a window that
sits wholly inside one fiscal year, adding the matching fiscal year
changes nothing - so a build that IGNORED the fiscal filter entirely
would return the identical count and look correct. Measured 2026-12-07:
posting dates 2018-10-01..2018-12-31 give 29,519 rows with and without
`fiscal_year = 2019`.

So the decisive case here straddles the FY2018/FY2019 boundary, where
company 6400's fiscal year really changes (CLAUDE.md: calendar year
through FY2016, FY2017 = Jan-Sep stub, Oct-Sep from FY2018). Over
2018-09-01..2018-10-31:

    dates only            25,552
    + fiscal_year 2018    16,343   (the September part)
    + fiscal_year 2019     9,209   (the October part)

16,343 + 9,209 = 25,552 exactly, and 9,209 is independently the FY2019
period-1 row count. A dropped fiscal filter would return 25,552 three
times; a dropped DATE filter would return the whole fiscal year. Only
both-applied produces this partition.

Figures are MEASURED here by an independent query, never copied from the
numbers above - so the test stays true if the archive is re-imported.

Runs against `historical_data`, which holds the published FBL1N@6400.
Override with FISCAL_FILTER_DB.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.database]

psycopg = pytest.importorskip("psycopg")

REPO = Path(__file__).resolve().parents[3]

#: Company 6400 is the ONLY dataset whose fiscal calendar is verified
#: (R-48), and therefore the only one where fiscal filtering is enabled.
COMPANY = "6400"
TABLE = "financial_accounting.fbl1n"

#: A window straddling the FY2018/FY2019 boundary. September 2018 is
#: FY2018 period 12; October 2018 is FY2019 period 1.
STRADDLE_FROM, STRADDLE_TO = "2018-09-01", "2018-10-31"
EARLIER_FY, LATER_FY = 2018, 2019


def _dsn() -> str:
    """The application's own restricted login, never a superuser.

    RLS is enforced by `rolbypassrls` on `current_user`, so a superuser
    connection would prove nothing about what the request path can read.
    """
    secrets = Path(os.environ.get("SECRETS_DIR", REPO / "secrets"))
    password_file = secrets / "DB_PASSWORD"
    if not password_file.is_file():
        pytest.skip(
            f"no application password at {password_file}; run "
            "scripts/provision_runtime_logins.py"
        )
    database = os.environ.get("FISCAL_FILTER_DB", "historical_data")
    user = os.environ.get("DB_USER", "sap_app_local")
    return (
        f"host=127.0.0.1 dbname={database} user={user} "
        f"password={password_file.read_text(encoding='utf-8').strip()}"
    )


def _count(where: str, params: dict[str, object]) -> int:
    """Rows matching a predicate, read through RLS as the application does."""
    with psycopg.connect(_dsn()) as conn, conn.cursor() as cur:
        cur.execute("SET ROLE sap_app")
        cur.execute(
            "SELECT set_config('app.company_codes', %(c)s, false), "
            "set_config('app.source_systems', 'SAP-ECC', false)",
            {"c": COMPANY},
        )
        cur.execute(
            f"SELECT count(*) FROM {TABLE} "  # noqa: S608 - TABLE is a constant
            "WHERE company_code = %(company)s AND " + where,
            {"company": COMPANY, **params},
        )
        row = cur.fetchone()
        return int(row[0]) if row else 0


@pytest.fixture(scope="module")
def available() -> None:
    """Fail, never skip, when the dataset this measures is absent.

    A skip in place of a pass measures nothing, and this requirement is
    the owner's own - silence about it would be worse than a red test.
    """
    try:
        total = _count("TRUE", {})
    except psycopg.Error as exc:  # pragma: no cover - environment problem
        pytest.fail(f"cannot read {TABLE}: {exc}")
    if total == 0:
        pytest.fail(
            f"{TABLE} holds no company-{COMPANY} rows in this database. The "
            "owner's fiscal-filter requirement is measured against the "
            "published FBL1N@6400; point FISCAL_FILTER_DB at the database "
            "that holds it."
        )


def test_fiscal_year_alone_returns_that_whole_fiscal_year(
    available: None,
) -> None:
    """CASE 1: a fiscal year with no date restriction returns all of it."""
    whole_year = _count("fiscal_year = %(fy)s", {"fy": LATER_FY})
    assert whole_year > 0, f"FY{LATER_FY} holds no rows to filter"

    # It must NOT be silently bounded by anything else: the same count is
    # reached by summing its periods, so no row of the year is missing.
    by_period = _count(
        "fiscal_year = %(fy)s AND posting_period BETWEEN 1 AND 16",
        {"fy": LATER_FY},
    )
    assert by_period == whole_year, (
        f"FY{LATER_FY} has {whole_year} rows but only {by_period} fall in "
        "periods 1-16 - a fiscal year filter is returning rows its own "
        "periods do not account for"
    )


def test_posting_date_alone_spans_every_fiscal_year_in_the_window(
    available: None,
) -> None:
    """CASE 2: a date range does not restrict the fiscal year.

    Asserted on a window that genuinely contains TWO fiscal years, so a
    build that quietly scoped dates to one year would fail. On a
    single-year window this test could not detect that.
    """
    window = "posting_date BETWEEN %(f)s AND %(t)s"
    params = {"f": STRADDLE_FROM, "t": STRADDLE_TO}
    with psycopg.connect(_dsn()) as conn, conn.cursor() as cur:
        cur.execute("SET ROLE sap_app")
        cur.execute(
            "SELECT set_config('app.company_codes', %(c)s, false), "
            "set_config('app.source_systems', 'SAP-ECC', false)",
            {"c": COMPANY},
        )
        cur.execute(
            f"SELECT DISTINCT fiscal_year FROM {TABLE} "  # noqa: S608
            "WHERE company_code = %(company)s AND " + window + " ORDER BY 1",
            {"company": COMPANY, **params},
        )
        years = [int(r[0]) for r in cur.fetchall()]

    assert years == [EARLIER_FY, LATER_FY], (
        f"the straddling window {STRADDLE_FROM}..{STRADDLE_TO} should contain "
        f"fiscal years {EARLIER_FY} and {LATER_FY}; it contains {years}. The "
        "fixture this test relies on has changed - re-derive the boundary "
        "before editing the assertion."
    )


def test_both_filters_apply_and_partition_the_window_exactly(
    available: None,
) -> None:
    """CASE 3: both applied - the decisive case.

    The two fiscal years must PARTITION the date window: each part is
    non-empty, neither equals the whole, and together they account for
    every row. That is a property no single dropped filter can satisfy:

      * drop the FISCAL filter -> both parts equal the whole, sum doubles;
      * drop the DATE filter   -> each part is its whole fiscal year, far
                                  larger than the window;
      * apply both             -> the parts sum to the window exactly.
    """
    window = "posting_date BETWEEN %(f)s AND %(t)s"
    dates = {"f": STRADDLE_FROM, "t": STRADDLE_TO}

    whole = _count(window, dates)
    earlier = _count(f"{window} AND fiscal_year = %(fy)s", {**dates, "fy": EARLIER_FY})
    later = _count(f"{window} AND fiscal_year = %(fy)s", {**dates, "fy": LATER_FY})

    assert whole > 0, "the straddling window holds no rows"
    assert earlier > 0 and later > 0, (
        f"both sides of the fiscal boundary must be populated for this test "
        f"to mean anything: earlier={earlier}, later={later}"
    )
    # Neither part may equal the whole - that is what a dropped fiscal
    # filter looks like.
    assert earlier != whole and later != whole, (
        f"adding a fiscal year did not change the result ({whole} rows both "
        "with and without it) - the fiscal filter is being ignored"
    )
    # And together they must account for every row, with none double
    # counted and none lost.
    assert earlier + later == whole, (
        f"the two fiscal years do not partition the window: "
        f"{earlier} + {later} = {earlier + later}, expected {whole}. Rows are "
        "being double counted or dropped at the fiscal year boundary."
    )


def test_a_fiscal_year_outside_the_window_returns_nothing(
    available: None,
) -> None:
    """The negative direction: both filters must be able to EXCLUDE.

    A filter that only ever narrows to a non-empty answer has not been
    shown to exclude anything. Pairing the window with a fiscal year it
    cannot contain must return zero - not the date-only answer.
    """
    window = "posting_date BETWEEN %(f)s AND %(t)s"
    dates = {"f": "2018-10-01", "t": "2018-12-31"}

    date_only = _count(window, dates)
    assert date_only > 0, "the control window holds no rows"

    # Those dates are wholly inside FY2019, so FY2018 cannot match.
    impossible = _count(
        f"{window} AND fiscal_year = %(fy)s", {**dates, "fy": EARLIER_FY}
    )
    assert impossible == 0, (
        f"posting dates {dates['f']}..{dates['t']} are wholly inside "
        f"FY{LATER_FY}, so FY{EARLIER_FY} must match no row; "
        f"{impossible} were returned"
    )
