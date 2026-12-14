"""ME2K@6400 (Purchasing Documents by Cost Center) on screen: the read side.

Owner 2026-12-07: *"wire ME2K to the frontend like ZFI114"*. These tests pin
the wiring, each against the specific way it could be wrong. The route is
driven through the REAL `_prepare` and `execute` with only authorization and
the database stubbed: ZFI114's helpers were all tested while the response
that combined them crashed (GEN_500, `totals_note` passed twice).
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Any, cast

import pytest

from app.api.v1 import retrieval_routes as rr
from app.contract.catalogue import CATALOGUE
from app.contract.fields import FieldDescriptor
from app.datasets.execution_class import ExecutionClass, classify
from app.datasets.purchasing_report import (
    AMOUNT_COLUMN,
    BUSINESS_COLUMN_ORDER,
    CURRENCY_COLUMN,
    DEFAULT_VISIBLE,
    DOCUMENT_ITEM_TABLE,
    PRESENTATION_ONLY,
    PURCHASING_RESOLVER,
    SOURCE_ONLY_COLUMNS,
    column_id,
    is_purchasing_report,
    label_of,
    purchasing_field_set,
    reporting_currency_totals,
)
from app.datasets.purchasing_sources import ME2K_6400
from app.errors.taxonomy import AppError
from app.selection import registry
from app.selection.modes import FieldState, SelectionMode
from app.selection.query_builder import QuerySpec, UnsafeIdentifierError, build_select

DATASET = "ME2K_6400"
KEY = "ME2K@6400"


def _fields() -> dict[str, FieldDescriptor]:
    return {f.field: f for f in purchasing_field_set(DATASET).fields}


class TestEveryDeliveredColumnIsServed:
    def test_121_of_122_served_and_the_icon_omitted_with_its_reason(self) -> None:
        fs = purchasing_field_set(DATASET)
        # 122 approved layout columns, then (since 0067) the 51 columns only the
        # 1885 extract carries, which 6400 does not serve, then (0068, 0069) the four
        # derived columns, which both companies serve.
        assert len(BUSINESS_COLUMN_ORDER) == 122 + len(SOURCE_ONLY_COLUMNS) + 4 == 177
        assert len(fs.fields) == 125
        assert set(fs.field_names) == (
            set(BUSINESS_COLUMN_ORDER) - set(PRESENTATION_ONLY) - set(SOURCE_ONLY_COLUMNS)
        )
        fs1885 = purchasing_field_set("ME2K_1885")
        assert len(fs1885.fields) == 176
        assert set(SOURCE_ONLY_COLUMNS) <= set(fs1885.field_names)
        assert fs.omitted == (
            (column_id("purchase_order_history_icon"), "PRESENTATION_MARKUP_NOT_BUSINESS_DATA"),
        )

    def test_the_default_layout_leads_and_is_all_populated(self) -> None:
        fs = purchasing_field_set(DATASET)
        visible = tuple(f.field for f in fs.fields if f.default_visible)
        assert visible == DEFAULT_VISIBLE
        assert fs.field_names[: len(DEFAULT_VISIBLE)] == DEFAULT_VISIBLE
        # An all-empty column only costs width.
        assert not set(DEFAULT_VISIBLE) & set(ME2K_6400.empty_in_every_row)

    def test_no_sap_field_name_is_a_label(self) -> None:
        """Q17: the technical names the delivered headers carry in brackets
        - `(LOEKZ)`, `(EBELP)`, `(AUFPL_ORD)` - stay provenance."""
        technical = {
            m.group(1) for h in ME2K_6400.column_map
            if (m := re.search(r"\(([A-Z][A-Z_]+)\)", h))
        }
        assert {"LOEKZ", "EBELP", "AUFPL_ORD", "PSTYP"} <= technical
        for f in purchasing_field_set(DATASET).fields:
            assert not any(t in f.label.upper().split() or f"({t})" in f.label.upper()
                           for t in technical), f.label
            assert f.field == f.field.lower()


class TestTypes:
    def test_amounts_are_money_on_the_document_currency(self) -> None:
        fields = _fields()
        for name in ME2K_6400.amount_columns:
            assert fields[name].display_type == "amount"
            assert fields[name].basis_field == CURRENCY_COLUMN

    def test_quantities_keep_three_places_and_assert_no_unit(self) -> None:
        """Typed `amount`, 1.125 would render as 1.12. And no unit is
        claimed: `Quantity in SKU` is not in the order unit."""
        fields = _fields()
        for name in ME2K_6400.quantity_columns:
            assert fields[name].display_type == "quantity"
            assert fields[name].basis_field is None

    def test_dates_are_the_six_measured_ones(self) -> None:
        fields = _fields()
        dates = {n for n, f in fields.items() if f.display_type == "date"}
        assert dates == set(ME2K_6400.date_columns)

    def test_the_percentage_is_neither_money_nor_quantity(self) -> None:
        f = _fields()["distribution_percentage"]
        assert (f.display_type, f.basis_field) == ("decimal", None)


class TestLabels:
    @pytest.mark.parametrize(("name", "label"), [
        ("purchase_order_date", "Purchase order date"),
        ("gl_account_code", "G/L account code"),
        ("account_assignment_net_value_amount", "Account assignment net value"),
        ("counted_item_net_value_amount", "Item net value (counted once per item)"),
        ("counted_item_net_value_basis", "Item net value basis"),
        ("vendor_code_and_name", "Vendor"),
        ("supplying_plant_code_and_name", "Supplying plant"),
        ("rfq_status", "RFQ status"),
    ])
    def test_label(self, name: str, label: str) -> None:
        assert label_of(name) == label

    def test_the_notes(self) -> None:
        fields = _fields()
        noted = {n for n, f in fields.items() if f.note}
        assert noted == {
            CURRENCY_COLUMN, "purchasing_document_number", "account_assignment_net_value_amount",
            "counted_item_net_value_amount", "counted_item_net_value_basis",
            "vendor_code_and_name", "supplying_plant_code_and_name",
        }
        # A derived value must say it is not an SAP field (0031's precedent).
        assert "not an SAP field" in (fields["counted_item_net_value_amount"].note or "")
        assert "not the item's order value" in (
            fields["account_assignment_net_value_amount"].note or "")
        assert "CNY" in (fields[CURRENCY_COLUMN].note or "")
        assert "category F" in (fields["purchasing_document_number"].note or "")


class TestReachability:
    def test_listed_in_the_catalogue(self) -> None:
        entry = CATALOGUE[KEY]
        assert (entry.t_code, entry.dataset_id, entry.company_code) == ("ME2K", DATASET, "6400")
        assert entry.title == ME2K_6400.title

    def test_classified_real_approved(self) -> None:
        assert classify(DATASET) is ExecutionClass.REAL_APPROVED
        assert is_purchasing_report(DATASET)

    def test_selection_is_by_purchase_order_date_only(self) -> None:
        cfg = registry.get("ME2K", DATASET)
        assert cfg.supported_modes == (SelectionMode.DATE_RANGE,)
        assert cfg.business_date_column_id == column_id("purchase_order_date")
        assert cfg.fiscal_field_state is FieldState.HIDDEN
        assert cfg.date_field_state is FieldState.MANDATORY
        # MEASURED min/max over all 626,621 rows, not the file name's range.
        assert (cfg.coverage_from, cfg.coverage_to) == (date(2009, 7, 21), date(2024, 3, 29))

    def test_the_date_resolves_to_its_physical_column(self) -> None:
        resolved = PURCHASING_RESOLVER.resolve(
            business_column_id=column_id("purchase_order_date"), dataset_id=DATASET,
        )
        assert resolved.physical_column == "purchase_order_date"


def _body() -> rr.ExecuteRequest:
    return rr.ExecuteRequest(mode="A", start_date=date(2015, 1, 1), end_date=date(2015, 12, 31))


def _prepare(monkeypatch: pytest.MonkeyPatch) -> rr._Prepared:
    monkeypatch.setattr(rr, "_require_entry", lambda auth, key: CATALOGUE[KEY])
    # The wide per-T-Code probe needs a database; ME2K must never reach it.
    def _no_wide(*a: object, **k: object) -> None:
        raise AssertionError("ME2K must not probe the FI per-T-Code tables")
    monkeypatch.setattr(rr, "_wide_columns_if_loaded", _no_wide)
    return rr._prepare(cast(Any, None), KEY, _body(), None)


class TestTheRouteChoosesTheMoneyShape:
    def test_prepare_reads_document_item_and_sums_net_order_value(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        p = _prepare(monkeypatch)
        assert p.table == DOCUMENT_ITEM_TABLE
        assert (p.amount_column, p.currency_column) == (AMOUNT_COLUMN, CURRENCY_COLUMN)
        # Since 0067 the table stores CNY (RMB kept as evidence), so no re-keying.
        assert p.reports_source_currency is False
        assert p.unit_column is None and p.quantity_columns == ()
        # No business key is asserted unique: the surrogate is the
        # tiebreaker, behind the date the scope index is ordered by.
        assert p.key_columns == ("purchase_order_date", "fact_id")
        assert p.dataset_scope == (("t_code", "ME2K"), ("company_code", "6400"))
        assert p.synthetic is False
        # Stored under the approved name itself.
        assert p.select_columns[:-1] == p.api_columns[:-1]

    def test_totals_are_per_currency_over_the_grids_rows(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        p = _prepare(monkeypatch)
        q = rr._totals_query(p.cfg, p.criteria, p, filters=(), version_id="v", attachment_states=())
        assert f"sum({AMOUNT_COLUMN})" in q.sql
        assert f"GROUP BY {CURRENCY_COLUMN}" in q.sql
        basis = rr._totals_basis(p)
        assert basis["amount_field"] == AMOUNT_COLUMN
        assert basis["currency_field"] == CURRENCY_COLUMN

    def test_the_grid_is_read_in_scope_index_order(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Ordered by `fact_id` alone, January 2019 at plant 6400 walked the
        primary key and discarded 469,347 rows (840 ms, measured). With the
        index's two leading columns equal and the date leading the keyset,
        PostgreSQL reads `document_item_scope` in order (0.4 ms)."""
        p = _prepare(monkeypatch)
        spec = QuerySpec(
            table=p.table, select_columns=p.select_columns, sort_columns=(),
            key_columns=p.key_columns, page_size=50, dataset_version_id="v",
            dataset_scope=p.dataset_scope,
        )
        q = build_select(p.cfg, p.criteria, spec, resolver=p.resolver)
        assert "ORDER BY purchase_order_date ASC, fact_id ASC" in q.sql
        assert "t_code = :scope_0" in q.sql and "company_code = :scope_1" in q.sql
        # Bound, never interpolated.
        assert (q.params["scope_0"], q.params["scope_1"]) == ("ME2K", "6400")
        assert "'ME2K'" not in q.sql

    def test_the_totals_carry_the_same_scope_as_the_grid(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """I8: the totals describe exactly the grid's rows."""
        p = _prepare(monkeypatch)
        q = rr._totals_query(p.cfg, p.criteria, p, filters=(), version_id="v", attachment_states=())
        assert "t_code = :scope_0" in q.sql and "company_code = :scope_1" in q.sql
        assert (q.params["scope_0"], q.params["scope_1"]) == ("ME2K", "6400")

    def test_document_lookup_is_refused_with_the_real_reason(self) -> None:
        with pytest.raises(AppError) as exc:
            rr._document_table(CATALOGUE[KEY])
        assert "purchasing document items" in str(exc.value.detail)


class TestRmbIsReportedAsCny:
    def test_rmb_is_rekeyed_and_names_its_source(self) -> None:
        out = reporting_currency_totals([
            {"currency": "EUR", "row_count": 2, "total": "10.50"},
            {"currency": "RMB", "row_count": 3, "total": "0.00"},
        ])
        assert out == [
            {"currency": "CNY", "row_count": 3, "total": "0.00", "source_currencies": ["RMB"]},
            {"currency": "EUR", "row_count": 2, "total": "10.50"},
        ]

    def test_cny_and_rmb_are_one_currency_summed_exactly(self) -> None:
        out = reporting_currency_totals([
            {"currency": "CNY", "row_count": 1, "total": "0.10"},
            {"currency": "RMB", "row_count": 1, "total": "0.20"},
        ])
        assert out == [{
            "currency": "CNY", "row_count": 2, "total": "0.30",
            "source_currencies": ["CNY", "RMB"],
        }]
        assert Decimal(out[0]["total"]) == Decimal("0.30")

    def test_an_iso_code_is_untouched(self) -> None:
        rows = [{"currency": "INR", "row_count": 5, "total": "-1.25"}]
        assert reporting_currency_totals(rows) == rows

    def test_an_all_null_group_keeps_a_null_total(self) -> None:
        """A group with no amount has no total; "0" would claim one."""
        out = reporting_currency_totals([{"currency": "USD", "row_count": 4, "total": None}])
        assert out == [{"currency": "USD", "row_count": 4, "total": None}]

    def test_a_null_currency_is_its_own_group_last(self) -> None:
        out = reporting_currency_totals([
            {"currency": None, "row_count": 1, "total": "1.00"},
            {"currency": "USD", "row_count": 1, "total": "2.00"},
        ])
        assert [r["currency"] for r in out] == ["USD", None]


class TestTheExecuteResponseAssembles:
    def test_money_totals_are_reported_with_cny(self, monkeypatch: pytest.MonkeyPatch) -> None:
        p = _prepare(monkeypatch)
        monkeypatch.setattr(rr, "_prepare", lambda *a, **k: p)
        monkeypatch.setattr(rr, "scope_for_dataset", lambda *a, **k: None)
        raw = [
            {"currency": "CNY", "row_count": 1, "total": "0.00"},
            {"currency": "INR", "row_count": 4, "total": "100.00"},
        ]
        monkeypatch.setattr(rr, "_run", lambda *a, **k: ([], raw, False))

        class _Auth:
            user = None

        body = rr.execute(KEY, _body(), cast(Any, _Auth()), cast(Any, None), None)
        meta = body["meta"]
        # The table stores CNY since 0067; the totals are reported as stored.
        assert [t["currency"] for t in meta["totals"]] == ["CNY", "INR"]
        assert "source_currencies" not in meta["totals"][0]
        # A money report: no per-unit shape is sent at all.
        assert "totals_by_unit" not in meta
        assert meta["totals_basis"]["amount_field"] == AMOUNT_COLUMN


class TestTheDatasetScopeIsSafe:
    def test_a_scope_column_is_validated_as_an_identifier(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        p = _prepare(monkeypatch)
        spec = QuerySpec(
            table=p.table, select_columns=p.select_columns, sort_columns=(),
            key_columns=p.key_columns, dataset_version_id="v",
            dataset_scope=(("t_code; DROP TABLE x", "ME2K"),),
        )
        with pytest.raises(UnsafeIdentifierError):
            build_select(p.cfg, p.criteria, spec, resolver=p.resolver)

    def test_no_scope_means_no_predicate(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Every other dataset is unaffected: the default adds nothing."""
        p = _prepare(monkeypatch)
        spec = QuerySpec(
            table=p.table, select_columns=p.select_columns, sort_columns=(),
            key_columns=("fact_id",), dataset_version_id="v",
        )
        q = build_select(p.cfg, p.criteria, spec, resolver=p.resolver)
        assert "scope_" not in q.sql and not any(k.startswith("scope_") for k in q.params)
