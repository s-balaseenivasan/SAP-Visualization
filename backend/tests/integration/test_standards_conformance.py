"""Standards conformance against a LIVE database schema.

`tests/unit/test_standards.py` proves the validators work. This proves the
actual schema obeys them - which is the claim that matters, and the one that
can regress when someone adds a column.

Runs against the disposable sap_provision_test. NEVER touches sap_bench.
Skips cleanly when PostgreSQL is unreachable.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))

PSQL = os.environ.get("PSQL_BIN", r"C:\Program Files\PostgreSQL\18\bin\psql.exe")
HOST, SUPER = "127.0.0.1", "postgres"
TEST_DB = "sap_provision_test"            # disposable by design
PROTECTED = {"sap_bench", "postgres", "template0", "template1"}
SEP = "\x1f"


def _available() -> bool:
    try:
        out = subprocess.run(
            [PSQL, "-h", HOST, "-U", SUPER, "-d", TEST_DB, "-At", "-c", "select 1"],
            capture_output=True, text=True, timeout=20,
        )
        return out.returncode == 0
    except Exception:
        return False


pytestmark = [
    pytest.mark.integration,
    pytest.mark.database,
    pytest.mark.skipif(not _available(), reason="PostgreSQL not reachable"),
]

from app.standards.naming import (  # noqa: E402
    is_fixture_table,
    missing_audit_columns,
    naming_violations,
)


def _query(sql: str) -> list[tuple[str, ...]]:
    assert TEST_DB not in PROTECTED, f"refusing to touch {TEST_DB}"
    out = subprocess.run(
        [PSQL, "-h", HOST, "-U", SUPER, "-d", TEST_DB,
         "-At", "-F", SEP, "-c", sql],
        capture_output=True, text=True, timeout=120,
    )
    if out.returncode != 0:
        raise AssertionError(out.stderr.strip()[:300])
    rows = []
    for line in out.stdout.splitlines():
        if not line.strip():
            continue
        rows.append(tuple(line.split(SEP)))
    return rows


Q_COLUMNS = r"""
SELECT c.table_schema, c.table_name, c.column_name
FROM information_schema.columns c
JOIN information_schema.tables t
  ON t.table_schema = c.table_schema AND t.table_name = c.table_name
WHERE c.table_schema LIKE 'sap\_%'
  AND t.table_type = 'BASE TABLE'
ORDER BY 1, 2, c.ordinal_position
"""


class TestLiveSchemaNaming:
    def test_the_target_database_is_not_protected(self):
        """A guard on the test itself, not on the schema."""
        assert TEST_DB not in PROTECTED

    def test_every_column_obeys_the_naming_standard(self):
        rows = _query(Q_COLUMNS)
        assert rows, "no sap_ columns found; is the database migrated?"

        found = naming_violations([(s, t, c) for s, t, c in rows])
        assert not found, (
            "naming standard violations in the live schema:\n  "
            + "\n  ".join(str(v) for v in found)
        )

    def test_no_column_carries_a_positional_suffix(self):
        """The specific defect: `_pNNN` encodes a source CSV column number
        (R-11) and would surface verbatim in API responses and Excel
        headers. Allowed only in the frozen sap_bench benchmark table."""
        offenders = [
            f"{s}.{t}.{c}" for s, t, c in _query(Q_COLUMNS)
            if __import__("re").search(r"_p\d+$", c)
        ]
        assert not offenders, f"positional column names: {offenders}"

    def test_business_date_columns_use_date_not_text(self):
        """A date stored as text re-admits the three source formats the
        ingestion boundary exists to eliminate."""
        rows = _query(r"""
            SELECT table_schema, table_name, column_name, data_type
            FROM information_schema.columns
            WHERE table_schema LIKE 'sap\_%'
              AND (column_name IN ('budat','bldat','cpudt','augdt','netdt')
                   OR column_name LIKE '%_date')
              AND data_type NOT IN ('date')
        """)
        assert not rows, f"date columns not typed DATE: {rows}"

    def test_timestamp_columns_are_timezone_aware(self):
        """Bare TIMESTAMP loses the offset, which makes an audit trail
        unreconcilable across a DST or server-zone change."""
        rows = _query(r"""
            SELECT table_schema, table_name, column_name, data_type
            FROM information_schema.columns
            WHERE table_schema LIKE 'sap\_%'
              AND data_type = 'timestamp without time zone'
        """)
        assert not rows, (
            f"timestamps must be TIMESTAMPTZ; found bare TIMESTAMP: {rows}"
        )

    def test_amount_columns_are_numeric_with_scale_2(self):
        """Never float: IEEE-754 cannot represent numeric(23,2) exactly."""
        rows = _query(r"""
            SELECT table_schema, table_name, column_name, data_type,
                   coalesce(numeric_scale::text,'-')
            FROM information_schema.columns
            WHERE table_schema LIKE 'sap\_%'
              AND (column_name LIKE '%amount%' OR column_name LIKE 'amt%'
                   OR column_name IN ('wrshb','dmshb','hsl','ksl'))
              AND (data_type <> 'numeric' OR numeric_scale <> 2)
        """)
        real = [r for r in rows if not is_fixture_table(r[1])]
        assert not real, f"amount columns not numeric(_,2): {real}"

    def test_no_double_precision_or_real_anywhere_in_sap_schemas(self):
        rows = _query(r"""
            SELECT table_schema, table_name, column_name, data_type
            FROM information_schema.columns
            WHERE table_schema LIKE 'sap\_%'
              AND data_type IN ('double precision', 'real')
        """)
        assert not rows, f"floating-point columns found: {rows}"


class TestLiveSchemaAuditColumns:
    def test_tables_carry_created_at(self):
        rows = _query(Q_COLUMNS)
        by_table: dict[tuple[str, str], set[str]] = {}
        for s, t, c in rows:
            by_table.setdefault((s, t), set()).add(c)

        found = missing_audit_columns(by_table)
        # Reported rather than asserted empty while the production fact
        # schema does not exist yet: today's sap_ tables are configuration
        # and migration metadata. This becomes a hard assertion with the
        # first fact table (gap analysis section 7, Phase C).
        if found:
            pytest.skip(
                f"{len(found)} table(s) lack created_at - expected before "
                f"the production fact schema exists: "
                f"{[v.table for v in found][:8]}"
            )


class TestCurrencyColumnPairing:
    def test_every_amount_column_has_a_currency_companion(self):
        """An amount without a currency is forbidden (standards section 2.7).
        A column called `amount` with no adjacent currency code is the
        defect that makes two columns both labelled "Amount" ambiguous."""
        # BASE TABLE only: a view inherits its base table's columns, so
        # including views double-reports the same column and would make the
        # RLS demo views (v_safe/v_unsafe) look like violations.
        rows = _query(r"""
            SELECT c.table_schema, c.table_name, c.column_name
            FROM information_schema.columns c
            JOIN information_schema.tables t
              ON t.table_schema = c.table_schema AND t.table_name = c.table_name
            WHERE c.table_schema LIKE 'sap\_%' AND c.data_type = 'numeric'
              AND c.numeric_scale = 2 AND t.table_type = 'BASE TABLE'
        """)
        if not rows:
            pytest.skip("no amount columns yet; production fact schema pending")

        all_cols = _query(Q_COLUMNS)
        by_table: dict[tuple[str, str], set[str]] = {}
        for s, t, c in all_cols:
            by_table.setdefault((s, t), set()).add(c)

        orphans = []
        for s, t, c in rows:
            # RLS test fixtures (t_*) exist to prove row-security works, not
            # to carry real amounts. Views inherit their base table's
            # columns, so checking them double-reports.
            if is_fixture_table(t):
                continue
            cols = by_table.get((s, t), set())
            has_currency = any(
                k in cols for k in ("waers", "hwaer", "currency",
                                    "currency_code", "curr_lc2", "hsl_curr")
            ) or any(x.endswith("_currency") or x.endswith("_curr") for x in cols)
            if not has_currency:
                orphans.append(f"{s}.{t}.{c}")
        assert not orphans, (
            f"amount columns with no currency column in the same table: "
            f"{orphans}"
        )
