"""ME2N package catalogue, revision 0066 and the importer's column planner.

The catalogue (`app/datasets/me2n_package.py`) and revision `0066` each
carry the same 73-row COLUMNS literal: an applied revision must be
self-contained, so it cannot import the catalogue. These tests keep the
two from drifting and pin the planner's refusals, which are what stop a
package column from being loaded nowhere (silent field loss).
"""
from __future__ import annotations

import csv
import importlib.util
from pathlib import Path

import pytest

from app.datasets import me2n_package as P
from app.importer.me2n_package_import import Me2nImportRefused, plan_columns

_BACKEND = Path(__file__).resolve().parents[2]
_MIGRATION = _BACKEND / "alembic" / "versions" / "0066_me2n_table_from_verified_package.py"
_DICTIONARY = _BACKEND.parent / "Data" / "ME2N" / "metadata" / "me2n_columns.csv"


def _migration_columns() -> tuple[tuple[object, ...], ...]:
    spec = importlib.util.spec_from_file_location("rev_0066", _MIGRATION)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return tuple(mod.COLUMNS)


def _package_header() -> list[str]:
    """The package's header, rebuilt from the catalogue in its own order."""
    stored = {c[2] for c in P.COLUMNS}
    order = ["id", *(c[2] for c in P.COLUMNS), "created_at"]
    # The one stored-nowhere business column sits where the package puts it;
    # its position does not matter to the planner, only its presence.
    order.insert(order.index("source_company_code"), "po_history_status_icon")
    assert set(P.NOT_STORED) <= set(order) and stored <= set(order)
    return order


def _table_columns() -> list[str]:
    return [c[0] for c in P.COLUMNS]


def test_catalogue_and_revision_0066_carry_the_same_columns() -> None:
    assert _migration_columns() == tuple(P.COLUMNS)


def test_catalogue_matches_the_packages_own_dictionary() -> None:
    """Every package column is either stored or deliberately not stored,
    and the catalogue's types and fill counts are the dictionary's."""
    if not _DICTIONARY.exists():
        pytest.fail(f"package dictionary not found at {_DICTIONARY}; Data/ is required")
    with _DICTIONARY.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    names = [r["column_name"] for r in rows]
    by_package = {c[2]: c for c in P.COLUMNS}
    assert set(names) == set(by_package) | set(P.NOT_STORED)
    for r in rows:
        c = by_package.get(r["column_name"])
        if c is None:
            continue
        if c[0] in P.AMOUNT_COLUMNS:
            # The one permitted difference: amounts widen to the
            # application standard numeric(23,2). Never narrowed.
            assert (r["postgres_type"], c[1]) == ("numeric(15,2)", "numeric(23,2)"), c[0]
        else:
            assert c[1] == r["postgres_type"], r["column_name"]
        assert c[3] == (r["sap_field_name"] or "-"), r["column_name"]


def test_planner_maps_every_table_column_to_a_header_position() -> None:
    header = _package_header()
    table = _table_columns()
    positions = plan_columns(header, table)
    assert len(positions) == len(table) == 73
    assert [header[i] for i in positions] == [c[2] for c in P.COLUMNS]


def test_planner_refuses_a_repeated_header_cell() -> None:
    header = _package_header() + ["plant_code"]
    with pytest.raises(Me2nImportRefused, match="repeats"):
        plan_columns(header, _table_columns())


def test_planner_refuses_a_package_column_with_nowhere_to_go() -> None:
    header = _package_header() + ["a_new_sap_field"]
    with pytest.raises(Me2nImportRefused, match="silent field loss"):
        plan_columns(header, _table_columns())


def test_planner_refuses_a_table_column_the_package_does_not_fill() -> None:
    header = [h for h in _package_header() if h != "vendor_display_name"]
    with pytest.raises(Me2nImportRefused, match="does not fill"):
        plan_columns(header, _table_columns())


def test_planner_refuses_a_header_without_the_company_column() -> None:
    header = [h for h in _package_header() if h != P.COMPANY_COLUMN]
    with pytest.raises(Me2nImportRefused, match="no source_company_code"):
        plan_columns(header, _table_columns())


def test_the_icon_column_is_checked_not_stored() -> None:
    """ICON_PO_HIST is ALV markup, empty in every row: it must be present
    (so a populated one is noticed) and never become a table column."""
    assert "po_history_status_icon" in P.MUST_BE_EMPTY
    assert "po_history_status_icon" not in _table_columns()
    header = [h for h in _package_header() if h != "po_history_status_icon"]
    with pytest.raises(Me2nImportRefused, match="po_history_status_icon"):
        plan_columns(header, _table_columns())
