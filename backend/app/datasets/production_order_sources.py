"""COOIS (production order headers) - the source spec for `production.production_order`.

WHAT IS LOADED, AND FROM WHERE
------------------------------
`Data/COOIS/data/6400/coois_6400_2009-07_to_2024-03.csv` (the processed package) supplies the
typed values: dates as ISO, numbers without thousands separators or trailing minus. Its content
was verified cell by cell against the ORIGINAL extract
`Data/COOIS_6400/deliverables/csv/COOIS_final_dataset.csv` on 2026-12-08
(`scripts/coois_verify_cells.py`): 277,296 rows, every mapped cell, 0 content differences, every
`source_row_no` aligned.

⚠ TEXT COMES FROM THE ORIGINAL. The package rewrote **49** text cells (TAB/CR/LF -> space, ends
trimmed, its "control character sanitisation"). So every text column is read from the original
row, trimmed of SPACES only (the rule the MB51 package used and the verifier measured), and the
original row must be the one the package row names (`source_row_no`) - checked on every row.

OWNER DECISIONS, 2026-12-08 ("all a prove", holds items COOIS-1/COOIS-2)
-----------------------------------------------------------------------
* Target schema `production`, created by migration 0055 with RLS. Never `manufacturing`.
* The package's 246 English names are the basis: owner-approved.

MEASURED VALUE DOMAINS (all 277,296 rows, 2026-12-08)
-----------------------------------------------------
* `committed_date` = `9999-12-31` in 76,420 rows (SAP's high date): quarantined with its flag,
  the delivered value kept in `committed_date_source_value`. No ruling on year 9999 is invented.
* `24:00:00` in four time columns (up to 262,154 rows): SAP's end of day, stored as delivered.
* One currency, INR, in every row. `estimated_costs_amount` and `non_activable_amount` sum to
  **0.00 INR** in the original (measured independently, Decimal). SAP's COOIS list carries no
  amount total, so the money reconciliation is a measured zero, not a business total: the row
  count and the cell verification are what this load rests on.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Final

PROPOSED_PRODUCTION_ORDER_MAPPING_VERSION: Final = "coois-proposed-v1"

#: Owner approval of the NAMING (Q17), 2026-12-08. Not a claim that every field's business
#: meaning is settled: 91 columns are empty in every row and have no measured value domain.
APPROVED_PRODUCTION_ORDER_MAPPING_VERSION: Final[str | None] = "coois-owner-approved-v1"

EXECUTABLE_PRODUCTION_ORDER_DATASETS: Final = frozenset({"COOIS_6400"})

TARGET_SCHEMA: Final = "production"
TARGET_TABLE: Final = "coois"

#: Package lineage columns renamed so they cannot be confused with this project's provenance.
LINEAGE_RENAMES: Final[dict[str, str]] = {
    "source_system": "extraction_system",
    "source_file": "original_source_file",
    "source_row_no": "original_source_row_number",
}

#: Package columns the mapping labels `Provenance` (added by the package, not delivered by SAP)
#: but which DO exist in the original under another heading. Measured 2026-12-08:
#: `source_extract_file` equals the original's `Source file` in all 277,296 rows. Every other
#: `Provenance` column is the package's own lineage and is taken from the package.
ORIGINAL_HEADING_OVERRIDES: Final[dict[str, str]] = {"source_extract_file": "Source file"}

#: The heading the mapping gives every column the package added itself.
PACKAGE_LINEAGE_HEADING: Final = "Provenance"

#: The quarantined date whose delivered value is also kept (migration 0055).
DATE_WITH_SOURCE_VALUE: Final = "committed_date"

#: An end-of-day time SAP delivers and PostgreSQL's `time` accepts. The ONLY value past
#: 23:59:59 that is accepted.
END_OF_DAY: Final = "24:00:00"


@dataclass(frozen=True)
class ProductionOrderDataset:
    dataset_id: str
    t_code: str
    company_code: str
    source_system: str
    extraction_run: str
    package_file: str
    original_file: str
    mapping_file: str
    measured_rows: int
    title: str
    module: str
    #: amount column -> (currency column, {currency: expected total}), measured from the ORIGINAL.
    expected_amounts: dict[str, tuple[str, dict[str, Decimal]]]
    target_schema: str = TARGET_SCHEMA
    target_table: str = TARGET_TABLE


COOIS_6400: Final = ProductionOrderDataset(
    dataset_id="COOIS_6400",
    t_code="COOIS",
    company_code="6400",
    source_system="SAP-ECC",
    extraction_run="COOIS_6400_20090701_20240331",
    package_file="COOIS/data/6400/coois_6400_2009-07_to_2024-03.csv",
    original_file="COOIS_6400/deliverables/csv/COOIS_final_dataset.csv",
    mapping_file="COOIS/metadata/coois_column_mapping.csv",
    measured_rows=277_296,
    title="Production order headers (COOIS), company 6400",
    module="production",
    # ⚠ ONLY `estimated_costs_amount` IS RECONCILED. `non_activable_amount` is EMPTY in 178,875
    # of 277,296 source rows, and the reconciliation engine correctly refuses to count an empty
    # amount as zero (measured in the 2026-12-08 rehearsal: AMOUNT_DIFFERENCE, "178,875 rows
    # carry no parseable amount"). An amount that is absent in most rows is not a total; it is
    # stored as delivered, NULL where empty, and not reconciled. The engine was NOT relaxed.
    expected_amounts={
        "estimated_costs_amount": ("currency_code", {"INR": Decimal("0.00")}),
    },
)

PRODUCTION_ORDER_DATASETS: Final = {d.dataset_id: d for d in (COOIS_6400,)}
