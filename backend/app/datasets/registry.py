"""Measured completeness states for the delivered datasets.

Every state here is traceable to a measurement recorded in
`docs/reports/data-completeness-audit-2026-12-05.md`. Nothing is asserted
from a document's title or an extraction team's one-word verdict alone.

The SAP source system's validity period has ended, so these describe a
**fixed archive**. `archive_limitations` entries are permanent unless the
owner states otherwise - no re-extraction, ArchiveLink retry or SAP
connectivity is assumed.

Only datasets actually measured appear. A dataset absent from here resolves
to all-UNVERIFIED, which is the correct default: this registry must never
make a dataset look better than its evidence.
"""
from __future__ import annotations

from typing import Final

from app.datasets.completeness import (
    CompletenessState as S,
)
from app.datasets.completeness import (
    DatasetCompleteness,
    DimensionStatus,
)

_NA_ATTACH = DimensionStatus(
    S.NOT_APPLICABLE, "master/reference extract carries no attachments"
)

MEASURED: Final[dict[str, DatasetCompleteness]] = {
    # ---------------------------------------------------------------
    "FBL1N_6400": DatasetCompleteness(
        dataset_id="FBL1N_6400", t_code="FBL1N", company_code="6400",
        transaction_records=DimensionStatus(
            S.VERIFIED_COMPLETE,
            "1,392,252 rows re-derived from the source CSV; 177 of 177 months "
            "downloaded; 0 unparseable; 100% company 6400",
        ),
        source_layout_verification=DimensionStatus(
            S.PARTIAL,
            "delivered header is LABEL_ONLY (no technical names); 3 labels "
            "duplicated, so 6 columns cannot be resolved from the extract alone",
            affected_count=6, population_count=177,
        ),
        column_mapping_approval=DimensionStatus(
            S.PARTIAL,
            "batch 1 of 16 canonical names awaits owner approval; the vendor "
            "pair LIFNR/U_LIFNR stays PENDING (Q20)",
        ),
        reconciliation=DimensionStatus(
            S.VERIFIED_COMPLETE,
            "sum(dmshb) = -1,091,062,891.25 over 1,392,252 rows, matching the "
            "protected reference exactly; HWAER is INR only, so a single "
            "aggregate is valid",
        ),
        attachment_availability=DimensionStatus(
            S.UNVERIFIED,
            "not measured for this dataset; estate-wide, all 4,321 audit rows "
            "report 'Already downloaded = no' while ~800 files exist on disk",
        ),
        import_processing=DimensionStatus(
            S.UNVERIFIED, "no real historical data has been imported"
        ),
        publication_readiness=DimensionStatus(
            S.PARTIAL,
            "retrieval is implementable without Q20 provided no vendor column "
            "is exposed; a vendor-inclusive report is blocked, not shortened",
        ),
        archive_limitations=(
            "49 of 177 columns are empty in every row.",
            "Vendor identity is unavailable: LIFNR (pos 28) and U_LIFNR "
            "(pos 84) agree in all 1,378,667 populated rows with 0 "
            "differences, but value equality is not semantic equivalence, so "
            "neither may be exposed (Q20).",
        ),
    ),
    # ---------------------------------------------------------------
    "FBL1N_1885": DatasetCompleteness(
        dataset_id="FBL1N_1885", t_code="FBL1N", company_code="1885",
        transaction_records=DimensionStatus(
            S.VERIFIED_COMPLETE,
            "Period_Check: 17 of 17 periods OK with SAP grid rows == rows in "
            "file and SAP items displayed == line items in file; per-period "
            "counts sum to exactly 11,688",
        ),
        source_layout_verification=DimensionStatus(
            S.VERIFIED_COMPLETE,
            "delivered header is LABEL_AND_TECH: 177 of 182 columns carry an "
            "inline technical name, 0 duplicates among them",
        ),
        column_mapping_approval=DimensionStatus(
            S.UNVERIFIED, "no mapping review performed for company 1885"
        ),
        reconciliation=DimensionStatus(
            S.VERIFIED_COMPLETE, "3,783 match, 0 differences"
        ),
        attachment_availability=DimensionStatus(
            S.PARTIAL,
            "2,241 of 12,292 attachment rows FAILED across 2,239 distinct "
            "documents, all type FI; the SAP content repository did not "
            "deliver the ArchiveLink scans",
            affected_count=2_239, population_count=12_287,
        ),
        import_processing=DimensionStatus(
            S.UNVERIFIED, "no real historical data has been imported"
        ),
        publication_readiness=DimensionStatus(
            S.PARTIAL,
            "transaction retrieval is sound; attachment links must not be "
            "presented as openable for the 2,239 affected documents",
        ),
        archive_limitations=(
            "2,239 documents (18.2%) have archived attachments the SAP "
            "content repository never delivered. The source system's "
            "validity period has ended, so no retry is assumed available.",
            "81 columns are empty in all rows.",
            "Company 1885 has no vendor line items before April 2010; the "
            "Jul 2009-Mar 2010 run returned 0 records with no authorization "
            "message, corroborated by KE5Z_1885's per-period ledger.",
        ),
    ),
    # ---------------------------------------------------------------
    "ZFI111_6400": DatasetCompleteness(
        dataset_id="ZFI111_6400", t_code="ZFI111", company_code="6400",
        transaction_records=DimensionStatus(
            S.VERIFIED_COMPLETE,
            "458,867 invoice lines delivered, matching the extract's own "
            "Summary figure; date coverage 'fully covered'. Run 120 "
            "(Sep 2021) re-verified independently 2026-12-05: the archive "
            "holds 6,414 rows with Row-in-file 2..6415 contiguous, 0 gaps, "
            "0 duplicates, and the SAP total line correctly excluded",
        ),
        reconciliation=DimensionStatus(
            S.VERIFIED_COMPLETE,
            "D1 RESOLVED 2026-12-05. The reported 2-line gap was an "
            "off-by-two defect in the workbook's own 'Lines in app' counter "
            "for run 120, not missing data. Independently re-summed the "
            "6,414 delivered lines against SAP's control total on "
            "job120_ZFI111.XLSX row 6416: Basic Revenue 10,889,306,260.46, "
            "Total Tax 772,113,875.99, Gross Revenue 11,661,420,136.45 - "
            "all three match to the cent. NO financial value is affected",
        ),
        attachment_availability=DimensionStatus(
            S.UNVERIFIED, "not assessed"
        ),
        import_processing=DimensionStatus(
            S.UNVERIFIED, "no real historical data has been imported"
        ),
        publication_readiness=DimensionStatus(
            S.PARTIAL,
            "no longer blocked by a reconciliation difference; still gated "
            "on column mapping approval and import authorization",
        ),
        archive_limitations=(
            "The delivered workbook self-reports 'State: NOT COMPLETE'. "
            "That flag is driven by a counter defect in its own Run check "
            "sheet, not by a data gap: its Coverage sheet says 'fully "
            "covered', 146 of 146 SAP total checks pass, and its own "
            "'Reconciliation by month' sheet records 6,414 lines for "
            "2021-09 - contradicting its Run check sheet. Treat the "
            "verdict cell as unreliable for this extract.",
        ),
    ),
    # ---------------------------------------------------------------
    "ZQM36_6400": DatasetCompleteness(
        dataset_id="ZQM36_6400", t_code="ZQM36", company_code="6400",
        transaction_records=DimensionStatus(
            S.KNOWN_MISSING_RECORDS,
            "2 of 239,954 production orders (0.00083%) have no traceability "
            "tree: 300039682 (08.06.2012, plant 9992, serial 225) and "
            "300087018 (28.02.2017, plant 3700, serial 70287), both order "
            "type ZM02. Verified absent 2026-12-05: 0 rows with OF_EM = "
            "either order and 0 rows with their SERNR_FINAL+MAT_FINAL "
            "across 294,630 (2012) and 1,632,464 (2017) delivered rows. "
            "Cause is a HARD LIMIT IN THE SOURCE TRANSACTION, not an "
            "extraction gap: ZQM36 Downwards aborts with SAP's 'Memory "
            "low' message - retried in a batch, alone on screen 3x, "
            "without 'Display replacements', and as a background job "
            "(cancelled after 403 s / 414 s) on 22.11.2026",
            affected_count=2, population_count=239_954,
        ),
        import_processing=DimensionStatus(
            S.VERIFIED_COMPLETE, "16,185,935 reconciled traceability rows are published for company 6400"
        ),
        publication_readiness=DimensionStatus(
            S.PARTIAL,
            "the 239,952 delivered orders remain retrievable; the 2 absent "
            "orders must be reported, never silently omitted",
        ),
        archive_limitations=(
            "PERMANENT: no serial-number traceability tree exists for "
            "production orders 300039682 and 300087018. The source "
            "transaction could not produce them and the SAP system is "
            "decommissioned, so the data was never obtainable - not "
            "merely missed. No synthetic or reconstructed tree rows may "
            "be created.",
            "PARTIAL SUBSTITUTES exist in other delivered extracts and "
            "must be labelled partial, never presented as ZQM36 tree "
            "data: COOIS_6400 carries the full order header for both "
            "(verified: 1 row each at the AUFNR column, all 7 "
            "cross-checked fields matching); ZMM67_6400 carries "
            "LEVEL-1 ONLY serial parent/child links; MB51_6400 carries "
            "the goods receipt/issue movements. None supplies the "
            "multi-level tree, replacement history, external "
            "manufacturer or windfarm chain.",
            "Both missing orders are order type ZM02 blade assemblies, "
            "so the gap is concentrated in one product family rather "
            "than spread across the archive - relevant if blade serial "
            "traceability becomes a reporting requirement.",
        ),
    ),
    # ---------------------------------------------------------------
    # The SYNTHETIC pilot. Present so the publication workflow can be
    # exercised end to end on data that is safe to publish.
    #
    # Every state below describes the SYNTHETIC dataset only. None of
    # it is copied from FBL1N_6400's real measurements, and the
    # limitations say so in the first line a user will read - a
    # synthetic dataset that looked like a verified archive extract
    # would be the most misleading thing in this registry.
    # ---------------------------------------------------------------
    "FBL1N_6400_SYNTHETIC": DatasetCompleteness(
        dataset_id="FBL1N_6400_SYNTHETIC", t_code="FBL1N",
        company_code="6400",
        transaction_records=DimensionStatus(
            S.VERIFIED_COMPLETE,
            "constructed, not extracted: every record is generated by "
            "app/synthetic/sources.py and carried through the real "
            "import engine, so the population is exactly what the "
            "generator wrote",
        ),
        source_layout_verification=DimensionStatus(
            S.VERIFIED_COMPLETE,
            "the delivered header is compared against SOURCE_HEADER "
            "before any parse; the generator and the verifier share no "
            "code path",
        ),
        column_mapping_approval=DimensionStatus(
            S.VERIFIED_COMPLETE,
            "14 English business names, none of them an SAP technical "
            "field name; the Q20 vendor pair and the Q22 payment-date "
            "pair are deliberately ABSENT from the synthetic layout, so "
            "no unresolved column can be exposed",
        ),
        reconciliation=DimensionStatus(
            S.VERIFIED_COMPLETE,
            "per-currency totals computed from the rows as written and "
            "compared against an independent database measurement; a "
            "parser figure cannot be compared against itself because "
            "DatabaseTotals refuses construction unless measured_by is "
            "'database'",
        ),
        attachment_availability=_NA_ATTACH,
        import_processing=DimensionStatus(
            S.VERIFIED_COMPLETE,
            "streaming parse, typed conversion, COPY into per-run "
            "staging, fenced transfer and durable checkpoints all "
            "exercised on real files in CSV, TAB-delimited TXT and "
            "XLSX form",
        ),
        publication_readiness=DimensionStatus(
            S.VERIFIED_COMPLETE,
            "publishable: synthetic data carries no confidentiality or "
            "financial-accuracy risk, so the lifecycle can be "
            "demonstrated without an exceptional publication",
        ),
        archive_limitations=(
            "SYNTHETIC DATA - not an SAP extract. These records were "
            "generated to exercise the import, publication, retrieval "
            "and export path. They must never be read as historical "
            "business facts, and no figure from them belongs in a "
            "financial report.",
            "The record population is tiny by design (tens of rows, "
            "not 1,392,252). It is built for scenario COVERAGE - "
            "leading zeros, exact decimals at the numeric(23,2) "
            "boundary, mixed date forms in one column, SAP null-date "
            "sentinels, legitimate duplicates, multiline text - not "
            "for volume.",
            "No vendor column and no payment-date column exist here. "
            "Q20 (LIFNR/U_LIFNR) and Q22 (Net Due Date/Payment Date) "
            "are unresolved, so binding either would assert a business "
            "equivalence that has not been verified.",
        ),
    ),
}


def get(dataset_id: str) -> DatasetCompleteness:
    """Completeness for a dataset, defaulting to all-UNVERIFIED.

    An unmeasured dataset must never look complete, so the default is the
    pessimistic one rather than a KeyError a caller might swallow.
    """
    found = MEASURED.get(dataset_id)
    if found is not None:
        return found
    t_code, _, company = dataset_id.partition("_")
    return DatasetCompleteness(
        dataset_id=dataset_id, t_code=t_code, company_code=company
    )
