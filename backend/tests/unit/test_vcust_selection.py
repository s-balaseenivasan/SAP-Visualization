"""Customer and name must constrain both the VCUST result and its count."""
from typing import Any, cast

import pytest

from app.api.v1 import retrieval_routes as routes
from app.contract.catalogue import CATALOGUE


def test_vcust_count_uses_the_same_customer_and_name_filters(monkeypatch: pytest.MonkeyPatch) -> None:
    entry = CATALOGUE["VCUST@6400"]
    monkeypatch.setattr(routes, "_require_entry", lambda _auth, _key: entry)
    body = routes.ExecuteRequest(
        mode="M",
        filters=[
            routes.FilterSpec(field="customer_account_number", operator="eq", value="000123"),
            routes.FilterSpec(field="customer_name", operator="contains", value="A_100%"),
        ],
    )
    prepared = routes._prepare(cast(Any, None), entry.key(), body, cast(Any, None))
    filters = routes._parse_filters(body.filters, prepared)
    query = routes._totals_query(
        prepared.cfg, prepared.criteria, prepared,
        filters=filters, version_id="vcust-test", attachment_states=(),
    )
    assert "FROM sales_distribution.vcust" in query.sql
    assert "customer_account_number = :flt_0" in query.sql
    assert "customer_name::text ILIKE :flt_1" in query.sql
    assert query.params["flt_0"] == "000123"
    assert query.params["flt_1"] == r"%A\_100\%%"
    assert "count(*) AS row_count" in query.sql
    assert "GROUP BY" not in query.sql


def test_multiple_names_are_bound_as_literal_substrings(monkeypatch: pytest.MonkeyPatch) -> None:
    entry = CATALOGUE["VCUST@6400"]
    monkeypatch.setattr(routes, "_require_entry", lambda _auth, _key: entry)
    body = routes.ExecuteRequest(
        mode="M",
        filters=[routes.FilterSpec(field="customer_name", operator="contains_any", value=["A_100%", "B"])],
    )
    prepared = routes._prepare(cast(Any, None), entry.key(), body)
    query = routes._totals_query(
        prepared.cfg, prepared.criteria, prepared,
        filters=routes._parse_filters(body.filters, prepared),
        version_id="vcust-test", attachment_states=(),
    )
    assert "customer_name::text ILIKE ANY(:flt_0)" in query.sql
    assert query.params["flt_0"] == [r"%A\_100\%%", "%B%"]
