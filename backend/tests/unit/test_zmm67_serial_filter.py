"""Unit tests for ZMM67 selection filters and coverage."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from app.api.v1 import retrieval_routes as R
from app.datasets import selection_reports as SR
from app.errors.taxonomy import AppError
from app.selection import registry as selection_registry
from app.selection.modes import SelectionMode
from app.selection.query_builder import ColumnFilter, _filter_fragment

_ZMM67_FIELDS = tuple(f.field for f in SR.field_set("ZMM67_6400").fields)
_PHYSICAL = {c: SR.REPORT_OF["ZMM67_6400"].physical(c) for c in _ZMM67_FIELDS}


def _spec(value: object, operator: str = "in") -> R.FilterSpec:
    return R.FilterSpec(field=SR.ZMM67_SERIAL_FORMAT_FIELD, operator=operator, value=value)


def test_nine_digit_key_builds_bound_regex_fragment() -> None:
    flt = R._derived_filter(_spec(["nine_digit_only"]), SR.ZMM67_SERIAL_FORMAT_CONDITIONS, _PHYSICAL)
    assert isinstance(flt, ColumnFilter)
    assert flt.operator == "any_of"
    assert flt.value == ((("serial_number", "~", "^[0-9]{9}$"),),)

    sql_frag, params = _filter_fragment(flt, 0, tuple(_PHYSICAL.values()))
    assert sql_frag == "((serial_number ~ :flt_0_0_0))"
    assert params == {"flt_0_0_0": "^[0-9]{9}$"}


@pytest.mark.parametrize(
    ("value", "operator"),
    [(["other"], "in"), ([], "in"), ("nine_digit_only", "in"), (["nine_digit_only"], "eq"), ([1], "in")],
)
def test_serial_format_refuses_unknown_keys_and_operators(value: object, operator: str) -> None:
    with pytest.raises(AppError):
        R._derived_filter(_spec(value, operator), SR.ZMM67_SERIAL_FORMAT_CONDITIONS, _PHYSICAL)


def test_parse_filters_accepts_serial_format_only_when_configured() -> None:
    prepared = SimpleNamespace(
        physical_of=_PHYSICAL,
        api_columns=_ZMM67_FIELDS,
        field_set=SimpleNamespace(fields=()),
        derived_filters={SR.ZMM67_SERIAL_FORMAT_FIELD: SR.ZMM67_SERIAL_FORMAT_CONDITIONS},
        cfg=SimpleNamespace(sap_period_filtering_enabled=False),
        criteria=SimpleNamespace(mode=SelectionMode.MASTER_DATA),
        entry=SimpleNamespace(t_code="ZMM67"),
    )
    out = R._parse_filters([_spec(["nine_digit_only"])], prepared)  # type: ignore[arg-type]
    assert len(out) == 1
    assert out[0].operator == "any_of"

    prepared.derived_filters = {}
    with pytest.raises(AppError) as refused:
        R._parse_filters([_spec(["nine_digit_only"])], prepared)  # type: ignore[arg-type]
    assert "not a column" in (refused.value.detail or "")


def test_parse_filters_accepts_production_order_number_and_builds_any_clause() -> None:
    prepared = SimpleNamespace(
        physical_of=_PHYSICAL,
        api_columns=_ZMM67_FIELDS,
        field_set=SR.field_set("ZMM67_6400"),
        derived_filters={},
        cfg=SimpleNamespace(sap_period_filtering_enabled=False),
        criteria=SimpleNamespace(mode=SelectionMode.MASTER_DATA),
        entry=SimpleNamespace(t_code="ZMM67"),
    )
    spec = R.FilterSpec(
        field="production_order_number",
        operator="in",
        value=["50720315IN", "106024109"],
    )
    out = R._parse_filters([spec], prepared)  # type: ignore[arg-type]
    assert out == (
        ColumnFilter(
            column="production_order_number",
            operator="in",
            value=["50720315IN", "106024109"],
        ),
    )
    sql_frag, params = _filter_fragment(out[0], 0, tuple(_PHYSICAL.values()))
    assert sql_frag == "production_order_number = ANY(:flt_0)"
    assert params == {"flt_0": ["50720315IN", "106024109"]}


def test_zmm67_coverage_dates_are_configured() -> None:
    cfg = selection_registry.get("ZMM67", "ZMM67_6400")
    assert cfg.coverage_from == date(2009, 7, 30)
    assert cfg.coverage_to == date(2024, 3, 31)
