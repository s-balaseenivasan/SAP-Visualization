"""ME2J (Purchasing Documents for Project) on screen: the read side.

Owner 2026-12-09: selection criteria company code, supplier code, PO date
from/to, PO status (multi), material (optional), plant (multi), WBS element
(multi, optional), PO group (multi). Driven through the REAL `_prepare` with
only authorization and the database stubbed, as `test_purchasing_report` does
for ME2K.
"""
from __future__ import annotations

from datetime import date
from typing import Any, cast

import pytest

from app.api.v1 import retrieval_routes as rr
from app.contract.catalogue import CATALOGUE
from app.datasets import me2j_package as J
from app.datasets.controlling_report import CONTROLLING_RESOLVER
from app.datasets.execution_class import ExecutionClass, classify
from app.datasets.logistics_report import LOGISTICS_RESOLVER
from app.datasets.me2j_report import (
    AMOUNT_COLUMN,
    BUSINESS_COLUMN_ORDER,
    CURRENCY_COLUMN,
    DEFAULT_VISIBLE,
    ME2J_RESOLVER,
    ME2J_TABLE,
    PICKLIST_FIELDS,
    column_id,
    is_me2j_report,
    me2j_field_set,
)
from app.datasets.me2n_report import ME2N_RESOLVER, PO_STATUS_CONDITIONS, PO_STATUS_FIELD
from app.datasets.purchasing_report import PURCHASING_RESOLVER, is_purchasing_report
from app.errors.taxonomy import AppError
from app.selection import registry
from app.selection.modes import FieldState, SelectionMode

COVERAGE = {
    "ME2J_6400": (date(2009, 7, 21), date(2024, 3, 29)),
    "ME2J_1885": (date(2012, 3, 16), date(2024, 3, 25)),
}


def _ids(resolver: Any) -> set[int]:
    return set(resolver._columns)


class TestColumns:
    def test_125_of_126_served_and_the_icon_omitted_with_its_reason(self) -> None:
        fs = me2j_field_set("ME2J_6400")
        assert len(BUSINESS_COLUMN_ORDER) == 126
        assert len(fs.fields) == 125
        assert (column_id("purchase_order_history_icon"),
                "PRESENTATION_MARKUP_NOT_BUSINESS_DATA") in fs.omitted

    def test_the_default_layout_leads(self) -> None:
        fields = me2j_field_set("ME2J_1885").fields
        assert tuple(f.field for f in fields[: len(DEFAULT_VISIBLE)]) == DEFAULT_VISIBLE
        assert all(f.default_visible for f in fields[: len(DEFAULT_VISIBLE)])
        assert not any(f.default_visible for f in fields[len(DEFAULT_VISIBLE):])

    def test_no_sap_field_name_is_a_label(self) -> None:
        sap = {c[3] for c in J.COLUMNS if c[3] != "-"}
        for f in me2j_field_set("ME2J_6400").fields:
            assert f.label not in sap and f.field not in sap

    def test_names_are_me2ks_one_standard(self) -> None:
        """Every ME2J business column is a name ME2K also serves."""
        me2k = {c.canonical_name for c in PURCHASING_RESOLVER._columns.values()}
        assert set(BUSINESS_COLUMN_ORDER) <= me2k

    def test_ids_are_its_own_and_disjoint_from_every_other_report(self) -> None:
        ids = _ids(ME2J_RESOLVER)
        assert ids == set(range(8300, 8426))
        for other in (PURCHASING_RESOLVER, ME2N_RESOLVER, LOGISTICS_RESOLVER,
                      CONTROLLING_RESOLVER):
            assert not ids & _ids(other)

    def test_amounts_are_money_on_the_document_currency(self) -> None:
        f = {x.field: x for x in me2j_field_set("ME2J_6400").fields}
        assert f[AMOUNT_COLUMN].basis_field == CURRENCY_COLUMN
        assert f["order_quantity"].display_type == "quantity"
        assert f["order_quantity"].basis_field is None


class TestReachability:
    @pytest.mark.parametrize("dataset", sorted(COVERAGE))
    def test_catalogued_classified_and_configured(self, dataset: str) -> None:
        company = dataset[-4:]
        entry = CATALOGUE[f"ME2J@{company}"]
        assert (entry.t_code, entry.dataset_id, entry.company_code) == ("ME2J", dataset, company)
        assert classify(dataset) is ExecutionClass.REAL_APPROVED
        assert is_me2j_report(dataset) and not is_purchasing_report(dataset)
        cfg = registry.get("ME2J", dataset)
        assert cfg.supported_modes == (SelectionMode.DATE_RANGE,)
        assert cfg.business_date_column_id == column_id("purchase_order_date")
        assert cfg.fiscal_field_state is FieldState.HIDDEN
        assert cfg.date_field_state is FieldState.MANDATORY
        # MEASURED min/max in production, not the file names' ranges.
        assert (cfg.coverage_from, cfg.coverage_to) == COVERAGE[dataset]


def _prepare(monkeypatch: pytest.MonkeyPatch, key: str) -> rr._Prepared:
    monkeypatch.setattr(rr, "_require_entry", lambda auth, k: CATALOGUE[key])

    def _no_wide(*a: object, **k: object) -> None:
        raise AssertionError("ME2J must not probe the FI per-T-Code tables")

    monkeypatch.setattr(rr, "_wide_columns_if_loaded", _no_wide)
    body = rr.ExecuteRequest(mode="A", start_date=date(2015, 1, 1), end_date=date(2015, 12, 31))
    return rr._prepare(cast(Any, None), key, body, None)


class TestTheRoute:
    @pytest.mark.parametrize("key", ["ME2J@6400", "ME2J@1885"])
    def test_prepare_reads_me2j_and_sums_the_counted_value(
        self, monkeypatch: pytest.MonkeyPatch, key: str,
    ) -> None:
        p = _prepare(monkeypatch, key)
        assert p.table == ME2J_TABLE == "materials_management.me2j"
        assert (p.amount_column, p.currency_column) == (
            "counted_item_net_value_amount", "document_currency_code")
        assert p.key_columns == ("purchase_order_date", "fact_id")
        assert p.dataset_scope == (("t_code", "ME2J"), ("company_code", key[-4:]))
        assert p.derived_filters == {PO_STATUS_FIELD: dict(PO_STATUS_CONDITIONS)}
        assert p.synthetic is False

    def test_the_totals_are_per_currency_with_the_grids_scope(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        p = _prepare(monkeypatch, "ME2J@6400")
        q = rr._totals_query(p.cfg, p.criteria, p, filters=(), version_id="v", attachment_states=())
        assert f"sum({AMOUNT_COLUMN})" in q.sql
        assert f"GROUP BY {CURRENCY_COLUMN}" in q.sql
        assert (q.params["scope_0"], q.params["scope_1"]) == ("ME2J", "6400")

    def test_every_selection_field_is_a_served_column(self) -> None:
        served = {f.field for f in me2j_field_set("ME2J_6400").fields}
        for name in ("vendor_or_supplying_plant", "purchase_order_date", "material_code",
                     *PICKLIST_FIELDS):
            assert name in served

    def test_the_wbs_list_has_a_stated_cap_above_its_population(self) -> None:
        # 8,977 distinct WBS elements in ME2J@6400 (measured 2026-12-09).
        assert rr.VALUE_LIST_LIMITS["wbs_element_code"] > 8977
        assert rr.MAX_VALUE_LIST == 500

    def test_document_lookup_is_refused_with_the_real_reason(self) -> None:
        with pytest.raises(AppError) as exc:
            rr._document_table(CATALOGUE["ME2J@6400"])
        assert "purchasing document items" in str(exc.value.detail)
