"""ME2K catalogue, revision 0067 and the importer's pure parts.

Pins: the catalogue literals equal the migration's; every accepted name comes from
the owner-ruled proposal and no held field became a column; the approved 2026-12-07
names survive; the source-value converter converts what the profile measured and
refuses anything else; the column plan refuses silent field loss.
"""
from __future__ import annotations

import csv
import importlib.util
from pathlib import Path

import pytest

from app.datasets import me2k_package as P
from app.datasets.purchasing_sources import ME2K_6400
from app.importer.me2k_package_import import (
    Me2kImportRefused,
    convert_source_value,
    plan_columns,
)

ROOT = Path(__file__).resolve().parents[3]
VERSIONS = ROOT / "backend" / "alembic" / "versions"
MIGRATION = VERSIONS / "0067_me2k_tables_from_package_and_source.py"
MIGRATION_0069 = VERSIONS / "0069_me2k_vendor_and_supplying_plant_split.py"
MIGRATION_0068 = VERSIONS / "0068_me2k_account_assignment_value_and_counted_item_net_value.py"
PROPOSAL = ROOT / "docs" / "reports" / "me2k-1885-name-proposal-2026-12-09.csv"


def _migration(path: Path = MIGRATION, name: str = "rev0067"):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_catalogue_equals_migration() -> None:
    """0067's literals, with 0068's one rename applied, are the catalogue's."""
    rev, rev68 = _migration(), _migration(MIGRATION_0068, "rev0068")
    renamed = tuple(
        (rev68.NEW_NAME, *c[1:]) if c[0] == rev68.OLD_NAME else c for c in rev.COLUMNS
    )
    assert renamed != rev.COLUMNS
    assert renamed == P.COLUMNS
    assert rev.UNASSIGNED_COLUMNS == P.UNASSIGNED_COLUMNS


def test_derivation_sql_equals_revision_0068() -> None:
    assert _migration(MIGRATION_0068, "rev0068").DERIVE_SQL == P.DERIVE_COUNTED_ITEM_NET_VALUE_SQL


def test_party_split_sql_equals_revision_0069() -> None:
    assert _migration(MIGRATION_0069, "rev0069").DERIVE_SQL == P.DERIVE_PARTY_SQL
    assert P.DERIVE_SQLS == (P.DERIVE_COUNTED_ITEM_NET_VALUE_SQL, P.DERIVE_PARTY_SQL)


def test_split_targets_cover_every_row() -> None:
    for d in P.ME2K_DATASETS:
        assert d.vendor_rows + d.supplying_plant_rows == d.assigned_rows


def test_derived_columns_are_not_file_columns() -> None:
    assert not set(P.DERIVED_COLUMNS) & {c[0] for c in P.COLUMNS}
    rev68 = _migration(MIGRATION_0068, "rev0068")
    assert set(P.COUNTED_VALUE_BASES) <= set(rev68.BASES)


def test_counted_targets_are_internally_consistent() -> None:
    """Every row has exactly one basis; 1885 uses SAP's value only."""
    for d in P.ME2K_DATASETS:
        assert sum(d.counted_basis_rows.values()) == d.assigned_rows
    assert P.by_id("ME2K_1885").counted_basis_rows == {"SAP_ITEM_NET_VALUE": 3_705}
    assert "SAP_ITEM_NET_VALUE" not in P.by_id("ME2K_6400").counted_basis_rows


def test_derivation_counts_an_item_once() -> None:
    """The mandatory condition: only the first account-assignment row of an item
    can carry a value."""
    sql = P.DERIVE_COUNTED_ITEM_NET_VALUE_SQL
    assert "WHEN rn > 1 THEN NULL" in sql
    assert "WHEN rn > 1 THEN 'COUNTED_ON_ANOTHER_ROW_OF_ITEM'" in sql
    partition = " ".join(sql.split("PARTITION BY", 1)[1].split("ORDER BY", 1)[0].split())
    assert partition == "dataset_version_id, purchasing_document_number, purchasing_document_item"


def test_approved_layout_names_all_kept() -> None:
    names = {c[0] for c in P.COLUMNS}
    assert set(ME2K_6400.column_map.values()) <= names


def test_source_columns_follow_the_owner_rulings() -> None:
    rows = list(csv.DictReader(PROPOSAL.open(encoding="utf-8")))
    for prefix, columns, held in (
        ("me2k (", P.COLUMNS, P.HELD_FIELDS),
        ("me2k_u", P.UNASSIGNED_COLUMNS, P.UNASSIGNED_HELD_FIELDS),
    ):
        ruled = [r for r in rows if r["target_table"].startswith(prefix)]
        accepted = {
            f"{r['sap_table']}-{r['sap_field']}": r["proposed_name"]
            for r in ruled if r["owner_decision_2026_12_09"].startswith("ACCEPT")
        }
        stored = {c[3]: c[0] for c in columns if c[2].startswith("source:") and c[3] != "-"}
        assert stored == accepted
        assert set(held) == {
            f"{r['sap_table']}-{r['sap_field']}" for r in ruled
            if not r["owner_decision_2026_12_09"].startswith("ACCEPT")
        }
        assert not set(held) & set(stored)


def test_collision_renames_hold() -> None:
    names = {c[3]: c[0] for c in P.COLUMNS}
    assert names["EKPO-AEDAT"] == "item_changed_on_date"
    assert names["EKPO-NETWR"] == "item_net_order_value_amount"
    assert names["EKPO-NAVNW"] == "item_non_deductible_amount"
    assert names["EKPO-TXZ01"] == "item_table_short_text"
    # The approved layout names stay on the account-assignment fields.
    pkg = {c[2]: c[0] for c in P.COLUMNS}
    assert pkg["record_changed_date"] == "created_on_date"
    assert pkg["net_order_value"] == "account_assignment_net_value_amount"


def test_monetary_columns_are_widened() -> None:
    for columns in (P.COLUMNS, P.UNASSIGNED_COLUMNS):
        assert not [c for c in columns if c[1] == "numeric(15,2)"]


@pytest.mark.parametrize(("raw", "pg_type", "expected"), [
    ("", "date", None),
    ("15.11.2023", "date", "2023-11-15"),
    ("00.00.0000", "date", None),
    ("540,000.00", "numeric(23,2)", "540000.00"),
    ("12.50-", "numeric(23,2)", "-12.50"),
    ("00:00:00", "time", "00:00:00"),
    ("0201", "varchar(4)", "0201"),
    ("Katunayeka\tHead Office", "varchar(40)", "Katunayeka\tHead Office"),
    ("10", "integer", "10"),
])
def test_converter_converts(raw: str, pg_type: str, expected: str | None) -> None:
    assert convert_source_value(raw, pg_type) == expected


@pytest.mark.parametrize(("raw", "pg_type"), [
    ("11/15/2023", "date"),
    ("2023-11-15", "date"),
    ("abc", "numeric(23,2)"),
    ("NaN", "numeric(23,2)"),
    ("1.5", "integer"),
    ("0000", "time"),
])
def test_converter_refuses(raw: str, pg_type: str) -> None:
    with pytest.raises(ValueError, match="not"):
        convert_source_value(raw, pg_type)


def _cols() -> tuple[tuple[str, str, str, str, str, int, int], ...]:
    return (
        ("a", "text", "pkg_a", "A", "", 0, 0),
        ("b", "date", "source:EKPO-AEDAT", "EKPO-AEDAT", "", 0, 0),
        ("j", "text", "source:held", "-", "", -1, -1),
    )


def test_plan_maps_every_origin() -> None:
    plan = plan_columns(["id", "company_code", "pkg_a"], ["x", "EKPO-AEDAT"], ["a", "b", "j"], _cols())
    assert plan == [("package", 2), ("source", 1), ("held", -1)]


def test_plan_refuses_a_package_column_stored_nowhere() -> None:
    with pytest.raises(Me2kImportRefused, match="silent field loss"):
        plan_columns(["company_code", "pkg_a", "extra"], None, ["a", "b", "j"], _cols())


def test_plan_refuses_a_table_column_nothing_fills() -> None:
    with pytest.raises(Me2kImportRefused, match="disagree"):
        plan_columns(["company_code", "pkg_a"], None, ["a", "b", "j", "z"], _cols())


def test_plan_refuses_a_missing_source_column() -> None:
    with pytest.raises(Me2kImportRefused, match="no column"):
        plan_columns(["company_code", "pkg_a"], ["x"], ["a", "b", "j"], _cols())


def test_plan_refuses_repeated_package_header() -> None:
    with pytest.raises(Me2kImportRefused, match="repeats"):
        plan_columns(["company_code", "pkg_a", "pkg_a"], None, ["a", "b", "j"], _cols())
