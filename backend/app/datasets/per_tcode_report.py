"""The report over the per-T-Code tables: EVERY delivered column.

Owner, 2026-12-07: *"fbl1n, fbl3n, fbl5n these all tcode ui show only 13
columns ... i want all column show ui"*, choosing **"All ~177, load the
tables"**. The narrow report reads `financial_accounting.line_item`, which
holds 13 approved concepts. This module describes the WIDE report over
`financial_accounting.fbl1n/fbl3n/fbl5n` (revision 0036, filled by
a per-T-Code importer; catalogue in `app.datasets.fbl_tables`).

TWO KINDS OF COLUMN, KEPT APART
-------------------------------
1. The 13 owner-approved registry concepts keep their registry names and
   labels, and pass the registry allow-list exactly as before
   (`build_field_set`). Only their PHYSICAL column changes:
   `accounting_document_number` is stored as `document_number` here. The
   map below was DERIVED from each concept's measured source position
   through the loader's technical-name plan, and it is the same for all
   four datasets (FBL1N_6400's positions read 1-based, as
   `discover_layout` records them). The reconciliation of FBL3N/FBL5N
   compared document number, posting date, fiscal year and amount row by
   row against `line_item`: 0 differences.
2. Every other column is shown under its English column name - the name
   revision `0036` gave it and validated against
   `validate_canonical_name` - with no business meaning invented. These
   are NOT registry concepts, which is stated rather than hidden: the
   registry allow-list is not applied to them, the Q17 SAP-name block-list
   and shape check ARE. This follows the owner's 2026-12-07 ruling for the
   archive grid, which shows 40 such columns the same way.

WHAT IS WITHHELD, AND WHY
-------------------------
* Q20: the `LIFNR`/`U_LIFNR` vendor pair is unresolved pending the
  Extraction Team, so neither member is shown - in FBL1N AND in FBL5N,
  which delivers the same pair. On FBL1N `account` (`KONTO`) holds the
  vendor number itself, so showing it would expose the vendor by another
  name.
* ALV icon markup (`ICO_*`): presentation, not data. The paired status
  code column carries the business value and IS shown.

Withheld columns are reported in the field set's `omitted` list, so an
administrator sees what is absent and why.
"""
from __future__ import annotations

import dataclasses
import re
from typing import Final

from app.columns.conformance import NamingConformanceError, check_many
from app.columns.registry_seed import (
    ACCOUNTING_DOCUMENT_NUMBER,
    AMOUNT_COMPANY_CURRENCY,
    BUSINESS_COLUMNS,
    CLEARING_DOCUMENT_NUMBER,
    COMPANY_CODE,
    COMPANY_CURRENCY_CODE,
    DOCUMENT_DATE,
    DOCUMENT_TYPE,
    FISCAL_PERIOD,
    FISCAL_YEAR,
    GL_ACCOUNT,
    LINE_ITEM_TEXT,
    POSTING_DATE,
    REFERENCE_DOCUMENT_NUMBER,
)
from app.columns.resolution import RegistryResolver, ResolutionSource
from app.contract.fields import FieldDescriptor, FieldSet
from app.datasets.fbl_tables import SCHEMA, TABLE_OF_TCODE, TargetColumn
from app.datasets.real_fi_report import (
    EXECUTABLE_REAL_DATASETS,
    approved_mappings,
)
from app.datasets.tcode_layouts import TEMPLATE_LAYOUT

__all__ = [
    "CONCEPT_COLUMN",
    "PER_TCODE_ID_BASE",
    "WITHHELD",
    "apply_template_layout",
    "merge_field_sets",
    "physical_of",
    "per_tcode_resolver",
    "per_tcode_table",
    "wide_extra_fields",
    "withheld_columns",
]

#: Concept -> physical column of the per-T-Code table. Identical across
#: fbl1n, fbl3n and fbl5n (derived 2026-12-07, see module docstring).
CONCEPT_COLUMN: Final[dict[int, str]] = {
    COMPANY_CODE: "company_code",
    ACCOUNTING_DOCUMENT_NUMBER: "accounting_document_number",
    FISCAL_YEAR: "fiscal_year",
    FISCAL_PERIOD: "posting_period",
    POSTING_DATE: "posting_date",
    DOCUMENT_DATE: "document_date",
    DOCUMENT_TYPE: "document_type_code",
    REFERENCE_DOCUMENT_NUMBER: "reference_document_number",
    LINE_ITEM_TEXT: "line_item_text",
    CLEARING_DOCUMENT_NUMBER: "clearing_document_number",
    GL_ACCOUNT: "general_ledger_account_number",
    AMOUNT_COMPANY_CURRENCY: "local_currency_amount",
    COMPANY_CURRENCY_CODE: "local_currency_code",
}

#: Ids for the non-registry columns, disjoint from the registry
#: (1001-1021), the synthetic pilot (7000-7013) and the real-FI evidence
#: space (8000+). Ordinal in the table, so stable while the table is.
PER_TCODE_ID_BASE: Final = 9000

_Q20 = (
    "BLOCKED - Q20: the LIFNR/U_LIFNR vendor pair is unresolved pending "
    "the Extraction Team, so no vendor column may be exposed"
)

#: Explicitly withheld columns per table, with the reason.
WITHHELD: Final[dict[str, dict[str, str]]] = {
    "fbl1n": {
        "vendor_code": _Q20,
        "line_item_vendor_code": _Q20,
        "account_number": (
            _Q20 + "; on FBL1N the account (KONTO) IS the vendor number"
        ),
    },
    "fbl3n": {},
    "fbl5n": {
        "vendor_code": _Q20,
        "line_item_vendor_code": _Q20,
    },
}

_ICON_REASON: Final = (
    "WITHHELD - ALV icon markup is presentation, not data; the paired "
    "status code column carries the value"
)

_PROVENANCE: Final = (
    "owner-approved concept 2026-12-06; physical column in the per-T-Code "
    "table resolved by SAP technical name 2026-12-07"
)


def per_tcode_table(t_code: str) -> str | None:
    """`financial_accounting.<t>` for a T-Code with a per-T-Code table."""
    table = TABLE_OF_TCODE.get(t_code)
    return f"{SCHEMA}.{table}" if table else None


def per_tcode_resolver() -> RegistryResolver:
    """The 13 approved concepts, resolved to per-T-Code physical columns.

    Built FROM the approved line_item mappings - same measured source
    position, header and SAP field - with only the physical column
    replaced, so no second copy of the source evidence exists to drift.
    """
    mappings = [
        dataclasses.replace(
            m,
            physical_column=CONCEPT_COLUMN[m.business_column_id],
            provenance=_PROVENANCE,
        )
        for m in approved_mappings()
    ]
    return RegistryResolver(
        columns=BUSINESS_COLUMNS,
        mappings=mappings,
        profiled_datasets=EXECUTABLE_REAL_DATASETS,
        source=ResolutionSource.REAL_APPROVED,
    )


def withheld_columns(
    table: str, columns: tuple[TargetColumn, ...]
) -> dict[str, str]:
    """Column -> reason, for every column this report will not show."""
    out = dict(WITHHELD.get(table, {}))
    for col in columns:
        if col.sap_field and col.sap_field.startswith("ICO_"):
            out[col.name] = _ICON_REASON
    return out


def _label(col: TargetColumn) -> str:
    """A display label from the English column name.

    A technical suffix (`exch_rate_kurse`) flags provenance on the
    PHYSICAL name; it is dropped from the label so no SAP field name is
    shown in a header (Q17).
    """
    name = col.name
    if col.sap_field:
        suffix = "_" + re.sub(r"[^a-z0-9]+", "_", col.sap_field.lower())
        if name.endswith(suffix) and len(name) > len(suffix):
            name = name[: -len(suffix)]
    text = name.replace("_", " ").strip()
    text = re.sub(r"\bg l\b", "G/L", text)
    return text[:1].upper() + text[1:]


def _display_type(col: TargetColumn) -> str:
    if col.kind == "date":
        return "date"
    if col.kind == "numeric":
        # Scale 2 is money; scale 3/5 are rates and quantities, shown
        # VERBATIM (the amount renderer fixes two decimals and would cut
        # an exchange rate of 1.84802 to 1.84).
        return "amount" if col.scale == 2 else "quantity"
    return "text"


def wide_extra_fields(
    table: str, columns: tuple[TargetColumn, ...]
) -> tuple[tuple[FieldDescriptor, ...], tuple[tuple[int, str], ...]]:
    """`(extra fields, omitted)` for every non-concept column, table order.

    Raises `NamingConformanceError` if any name or label fails the Q17
    block-list or shape check - refused, never silently dropped.
    """
    concept_physical = set(CONCEPT_COLUMN.values())
    withheld = withheld_columns(table, columns)
    fields: list[FieldDescriptor] = []
    omitted: list[tuple[int, str]] = []
    for ordinal, col in enumerate(columns):
        cid = PER_TCODE_ID_BASE + ordinal
        if col.name in concept_physical:
            continue
        if col.name in withheld:
            omitted.append((cid, f"{col.name}: {withheld[col.name]}"))
            continue
        fields.append(FieldDescriptor(
            field=col.name,
            label=_label(col),
            display_type=_display_type(col),
            business_column_id=cid,
        ))
    violations = check_many(
        {f.field: f.field for f in fields}, surface="api_field"
    ) + check_many(
        {f.field: f.label for f in fields}, surface="display_label"
    )
    if violations:
        raise NamingConformanceError(violations)
    return tuple(fields), tuple(omitted)


def merge_field_sets(
    concepts: FieldSet, extras: tuple[FieldDescriptor, ...],
    omitted: tuple[tuple[int, str], ...],
) -> FieldSet:
    """The approved concepts first (the layout users know), then the rest."""
    return FieldSet(
        dataset_id=concepts.dataset_id,
        fields=(*concepts.fields, *extras),
        omitted=(*concepts.omitted, *omitted),
    )


def physical_of(field: FieldDescriptor) -> str:
    """The per-T-Code table column a served field reads."""
    return CONCEPT_COLUMN.get(field.business_column_id, field.field)


def apply_template_layout(table: str, field_set: FieldSet) -> FieldSet:
    """Template columns first, in template order, shown; the rest hidden.

    Nothing is removed: every field the report serves is still in the
    set, so the Columns panel can switch any of them on. A template entry
    the report withholds is skipped here and already listed in `omitted`.
    A table with no template layout is returned unchanged.
    """
    layout = TEMPLATE_LAYOUT.get(table)
    if layout is None:
        return field_set
    by_physical = {physical_of(f): f for f in field_set.fields}
    chosen = [by_physical[c] for c in layout if c in by_physical]
    chosen_ids = {id(f) for f in chosen}
    rest = [
        dataclasses.replace(f, default_visible=False)
        for f in field_set.fields if id(f) not in chosen_ids
    ]
    return FieldSet(
        dataset_id=field_set.dataset_id,
        fields=(*chosen, *rest),
        omitted=field_set.omitted,
    )
