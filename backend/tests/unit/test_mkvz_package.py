"""MKVZ (vendor list by purchasing organization): catalogue, revision 0072, importer plan.

Owner 2026-12-09: "start import mkvz", "Report list first", names approved ("yes")
from docs/reports/mkvz-name-proposal-2026-12-09.csv.
"""
from __future__ import annotations

import csv
import importlib.util
import os
from pathlib import Path
from typing import Any

import pytest

from app.datasets import mkvz_package as Z
from app.importer.mkvz_package_import import MkvzImportRefused, plan_columns

ROOT = Path(__file__).resolve().parents[3]
VERSIONS = ROOT / "backend" / "alembic" / "versions"
PROPOSAL = ROOT / "docs" / "reports" / "mkvz-name-proposal-2026-12-09.csv"


def _rev(name: str) -> Any:
    path = next(VERSIONS.glob(f"{name}_*.py"))
    spec = importlib.util.spec_from_file_location(f"rev{name}", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _header() -> list[str]:
    cols = [c[2] for c in Z.COLUMNS]
    return ["id", *cols, "created_at"]


def test_catalogue_equals_migration() -> None:
    rev = _rev("0072")
    assert rev.COLUMNS == Z.COLUMNS
    assert (rev.SCHEMA, rev.TABLE) == (Z.SCHEMA, Z.TABLE)
    assert rev.down_revision == "0071"


def test_names_are_the_approved_proposal() -> None:
    with PROPOSAL.open(encoding="utf-8", newline="") as fh:
        approved = {
            r["package_name"]: r["recommended_name"]
            for r in csv.DictReader(fh) if r["table"] == "mkvz_purchasing_list"
        }
    stored = {pkg: col for col, _t, pkg, _s, _h, _n in Z.COLUMNS}
    for pkg, col in stored.items():
        assert approved[pkg] == col, pkg
    # Every proposed column is stored except the two checked-not-stored ones.
    assert set(approved) - set(stored) == set(Z.NOT_STORED)


def test_one_name_one_type_and_no_sap_field_names() -> None:
    names = [c[0] for c in Z.COLUMNS]
    assert len(set(names)) == len(names)
    sap = {c[3].split("-")[-1].lower() for c in Z.COLUMNS if c[3] != "-"}
    assert not sap & set(names)


def test_dataset_targets_are_self_consistent() -> None:
    d = Z.MKVZ_LIST
    assert sum(d.rows_by_purchasing_organization.values()) == d.rows
    assert sum(d.rows_by_currency.values()) == d.rows
    assert Z.POPULATED["vendor_code"] == d.rows
    assert d.rows - d.rows_by_currency[""] == Z.POPULATED["order_currency"]
    assert Z.POPULATED["source_currency_code"] == d.rmb_rows


def test_plan_maps_every_column() -> None:
    table = [c[0] for c in Z.COLUMNS]
    header = _header()
    positions = plan_columns(header, table)
    assert [header[p] for p in positions] == [c[2] for c in Z.COLUMNS]


def test_plan_refuses_an_unknown_package_column() -> None:
    table = [c[0] for c in Z.COLUMNS]
    with pytest.raises(MkvzImportRefused, match="silent field loss"):
        plan_columns([*_header(), "surprise"], table)


def test_plan_refuses_a_table_column_the_package_does_not_fill() -> None:
    table = [c[0] for c in Z.COLUMNS]
    header = [h for h in _header() if h != "salesperson"]
    with pytest.raises(MkvzImportRefused, match="does not fill"):
        plan_columns(header, table)


def test_plan_refuses_a_missing_row_id() -> None:
    table = [c[0] for c in Z.COLUMNS]
    with pytest.raises(MkvzImportRefused, match="no id column"):
        plan_columns(_header()[1:], table)


def test_plan_refuses_a_repeated_header() -> None:
    table = [c[0] for c in Z.COLUMNS]
    with pytest.raises(MkvzImportRefused, match="repeats"):
        plan_columns([*_header(), "vendor"], table)


def test_the_live_file_header_plans_cleanly() -> None:
    root = Path(os.environ.get("ARCHIVE_DATA_ROOT", ROOT / "Data"))
    path = root / Z.MKVZ_LIST.file[0]
    if not path.is_file():
        pytest.skip(f"{path} not present")
    with path.open(encoding="utf-8", newline="") as fh:
        header = next(csv.reader(fh))
    plan_columns(header, [c[0] for c in Z.COLUMNS])


# --- revision 0077: the DERIVED plant (owner 2026-12-09, "Add from LFA1") -----

def test_plant_pairs_equal_revision_0077() -> None:
    rev = _rev("0077")
    assert rev.PLANT_BY_VENDOR == Z.PLANT_BY_VENDOR
    assert rev.down_revision == "0076"
    assert len(Z.PLANT_BY_VENDOR) == 122
    assert all(len(p) == 4 for p in Z.PLANT_BY_VENDOR.values())


def test_plant_pairs_rederived_from_the_cleared_lfa1_file() -> None:
    import hashlib

    root = Path(os.environ.get("ARCHIVE_DATA_ROOT", ROOT / "Data"))
    general = root / Z.VENDOR_GENERAL_FILE[0]
    listing = root / Z.MKVZ_LIST.file[0]
    if not (general.is_file() and listing.is_file()):
        pytest.skip("MKVZ package not present")
    assert hashlib.sha256(general.read_bytes()).hexdigest() == Z.VENDOR_GENERAL_FILE[1]
    with listing.open(encoding="utf-8", newline="") as fh:
        rows = [r["vendor"] for r in csv.DictReader(fh)]
    with general.open(encoding="utf-8", newline="") as fh:
        lfa1 = list(csv.DictReader(fh))
    assert len(lfa1) == Z.VENDOR_GENERAL_FILE[2]
    in_list = set(rows)
    derived = {r["vendor"]: r[Z.PLANT_SOURCE_COLUMN] for r in lfa1
               if r[Z.PLANT_SOURCE_COLUMN] and r["vendor"] in in_list}
    assert derived == Z.PLANT_BY_VENDOR
    assert sum(1 for v in rows if v in derived) == Z.PLANT_ROWS


def test_the_importer_does_not_expect_the_package_to_fill_the_plant() -> None:
    table = [c[0] for c in Z.COLUMNS]
    # The live table has plant_code; the importer excludes it as DERIVED.
    assert Z.PLANT_COLUMN in Z.DERIVED_COLUMNS
    plan_columns(_header(), table)


# --- read side --------------------------------------------------------------

def test_read_side_ids_are_its_own_range() -> None:
    from app.datasets import me2m_report, mkvz_report

    ids = [mkvz_report.column_id(n) for n in mkvz_report.BUSINESS_COLUMN_ORDER]
    assert ids == list(range(8700, 8700 + len(ids)))
    assert max(ids) < 8850  # VCUST starts at 8850
    me2m_ids = {me2m_report.column_id(n) for n in me2m_report.BUSINESS_COLUMN_ORDER}
    assert not me2m_ids & set(ids)


def test_field_set_serves_every_business_column_and_the_plant_without_sap_names() -> None:
    from app.datasets.mkvz_report import DEFAULT_VISIBLE, mkvz_field_set

    fs = mkvz_field_set("MKVZ_6400")
    names = [f.field for f in fs.fields]
    assert set(names) == {*Z.BUSINESS_COLUMNS, Z.PLANT_COLUMN}
    assert names[: len(DEFAULT_VISIBLE)] == list(DEFAULT_VISIBLE)
    sap = {c[3].split("-")[-1].upper() for c in Z.COLUMNS if c[3] != "-"} | {"WERKS"}
    for f in fs.fields:
        assert f.label.upper() not in sap, f.label
    # The package evidence columns are not served.
    assert not {"source_file_name", "source_row_number"} & set(names)


def test_selection_screen_is_master_data_with_the_owners_tick_lists() -> None:
    from app.contract.catalogue import CATALOGUE
    from app.datasets.execution_class import ExecutionClass, classify
    from app.datasets.mkvz_report import PICKLIST_FIELDS, mkvz_field_set
    from app.selection import registry
    from app.selection.modes import SelectionMode

    entry = CATALOGUE["MKVZ@6400"]
    assert (entry.t_code, entry.dataset_id, entry.company_code) == ("MKVZ", "MKVZ_6400", "6400")
    cfg = registry.get("MKVZ", "MKVZ_6400")
    assert cfg.supported_modes == (SelectionMode.MASTER_DATA,)
    assert classify("MKVZ_6400") is ExecutionClass.REAL_APPROVED
    served = {f.field for f in mkvz_field_set("MKVZ_6400").fields}
    assert set(PICKLIST_FIELDS) == {
        "plant_code", "purchasing_organization_code", "vendor_account_group_code"}
    assert set(PICKLIST_FIELDS) <= served


def test_frontend_offers_the_owners_five_criteria() -> None:
    text = (ROOT / "frontend" / "src" / "selection" / "criteria.ts").read_text(encoding="utf-8")
    block = text[text.index("  MKVZ: ["): text.index("  ME2N: [")]
    assert "COMPANY" in block
    for field in ("plant_code", "purchasing_organization_code", "vendor_code",
                  "vendor_account_group_code"):
        assert f'field: "{field}"' in block, field
    assert "base-date-range" not in block


def test_prepare_reads_mkvz_with_no_date_and_no_totals(monkeypatch: pytest.MonkeyPatch) -> None:
    from typing import cast

    from app.api.v1 import retrieval_routes as rr
    from app.contract.catalogue import CATALOGUE

    monkeypatch.setattr(rr, "_require_entry", lambda auth, k: CATALOGUE["MKVZ@6400"])

    def _no_wide(*a: object, **k: object) -> None:
        raise AssertionError("MKVZ must not probe the FI per-T-Code tables")

    monkeypatch.setattr(rr, "_wide_columns_if_loaded", _no_wide)
    body = rr.ExecuteRequest(mode="M")
    p = rr._prepare(cast(Any, None), "MKVZ@6400", body, None)
    assert p.table == "materials_management.mkvz"
    assert p.key_columns[-1] == "fact_id"
    assert p.dataset_scope == (("t_code", "MKVZ"), ("company_code", "6400"))
    assert (p.amount_column, p.currency_column) == (None, None)


def test_document_lookup_is_refused_with_the_real_reason() -> None:
    from app.api.v1 import retrieval_routes as rr
    from app.contract.catalogue import CATALOGUE
    from app.errors.taxonomy import AppError

    with pytest.raises(AppError) as exc:
        rr._document_table(CATALOGUE["MKVZ@6400"])
    assert "suppliers, not accounting documents" in str(exc.value.detail)
