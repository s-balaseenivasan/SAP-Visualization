"""The ME2K_6400 spec must keep describing the file it claims to describe.

These tests are cheap and read no 256 MiB file except where a test says
so. They exist because every defect this project has recorded in a
dataset spec came from a value drifting away from the measurement that
produced it.
"""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.datasets.purchasing_sources import (
    APPROVED_PURCHASING_MAPPING_VERSION,
    EXECUTABLE_PURCHASING_DATASETS,
    ME2K_6400,
)
from app.importer.conversion import DateForm

D = ME2K_6400


class TestShape:
    def test_the_map_has_one_entry_per_delivered_column(self) -> None:
        assert len(D.column_map) == D.expected_columns == 122

    def test_no_two_source_cells_map_to_one_business_column(self) -> None:
        """A collision silently merges two SAP fields into one column.

        Measured precedent: merging by LABEL stored `QBSHB` into two
        half-NULL columns, because `Amt` and `Amnt` read as the same
        concept. 122 distinct targets is the assertion that cannot.
        """
        targets = list(D.column_map.values())
        dupes = {n for n in targets if targets.count(n) > 1}
        assert not dupes, f"these business names are reused: {sorted(dupes)}"
        assert len(set(targets)) == 122

    def test_every_typed_column_is_a_real_map_target(self) -> None:
        targets = set(D.column_map.values())
        for label, group in (
            ("amount", D.amount_columns),
            ("quantity", D.quantity_columns),
            ("date", D.date_columns),
            ("empty_in_every_row", D.empty_in_every_row),
        ):
            missing = sorted(n for n in group if n not in targets)
            assert not missing, f"{label} names absent from the map: {missing}"
        assert D.currency_column in targets

    def test_the_measured_type_counts(self) -> None:
        """Named, not derived. A derived count moves with a regression."""
        assert len(D.amount_columns) == 9
        assert len(D.quantity_columns) == 9
        assert len(D.date_columns) == 6
        assert len(D.empty_in_every_row) == 39


class TestNoSapFieldNameIsApplicationFacing:
    """Q17. The map's KEYS are the delivered SAP labels; its VALUES are
    the application-facing names and must carry no SAP technical name."""

    #: Owner-prescribed names (ADR-048 Q17), which must not be renamed.
    OWNER_PRESCRIBED = {
        "company_code", "vendor_code", "cost_center", "plant_code",
        "posting_date",
    }

    def test_business_names_are_lowercase_snake_case(self) -> None:
        bad = sorted(
            n for n in D.column_map.values()
            if not n.replace("_", "").isalnum() or n != n.lower()
        )
        assert not bad, f"not lower snake_case: {bad}"

    def test_no_business_name_is_a_bare_sap_field_name(self) -> None:
        """An all-caps SAP token must never survive into a column name."""
        suspects = sorted(
            n for n in D.column_map.values()
            if n.upper() == n and len(n) <= 8 and "_" not in n
        )
        assert not suspects, f"look like SAP field names: {suspects}"

    def test_the_document_number_is_not_called_a_purchase_order(self) -> None:
        """`EBELN` spans purchase orders AND scheduling agreements.

        Measured in ME2N_6400: `BSTYP` `F` = 1,173,726 purchase orders and
        `L` = 25,255 scheduling agreements, so 25,255 rows are not POs.
        ME2K's own `BSTYP` distribution is NOT measured, which is the
        reason to keep the neutral name rather than a reason to guess.
        """
        names = set(D.column_map.values())
        assert "purchasing_document_number" in names
        assert "purchase_order_number" not in names

    def test_cost_center_uses_us_spelling(self) -> None:
        assert "cost_center" in set(D.column_map.values())
        assert "cost_centre" not in set(D.column_map.values())


class TestMeasuredFacts:
    def test_the_row_count_is_the_workbook_and_csv_figure(self) -> None:
        """626,621 from BOTH the control sheet and a real csv.reader.

        `Validation_Reconciliation.xlsx` sums 626,645 `Rows SAP listed`
        over 24 periods and 626,621 `Lines`; the 24-row gap is one SAP ALV
        total line per period, which the CSV does not contain.
        """
        assert D.measured_rows == 626621

    def test_dates_are_month_first_and_the_form_is_explicit(self) -> None:
        """`DateForm` has no "slash" member, deliberately.

        A day-first misreading of `MM/DD/YYYY` fails loudly only past day
        12 and SILENTLY returns the wrong date for the 1st-12th. Proven
        month-first by field maxima: 0 rows have field 1 > 12 while field
        2 reaches 31.
        """
        assert D.date_form is DateForm.MM_DD_YYYY
        assert D.date_form is not DateForm.DD_MM_YYYY
        assert D.additional_date_forms == ()

    def test_the_thousands_separator_is_declared(self) -> None:
        """478,297 values carry one. Without this, every such amount
        either fails to parse or parses to the wrong magnitude."""
        assert D.thousands_separator == ","

    def test_the_icon_column_is_mapped_and_named_as_an_icon(self) -> None:
        """`ICON_PO_HIST` is ALV markup, not a business value.

        It must be STORED (never silently discarded) and its name must
        say what it is, so no report offers it as data. The `ICO_AUGP` /
        `SYM_AUGP` precedent: the icon is presentation, the code is the
        business value.
        """
        names = set(D.column_map.values())
        assert "purchase_order_history_icon" in names
        assert "purchase_order_history_icon" in D.empty_in_every_row

    def test_all_39_empty_columns_are_still_mapped(self) -> None:
        """Never silently discard a source field.

        An empty column in this extract may be populated in a later one,
        and a column absent from the table cannot receive it without a
        migration.
        """
        targets = set(D.column_map.values())
        assert len(D.empty_in_every_row) == 39
        assert set(D.empty_in_every_row) <= targets


class TestCurrencyTotals:
    def test_every_total_is_a_decimal_never_a_float(self) -> None:
        """Past 2^53 cents a float is not exactly representable, and
        because `repr(float)` round-trips, a naive check PASSES. INR
        10,630,800,935.46 is comfortably in that territory."""
        for code, total in D.expected_currency_totals.items():
            assert isinstance(total, Decimal), f"{code} is {type(total).__name__}"

    def test_the_ten_measured_currencies(self) -> None:
        assert set(D.expected_currency_totals) == {
            "CHF", "DKK", "EUR", "GBP", "INR", "JPY", "LKR", "RMB", "SGD", "USD",
        }

    def test_the_three_populated_totals(self) -> None:
        assert D.expected_currency_totals["INR"] == Decimal("10630800935.46")
        assert D.expected_currency_totals["USD"] == Decimal("9459739.98")
        assert D.expected_currency_totals["EUR"] == Decimal("1066340.20")

    def test_the_seven_zero_totals_are_present_and_are_real_zeros(self) -> None:
        """A dropped column also sums to zero.

        These seven are the most valuable entries in the table: the
        workbook independently states 0.00 for each, so keeping them
        asserted means a reconciliation cannot confuse a correct zero
        with a column that failed to map. Omitting them would make the
        check unable to tell the difference.
        """
        for code in ("CHF", "DKK", "GBP", "JPY", "LKR", "RMB", "SGD"):
            assert D.expected_currency_totals[code] == Decimal("0.00")

    def test_rmb_is_carried_as_the_source_code_not_converted(self) -> None:
        """Q19: `CNY` is the reporting code; the SOURCE value is preserved
        and no conversion happens. `RMB` is not ISO 4217, so it must
        appear here as measured, not silently normalised in the spec."""
        assert "RMB" in D.expected_currency_totals
        assert "CNY" not in D.expected_currency_totals

    def test_the_totals_must_not_be_summed_across_currencies(self) -> None:
        """R-68. An unscoped total over 10 currencies is not a financial
        figure. This test documents the hazard by naming it: the spec
        offers per-currency values only, and there is no aggregate field
        for anything to read by mistake."""
        assert not hasattr(D, "expected_total")
        assert len(D.expected_currency_totals) > 1


class TestTheApprovalGate:
    """⚠ ME2K_6400 WAS APPROVED BY THE OWNER ON 2026-12-07, so the two
    tests that pinned the unapproved state could no longer express their
    own requirement. They were REWRITTEN, not flipped.

    Flipping `is None` to `== "purchasing-owner-approved-v1"` would have
    deleted the control: nothing would then assert that an *unapproved*
    dataset is still refused. The project's measured lesson is that
    lifting a gate must not delete its proof - re-point the refusal at a
    subject that is genuinely still gated, and keep an anchor for the
    fact that was decided.
    """

    def test_approval_is_an_explicit_named_version(self) -> None:
        """The anchor. Approval must be a deliberate, auditable value.

        `None` is the fail-closed default, so the only way to reach an
        approved state is to write a name - which is a recorded act, not
        something a refactor can produce by accident.
        """
        assert APPROVED_PURCHASING_MAPPING_VERSION == (
            "purchasing-owner-approved-v1"
        )

    def test_the_approved_version_is_not_the_proposed_one(self) -> None:
        """A successful conversion is not a mapping approval.

        If approval ever resolved to the import's own proposed version,
        the gate would be satisfied by the act of importing - the
        measured defect shape where a check and the thing it checks
        become the same value.
        """
        assert APPROVED_PURCHASING_MAPPING_VERSION is not None
        assert "proposed" not in APPROVED_PURCHASING_MAPPING_VERSION

    def test_only_the_approved_datasets_are_executable(self) -> None:
        """The three approved purchasing datasets are in; nothing else.

        This is the still-gated counterpart the rewrite needed. The set
        is an allow-list, so a NEW purchasing dataset is refused until
        someone adds it deliberately - membership can never be acquired
        by merely existing.

        ⚠ ME2N_6400 AND THEN ME2N_1885 WERE APPROVED BY THE OWNER ON
        2026-12-07, exactly as ME2K was on the same day; ME2J_1885 and
        ME2J_6400 on 2026-12-08; ME2K_1885 on 2026-12-09. Pinned by
        EQUALITY so a FOURTH dataset appearing cannot pass unnoticed -
        two membership tests cannot notice an addition, which is the
        whole hazard with an allow-list.

        Note the order: `sorted()` puts `ME2N_1885` BEFORE `ME2N_6400`.
        """
        assert D.dataset_id in EXECUTABLE_PURCHASING_DATASETS
        assert sorted(EXECUTABLE_PURCHASING_DATASETS) == [
            "ME2J_1885", "ME2J_6400", "ME2K_1885", "ME2K_6400", "ME2N_1885", "ME2N_6400",
        ]

    @pytest.mark.parametrize(
        "unapproved", ["ME2L_6400", "ME2M_6400", "ME2K_9999", "ME2M_1885"]
    )
    def test_an_unlisted_purchasing_dataset_is_still_refused(
        self, unapproved: str
    ) -> None:
        """The refusal still works, demonstrated on real candidates.

        `ME2L`/`ME2M`/`ME2J` are real T-Codes in the archive;
        `ME2K_1885` is a company variant of a T-Code that IS approved
        for 6400 - deliberately, because approval is per DATASET and
        must never be inherited by another company's extract of the
        same T-Code.

        ⚠ THIS LIST HAS BEEN RE-POINTED TWICE, each time an approval
        landed: `ME2N_6400` left it on 2026-12-07 and `ME2N_1885`
        replaced it, then `ME2N_1885` was itself approved later the same
        day and `ME2J_1885` replaced that; `ME2J_1885` was approved
        2026-12-08 and `ME2M_1885` (names approved, table not yet built)
        replaced it. Lifting a gate must not
        delete its proof - the refusal moves to a subject that is
        genuinely still gated rather than being dropped, so the refusing
        direction stays exercised however many datasets are approved.

        `ME2K_1885` was the per-company control until the owner approved it
        2026-12-09 ("then start me2k import"); `ME2K_9999` replaces it, a
        company variant of an approved T-Code that nobody approved.
        """
        assert unapproved not in EXECUTABLE_PURCHASING_DATASETS


class TestAgainstTheDeliveredFile:
    """The one test that reads the real header. Skips if the archive is
    not mounted rather than passing vacuously - a skip is visible, a
    silent pass is not."""

    def test_the_map_matches_the_delivered_header_exactly(self) -> None:
        from pathlib import Path

        from app.columns.discovery import discover_layout

        root = Path(__file__).resolve().parents[3] / "Data"
        src = root / D.relative_path
        if not src.is_file():
            pytest.skip(f"archive not mounted: {src}")

        layout = discover_layout(
            t_code=D.t_code, dataset_id=D.dataset_id, source_file=src
        )
        delivered = [c.original_header.strip() for c in layout.columns]

        assert len(delivered) == 122
        assert len(set(delivered)) == 122, "duplicate header cells appeared"

        unmapped = [h for h in delivered if h not in D.column_map]
        assert not unmapped, (
            f"the delivered header carries {len(unmapped)} cell(s) this map "
            f"does not name: {unmapped}. The delivered file is the authority "
            f"on its own layout."
        )
        stale = [k for k in D.column_map if k not in delivered]
        assert not stale, f"map keys no longer in the file: {stale}"
