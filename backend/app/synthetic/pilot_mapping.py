"""The pilot mapping used by the synthetic demonstration import.

WHY THIS MODULE EXISTS

The engine chain that carries a real file from disk into the database
was defined inside `tests/integration/test_end_to_end_synthetic.py`:
the column tuple, the business-column ids, the criticality map, the
nullable set and the date forms. That was fine while the only caller
was a test.

Owner §10 requires *"actual isolated worker processes"*. A separate
process cannot import a pytest module without dragging in pytest's
collection machinery and that module's `pytest.skip` at import time, so
the worker would have needed its own copy of these constants - and a
second copy is a second mapping. The project's own rule applies: a
reimplementation here would be a second import path, and then recovery
would be proven against something the engine never runs.

So the definitions live here, in `app/`, and both the test suite and
`app/importer/worker.py` import them. Nothing is redefined.

WHAT IS AND IS NOT IN THE MAPPING

English business names only (Q17). No vendor column, because Q20's
`lifnr_p028`/`lifnr_p084` pair is unresolved and no production fact
table may expose the vendor pair. No payment date, because Q22 is
unresolved. These absences are deliberate and must not be "completed".
"""
from __future__ import annotations

from typing import Final

from app.columns.resolution import ResolutionSource, ResolvedColumn
from app.importer.conversion import ColumnConversion, DateForm
from app.importer.loading import FieldCriticality, FieldPolicy, LoadTarget

__all__ = [
    "BID",
    "CRITICAL",
    "DATE_FORMS",
    "NULLABLE",
    "PHYSICAL",
    "PILOT_DATASET_ID",
    "POSITIONS",
    "TYPES",
    "conversions",
    "pilot_target",
    "policies",
    "resolved",
]

#: The dataset this mapping belongs to. Synthetic: it is a pilot for
#: the engine, never an approved mapping for real FBL1N data.
PILOT_DATASET_ID: Final[str] = "DS_E2E"

PHYSICAL: Final[tuple[str, ...]] = (
    "company_code",
    "source_system",
    "accounting_document_number",
    "line_item_number",
    "fiscal_year",
    "fiscal_period",
    "posting_date",
    "document_date",
    "amount_company_currency",
    "company_currency_code",
    "amount_transaction_currency",
    "transaction_currency_code",
    "line_item_text",
    "clearing_date",
)

BID: Final[dict[str, int]] = {
    name: 7000 + i for i, name in enumerate(PHYSICAL)
}

TYPES: Final[dict[str, str]] = {
    "company_code": "text",
    "source_system": "text",
    "accounting_document_number": "text",
    "line_item_number": "integer",
    "fiscal_year": "integer",
    "fiscal_period": "integer",
    "posting_date": "date",
    "document_date": "date",
    "amount_company_currency": "numeric(23,2)",
    "company_currency_code": "text",
    "amount_transaction_currency": "numeric(23,2)",
    "transaction_currency_code": "text",
    "line_item_text": "text",
    "clearing_date": "date",
}

CRITICAL: Final[dict[str, FieldCriticality]] = {
    "company_code": FieldCriticality.AUTHORIZATION,
    "source_system": FieldCriticality.AUTHORIZATION,
    "accounting_document_number": FieldCriticality.IDENTITY,
    "line_item_number": FieldCriticality.IDENTITY,
    "fiscal_year": FieldCriticality.IDENTITY,
    "fiscal_period": FieldCriticality.PARTITIONING,
    "posting_date": FieldCriticality.PARTITIONING,
    "document_date": FieldCriticality.PARTITIONING,
    "amount_company_currency": FieldCriticality.RECONCILIATION,
    "company_currency_code": FieldCriticality.RECONCILIATION,
    "amount_transaction_currency": FieldCriticality.RECONCILIATION,
    "transaction_currency_code": FieldCriticality.RECONCILIATION,
}

#: Only genuinely nullable columns may carry a field-level quarantine.
#: Verified against the live schema, not assumed - `document_date` is
#: NOT NULL, so a policy permitting substitution there fails mid-COPY
#: and aborts the whole batch.
NULLABLE: Final[frozenset[str]] = frozenset(
    {"clearing_date", "line_item_text"}
)

#: Slash form plus the ISO form, because the measured FBL1N reality is
#: that ONE column carries both. `DateForm` has no "slash" member: a
#: config must name MM_DD_YYYY or DD_MM_YYYY, since a day-first misread
#: is silent for the 1st-12th.
DATE_FORMS: Final[tuple[DateForm, tuple[DateForm, ...]]] = (
    DateForm.MM_DD_YYYY,
    (DateForm.ISO_YYYY_MM_DD,),
)

#: Source position of each business column, from the VERIFIED header.
#: Derived from `PHYSICAL` order, which the layout check confirms
#: against the delivered file - never inferred.
POSITIONS: Final[dict[int, int]] = {
    BID[name]: i for i, name in enumerate(PHYSICAL)
}


def resolved(name: str) -> ResolvedColumn:
    return ResolvedColumn(
        business_column_id=BID[name],
        canonical_name=name,
        physical_column=name,
        dataset_id=PILOT_DATASET_ID,
        data_type=TYPES[name],
        source=ResolutionSource.SYNTHETIC_FIXTURE,
    )


def conversions() -> list[ColumnConversion]:
    out: list[ColumnConversion] = []
    for name in PHYSICAL:
        if TYPES[name] == "date":
            out.append(
                ColumnConversion(
                    column=resolved(name),
                    date_form=DATE_FORMS[0],
                    additional_date_forms=DATE_FORMS[1],
                )
            )
        else:
            out.append(
                ColumnConversion(
                    column=resolved(name),
                    preserve_leading_zeros=(
                        name == "accounting_document_number"
                    ),
                )
            )
    return out


def policies() -> list[FieldPolicy]:
    return [
        FieldPolicy(
            BID[name],
            name,
            CRITICAL.get(name, FieldCriticality.OPTIONAL),
            null_substitution_permitted=name in NULLABLE,
        )
        for name in PHYSICAL
    ]


def pilot_target(run_id: str) -> LoadTarget:
    return LoadTarget(
        schema="sap_synthetic",
        table="fbl1n_line_item_synthetic",
        staging_schema="sap_staging",
        columns=PHYSICAL,
        dataset_version_id=f"dsv-{run_id}",
        mapping_version="map-e2e-synthetic-v1",
        source_file_id=f"sf-{run_id}",
        import_run_id=run_id,
    )
