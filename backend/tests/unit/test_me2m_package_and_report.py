"""ME2M (Purchasing Documents by Material): catalogue, revision 0071, importer plan, read side.

Owner 2026-12-09: "next me2m and selection cretira Company code, Supiler code, PO
date (From & to), Po status (multi select list), Matrial code (optinal), plant code
(multi list), PO Group (multi list)". The route is driven through the REAL
`_prepare` with only authorization and the database stubbed, as for ME2J.
"""
from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path
from typing import Any, cast

import pytest

from app.api.v1 import retrieval_routes as rr
from app.contract.catalogue import CATALOGUE
from app.datasets import me2k_package as K
from app.datasets import me2m_package as M
from app.datasets.controlling_report import CONTROLLING_RESOLVER
from app.datasets.execution_class import ExecutionClass, classify
from app.datasets.logistics_report import LOGISTICS_RESOLVER
from app.datasets.me2j_report import ME2J_RESOLVER
from app.datasets.me2m_report import (
    AMOUNT_COLUMN,
    BUSINESS_COLUMN_ORDER,
    CURRENCY_COLUMN,
    DEFAULT_VISIBLE,
    ME2M_RESOLVER,
    ME2M_TABLE,
    PICKLIST_FIELDS,
    column_id,
    is_me2m_report,
    me2m_field_set,
)
from app.datasets.me2n_report import ME2N_RESOLVER, PO_STATUS_CONDITIONS, PO_STATUS_FIELD
from app.datasets.purchasing_report import PURCHASING_RESOLVER, is_purchasing_report
from app.errors.taxonomy import AppError
from app.importer.me2m_package_import import Me2mImportRefused, plan_columns
from app.selection import registry
from app.selection.modes import FieldState, SelectionMode

VERSIONS = Path(__file__).resolve().parents[2] / "alembic" / "versions"

COVERAGE = {
    "ME2M_6400": (date(2009, 7, 6), date(2024, 3, 31)),
    "ME2M_1885": (date(2012, 1, 25), date(2024, 3, 26)),
}


def _rev(name: str) -> Any:
    path = next(VERSIONS.glob(f"{name}_*.py"))
    spec = importlib.util.spec_from_file_location(f"rev{name}", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestCatalogue:
    def test_catalogue_equals_migration(self) -> None:
        assert _rev("0071").COLUMNS == M.COLUMNS

    def test_a_sap_field_me2k_names_keeps_me2ks_name(self) -> None:
        """One name per SAP field (Q17): where ME2K named the field, ME2M uses that name."""
        me2k = {c[3]: c[0] for c in K.COLUMNS
                if not c[2].startswith("source:") and c[3] not in ("-",)}
        shared = {c[3]: c[0] for c in M.COLUMNS if c[3] in me2k}
        assert shared, "ME2M shares no SAP field with ME2K - the check measured nothing"
        # ME2K's EKKN-NETWR is the account-assignment value (0068); ME2M's NETWR
        # is the item's ME2M net value, so it keeps the item name.
        differing = {f: (n, me2k[f]) for f, n in shared.items() if n != me2k[f]}
        assert set(differing) <= {"NETWR"}

    def test_derivation_is_me2ks_0069_rule_on_me2m(self) -> None:
        party = K.DERIVE_PARTY_SQL.replace("materials_management.me2k", "materials_management.me2m")
        assert party == M.DERIVE_PARTY_SQL

    def test_targets_split_every_me2m_row(self) -> None:
        for d in M.ME2M_DATASETS:
            assert d.vendor_rows + d.supplying_plant_rows <= d.rows
            assert d.rows == sum(d.rows_by_source.values())
            assert d.rows == sum(n for _r, _s, n in d.files)

    def test_no_held_field_has_a_table_column(self) -> None:
        held = {h[1] for h in M.HELD_FIELDS}
        assert not held & set(M.PACKAGE_NAME_TO_COLUMN)


def _header() -> list[str]:
    return ([c[2] for c in M.COLUMNS if c[0] != M.HELD_JSON_COLUMN]
            + [h[1] for h in M.HELD_FIELDS] + list(M.NOT_STORED))


class TestPlan:
    def test_maps_every_table_column(self) -> None:
        table = [c[0] for c in M.COLUMNS]
        positions = plan_columns(_header(), table)
        header = _header()
        for col, pos in zip(table, positions, strict=True):
            if col == M.HELD_JSON_COLUMN:
                assert pos == -1
            else:
                assert M.PACKAGE_NAME_TO_COLUMN[header[pos]] == col

    @pytest.mark.parametrize("mutate", ["extra", "missing", "repeat", "held_missing"])
    def test_refuses(self, mutate: str) -> None:
        header = _header()
        table = [c[0] for c in M.COLUMNS]
        if mutate == "extra":
            header.append("surprise_column")
        elif mutate == "missing":
            header.remove("net_price_amount")
        elif mutate == "repeat":
            header.append(header[0])
        else:
            header.remove(M.HELD_FIELDS[0][1])
        with pytest.raises(Me2mImportRefused):
            plan_columns(header, table)


def _ids(resolver: Any) -> set[int]:
    return set(resolver._columns)


class TestColumns:
    def test_121_of_122_served_and_the_icon_omitted_with_its_reason(self) -> None:
        fs = me2m_field_set("ME2M_6400")
        assert len(BUSINESS_COLUMN_ORDER) == 122
        assert len(fs.fields) == 121
        assert (column_id("purchase_order_history_icon"),
                "PRESENTATION_MARKUP_NOT_BUSINESS_DATA") in fs.omitted

    def test_held_and_evidence_columns_are_not_served(self) -> None:
        served = {f.field for f in me2m_field_set("ME2M_6400").fields}
        for name in (M.HELD_JSON_COLUMN, M.RECORD_SOURCE_COLUMN, "source_file_name",
                     "source_row_number", "source_document_currency_code"):
            assert name not in served

    def test_the_default_layout_leads(self) -> None:
        fields = me2m_field_set("ME2M_1885").fields
        assert tuple(f.field for f in fields[: len(DEFAULT_VISIBLE)]) == DEFAULT_VISIBLE
        assert not any(f.default_visible for f in fields[len(DEFAULT_VISIBLE):])

    def test_no_sap_field_name_is_a_label(self) -> None:
        sap = {c[3] for c in M.COLUMNS if c[3] not in ("-",)}
        for f in me2m_field_set("ME2M_6400").fields:
            assert f.label not in sap and f.field not in sap

    def test_ids_are_its_own_and_disjoint_from_every_other_report(self) -> None:
        ids = _ids(ME2M_RESOLVER)
        assert ids == set(range(8500, 8622))
        for other in (PURCHASING_RESOLVER, ME2N_RESOLVER, ME2J_RESOLVER,
                      LOGISTICS_RESOLVER, CONTROLLING_RESOLVER):
            assert not ids & _ids(other)

    def test_amounts_are_money_on_the_document_currency(self) -> None:
        f = {x.field: x for x in me2m_field_set("ME2M_6400").fields}
        assert f[AMOUNT_COLUMN].basis_field == CURRENCY_COLUMN
        assert f["order_quantity"].display_type == "quantity"
        assert f["first_delivery_date"].display_type == "date"


class TestReachability:
    @pytest.mark.parametrize("dataset", sorted(COVERAGE))
    def test_catalogued_classified_and_configured(self, dataset: str) -> None:
        company = dataset[-4:]
        entry = CATALOGUE[f"ME2M@{company}"]
        assert (entry.t_code, entry.dataset_id, entry.company_code) == ("ME2M", dataset, company)
        assert classify(dataset) is ExecutionClass.REAL_APPROVED
        assert is_me2m_report(dataset) and not is_purchasing_report(dataset)
        cfg = registry.get("ME2M", dataset)
        assert cfg.supported_modes == (SelectionMode.DATE_RANGE,)
        assert cfg.business_date_column_id == column_id("purchase_order_date")
        assert cfg.fiscal_field_state is FieldState.HIDDEN
        assert cfg.date_field_state is FieldState.MANDATORY
        assert (cfg.coverage_from, cfg.coverage_to) == COVERAGE[dataset]


def _prepare(monkeypatch: pytest.MonkeyPatch, key: str) -> rr._Prepared:
    monkeypatch.setattr(rr, "_require_entry", lambda auth, k: CATALOGUE[key])

    def _no_wide(*a: object, **k: object) -> None:
        raise AssertionError("ME2M must not probe the FI per-T-Code tables")

    monkeypatch.setattr(rr, "_wide_columns_if_loaded", _no_wide)
    body = rr.ExecuteRequest(mode="A", start_date=date(2015, 1, 1), end_date=date(2015, 12, 31))
    return rr._prepare(cast(Any, None), key, body, None)


class TestTheRoute:
    @pytest.mark.parametrize("key", ["ME2M@6400", "ME2M@1885"])
    def test_prepare_reads_me2m_items_only(
        self, monkeypatch: pytest.MonkeyPatch, key: str,
    ) -> None:
        p = _prepare(monkeypatch, key)
        assert p.table == ME2M_TABLE == "materials_management.me2m"
        assert (p.amount_column, p.currency_column) == (
            "net_order_value_amount", "document_currency_code")
        assert p.key_columns == ("purchase_order_date", "fact_id")
        # The contract items the package added are NOT what ME2M listed.
        assert p.dataset_scope == (
            ("t_code", "ME2M"), ("company_code", key[-4:]), ("record_source", "me2m_item"))
        assert p.derived_filters == {PO_STATUS_FIELD: dict(PO_STATUS_CONDITIONS)}
        assert p.synthetic is False

    def test_totals_carry_the_record_scope(self, monkeypatch: pytest.MonkeyPatch) -> None:
        p = _prepare(monkeypatch, "ME2M@6400")
        q = rr._totals_query(p.cfg, p.criteria, p, filters=(), version_id="v", attachment_states=())
        assert f"sum({AMOUNT_COLUMN})" in q.sql
        assert f"GROUP BY {CURRENCY_COLUMN}" in q.sql
        assert (q.params["scope_0"], q.params["scope_1"], q.params["scope_2"]) == (
            "ME2M", "6400", "me2m_item")
        assert "record_source = :scope_2" in q.sql

    def test_every_selection_field_is_a_served_column(self) -> None:
        served = {f.field for f in me2m_field_set("ME2M_6400").fields}
        for name in ("vendor_or_supplying_plant", "purchase_order_date", "material_code",
                     "quantity_still_to_deliver", "quantity_still_to_invoice",
                     *PICKLIST_FIELDS):
            assert name in served

    def test_document_lookup_is_refused_with_the_real_reason(self) -> None:
        with pytest.raises(AppError) as exc:
            rr._document_table(CATALOGUE["ME2M@6400"])
        assert "purchasing document items" in str(exc.value.detail)
