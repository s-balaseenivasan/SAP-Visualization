"""The verified FBL1N / FBL3N / FBL5N processed packages, as cleared for import.

Each entry is ONE dataset: one company's file in `Data/<T-Code>/data/`.
Every figure below was measured by the independent verification session
(sap-visualization-51) on 2026-12-09, which compared each package cell by
cell against its source data, at zero tolerance. The figures are what the
import must REPRODUCE:

* `sha256`: the exact bytes that were verified. A file with any other hash
  is refused before anything is written. The verification covered those
  bytes and no others.
* `rows`: line items in the file.
* `local_totals`: sum of `local_currency_amount` per `local_currency_code`
  (`DMSHB`/`HWAER`, the reconciliation basis, R-68).
* `document_totals`: sum of `document_currency_amount` per
  `document_currency_code` (`WRSHB`/`WAERS`) AFTER RMB->CNY normalisation
  (Q19). The raw code survives in `source_document_currency_code`.

These were independently re-measured here on 2026-12-09 for the sha256
values and row counts (all four match). The totals are checked by the
import itself, against the DATABASE after loading.

Clearance covers LINE ITEMS ONLY. Attachments are not cleared by it and
are not imported by `app.importer.fbl_package_import`.

The package README records the corrections it carries: date years fixed
only where exactly one evidence-consistent candidate exists, otherwise
NULL with the raw value kept in `anomalous_date_fields_json`; 10 FBL1N
indirect exchange rates stored as 1/X, with the raw value kept in
`source_exchange_rate_raw`; and leading spaces stripped from 7,916
FBL1N_6400 text cells (not preserved). The verification session relayed
these as owner rulings. They are recorded here as the package's own
declarations. Publication still needs the owner's direct approval.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

__all__ = [
    "CLEARED_BY",
    "FBL_PACKAGE_DATASETS",
    "FblPackageDataset",
    "by_id",
]

CLEARED_BY: Final = "verification session sap-visualization-51, 2026-12-09"

#: The source system every FI dataset already registers under (`real_fi.py`).
SOURCE_SYSTEM: Final = "SAP-ECC"


@dataclass(frozen=True)
class FblPackageDataset:
    dataset_id: str
    t_code: str
    company_code: str
    #: Relative to the archive root (`Data/`).
    relative_path: str
    sha256: str
    rows: int
    local_totals: Mapping[str, Decimal]
    document_totals: Mapping[str, Decimal]
    source_system: str = SOURCE_SYSTEM
    #: The columns `local_totals` and `document_totals` were measured over.
    #: Declared here, never at the reconciliation call site (R-68): a dataset
    #: whose control total covers another column must say so here.
    local_amount_column: str = "local_currency_amount"
    local_currency_column: str = "local_currency_code"
    document_amount_column: str = "document_currency_amount"
    document_currency_column: str = "document_currency_code"

    def __post_init__(self) -> None:
        if len(self.sha256) != 64:
            raise ValueError(f"{self.dataset_id}: sha256 must be 64 hex characters")
        for name, totals in (("local", self.local_totals), ("document", self.document_totals)):
            for code, value in totals.items():
                if not isinstance(value, Decimal):
                    raise TypeError(f"{self.dataset_id} {name} {code}: totals are Decimal, never float")


def _d(**amounts: str) -> dict[str, Decimal]:
    return {code: Decimal(value) for code, value in amounts.items()}


FBL_PACKAGE_DATASETS: Final[tuple[FblPackageDataset, ...]] = (
    FblPackageDataset(
        dataset_id="FBL1N_6400",
        t_code="FBL1N",
        company_code="6400",
        relative_path="FBL1N/data/fbl1n_vendor_line_item_6400.csv",
        sha256="0ae8900db3b0fa02cdd94e8c4016c5ee3369499310eac4c074b82474fee2c038",
        rows=1_392_252,
        local_totals=_d(INR="-1091062891.25"),
        document_totals=_d(
            AED="-4437.80", BRL="-682993.54", CHF="0.00", CNY="-28384489.20",
            DKK="0.00", EUR="-220657196.41", GBP="-2302.03", HKD="-133.00",
            INR="19790041603.42", JPY="-50850545", LKR="-55490828.72",
            MVR="-8562.70", SGD="-2026.95", USD="-87365972.46",
        ),
    ),
    FblPackageDataset(
        dataset_id="FBL1N_1885",
        t_code="FBL1N",
        company_code="1885",
        relative_path="FBL1N/data/fbl1n_vendor_line_item_1885.csv",
        sha256="61be0939c99b932a6cb0b60bb53a14d036d8c01611600fcdab7e8026f8a13318",
        rows=11_688,
        local_totals=_d(LKR="-350865194.55"),
        document_totals=_d(
            EUR="-1093893.49", INR="7998868.16", LKR="41109254.26", USD="-854674.59",
        ),
    ),
    FblPackageDataset(
        dataset_id="FBL3N_1885",
        t_code="FBL3N",
        company_code="1885",
        relative_path="FBL3N/data/fbl3n_gl_line_item.csv",
        sha256="a1315f2e26a87ba1689fa90ae300b54a4e5d53bbc5ef8f34b78da2859d12542d",
        rows=126_874,
        local_totals=_d(LKR="180459457.08"),
        document_totals=_d(
            EUR="1112793.49", INR="-7998868.16", LKR="242488603.78", USD="-2073720.11",
        ),
    ),
    FblPackageDataset(
        dataset_id="FBL5N_1885",
        t_code="FBL5N",
        company_code="1885",
        relative_path="FBL5N/data/fbl5n_customer_line_item.csv",
        sha256="cf18cdd9656009b9e8fda150b56edee4e39b3ab957204b14905f269434dd15a2",
        rows=830,
        local_totals=_d(LKR="170405737.45"),
        document_totals=_d(EUR="-18900.00", LKR="-27064287.04", USD="1223852.70"),
    ),
)


def by_id(dataset_id: str) -> FblPackageDataset:
    for dataset in FBL_PACKAGE_DATASETS:
        if dataset.dataset_id == dataset_id:
            return dataset
    raise KeyError(
        f"{dataset_id} is not a cleared FBL package dataset; cleared: "
        f"{[d.dataset_id for d in FBL_PACKAGE_DATASETS]}"
    )
