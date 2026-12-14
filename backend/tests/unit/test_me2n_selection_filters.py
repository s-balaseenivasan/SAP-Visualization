"""ME2N selection criteria (owner 2026-12-09): supplier code, PO status, tick-lists.

Pins the two new filter shapes in the query builder and the route's
translation of a PO-status key into FIXED conditions. The live counts are
re-measured against the database separately; these tests pin the SQL shape
and every refusal.
"""
from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.api.v1 import retrieval_routes as R
from app.datasets import me2n_report as N
from app.errors.taxonomy import AppError
from app.selection.query_builder import (
    FILTER_OPERATORS,
    INTERNAL_FILTER_OPERATORS,
    ColumnFilter,
    FilterNotPermittedError,
    _filter_fragment,
)

PROJECTED = ("vendor_or_supplying_plant", "quantity_still_to_deliver",
             "quantity_still_to_invoice", "plant_code")


# --- leading_code_in ------------------------------------------------------

def test_leading_code_matches_the_first_token_exactly() -> None:
    sql, params = _filter_fragment(
        ColumnFilter("vendor_or_supplying_plant", "leading_code_in", ["501134", " 6404 "]),
        0, PROJECTED,
    )
    assert sql == "split_part(ltrim(vendor_or_supplying_plant::text), ' ', 1) = ANY(:flt_0)"
    assert params == {"flt_0": ["501134", "6404"]}


@pytest.mark.parametrize("value", [[], "501134", [""], ["  "], [5011]])
def test_leading_code_refuses_a_malformed_list(value: object) -> None:
    with pytest.raises(ValueError, match="leading_code_in"):
        _filter_fragment(
            ColumnFilter("vendor_or_supplying_plant", "leading_code_in", value), 0, PROJECTED,
        )


def test_leading_code_refuses_an_unprojected_column() -> None:
    with pytest.raises(FilterNotPermittedError):
        _filter_fragment(ColumnFilter("vendor_name", "leading_code_in", ["1"]), 0, PROJECTED)


# --- any_of ---------------------------------------------------------------

def test_any_of_is_never_a_request_operator() -> None:
    """A client must not be able to send condition groups of its own."""
    assert "any_of" in INTERNAL_FILTER_OPERATORS
    assert "any_of" not in FILTER_OPERATORS


def test_any_of_ors_groups_and_ands_conditions_with_bound_constants() -> None:
    groups = (
        (("quantity_still_to_deliver", ">", 0),),
        (("quantity_still_to_deliver", "<=", 0), ("quantity_still_to_invoice", "<=", 0)),
    )
    sql, params = _filter_fragment(
        ColumnFilter("purchase_order_status", "any_of", groups), 3, PROJECTED,
    )
    assert sql == (
        "((quantity_still_to_deliver > :flt_3_0_0) OR "
        "(quantity_still_to_deliver <= :flt_3_1_0 AND quantity_still_to_invoice <= :flt_3_1_1))"
    )
    assert params == {"flt_3_0_0": 0, "flt_3_1_0": 0, "flt_3_1_1": 0}


@pytest.mark.parametrize(
    ("groups", "error"),
    [
        ((), ValueError),
        (((("quantity_still_to_deliver", "> 0 OR 1=1 --", 0),),), ValueError),
        (((("quantity_still_to_deliver", ">", 0.5),),), ValueError),
        (((("vendor_name", ">", 0),),), FilterNotPermittedError),
    ],
)
def test_any_of_refuses(groups: object, error: type[Exception]) -> None:
    with pytest.raises(error):
        _filter_fragment(ColumnFilter("purchase_order_status", "any_of", groups), 0, PROJECTED)


def test_any_of_accepts_a_decimal_constant() -> None:
    _, params = _filter_fragment(
        ColumnFilter("s", "any_of", ((("quantity_still_to_deliver", ">", Decimal("0.000")),),)),
        0, PROJECTED,
    )
    assert params == {"flt_0_0_0": Decimal("0.000")}


# --- the route's PO-status translation -----------------------------------

def _spec(value: object, operator: str = "in") -> R.FilterSpec:
    return R.FilterSpec(field=N.PO_STATUS_FIELD, operator=operator, value=value)


_PHYSICAL = {c: c for c in N.BUSINESS_COLUMN_ORDER}


def test_status_keys_become_the_reports_fixed_conditions() -> None:
    flt = R._derived_filter(
        _spec(["open_for_invoice", "closed", "open_for_invoice"]),
        N.PO_STATUS_CONDITIONS, _PHYSICAL,
    )
    assert flt.operator == "any_of"
    # Duplicates collapse; order follows the request.
    assert flt.value == (
        (("quantity_still_to_invoice", ">", 0),),
        (("quantity_still_to_deliver", "<=", 0), ("quantity_still_to_invoice", "<=", 0)),
    )


@pytest.mark.parametrize(
    ("value", "operator"),
    [(["open"], "in"), ([], "in"), ("closed", "in"), (["closed"], "eq"), ([1], "in")],
)
def test_status_refuses_anything_but_known_keys_with_in(value: object, operator: str) -> None:
    with pytest.raises(AppError):
        R._derived_filter(_spec(value, operator), N.PO_STATUS_CONDITIONS, _PHYSICAL)


def test_status_definitions_name_served_quantity_columns() -> None:
    assert set(N.PO_STATUS_CONDITIONS) == {"open_for_delivery", "open_for_invoice", "closed"}
    for groups in N.PO_STATUS_CONDITIONS.values():
        for group in groups:
            for column, _, _ in group:
                assert column in N.BUSINESS_COLUMN_ORDER
                assert column.startswith("quantity_still_to_")


def test_parse_filters_routes_the_virtual_field_and_refuses_others() -> None:
    """The virtual field is accepted only where the report defines it."""
    prepared = SimpleNamespace(
        physical_of=_PHYSICAL,
        api_columns=N.BUSINESS_COLUMN_ORDER,
        field_set=SimpleNamespace(fields=()),
        derived_filters={N.PO_STATUS_FIELD: N.PO_STATUS_CONDITIONS},
        cfg=SimpleNamespace(sap_period_filtering_enabled=False),
        entry=SimpleNamespace(t_code="ME2N"),
    )
    out = R._parse_filters([_spec(["closed"])], prepared)  # type: ignore[arg-type]
    assert out[0].operator == "any_of"
    prepared.derived_filters = {}
    with pytest.raises(AppError) as refused:
        R._parse_filters([_spec(["closed"])], prepared)  # type: ignore[arg-type]
    assert "not a column" in (refused.value.detail or "")


@pytest.mark.parametrize("value", [["501134 Siemens"], [""], "501134", []])
def test_supplier_code_value_is_checked(value: object) -> None:
    spec = R.FilterSpec(field="vendor_or_supplying_plant", operator="leading_code_in", value=value)
    with pytest.raises(AppError):
        R._coerce_filter_value(spec, "text")


def test_supplier_code_refuses_a_non_text_column() -> None:
    spec = R.FilterSpec(field="order_quantity", operator="leading_code_in", value=["1"])
    with pytest.raises(AppError) as refused:
        R._coerce_filter_value(spec, "amount")
    assert "text columns" in (refused.value.detail or "")
