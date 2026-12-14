"""VA05 (sales order list, one row per schedule line): catalogue, revision 0078,
importer plan, read side.

Owner 2026-12-09: "start import VA05 and selection screen Sale order no,customer
no"; "Report list first"; names "Approve as proposed" from
docs/reports/va05-name-proposal-2026-12-09.csv; totals "Count each item once".
"""
from __future__ import annotations

import csv
import importlib.util
import os
from pathlib import Path
from typing import Any, cast

import pytest

from app.datasets import va05_package as V
from app.importer.va05_package_import import Va05ImportRefused, plan_columns

ROOT = Path(__file__).resolve().parents[3]
VERSIONS = ROOT / "backend" / "alembic" / "versions"
PROPOSAL = ROOT / "docs" / "reports" / "va05-name-proposal-2026-12-09.csv"
TABLE_COLUMNS = [c[0] for c in V.COLUMNS]


def _rev(name: str) -> Any:
    path = next(VERSIONS.glob(f"{name}_*.py"))
    spec = importlib.util.spec_from_file_location(f"rev{name}", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _header() -> list[str]:
    return [V.ROW_ID_COLUMN, *(c[2] for c in V.COLUMNS), V.PACKAGE_TIMESTAMP_COLUMN]


# --- catalogue == revision 0078 == approved names ---------------------------

def test_catalogue_equals_migration() -> None:
    rev = _rev("0078")
    assert rev.COLUMNS == V.COLUMNS
    assert (rev.SCHEMA, rev.TABLE) == (V.SCHEMA, V.TABLE)
    assert rev.down_revision == "0077"


def test_derived_sql_is_the_one_the_importer_runs() -> None:
    assert "/*VERSION*/" in V.DERIVE_COUNTED_SQL
    assert V.DERIVED_COLUMNS == (V.COUNTED_COLUMN,)
    # Once per item: one row per (version, order, item), lowest schedule line.
    assert "DISTINCT ON (dataset_version_id, sales_document_number, sales_document_item)" \
        in V.DERIVE_COUNTED_SQL
    assert "schedule_line_number NULLS FIRST" in V.DERIVE_COUNTED_SQL


def test_names_are_the_approved_proposal() -> None:
    with PROPOSAL.open(encoding="utf-8", newline="") as fh:
        approved = {r["package_name"]: r["recommended_name"] for r in csv.DictReader(fh)}
    stored = {pkg: col for col, _t, pkg, _s, _h, _n in V.COLUMNS}
    for pkg, col in stored.items():
        assert approved[pkg] == col, pkg
    assert set(approved) - set(stored) == set(V.NOT_STORED)


def test_one_name_one_type_and_no_sap_field_names() -> None:
    assert len(set(TABLE_COLUMNS)) == len(TABLE_COLUMNS)
    sap = {c[3].split("-")[-1].lower() for c in V.COLUMNS if c[3] != "-"}
    assert not sap & set(TABLE_COLUMNS)


def test_dataset_targets_are_self_consistent() -> None:
    d = V.VA05_LIST
    assert sum(d.rows_by_currency.values()) == d.file[2]
    assert set(d.counted_item_net_value) == set(d.rows_by_currency)
    assert d.items <= d.file[2]


# --- importer plan ----------------------------------------------------------

def test_plan_maps_every_column() -> None:
    header = _header()
    positions = plan_columns(header, TABLE_COLUMNS)
    assert [header[p] for p in positions] == [c[2] for c in V.COLUMNS]


def test_plan_refuses_an_unknown_package_column() -> None:
    with pytest.raises(Va05ImportRefused, match="silent field loss"):
        plan_columns([*_header(), "surprise"], TABLE_COLUMNS)


def test_plan_refuses_a_table_column_the_package_does_not_fill() -> None:
    header = [h for h in _header() if h != V.COLUMNS[5][2]]
    with pytest.raises(Va05ImportRefused, match="does not fill"):
        plan_columns(header, TABLE_COLUMNS)


def test_plan_refuses_a_missing_row_id_and_a_repeat() -> None:
    with pytest.raises(Va05ImportRefused, match="no id column"):
        plan_columns(_header()[1:], TABLE_COLUMNS)
    with pytest.raises(Va05ImportRefused, match="repeats"):
        plan_columns([*_header(), V.COLUMNS[0][2]], TABLE_COLUMNS)


def test_the_live_file_header_plans_cleanly() -> None:
    root = Path(os.environ.get("ARCHIVE_DATA_ROOT", ROOT / "Data"))
    path = root / V.VA05_LIST.file[0]
    if not path.is_file():
        pytest.skip(f"{path} not present")
    with path.open(encoding="utf-8", newline="") as fh:
        header = next(csv.reader(fh))
    plan_columns(header, TABLE_COLUMNS)


# --- read side --------------------------------------------------------------

def test_read_side_ids_are_its_own_range() -> None:
    from app.datasets import mkvz_report, va05_report

    ids = [va05_report.column_id(n) for n in va05_report.BUSINESS_COLUMN_ORDER]
    assert ids == list(range(8750, 8750 + len(ids)))
    assert max(ids) < 8850  # VCUST starts at 8850
    mkvz_ids = {mkvz_report.column_id(n) for n in mkvz_report.BUSINESS_COLUMN_ORDER}
    assert max(mkvz_ids) < min(ids)


def test_field_set_serves_every_column_without_sap_names() -> None:
    from app.datasets.va05_report import DEFAULT_VISIBLE, va05_field_set

    fs = va05_field_set("VA05_6400")
    names = [f.field for f in fs.fields]
    assert set(names) == {*V.BUSINESS_COLUMNS, V.COUNTED_COLUMN}
    assert names[: len(DEFAULT_VISIBLE)] == list(DEFAULT_VISIBLE)
    sap = {c[3].split("-")[-1].upper() for c in V.COLUMNS if c[3] != "-"}
    for f in fs.fields:
        assert f.label.upper() not in sap, f.label
    assert "source_document_currency_code" not in names
    by = {f.field: f for f in fs.fields}
    assert by[V.COUNTED_COLUMN].basis_field == "document_currency_code"


def test_selection_screen_is_master_data() -> None:
    from app.contract.catalogue import CATALOGUE
    from app.datasets.execution_class import ExecutionClass, classify
    from app.selection import registry
    from app.selection.modes import SelectionMode

    entry = CATALOGUE["VA05@6400"]
    assert (entry.t_code, entry.dataset_id, entry.company_code) == ("VA05", "VA05_6400", "6400")
    cfg = registry.get("VA05", "VA05_6400")
    assert cfg.supported_modes == (SelectionMode.MASTER_DATA,)
    assert classify("VA05_6400") is ExecutionClass.REAL_APPROVED


def test_frontend_offers_sales_order_and_customer() -> None:
    text = (ROOT / "frontend" / "src" / "selection" / "criteria.ts").read_text(encoding="utf-8")
    block = text[text.index("  VA05: ["): text.index("  ME2N: [")]
    assert "COMPANY" in block
    for field in ("sales_document_number", "customer_code"):
        assert f'field: "{field}"' in block, field
    assert "base-date-range" not in block


def test_prepare_counts_each_item_once(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.api.v1 import retrieval_routes as rr
    from app.contract.catalogue import CATALOGUE

    monkeypatch.setattr(rr, "_require_entry", lambda auth, k: CATALOGUE["VA05@6400"])

    def _no_wide(*a: object, **k: object) -> None:
        raise AssertionError("VA05 must not probe the FI per-T-Code tables")

    monkeypatch.setattr(rr, "_wide_columns_if_loaded", _no_wide)
    p = rr._prepare(cast(Any, None), "VA05@6400", rr.ExecuteRequest(mode="M"), None)
    assert p.table == "sales_distribution.va05"
    assert p.key_columns == ("sales_document_number", "fact_id")
    assert p.dataset_scope == (("t_code", "VA05"), ("company_code", "6400"))
    # Never the repeated per-line value: that would overstate INR by half.
    assert (p.amount_column, p.currency_column) == (
        "counted_item_net_value_amount", "document_currency_code")


def test_document_lookup_is_refused_with_the_real_reason() -> None:
    from app.api.v1 import retrieval_routes as rr
    from app.contract.catalogue import CATALOGUE
    from app.errors.taxonomy import AppError

    with pytest.raises(AppError) as exc:
        rr._document_table(CATALOGUE["VA05@6400"])
    assert "sales order schedule lines" in str(exc.value.detail)
