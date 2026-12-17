"""Seed selection configuration per T-Code.

Mirrors sap_config.tcode_selection_config. In production these are registry
rows an administrator edits; this module is the initial seed and the
single source of truth for tests.

Modes follow the business reality (docs/selection-engine.md 3):
  FI / CO line items  -> A, B, C   (have posting periods)
  Material documents  -> A         (document year, no posting period)
  Purchasing documents-> A         (no posting period at all)
  QM notifications    -> neither   (selection is NC Number only)
"""
from __future__ import annotations

from dataclasses import replace
from datetime import date
from typing import Final

from app.columns.registry_seed import (
    FISCAL_PERIOD,
    FISCAL_YEAR,
    POSTING_DATE,
)
from app.datasets.cji3_report import column_id as _cji3_column_id
from app.datasets.controlling_report import column_id as _ksb1_column_id
from app.datasets.logistics_report import BUSINESS_DATE_COLUMN as _ZFI114_DATE
from app.datasets.logistics_report import column_id as _logistics_column_id
from app.datasets.material_document_report import BUSINESS_DATE_COLUMN as _MB51_DATE
from app.datasets.material_document_report import column_id as _mb51_column_id
from app.datasets.me2j_report import BUSINESS_DATE_COLUMN as _ME2J_DATE
from app.datasets.me2j_report import column_id as _me2j_column_id
from app.datasets.me2m_report import BUSINESS_DATE_COLUMN as _ME2M_DATE
from app.datasets.me2m_report import column_id as _me2m_column_id
from app.datasets.production_order_report import (
    BUSINESS_DATE_COLUMN as _COOIS_DATE,
)
from app.datasets.purchasing_report import BUSINESS_DATE_COLUMN as _ME2K_DATE
from app.datasets.purchasing_report import column_id as _purchasing_column_id
from app.datasets.qm03_package import DATASET_ID as QM03_DATASET_ID
from app.datasets.qm03_report import NC_NUMBER_ID
from app.datasets.selection_reports import REPORT_OF, REPORTS
from app.datasets.vcust_package import DATASET_ID as VCUST_DATASET_ID

from .fiscal import fiscal_period_key
from .modes import FieldState, SelectionMode, TCodeSelectionConfig

#: ZFI114's goods-issue posting date, by its ZFI114-only registry id.
ZFI114_BUSINESS_DATE = _logistics_column_id(_ZFI114_DATE)
#: MB51 uses posting date for both companies.
MB51_BUSINESS_DATE = _mb51_column_id(_MB51_DATE)
#: ME2K's purchase order date (`Document Date`, BEDAT), by its ME2K-only id.
ME2K_BUSINESS_DATE = _purchasing_column_id(_ME2K_DATE)
#: ME2J's purchase order date (`Document Date`, BEDAT), by its ME2J-only id.
ME2J_BUSINESS_DATE = _me2j_column_id(_ME2J_DATE)
#: ME2M's purchase order date (`Document Date`, BEDAT), by its ME2M-only id.
ME2M_BUSINESS_DATE = _me2m_column_id(_ME2M_DATE)


#: COOIS's basic start date (GSTRP), by its COOIS-only registry id.
#:
#: ⚠ STATED AS A CONSTANT, AND VERIFIED AGAINST THE MAPPING WHEN COOIS IS
#: SERVED - it is deliberately NOT resolved at import time any more.
#:
#: The previous form called `_production_order_column_id(_COOIS_DATE)`
#: here, at module scope. The reasoning was right (a base date resolving
#: to a placeholder would offer a date filter over an unknown column) but
#: the blast radius was wrong, and only running the server showed it:
#: `app/api/main.py` imports `catalogue_routes`, which imports this
#: module, so a missing or differently-rooted COOIS mapping made THE
#: WHOLE APPLICATION fail to import - taking down `/health/live`,
#: `/api/v1/meta` and every unrelated T-Code, with a COOIS traceback.
#: Measured 2026-12-08 with `ARCHIVE_DATA_ROOT` pointed at the production
#: attachment tree: uvicorn exited before binding its port.
#:
#: A deployment serves attachments from `Attachments/` and the COOIS
#: package lives under `Data/`, so this is a NORMAL configuration, not an
#: unmounted archive.
#:
#: The id is deterministic - `PRODUCTION_ORDER_ID_BASE` (7400) plus the
#: column's 0-based position in the package mapping - so stating it costs
#: nothing and `verify_coois_business_date()` below re-measures it from
#: the file, so the constant cannot drift silently.
COOIS_BUSINESS_DATE: Final = 7494


def verify_coois_business_date() -> None:
    """Re-measure `COOIS_BUSINESS_DATE` from the package mapping.

    Called on the COOIS request path, where the archive IS required, so a
    drifted mapping refuses COOIS with a named error instead of either
    (a) failing the whole application at import, or (b) silently filtering
    on whatever column now sits at id 7494 - which would be a date filter
    over the wrong column, returning a plausible-looking wrong result.
    """
    from app.datasets.production_order_report import column_id

    measured = column_id(_COOIS_DATE)
    if measured != COOIS_BUSINESS_DATE:
        raise RuntimeError(
            f"COOIS base date {_COOIS_DATE!r} now resolves to id {measured}, "
            f"not the declared {COOIS_BUSINESS_DATE}. The package mapping's "
            "column order has changed, so every stored COOIS column id is "
            "suspect. Refusing to serve COOIS on a drifted layout."
        )

#: ME2N@6400's purchase order date (BEDAT), by its ME2N-ONLY registry id.
#:
#: ⚠ WAS `PURCHASE_ORDER_DATE` (1019), WHICH IS A SHARED FI REGISTRY ID,
#: AND THAT WAS A LIVE DEFECT - measured on the real request path
#: 2026-12-08: ME2N@6400 answered
#: `409 SEL_005 business date (business_column_id=1019) cannot be
#: resolved: UNKNOWN_BUSINESS_COLUMN`.
#:
#: The config predates ME2N having its own resolver. ME2N is now served
#: by `me2n_report`, whose id range is 8200-8268, so id 1019 is not a
#: column it knows and the selection screen's base date resolved to
#: nothing. `verify_me2n_business_date()` re-measures it from the module.
#:
#: Since revision 0066 (owner 2026-12-09, "one date column") both ME2N
#: datasets are served from the rebuilt package table, which populates
#: `purchase_order_date` (BEDAT) in every row of both companies. The old
#: 1885 base date `document_date` (8207) is a RETIRED id.
ME2N_6400_BUSINESS_DATE: Final = 8228

#: ME2N@1885's base date: the same column as 6400's since 0066. Kept as its
#: own constant so a divergence would have to be declared, never inherited.
ME2N_1885_BUSINESS_DATE: Final = 8228


def verify_me2n_business_date() -> None:
    """Re-measure `ME2N_6400_BUSINESS_DATE` from `me2n_report`.

    Cheap and import-safe: ME2N's column list is a static module
    constant, unlike COOIS's, which is read from the package mapping.
    """
    from app.datasets.me2n_report import business_date_column, column_id

    measured = column_id(business_date_column("ME2N_6400"))
    if measured != ME2N_6400_BUSINESS_DATE:
        raise RuntimeError(
            f"ME2N@6400's base date now resolves to id {measured}, not the "
            f"declared {ME2N_6400_BUSINESS_DATE}. ME2N's delivered column "
            "order has changed, so every stored ME2N column id is suspect."
        )
    measured_1885 = column_id(business_date_column("ME2N_1885"))
    if measured_1885 != ME2N_1885_BUSINESS_DATE:
        raise RuntimeError(
            f"ME2N@1885's base date now resolves to id {measured_1885}, not "
            f"the declared {ME2N_1885_BUSINESS_DATE}."
        )


A, B, C = (
    SelectionMode.DATE_RANGE,
    SelectionMode.FISCAL_PERIOD_RANGE,
    SelectionMode.COMBINED,
)

SEED: dict[str, TCodeSelectionConfig] = {
    # MKVZ is vendor master data: no date, so no base range (owner 2026-12-09).
    "MKVZ@6400": TCodeSelectionConfig(
        t_code="MKVZ", dataset_id="MKVZ_6400",
        supported_modes=(SelectionMode.MASTER_DATA,), default_mode=SelectionMode.MASTER_DATA,
        user_selectable_mode=False,
        date_field_state=FieldState.HIDDEN, fiscal_field_state=FieldState.HIDDEN,
    ),
    # VA05: selection by sales order / customer only, no date (owner 2026-12-09).
    "VA05@6400": TCodeSelectionConfig(
        t_code="VA05", dataset_id="VA05_6400",
        supported_modes=(SelectionMode.MASTER_DATA,), default_mode=SelectionMode.MASTER_DATA,
        user_selectable_mode=False,
        date_field_state=FieldState.HIDDEN, fiscal_field_state=FieldState.HIDDEN,
    ),
    "VCUST@6400": TCodeSelectionConfig(
        t_code="VCUST", dataset_id=VCUST_DATASET_ID,
        supported_modes=(SelectionMode.MASTER_DATA,), default_mode=SelectionMode.MASTER_DATA,
        user_selectable_mode=False,
        date_field_state=FieldState.HIDDEN, fiscal_field_state=FieldState.HIDDEN,
    ),
    "QM03@6400": TCodeSelectionConfig(
        t_code="QM03", dataset_id=QM03_DATASET_ID,
        supported_modes=(SelectionMode.MASTER_DATA, SelectionMode.NOTIFICATION_NUMBER),
        default_mode=SelectionMode.MASTER_DATA,
        user_selectable_mode=False, notification_number_column_id=NC_NUMBER_ID,
        date_field_state=FieldState.HIDDEN, fiscal_field_state=FieldState.HIDDEN,
    ),
    # --- FI: fully characterised, variant-aware, period filtering ENABLED ---
    "FBL1N@6400": TCodeSelectionConfig(
        t_code="FBL1N", dataset_id="FBL1N_6400",
        supported_modes=(A, B, C), default_mode=C,
        business_date_column_id=POSTING_DATE,
        fiscal_year_column_id=FISCAL_YEAR, fiscal_period_column_id=FISCAL_PERIOD,
        supports_special_periods=False,
        sap_period_filtering_enabled=True,   # docs/fiscal-calendar.md
        coverage_from=date(2009, 7, 1), coverage_to=date(2024, 3, 31),
        fiscal_coverage_from=fiscal_period_key(2009, 7),
        fiscal_coverage_to=fiscal_period_key(2024, 6),
        date_field_state=FieldState.OPTIONAL,
        fiscal_field_state=FieldState.OPTIONAL,
    ),
    # The synthetic development pilot, with its OWN configuration.
    #
    # Previously `_prepare` fetched FBL1N_6400's config and swapped the
    # dataset id onto it (`dataclasses.replace(cfg, dataset_id=...)`) -
    # the real dataset's selection semantics standing in for the
    # fixture's. Declaring it separately removes that conflation: the
    # fixture no longer borrows a real dataset's identity.
    #
    # Same coverage as FBL1N@6400 because the fixture was generated to
    # mirror it; that is now a STATED choice rather than a side effect.
    # ⚠ Period filtering DISABLED, and the test caught me enabling it.
    # `test_only_profiled_datasets_enable_sap_period_filtering` (R-48)
    # failed because I had copied FBL1N@6400's config wholesale,
    # inheriting its `sap_period_filtering_enabled=True`. 6400's Oct-Sep
    # calendar was verified against 1,392,252 REAL rows; it is a fact
    # about 6400, and a FIXTURE has no verified fiscal semantics at all.
    # Copying a real dataset's profile onto a fixture is the same error
    # class as copying a sibling's coverage dates.
    "FBL1N@6400-SYNTHETIC": TCodeSelectionConfig(
        t_code="FBL1N", dataset_id="FBL1N_6400_SYNTHETIC",
        supported_modes=(A, B, C), default_mode=A,
        business_date_column_id=POSTING_DATE,
        fiscal_year_column_id=FISCAL_YEAR, fiscal_period_column_id=FISCAL_PERIOD,
        supports_special_periods=False,
        sap_period_filtering_enabled=False,
        coverage_from=date(2009, 7, 1), coverage_to=date(2024, 3, 31),
        date_field_state=FieldState.OPTIONAL,
        fiscal_field_state=FieldState.DISABLED,
    ),
    # --- FI company 1885: PROFILED 2026-12-07, filtering ENABLED ---
    #
    # Owner request: *"fix all tcode fiscal year problem yiu only fix
    # fbl1n 6400 only"*. R-48 had these three gated off because company
    # 1885's fiscal semantics were unprofiled, and `fiscal-calendar.md` 6
    # is explicit that 6400's Oct-Sep cutover must NOT be assumed to apply
    # to another company code. So the gate was not widened - the profile
    # was measured, over the whole population, through the RLS request
    # path. See `docs/reports/fiscal-profile-company-1885-2026-12-07.md`.
    #
    # Measured: every row of all three obeys ONE stated rule, with 0
    # unexplained and 0 NULL fiscal_year/posting_period -
    # 11,688/11,688 + 126,874/126,874 + 830/830. Calendar year through
    # FY2016, **FY2017 a nine-month stub ending 2017-09-30**, Oct-Sep from
    # FY2018. That is 6400's verified calendar observed INDEPENDENTLY in
    # 1885's own rows, not copied onto them.
    #
    # `fiscal_coverage_*` is each dataset's OWN measured
    # min/max(fiscal_year*100 + posting_period). FBL5N begins 15 months
    # after the other two, so inheriting a sibling's bounds would
    # advertise coverage that does not exist - the defect the
    # `coverage_from` comment below already warns about.
    "FBL1N@1885": TCodeSelectionConfig(
        t_code="FBL1N", dataset_id="FBL1N_1885",
        supported_modes=(A, B, C), default_mode=C,
        business_date_column_id=POSTING_DATE,
        fiscal_year_column_id=FISCAL_YEAR, fiscal_period_column_id=FISCAL_PERIOD,
        # No period above 12 exists in this dataset's 11,688 rows.
        supports_special_periods=False,
        sap_period_filtering_enabled=True,
        # Coverage MEASURED over the published rows (min/max posting_date),
        # NOT copied from FBL1N@6400: 6400 starts 2009-07-01 and 1885
        # starts 2010-12-31, so inheriting the sibling's dates would have
        # advertised 18 months of coverage that does not exist.
        coverage_from=date(2010, 12, 31), coverage_to=date(2024, 3, 31),
        fiscal_coverage_from=fiscal_period_key(2010, 12),
        fiscal_coverage_to=fiscal_period_key(2024, 6),
        date_field_state=FieldState.OPTIONAL,
        fiscal_field_state=FieldState.OPTIONAL,
    ),
    # ⚠ THE ONLY DATASET IN THE ARCHIVE WITH REAL SPECIAL PERIODS.
    # Measured 2026-12-07: 26 rows carry `posting_period = 13`, across
    # FY2020 (8), FY2021 (2), FY2022 (12) and FY2023 (4), in 13 documents,
    # all type `SA`, and EVERY ONE dated 30 September - the last day of
    # the Oct-Sep fiscal year, while normal period 12 spans the whole of
    # that September. Periods 13-16 are year-end special periods by this
    # project's own approved standard (`standards.md`,
    # `sap_data_standards.md` 119, `data_dictionary.md`), so no business
    # semantics are invented here; a measurement is matched to a standard
    # that already existed.
    #
    # The flag is therefore REQUIRED, not cosmetic. With it false,
    # `validate_fiscal_range` refuses any period above 12: a user asking
    # FY2022 periods 1-13 is refused outright, and a user asking 1-12
    # never sees the 12 adjustment rows and is told nothing. Both are
    # silent data loss through the selection screen.
    #
    # It stays FALSE on the other two because their data holds none. A
    # flag advertising a capability the data does not have is as wrong as
    # one hiding data it does.
    #
    # ⚠ This falsifies two project documents written when only FBL1N@6400
    # existed: `test-plan-selection.md` 118 ("blocked - no dataset
    # contains them") and `fiscal-calendar.md` 5 ("None present in the
    # current data"). Both corrected.
    "FBL3N@1885": TCodeSelectionConfig(
        t_code="FBL3N", dataset_id="FBL3N_1885",
        supported_modes=(A, B, C), default_mode=C,
        business_date_column_id=POSTING_DATE,
        fiscal_year_column_id=FISCAL_YEAR, fiscal_period_column_id=FISCAL_PERIOD,
        supports_special_periods=True,
        sap_period_filtering_enabled=True,
        # ⚠ CORRECTED 2026-12-07. Declared 2010-04-01; the first posting
        # is 2010-12-31, so the screen advertised 8 months of coverage
        # the archive does not hold. Found by measuring, not by reading.
        coverage_from=date(2010, 12, 31), coverage_to=date(2024, 3, 31),
        fiscal_coverage_from=fiscal_period_key(2010, 12),
        fiscal_coverage_to=fiscal_period_key(2024, 6),
        date_field_state=FieldState.OPTIONAL,
        fiscal_field_state=FieldState.OPTIONAL,
    ),
    "FBL5N@1885": TCodeSelectionConfig(
        t_code="FBL5N", dataset_id="FBL5N_1885",
        supported_modes=(A, B, C), default_mode=C,
        business_date_column_id=POSTING_DATE,
        fiscal_year_column_id=FISCAL_YEAR, fiscal_period_column_id=FISCAL_PERIOD,
        # No period above 12 in these 830 rows.
        supports_special_periods=False,
        sap_period_filtering_enabled=True,
        # ⚠ CORRECTED 2026-12-07, and this one was badly wrong. Declared
        # 2009-07-01..2024-03-31 - FBL1N@6400's dates - while the real
        # population is 2012-03-02..2024-03-27: **32 months of
        # non-existent coverage advertised at the start**, and an end date
        # four days late. Exactly the sibling-inheritance defect the
        # FBL1N@1885 comment above warns about, sitting in the file
        # unnoticed because nobody had measured it.
        coverage_from=date(2012, 3, 2), coverage_to=date(2024, 3, 27),
        # Begins at 201203, NOT 201012 like its two siblings - measured.
        fiscal_coverage_from=fiscal_period_key(2012, 3),
        fiscal_coverage_to=fiscal_period_key(2024, 6),
        date_field_state=FieldState.OPTIONAL,
        fiscal_field_state=FieldState.OPTIONAL,
    ),
    # --- EC-PCA: RYEAR/POPER validated 1:1 on FY2016 ---
    "KE5Z@6400": TCodeSelectionConfig(
        t_code="KE5Z", dataset_id="KE5Z_6400",
        supported_modes=(A, B, C), default_mode=A,
        business_date_column_id=REPORT_OF["KE5Z_6400"].column_id("posting_date"),
        fiscal_year_column_id=REPORT_OF["KE5Z_6400"].column_id("fiscal_year"),
        fiscal_period_column_id=REPORT_OF["KE5Z_6400"].column_id("fiscal_period"),
        stored_fiscal_year_filtering_enabled=True,
        sap_period_filtering_enabled=True,
        coverage_from=date(2009, 7, 1), coverage_to=date(2024, 3, 31),
        fiscal_coverage_from=fiscal_period_key(2010, 1),
        fiscal_coverage_to=fiscal_period_key(2024, 12),
    ),
    "KE5Z@1885": TCodeSelectionConfig(
        t_code="KE5Z", dataset_id="KE5Z_1885",
        supported_modes=(A,), default_mode=A, user_selectable_mode=False,
        business_date_column_id=REPORT_OF["KE5Z_1885"].column_id("posting_date"),
        fiscal_year_column_id=REPORT_OF["KE5Z_1885"].column_id("fiscal_year"),
        stored_fiscal_year_filtering_enabled=True,
        coverage_from=date(2010, 12, 31), coverage_to=date(2024, 3, 31),
        fiscal_field_state=FieldState.DISABLED,
    ),
    # ⚠ COVERAGE WAS UNSTATED (`None`/`None`) UNTIL 2026-12-08 and is now
    # MEASURED over all 37,535 published rows through the RLS request
    # path: posting_date 2010-12-31 .. 2024-03-31, 100% populated.
    # `None` coverage advertises nothing, so a user cannot tell an empty
    # result from an out-of-range request - the same defect class as
    # FBL5N@1885's overstated 32 months, in the opposite direction.
    #
    # ⚠ PERIOD FILTERING STAYS DISABLED. All 37,535 rows carry a non-NULL
    # fiscal_year (2010..2024) and the table has fiscal_year/from_period/
    # to_period/fiscal_period, so enabling it is one argument away. R-48
    # still gates KSB1@1885: company 1885's Oct-Sep variant was measured
    # for FBL1N/FBL3N/FBL5N only, and `fiscal-calendar.md` 6 forbids
    # assuming one dataset's profile for another.
    "KSB1@1885": TCodeSelectionConfig(
        t_code="KSB1", dataset_id="KSB1_1885",
        supported_modes=(A, B, C), default_mode=A,
        business_date_column_id=_ksb1_column_id("posting_date"),
        fiscal_year_column_id=_ksb1_column_id("fiscal_year"),
        fiscal_period_column_id=_ksb1_column_id("fiscal_period"),
        stored_fiscal_year_filtering_enabled=True,
        sap_period_filtering_enabled=False,
        coverage_from=date(2010, 12, 31), coverage_to=date(2024, 3, 31),
        fiscal_field_state=FieldState.DISABLED,
    ),
    "CJI3@6400": TCodeSelectionConfig(
        t_code="CJI3", dataset_id="CJI3_6400",
        supported_modes=(A, B, C), default_mode=A,
        business_date_column_id=_cji3_column_id("posting_date"),
        fiscal_year_column_id=_cji3_column_id("fiscal_year"),
        fiscal_period_column_id=_cji3_column_id("fiscal_period"),
        stored_fiscal_year_filtering_enabled=True,
        sap_period_filtering_enabled=False,
        coverage_from=date(2009, 7, 13), coverage_to=date(2024, 3, 31),
        fiscal_field_state=FieldState.DISABLED,
    ),
    "CJI3@1885": TCodeSelectionConfig(
        t_code="CJI3", dataset_id="CJI3_1885",
        supported_modes=(A, B, C), default_mode=A,
        business_date_column_id=_cji3_column_id("posting_date"),
        fiscal_year_column_id=_cji3_column_id("fiscal_year"),
        fiscal_period_column_id=_cji3_column_id("fiscal_period"),
        stored_fiscal_year_filtering_enabled=True,
        sap_period_filtering_enabled=False,
        coverage_from=date(2012, 3, 20), coverage_to=date(2024, 3, 31),
        fiscal_field_state=FieldState.DISABLED,
    ),
    # --- MM material documents: date only (no posting period) ---
    # ⚠ `coverage_from` was 2009-07-01, the extraction window's nominal
    # start, and is now MEASURED over all 25,395,902 published rows:
    # posting_date 2009-07-27 .. 2024-03-31, 100% populated. The nominal
    # date overstated the start by 26 days of coverage the archive does
    # not hold.
    #
    # ⚠ `document_date` was considered and REJECTED on the measurement:
    # 25,395,790 populated (112 NULLs - the quarantined rows) over
    # 1995-06-30 .. 2025-03-05, outside the extraction window, because SAP
    # document dates carry data-entry slips. A MANDATORY filter over it
    # would silently exclude those 112 rows from every result.
    "MB51@6400": TCodeSelectionConfig(
        t_code="MB51", dataset_id="MB51_6400",
        supported_modes=(A,), default_mode=A, user_selectable_mode=False,
        business_date_column_id=MB51_BUSINESS_DATE,
        coverage_from=date(2009, 7, 27), coverage_to=date(2024, 3, 31),
        date_field_state=FieldState.MANDATORY,
        fiscal_field_state=FieldState.HIDDEN,
    ),
    "MB51@1885": TCodeSelectionConfig(
        t_code="MB51", dataset_id="MB51_1885",
        supported_modes=(A,), default_mode=A, user_selectable_mode=False,
        business_date_column_id=MB51_BUSINESS_DATE,
        coverage_from=date(2012, 1, 27), coverage_to=date(2024, 3, 29),
        date_field_state=FieldState.MANDATORY,
        fiscal_field_state=FieldState.HIDDEN,
    ),
    # --- MM purchasing: date only, on document date ---
    "ME2N@6400": TCodeSelectionConfig(
        t_code="ME2N", dataset_id="ME2N_6400",
        supported_modes=(A,), default_mode=A, user_selectable_mode=False,
        business_date_column_id=ME2N_6400_BUSINESS_DATE,
        coverage_from=date(2009, 7, 1), coverage_to=date(2024, 3, 31),
        date_field_state=FieldState.MANDATORY,
        fiscal_field_state=FieldState.HIDDEN,
    ),
    # Coverage MEASURED over all 8,719 rows of the 0066 package load
    # (rehearsal 2026-12-09: min/max `purchase_order_date`, 0 NULL) - not
    # copied from ME2N@6400, whose window is wider. Overstating coverage costs nothing at query
    # time and is exactly how FBL5N@1885 advertised 32 months of
    # non-existent data.
    "ME2N@1885": TCodeSelectionConfig(
        t_code="ME2N", dataset_id="ME2N_1885",
        supported_modes=(A,), default_mode=A, user_selectable_mode=False,
        business_date_column_id=ME2N_1885_BUSINESS_DATE,
        coverage_from=date(2012, 1, 25), coverage_to=date(2024, 3, 26),
        date_field_state=FieldState.MANDATORY,
        fiscal_field_state=FieldState.HIDDEN,
    ),
    # --- Logistics: stock transfers, date only, on the goods-issue date ---
    # ZFI114 has NO fiscal year or period column, so period selection is
    # not offered: it could only be satisfied by deriving a fiscal year,
    # which would invent a business fact. Coverage is MEASURED over all
    # 860,426 rows of the published version (min/max goods-issue date),
    # not the file name's "Jul2009-Mar2024".
    "ZFI114@6400": TCodeSelectionConfig(
        t_code="ZFI114", dataset_id="ZFI114_6400",
        supported_modes=(A, SelectionMode.MASTER_DATA), default_mode=SelectionMode.MASTER_DATA,
        user_selectable_mode=False,
        business_date_column_id=ZFI114_BUSINESS_DATE,
        coverage_from=date(2009, 9, 23), coverage_to=date(2024, 3, 31),
        date_field_state=FieldState.HIDDEN,
        fiscal_field_state=FieldState.HIDDEN,
    ),
    # ME2K has no fiscal year or period column either: selection is by the
    # purchase order date alone. Coverage MEASURED over all 626,621
    # delivered rows (2026-12-07), not taken from the file name, which says
    # 2009-07-01 .. 2024-03-31.
    "ME2K@6400": TCodeSelectionConfig(
        t_code="ME2K", dataset_id="ME2K_6400",
        supported_modes=(A,), default_mode=A, user_selectable_mode=False,
        business_date_column_id=ME2K_BUSINESS_DATE,
        coverage_from=date(2009, 7, 21), coverage_to=date(2024, 3, 29),
        date_field_state=FieldState.MANDATORY,
        fiscal_field_state=FieldState.HIDDEN,
    ),
    # ME2K@1885: same table and base date as 6400 since revision 0067.
    # Coverage MEASURED over all 3,705 imported rows (2026-12-09).
    "ME2K@1885": TCodeSelectionConfig(
        t_code="ME2K", dataset_id="ME2K_1885",
        supported_modes=(A,), default_mode=A, user_selectable_mode=False,
        business_date_column_id=ME2K_BUSINESS_DATE,
        coverage_from=date(2012, 1, 25), coverage_to=date(2024, 3, 26),
        date_field_state=FieldState.MANDATORY,
        fiscal_field_state=FieldState.HIDDEN,
    ),
    # ME2J (revision 0070): no fiscal column; selection by the purchase order
    # date. Coverage MEASURED over all imported rows in production 2026-12-09
    # (6400: 372,099 rows; 1885: 2,066), not taken from the file names.
    "ME2J@6400": TCodeSelectionConfig(
        t_code="ME2J", dataset_id="ME2J_6400",
        supported_modes=(A,), default_mode=A, user_selectable_mode=False,
        business_date_column_id=ME2J_BUSINESS_DATE,
        coverage_from=date(2009, 7, 21), coverage_to=date(2024, 3, 29),
        date_field_state=FieldState.MANDATORY,
        fiscal_field_state=FieldState.HIDDEN,
    ),
    "ME2J@1885": TCodeSelectionConfig(
        t_code="ME2J", dataset_id="ME2J_1885",
        supported_modes=(A,), default_mode=A, user_selectable_mode=False,
        business_date_column_id=ME2J_BUSINESS_DATE,
        coverage_from=date(2012, 3, 16), coverage_to=date(2024, 3, 25),
        date_field_state=FieldState.MANDATORY,
        fiscal_field_state=FieldState.HIDDEN,
    ),
    # ME2M (revision 0071): selection by the purchase order date. Coverage
    # MEASURED from the package's ME2M rows 2026-12-09 (record_source
    # 'me2m_item'; the contract items are not shown), to be re-measured
    # from the production import.
    "ME2M@6400": TCodeSelectionConfig(
        t_code="ME2M", dataset_id="ME2M_6400",
        supported_modes=(A,), default_mode=A, user_selectable_mode=False,
        business_date_column_id=ME2M_BUSINESS_DATE,
        coverage_from=date(2009, 7, 6), coverage_to=date(2024, 3, 31),
        date_field_state=FieldState.MANDATORY,
        fiscal_field_state=FieldState.HIDDEN,
    ),
    "ME2M@1885": TCodeSelectionConfig(
        t_code="ME2M", dataset_id="ME2M_1885",
        supported_modes=(A,), default_mode=A, user_selectable_mode=False,
        business_date_column_id=ME2M_BUSINESS_DATE,
        coverage_from=date(2012, 1, 25), coverage_to=date(2024, 3, 26),
        date_field_state=FieldState.MANDATORY,
        fiscal_field_state=FieldState.HIDDEN,
    ),
    # COOIS has NO fiscal year or period column, so period selection is
    # not offered: satisfying it would mean deriving a fiscal year, which
    # would invent a business fact.
    #
    # Base date: `Basic start date` (GSTRP), named by the owner
    # 2026-12-08. Coverage MEASURED over all 277,296 published rows
    # (min/max basic_start_date), not taken from the extraction run name
    # `COOIS_6400_20090701_20240331` - which would overstate both ends,
    # the same defect measured on FBL5N@1885's advertised coverage.
    #
    # ⚠ `created_on_date` (ERDAT) is also 100% populated and was NOT
    # chosen; it dates the ROW, not the order.
    "COOIS@6400": TCodeSelectionConfig(
        t_code="COOIS", dataset_id="COOIS_6400",
        supported_modes=(SelectionMode.MASTER_DATA, A),
        default_mode=SelectionMode.MASTER_DATA, user_selectable_mode=False,
        business_date_column_id=COOIS_BUSINESS_DATE,
        coverage_from=date(2009, 7, 21), coverage_to=date(2024, 3, 29),
        date_field_state=FieldState.HIDDEN,
        fiscal_field_state=FieldState.HIDDEN,
    ),
}


SEED["KSB1@6400"] = replace(
    SEED["KSB1@1885"], dataset_id="KSB1_6400", coverage_from=date(2009, 7, 1),
)
_REPORT_COVERAGE: Final[dict[str, tuple[date, date]]] = {
    "ZMM67@6400": (date(2009, 7, 30), date(2024, 3, 31)),
}
SEED.update({
    f"{report.t_code}@{company}": TCodeSelectionConfig(
        t_code=report.t_code, dataset_id=dataset,
        supported_modes=(SelectionMode.MASTER_DATA,), default_mode=SelectionMode.MASTER_DATA,
        user_selectable_mode=False, date_field_state=FieldState.HIDDEN, fiscal_field_state=FieldState.HIDDEN,
        coverage_from=_REPORT_COVERAGE.get(f"{report.t_code}@{company}", (None, None))[0],
        coverage_to=_REPORT_COVERAGE.get(f"{report.t_code}@{company}", (None, None))[1],
    )
    for report in REPORTS if report.t_code != "KE5Z" for dataset, company in report.companies
})


def get(t_code: str, dataset_id: str) -> TCodeSelectionConfig:
    key = f"{t_code}@{dataset_id.split('_')[-1]}"
    if key in SEED:
        return SEED[key]
    for cfg in SEED.values():
        if cfg.t_code == t_code and cfg.dataset_id == dataset_id:
            return cfg
    raise KeyError(f"No selection configuration for {t_code} / {dataset_id}")
