"""The per-T-Code FI tables, as the READ path sees them.

Moved here on 2026-12-09 from `app.importer.per_tcode_chain`, which was deleted on the owner's
instruction ("remove old import py"; the old chains are archived in
`SAP-Visualization-Backups/old_importers_2026-12-09.zip`). Only the read-side catalogue lives
here: which table holds each FI T-Code, and the business columns that table declares.

The column list is read LIVE from the database, never hard-coded: each business column's
COMMENT starts with `SAP field <TECH>.`, which is the provenance of that column. Spine
(standard metadata) columns and the package's evidence columns are not business columns and
are excluded.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Final

__all__ = [
    "PACKAGE_NAME_TO_COLUMN",
    "PER_TCODE_MAPPING_VERSION",
    "SCHEMA",
    "TABLE_OF_TCODE",
    "FblTableRefused",
    "TargetColumn",
    "read_target_columns",
]

SCHEMA: Final = "financial_accounting"

#: The mapping version stamped on FI rows: loaded from the verified package (0061).
PER_TCODE_MAPPING_VERSION: Final = "fbl-verified-package-v1"

#: Package column name -> table column name, where they differ. Revision 0062
#: renamed these package terms to the owner-approved Q17 / registry names
#: (owner 2026-12-09). The verified package files are read-only and keep
#: their own names, so every reader of a package translates through this
#: map. A test pins it equal to 0062's RENAMES.
PACKAGE_NAME_TO_COLUMN: Final[dict[str, str]] = {
    "vendor_account_number": "vendor_code",
    "line_item_vendor_account_number": "line_item_vendor_code",
    "cost_center_code": "cost_center",
    "custom_cost_center_code": "custom_cost_center",
    "customer_account_number": "customer_code",
    "material_number": "material_code",
}

#: One table per T-Code. A T-Code absent here has no per-T-Code table and is refused.
TABLE_OF_TCODE: Final[dict[str, str]] = {
    "FBL1N": "fbl1n",
    "FBL3N": "fbl3n",
    "FBL5N": "fbl5n",
}

#: Standard metadata columns: never business columns.
_SPINE: Final = frozenset({
    "fact_id", "created_at", "t_code", "source_system", "company_code",
    "dataset_version_id", "import_run_id", "source_file_id", "mapping_version",
    "source_record_number",
})

#: Evidence carried from the verified processed package (raw values behind a normalised
#: cell, data-quality notes). Provenance, not business data: excluded from the grid.
_EVIDENCE: Final = frozenset({
    "source_company_code", "source_file_name", "source_row_number",
    "source_duplicate_status", "source_duplicate_group", "source_check_status",
    "source_document_currency_code", "source_general_ledger_currency_code",
    "source_exchange_rate_raw", "anomalous_date_fields_json", "data_quality_notes",
    "sap_source_table_code",
})

_TECH_IN_COMMENT: Final = re.compile(r"^SAP field ([A-Z0-9_/]+)\.")
_NUMERIC_TYPE: Final = re.compile(r"^numeric\((\d+),(\d+)\)$")
_TEXT_TYPE: Final = re.compile(r"^(text|character varying(\(\d+\))?|character\(\d+\))$")
_INTEGER_TYPES: Final = frozenset({"integer", "smallint", "bigint"})


class FblTableRefused(RuntimeError):
    """The table is not a per-T-Code FI table, or declares a type the read path cannot serve."""


@dataclass(frozen=True)
class TargetColumn:
    """One business column of a per-T-Code table, as the DATABASE declares it."""

    name: str
    #: `text`, `date`, `integer` or `numeric`.
    kind: str
    precision: int | None
    scale: int | None
    #: The SAP technical name from the column's COMMENT, or None.
    sap_field: str | None


def read_target_columns(cur: Any, table: str) -> tuple[TargetColumn, ...]:
    """The table's business columns, types and SAP fields, read LIVE."""
    if table not in TABLE_OF_TCODE.values():
        raise FblTableRefused(f"{table!r} is not a per-T-Code table")
    cur.execute(
        """
        SELECT a.attname,
               format_type(a.atttypid, a.atttypmod),
               col_description(a.attrelid, a.attnum)
          FROM pg_attribute a
         WHERE a.attrelid = %s::regclass
           AND a.attnum > 0
           AND NOT a.attisdropped
         ORDER BY a.attnum
        """,
        (f"{SCHEMA}.{table}",),
    )
    out: list[TargetColumn] = []
    for name, sqltype, comment in cur.fetchall():
        if name in _SPINE or name in _EVIDENCE:
            continue
        match = _TECH_IN_COMMENT.match(comment or "")
        numeric = _NUMERIC_TYPE.match(sqltype)
        if numeric:
            kind, precision, scale = "numeric", int(numeric.group(1)), int(numeric.group(2))
        elif _TEXT_TYPE.match(sqltype):
            kind, precision, scale = "text", None, None
        elif sqltype == "date":
            kind, precision, scale = "date", None, None
        elif sqltype in _INTEGER_TYPES:
            kind, precision, scale = "integer", None, None
        else:
            raise FblTableRefused(
                f"{SCHEMA}.{table}.{name} has type {sqltype!r}, which the read path cannot serve"
            )
        out.append(TargetColumn(
            name=name, kind=kind, precision=precision, scale=scale,
            sap_field=match.group(1) if match else None,
        ))
    if not out:
        raise FblTableRefused(f"{SCHEMA}.{table} has no business columns")
    return tuple(out)
