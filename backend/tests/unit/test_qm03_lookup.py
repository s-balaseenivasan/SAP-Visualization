"""QM03 selects one exact notification without a date range."""
from dataclasses import replace

import pytest

from app.datasets.qm03_report import QM03_RESOLVER, REPORT_TABLE
from app.selection.modes import SelectionCriteria, SelectionMode, SelectionValidationError, validate
from app.selection.query_builder import QuerySpec, build_select
from app.selection.registry import get

_CONFIG = get("QM03", "QM03_6400")


def test_lookup_uses_a_bound_exact_match() -> None:
    criteria = validate(SelectionCriteria(
        mode=SelectionMode.NOTIFICATION_NUMBER, notification_number="0050709857",
    ), _CONFIG)
    query = build_select(
        _CONFIG, criteria,
        QuerySpec(
            table=REPORT_TABLE, select_columns=("notification_number", "fact_id"),
            sort_columns=(), key_columns=("fact_id",), page_size=1,
            dataset_version_id="qm03-test-version",
        ),
        resolver=QM03_RESOLVER,
    )
    assert "notification_number = :notification_number" in query.sql
    assert query.params["notification_number"] == "0050709857"
    assert "BETWEEN" not in query.sql


@pytest.mark.parametrize("number", [None, "", "50530219 50794561", "NC50794561"])
def test_lookup_requires_exactly_one_numeric_identifier(number: str | None) -> None:
    with pytest.raises(SelectionValidationError, match="Enter one NC number"):
        validate(SelectionCriteria(mode=SelectionMode.NOTIFICATION_NUMBER, notification_number=number), _CONFIG)


def test_date_mode_cannot_replace_the_notification_number() -> None:
    criteria = SelectionCriteria(mode=SelectionMode.NOTIFICATION_NUMBER, notification_number="50794561")
    with pytest.raises(SelectionValidationError, match="does not support selection mode"):
        validate(replace(criteria, mode=SelectionMode.DATE_RANGE), _CONFIG)
