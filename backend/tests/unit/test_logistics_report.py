"""ZFI114@6400 (Stock Transfer Report) on screen: the read side.

Owner 2026-12-07: *"import data frontend not show check it"* - ZFI114_6400
was imported, reconciled and published but unreachable: no catalogue entry,
no selection configuration, no retrieval path, no grant. These tests pin the
wiring, each against the specific way it could be wrong.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, cast

import pytest

from app.api.v1 import retrieval_routes as rr
from app.contract.catalogue import CATALOGUE
from app.contract.fields import FieldDescriptor
from app.datasets.execution_class import ExecutionClass, classify
from app.datasets.logistics_report import (
    BUSINESS_COLUMN_ORDER,
    DATE_COLUMNS,
    DEFAULT_VISIBLE,
    EMPTY_IN_SOURCE,
    LOGISTICS_RESOLVER,
    PROVISIONAL,
    QUANTITY_COLUMNS,
    STOCK_TRANSFER_TABLE,
    UNIT_COLUMN,
    column_id,
    is_logistics_report,
    label_of,
    logistics_field_set,
)
from app.datasets.logistics_sources import ZFI114_6400
from app.errors.taxonomy import AppError
from app.export.writer import MONEY_FORMAT, number_format_for
from app.selection import registry
from app.selection.modes import (
    FieldState,
    SelectionCriteria,
    SelectionMode,
    validate,
)
from app.selection.query_builder import (
    BuiltQuery,
    ColumnFilter,
    QuerySpec,
    build_quantity_totals,
    build_select,
)

DATASET = "ZFI114_6400"


def _fields() -> dict[str, FieldDescriptor]:
    return {f.field: f for f in logistics_field_set(DATASET).fields}


class TestEveryDeliveredColumnIsServed:
    def test_all_53_columns_and_none_omitted(self) -> None:
        """The approved NAMES cover all 53; omitting a column whose values
        are loaded, reconciled and published would discard a source field
        from view, and a blank-by-policy column reads like an empty one."""
        fs = logistics_field_set(DATASET)
        assert len(ZFI114_6400.column_map) == 53
        assert [f.field for f in fs.fields] == [
            *DEFAULT_VISIBLE,
            *[n for n in BUSINESS_COLUMN_ORDER if n not in DEFAULT_VISIBLE],
        ]
        assert set(fs.field_names) == set(ZFI114_6400.column_map.values())
        assert fs.omitted == ()

    def test_the_three_unapproved_mappings_are_shown_with_a_note(self) -> None:
        fields = _fields()
        noted = {name for name, f in fields.items() if f.note}
        assert noted == {"consignor_city", "consignee_city", "procurement_region"}
        assert noted == set(PROVISIONAL)
        for name in noted:
            assert "Provisional name" in (fields[name].note or "")
            assert fields[name].to_dict()["note"] == fields[name].note

    def test_a_note_is_sent_only_where_one_exists(self) -> None:
        """Every other response stays byte-identical to before `note`."""
        without = _fields()["material_code"].to_dict()
        assert "note" not in without

    def test_no_empty_in_source_column_is_in_the_default_layout(self) -> None:
        """Seven columns hold nothing in 860,426 rows: selectable, not default."""
        fields = _fields()
        assert len(EMPTY_IN_SOURCE) == 7
        assert set(fields) >= EMPTY_IN_SOURCE
        assert not EMPTY_IN_SOURCE & set(DEFAULT_VISIBLE)
        for name in EMPTY_IN_SOURCE:
            assert fields[name].default_visible is False


class TestTypes:
    def test_exactly_the_six_measured_date_columns_are_dates(self) -> None:
        fields = _fields()
        dated = {n for n, f in fields.items() if f.display_type == "date"}
        assert dated == DATE_COLUMNS
        assert len(dated) == 6

    def test_lorry_receipt_date_is_text_despite_its_name(self) -> None:
        """Stored as TEXT; measured values include '03', '1', '23998'. A date
        type would offer a calendar and a date filter that cannot work."""
        assert _fields()["lorry_receipt_date"].display_type == "text"

    def test_quantities_are_quantities_on_their_unit(self) -> None:
        fields = _fields()
        assert len(QUANTITY_COLUMNS) == 3
        for name in QUANTITY_COLUMNS:
            assert fields[name].display_type == "quantity"
            assert fields[name].basis_field == UNIT_COLUMN
        assert not [
            n for n, f in fields.items()
            if f.display_type in ("amount", "quantity") and n not in QUANTITY_COLUMNS
        ]


class TestLabels:
    @pytest.mark.parametrize(("name", "label"), [
        ("goods_issue_posting_date", "Goods issue posting date"),
        ("consignor_gstin", "Consignor GSTIN"),
        ("form_jj_number", "Form JJ number"),
        ("esugam_number", "e-Sugam number"),
        ("entered_by_user_id", "Entered by (user ID)"),
    ])
    def test_label(self, name: str, label: str) -> None:
        assert label_of(name) == label

    def test_every_label_is_the_name_in_words(self) -> None:
        """Presentation of the approved name, never a new name."""
        for name in BUSINESS_COLUMN_ORDER:
            words = label_of(name).lower().replace("(", "").replace(")", "")
            words = words.replace("-", "").replace(" ", "")
            assert words == name.replace("_", ""), name


class TestReachability:
    def test_listed_in_the_catalogue(self) -> None:
        entry = CATALOGUE["ZFI114@6400"]
        assert (entry.t_code, entry.dataset_id, entry.company_code) == ("ZFI114", DATASET, "6400")
        assert entry.title == "Stock Transfer Report"

    def test_classified_real_approved(self) -> None:
        assert classify(DATASET) is ExecutionClass.REAL_APPROVED
        assert is_logistics_report(DATASET)

    def test_simple_selection_is_default_and_api_still_supports_goods_issue_date(self) -> None:
        cfg = registry.get("ZFI114", DATASET)
        assert cfg.supported_modes == (SelectionMode.DATE_RANGE, SelectionMode.MASTER_DATA)
        assert cfg.default_mode is SelectionMode.MASTER_DATA
        assert cfg.business_date_column_id == column_id("goods_issue_posting_date")
        # No fiscal column exists: offering one would mean deriving a year.
        assert cfg.fiscal_field_state is FieldState.HIDDEN
        assert cfg.date_field_state is FieldState.HIDDEN
        # MEASURED min/max over all 860,426 rows, not the file name's range.
        assert (cfg.coverage_from, cfg.coverage_to) == (date(2009, 9, 23), date(2024, 3, 31))

    def test_the_date_resolves_to_its_physical_column(self) -> None:
        resolved = LOGISTICS_RESOLVER.resolve(
            business_column_id=column_id("goods_issue_posting_date"), dataset_id=DATASET,
        )
        assert resolved.physical_column == "goods_issue_posting_date"


def _criteria() -> SelectionCriteria:
    cfg = registry.get("ZFI114", DATASET)
    return validate(
        SelectionCriteria(
            mode=SelectionMode.DATE_RANGE,
            start_date=date(2019, 1, 1), end_date=date(2019, 12, 31),
        ),
        cfg,
    )


def _where(sql: str) -> str:
    return sql.split("WHERE", 1)[1].split("ORDER BY", 1)[0].split("GROUP BY", 1)[0].strip()


class TestQuantityTotals:
    PROJECTED = (*logistics_field_set(DATASET).field_names, "fact_id")
    FILTERS = (ColumnFilter("supplying_plant_code", "in", ("6404", "6102")),)

    def _totals(self, filters: tuple[ColumnFilter, ...] = ()) -> BuiltQuery:
        return build_quantity_totals(
            registry.get("ZFI114", DATASET), _criteria(),
            table=STOCK_TRANSFER_TABLE, unit_column=UNIT_COLUMN,
            quantity_columns=QUANTITY_COLUMNS, resolver=LOGISTICS_RESOLVER,
            filters=filters, projected=self.PROJECTED, dataset_version_id="dsv-x",
        )

    def test_the_where_clause_is_the_grids_own(self) -> None:
        """I8: the totals cover exactly the rows the grid shows - the same
        dates, the same version and the same column filters."""
        grid = build_select(
            registry.get("ZFI114", DATASET), _criteria(),
            QuerySpec(
                table=STOCK_TRANSFER_TABLE, select_columns=self.PROJECTED,
                sort_columns=(), key_columns=("fact_id",), page_size=50,
                filters=self.FILTERS, dataset_version_id="dsv-x",
            ),
            resolver=LOGISTICS_RESOLVER,
        )
        totals = self._totals(self.FILTERS)
        assert _where(totals.sql) == _where(grid.sql)
        assert "supplying_plant_code" in _where(totals.sql)
        assert "dataset_version_id = :dataset_version_id" in totals.sql

    def test_grouped_per_unit_with_no_unit_kept_and_last(self) -> None:
        sql = self._totals().sql
        assert "GROUP BY unit_of_measure" in sql
        assert sql.rstrip().endswith("ORDER BY unit_of_measure NULLS LAST")
        # Never a figure across units: no sum without the GROUP BY.
        assert sql.count("sum(") == 3
        assert "count(*) AS row_count" in sql.split("FROM", 1)[0].split(",")[1]

    def test_row_count_is_the_second_column_like_currency_totals(self) -> None:
        """The export counts rows as `sum(r[1])` over either shape."""
        select_list = self._totals().sql.split("FROM", 1)[0]
        assert [p.strip() for p in select_list.split(",")][1] == "count(*) AS row_count"

    def test_refuses_no_quantity_columns(self) -> None:
        with pytest.raises(ValueError, match="at least one quantity column"):
            build_quantity_totals(
                registry.get("ZFI114", DATASET), _criteria(),
                table=STOCK_TRANSFER_TABLE, unit_column=UNIT_COLUMN,
                quantity_columns=(), resolver=LOGISTICS_RESOLVER,
            )


class TestTheRouteChoosesTheQuantityShape:
    def _prepared(self) -> rr._Prepared:
        fs = logistics_field_set(DATASET)
        return rr._Prepared(
            entry=CATALOGUE["ZFI114@6400"], cfg=registry.get("ZFI114", DATASET),
            criteria=_criteria(), field_set=fs,
            select_columns=(*fs.field_names, "fact_id"), key_columns=("fact_id",),
            api_columns=(*fs.field_names, "fact_id"), resolver=LOGISTICS_RESOLVER,
            table=STOCK_TRANSFER_TABLE, unit_column=UNIT_COLUMN,
            quantity_columns=tuple(QUANTITY_COLUMNS), synthetic=False,
        )

    def test_a_quantity_report_never_builds_currency_totals(self) -> None:
        p = self._prepared()
        q = rr._totals_query(p.cfg, p.criteria, p, filters=(), version_id="v", attachment_states=())
        assert "GROUP BY unit_of_measure" in q.sql
        assert "currency" not in q.sql

    def test_the_basis_names_the_unit_and_three_quantities(self) -> None:
        basis = rr._quantity_basis(self._prepared())
        assert basis["unit_field"] == UNIT_COLUMN
        assert [q["field"] for q in basis["quantities"]] == list(QUANTITY_COLUMNS)
        # No money in a stock transfer: the currency basis names nothing.
        money = rr._totals_basis(self._prepared())
        assert money["amount_field"] is None and money["currency_field"] is None

    def test_document_lookup_is_refused_with_the_real_reason(self) -> None:
        with pytest.raises(AppError) as caught:
            rr._document_table(CATALOGUE["ZFI114@6400"])
        assert "not accounting documents" in str(caught.value.detail)


class TestExcelShowsEveryDecimalPlace:
    def test_an_amount_keeps_the_money_format(self) -> None:
        assert number_format_for(Decimal("-1091062891.25")) == MONEY_FORMAT
        assert number_format_for(Decimal("5")) == MONEY_FORMAT

    def test_a_three_place_quantity_is_not_displayed_rounded(self) -> None:
        """Under `#,##0.00` Excel DISPLAYS 1.125 as 1.13."""
        assert number_format_for(Decimal("1.125")) == "#,##0.000"
        assert number_format_for(Decimal("0.000")) == "#,##0.000"


class TestTheExecuteResponseAssembles:
    """Measured 2026-12-07: every ZFI114 run answered GEN_500 -
    `ok() got multiple values for keyword argument 'totals_note'`. The
    helpers above were tested; the response that combines them was not.
    This drives the real `execute` with only the database stubbed."""

    def _run_execute(self, monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
        prepared = TestTheRouteChoosesTheQuantityShape()._prepared()
        unit_rows = [
            {"unit": "KG", "row_count": 2, "quantities": dict.fromkeys(QUANTITY_COLUMNS, "1.125")},
            {"unit": None, "row_count": 1, "quantities": dict.fromkeys(QUANTITY_COLUMNS, "0.000")},
        ]
        monkeypatch.setattr(rr, "_prepare", lambda *a, **k: prepared)
        monkeypatch.setattr(rr, "scope_for_dataset", lambda *a, **k: None)
        monkeypatch.setattr(rr, "_run", lambda *a, **k: ([], unit_rows, False))

        class _Auth:
            user = None

        body = rr.ExecuteRequest(mode="A", start_date=date(2022, 9, 23), end_date=date(2024, 3, 31))
        # Stubs stand in for the authenticated user and the container: both
        # are only passed through to the functions patched above.
        return rr.execute("ZFI114@6400", body, cast(Any, _Auth()), cast(Any, None), None)

    def test_quantity_totals_replace_money_totals(self, monkeypatch: pytest.MonkeyPatch) -> None:
        meta = self._run_execute(monkeypatch)["meta"]
        assert isinstance(meta, dict)
        assert meta["totals"] == []
        assert [r["unit"] for r in meta["totals_by_unit"]] == ["KG", None]
        assert meta["quantity_basis"]["unit_field"] == UNIT_COLUMN
        assert "per unit of measure" in meta["totals_note"]
        assert "currency" not in meta["totals_note"]
