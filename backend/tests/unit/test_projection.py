"""Registry-driven projection, against SYNTHETIC fixtures only.

Replaces `test_query_builder.py`, which tested a duplicate SQL builder that
has been removed in favour of `app.selection.query_builder` (one application
= one standard). The SQL-construction assertions now belong to
`test_selection_engine.py`; what remains here is the part that module did
not cover: resolving stable registry identifiers, carrying basis columns,
deduplicating, and reporting what was left out.
"""
from __future__ import annotations

import pytest

from app.columns.projection import build_projection
from app.columns.resolution import (
    BusinessColumn,
    ColumnMapping,
    MappingStatus,
    RegistryResolver,
    ResolutionSource,
)

SYN_DS = "SYNTHETIC_DS_A"

COLS = [
    BusinessColumn(9001, "company_code", "Company Code", "text", is_identifier=True),
    BusinessColumn(9002, "posting_date", "Posting Date", "date"),
    BusinessColumn(9003, "document_number", "Document Number", "text",
                   is_identifier=True),
    BusinessColumn(9006, "local_currency_amount", "Amount in Local Currency",
                   "numeric(23,2)", currency_basis_column="local_currency_code"),
    BusinessColumn(9007, "local_currency_code", "Local Currency", "text"),
    BusinessColumn(9008, "vendor_code", "Vendor", "text", is_identifier=True),
    BusinessColumn(9010, "posted_quantity", "Quantity", "numeric(23,3)",
                   quantity_basis_column="base_unit_of_measure"),
    BusinessColumn(9011, "base_unit_of_measure", "Base Unit", "text"),
]


def _resolver(*, block_vendor=True, drop_currency=False):
    maps = []
    for c in COLS:
        if drop_currency and c.canonical_name == "local_currency_code":
            continue
        blocked = "Q20" if (block_vendor and c.canonical_name == "vendor_code") else None
        maps.append(
            ColumnMapping(
                business_column_id=c.business_column_id,
                dataset_id=SYN_DS,
                physical_column=c.canonical_name,
                source_position=c.business_column_id - 9000,
                source_header="Synthetic Header",
                sap_field_name="SYNTH",
                status=MappingStatus.APPROVED,
                provenance="synthetic_fixture",
                blocked_by=blocked,
            )
        )
    return RegistryResolver(
        columns={c.business_column_id: c for c in COLS},
        mappings=maps,
        profiled_datasets=frozenset({SYN_DS}),
        source=ResolutionSource.SYNTHETIC_FIXTURE,
    )


def _proj(requested, required=(), **kw):
    return build_projection(
        resolver=_resolver(**kw), dataset_id=SYN_DS,
        requested=requested, required=required,
    )


class TestResolution:
    def test_resolves_requested_columns(self):
        p = _proj(("document_number", "posting_date"))
        assert p.columns == ("document_number", "posting_date")
        assert p.is_complete

    def test_headers_are_business_names_in_column_order(self):
        """Export and UI headers must never be SAP technical names (Q17)."""
        p = _proj(("document_number", "posting_date"))
        assert p.headers == ("document_number", "posting_date")
        assert len(p.headers) == len(p.columns)

    def test_unknown_column_is_reported_not_dropped(self):
        p = _proj(("document_number", "not_a_column"))
        assert "not_a_column" not in p.columns
        assert dict(p.omitted)["not_a_column"] == "UNKNOWN_BUSINESS_COLUMN"
        assert not p.is_complete


class TestBasisColumnsTravelWithValues:
    def test_amount_pulls_in_its_currency(self):
        p = _proj(("local_currency_amount",))
        assert "local_currency_code" in p.columns

    def test_quantity_pulls_in_its_unit(self):
        p = _proj(("posted_quantity",))
        assert "base_unit_of_measure" in p.columns

    @pytest.mark.parametrize(
        "order",
        # Order-dependent: the implicit basis is added while resolving the
        # amount, and the explicit request must not append it again. A
        # duplicated SELECT column becomes a duplicated export header.
        [
            ("local_currency_amount", "local_currency_code"),
            ("local_currency_code", "local_currency_amount"),
        ],
    )
    def test_basis_column_is_not_duplicated(self, order):
        p = _proj(order)
        assert p.columns.count("local_currency_code") == 1

    def test_repeated_request_is_deduped(self):
        p = _proj(("document_number", "document_number"))
        assert p.columns.count("document_number") == 1

    def test_unresolvable_basis_is_reported_as_a_gap(self):
        """An amount presented without its currency is a correctness
        defect, so a missing basis column must surface."""
        p = _proj(("local_currency_amount",), drop_currency=True)
        assert "local_currency_code" not in p.columns
        assert any(n == "local_currency_code" for n, _ in p.omitted)
        assert not p.is_complete


class TestCompletenessIsReportedNotHidden:
    def test_blocked_column_is_omitted_with_its_reason(self):
        p = _proj(("document_number", "vendor_code"))
        assert "vendor_code" not in p.columns
        assert dict(p.omitted)["vendor_code"] == "BLOCKED_PENDING_QUESTION"

    def test_unrequested_mandatory_column_is_still_reported(self):
        p = _proj(("document_number",), required=("posting_date",))
        assert dict(p.omitted)["posting_date"] == "MANDATORY_COLUMN_NOT_REQUESTED"

    def test_completeness_note_names_the_dataset_and_columns(self):
        """The text a report must carry when it cannot be complete."""
        p = _proj(("document_number", "vendor_code"))
        note = p.completeness_note()
        assert note is not None
        assert SYN_DS in note
        assert "vendor_code" in note
        assert "NOT a complete" in note

    def test_a_complete_projection_has_no_note(self):
        p = _proj(("document_number",), block_vendor=False)
        assert p.is_complete
        assert p.completeness_note() is None

    def test_sap_field_name_is_refused_as_a_requested_column(self):
        """Q17 at the projection boundary, in any case."""
        for name in ("BUKRS", "bukrs", "LIFNR", "budat"):
            p = _proj(("document_number", name))
            assert dict(p.omitted)[name] == "SAP_FIELD_NAME_REJECTED"


class TestNoSqlIsBuiltHere:
    def test_projection_exposes_no_sql(self):
        """SQL construction belongs to app.selection.query_builder alone.
        If a `sql` attribute ever appears here, the duplication is back."""
        p = _proj(("document_number",))
        assert not hasattr(p, "sql")
        assert not hasattr(p, "params")
