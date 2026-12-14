"""ME2N_1885's spec, pinned against what was measured.

⚠ THE DEFECT THIS DATASET EXISTS TO HANDLE IS INVISIBLE STRUCTURALLY.
Six delivered rows are column-shifted and all six are EXACTLY 69 fields
wide; the file holds 0 rows of any other width. So the importer's
`len(row) != len(header)` rejection - the only row-level rejection that
existed before - cannot see them, and neither can the extractor's own
nine SAP checks, one of which is literally *"Lines longer than the
heading: 0"*.

They were found by a value-domain check: `Crcy` held AMOUNTS where ISO
codes belong. These tests pin that the rejection is keyed on the measured
value, that the list is verified rather than trusted, and that the
reconciliation's indifference to those rows is recorded rather than
mistaken for their absence.
"""
from __future__ import annotations

import csv
from decimal import Decimal
from pathlib import Path

import pytest

from app.datasets.me2n_1885_sources import (
    AMOUNT_COLUMNS,
    COLUMN_MAP,
    DATE_COLUMNS,
    EXPECTED_CURRENCY_TOTALS,
    EXPECTED_STILL_TO_INVOICE_TOTALS,
    ME2N_1885,
    NOT_STORED,
    QUANTITY_COLUMNS,
    REJECTED_SOURCE_LINES,
    UNRECONCILED_AMOUNT_COLUMNS,
)
from app.datasets.me2n_sources import POSITION_MAP as ME2N_6400_POSITION_MAP

SOURCE = Path("../Data") / ME2N_1885.relative_path
_ISO = ("EUR", "INR", "LKR", "USD")


class TestEveryDeliveredColumnIsAccountedFor:
    """46 stored + 23 not stored = 69. Nothing may fall between."""

    def test_the_two_sets_cover_every_delivered_column(self) -> None:
        assert len(COLUMN_MAP) + len(NOT_STORED) == ME2N_1885.expected_columns

    def test_no_column_is_in_both_sets(self) -> None:
        """A column both stored and documented-as-dropped is a
        contradiction the reader would resolve wrongly."""
        assert set(COLUMN_MAP) & set(NOT_STORED) == set()

    def test_no_two_columns_target_the_same_business_name(self) -> None:
        """Two sources writing one column makes the later one win
        silently - the measured `QBSHB` defect, where label matching put
        one SAP field into two half-NULL columns."""
        assert len(set(COLUMN_MAP.values())) == len(COLUMN_MAP)

    def test_every_dropped_column_states_a_measured_reason(self) -> None:
        for header, reason in NOT_STORED.items():
            assert reason.strip(), header
            assert ("empty in every" in reason) or ("real population 0" in reason), (
                f"{header}: a dropped column's reason must state the "
                f"measurement, not merely assert it is unused"
            )


class TestTheNamesAreReusedNeverReDeclared:
    """One application = one standard. Approval reused ME2N_6400's
    vocabulary rather than minting a second one for the same concepts."""

    def test_every_name_but_the_line_number_is_already_approved(self) -> None:
        approved = set(ME2N_6400_POSITION_MAP.values())
        new = {n for n in COLUMN_MAP.values() if n not in approved}
        assert new == {"source_line_number"}, (
            f"unexpected new business concept(s): {sorted(new)}. Reusing "
            f"ME2N_6400's approved names is what the owner approved; a "
            f"new name needs its own approval."
        )

    def test_no_name_carries_a_positional_suffix(self) -> None:
        """`_p27` names encode a position into a business name, which
        the project forbids - and here no position is even verified."""
        import re

        bad = [n for n in COLUMN_MAP.values() if re.search(r"_p\d+$", n)]
        assert bad == []

    def test_no_sap_field_name_is_exposed(self) -> None:
        """Q17: no SAP technical field name may be application-facing.

        The delivered headers include short all-caps cells (`POH`,
        `SKU`, `OPU`, `RU`) that `discover_layout` misclassified as
        technical names. None may become a stored column name.
        """
        for name in COLUMN_MAP.values():
            assert name == name.lower(), name
            assert name not in {"poh", "sku", "opu", "ru"}, name


class TestItemCategoryExternalNotPurchasing:
    """The one pairing that was WRONG, kept as a regression.

    `I (2)` was first paired with `item_category_purchasing`. Measured:
    ME2N_6400's positions 16 and 44 are byte-identical on the `0/7/3/9`
    domain while position 45 carries `''/U/L/D`. ME2N_1885's `I (2)`
    holds `''`/`U`, so it is the EXTERNAL representation.
    """

    def test_i2_maps_to_the_external_category(self) -> None:
        assert COLUMN_MAP["I (2)"] == "item_category_external"

    def test_i_maps_to_the_plain_category(self) -> None:
        assert COLUMN_MAP["I"] == "item_category"

    def test_the_purchasing_variant_is_not_used_at_all(self) -> None:
        """It is ME2N_6400's byte-identical duplicate of position 16.
        Binding a 1885 column to it would assert a sameness nothing
        here measured."""
        assert "item_category_purchasing" not in COLUMN_MAP.values()


class TestTheDateDeclarationMatchesTheMeasurement:
    def test_exactly_one_date_column(self) -> None:
        assert DATE_COLUMNS == ("document_date",)

    @pytest.mark.parametrize(
        "header", ["VP Start", "VPer.End", "QuotDdln"]
    )
    def test_the_validity_columns_are_not_dates_here(self, header: str) -> None:
        """⚠ They ARE dates in ME2N_6400 and `0049` built quarantine
        flags for them. Here their whole content is `0.000`/`0` from the
        6 shifted rows: real population 0. Typing them as dates would
        build a date domain out of corrupted cells.
        """
        assert header in NOT_STORED
        assert header not in COLUMN_MAP

    def test_no_additional_date_form_is_declared(self) -> None:
        """0 rows failed MM/DD/YYYY and 0 ISO-form values occur - stated
        from measurement, unlike FBL1N where both forms coexist."""
        assert ME2N_1885.additional_date_forms == ()


class TestTheRejectedRowsAreDeclaredAndJustified:
    def test_exactly_six_rows_are_rejected(self) -> None:
        assert len(REJECTED_SOURCE_LINES) == 6

    def test_they_are_the_measured_line_numbers(self) -> None:
        assert sorted(REJECTED_SOURCE_LINES, key=int) == [
            "1829", "1830", "1831", "5845", "6111", "6618",
        ]

    def test_each_reason_names_the_shift_and_the_evidence(self) -> None:
        for line, reason in REJECTED_SOURCE_LINES.items():
            assert "column-shifted" in reason, line
            assert "Crcy=" in reason, (
                f"{line}: the reason must quote the value-domain evidence, "
                f"because that is the only check that can find this defect"
            )

    def test_the_dataset_declares_a_column_to_identify_them_by(self) -> None:
        """A reject list with no identifying column would reject
        NOTHING and the import would silently load all six."""
        assert ME2N_1885.source_line_column == "Source_Line"
        assert ME2N_1885.rejected_source_lines == REJECTED_SOURCE_LINES

    def test_the_identifying_column_is_stored(self) -> None:
        """Otherwise a quarantine record could not name its source
        line."""
        assert COLUMN_MAP[ME2N_1885.source_line_column] == "source_line_number"

    def test_the_stored_count_is_not_the_delivered_count(self) -> None:
        """`measured_rows` is what the file HOLDS. The 6 rejected rows
        are counted and reported, never deducted to make the numbers
        agree."""
        assert ME2N_1885.measured_rows == 8719


class TestTheUnreconciledAmountsAreFlagged:
    """SAP's grand total covers two value columns. The others are
    stored and must not read as reconciled."""

    def test_net_order_value_is_declared_unreconciled(self) -> None:
        assert "net_order_value_amount" in UNRECONCILED_AMOUNT_COLUMNS

    def test_the_reconciled_columns_are_not_flagged_unreconciled(self) -> None:
        for col in ("value_still_to_deliver", "value_still_to_invoice"):
            assert col not in UNRECONCILED_AMOUNT_COLUMNS

    def test_every_flagged_column_is_actually_an_amount_column(self) -> None:
        for col in UNRECONCILED_AMOUNT_COLUMNS:
            assert col in AMOUNT_COLUMNS

    def test_no_column_is_both_an_amount_and_a_quantity(self) -> None:
        """⚠ A QUANTITY IS NOT A CURRENCY. The project already measured
        that a unit-bearing count and a monetary amount need different
        reconciliation (57 quantity totals are exact PER UNIT, which a
        currency aggregate cannot express), and that a shared numeric
        helper with no scale-3 type would have quarantined 860,426 rows.
        A column in both tuples would be converted and reconciled as
        both.
        """
        assert set(AMOUNT_COLUMNS) & set(QUANTITY_COLUMNS) == set()

    def test_every_declared_amount_and_quantity_column_is_stored(self) -> None:
        """A conversion rule naming a column the import never writes is
        inert, and reads as coverage that does not exist."""
        stored = set(COLUMN_MAP.values())
        for col in (*AMOUNT_COLUMNS, *QUANTITY_COLUMNS, *DATE_COLUMNS):
            assert col in stored, col

    def test_the_expectation_is_the_reconciled_column(self) -> None:
        """Reconciling against an unreconciled column would compare a
        figure derived from the file against itself."""
        assert ME2N_1885.expected_currency_totals is EXPECTED_CURRENCY_TOTALS

    def test_four_currencies_so_no_single_aggregate(self) -> None:
        """R-68. LKR is new to this archive's purchasing data."""
        assert set(EXPECTED_CURRENCY_TOTALS) == set(_ISO)
        assert set(EXPECTED_STILL_TO_INVOICE_TOTALS) == set(_ISO)

    def test_every_expected_total_is_a_decimal(self) -> None:
        """Money is never float: past 2^53 cents a float is not exactly
        representable, and `repr` round-trips so the naive check passes."""
        for totals in (
            EXPECTED_CURRENCY_TOTALS, EXPECTED_STILL_TO_INVOICE_TOTALS
        ):
            for code, value in totals.items():
                assert isinstance(value, Decimal), code


class TestTheCompanyCodeIsRecordedAsARuling:
    def test_the_company_code_is_the_approved_value(self) -> None:
        assert ME2N_1885.company_code == "1885"

    def test_the_plant_is_stored_separately(self) -> None:
        """Company code != plant code. The extract supplies a PLANT; the
        company code is the owner's ruling. Conflating them in storage
        would make the ruling unauditable."""
        assert COLUMN_MAP["Plnt"] == "plant_code"
        assert "company_code" not in COLUMN_MAP.values()

    def test_the_docstring_records_it_as_a_ruling_not_a_measurement(self) -> None:
        """Pinned against the source: the distinction is the whole point
        and a later editor must not quietly turn it into a fact."""
        import app.datasets.me2n_1885_sources as mod

        doc = mod.__doc__ or ""
        assert "no company code column" in doc.lower()
        assert "ruling" in doc.lower()


class TestTheTargetTableIsReused:
    def test_it_loads_into_the_existing_me2n_table(self) -> None:
        """Additive onboarding: a new COMPANY is an INSERT, not a migration -
        both ME2N companies share the T-Code's one table. Revision 0060 (owner
        redesign brief, 2026-12-09) moved that table to materials_management."""
        assert ME2N_1885.target_schema == "materials_management"
        assert ME2N_1885.target_table == "me2n"

    def test_it_declares_no_position_map(self) -> None:
        """None would be licensed: there is no layout verdict, because
        no map ships with this extract (R-67)."""
        assert ME2N_1885.position_map is None

    def test_the_header_keyed_map_is_safe_here(self) -> None:
        """A header-keyed map binds a repeated cell to its LAST
        position. ME2N_1885's 69 cells are unique, so that cannot
        happen - unlike ME2N_6400's 13 duplicate groups."""
        assert len(set(COLUMN_MAP)) == len(COLUMN_MAP)


@pytest.mark.skipif(
    not SOURCE.exists(), reason=f"archive not mounted: {SOURCE}"
)
class TestAgainstTheDeliveredFile:
    """The tests that read the real bytes. Every claim above that came
    from a measurement is re-measured here."""

    @staticmethod
    def _read() -> tuple[list[str], list[list[str]]]:
        with SOURCE.open(encoding="utf-8-sig", newline="") as fh:
            reader = csv.reader(fh)
            header = next(reader)
            return header, list(reader)

    def test_the_header_is_exactly_what_the_map_expects(self) -> None:
        header, _ = self._read()
        assert len(header) == ME2N_1885.expected_columns
        assert set(header) == set(COLUMN_MAP) | set(NOT_STORED), (
            "the delivered header no longer matches the spec; a column "
            "appearing or disappearing must be a deliberate change"
        )

    def test_the_row_count_is_the_declared_one(self) -> None:
        _, rows = self._read()
        assert len(rows) == ME2N_1885.measured_rows

    def test_every_row_is_the_declared_width(self) -> None:
        """⚠ And this is why the width check cannot find the defect."""
        header, rows = self._read()
        widths = {len(r) for r in rows}
        assert widths == {len(header)}

    def test_the_six_rejected_rows_all_fail_the_value_domain_check(
        self,
    ) -> None:
        """The check that FOUND them, re-run. If one of these ever
        passes, the list is rejecting a sound record."""
        header, rows = self._read()
        i_line = header.index("Source_Line")
        i_cur = header.index("Crcy")
        seen = set()
        for row in rows:
            line = row[i_line].strip()
            if line in REJECTED_SOURCE_LINES:
                seen.add(line)
                assert row[i_cur].strip() not in _ISO, (
                    f"source line {line} holds a valid ISO currency; it no "
                    f"longer fails the check it was listed for"
                )
        assert seen == set(REJECTED_SOURCE_LINES), (
            f"listed but not found in the file: "
            f"{sorted(set(REJECTED_SOURCE_LINES) - seen)}"
        )

    def test_no_other_row_fails_that_check(self) -> None:
        """The completeness half: the list is the WHOLE defect, so a
        seventh shifted row would be a new finding, not a pass."""
        header, rows = self._read()
        i_line = header.index("Source_Line")
        i_cur = header.index("Crcy")
        offenders = {
            row[i_line].strip()
            for row in rows
            if row[i_cur].strip() not in _ISO and row[i_cur].strip()
        }
        assert offenders == set(REJECTED_SOURCE_LINES)

    def test_the_reconciliation_holds_over_the_clean_rows(self) -> None:
        """SAP's own grand total, reproduced to the cent."""
        header, rows = self._read()
        i_line = header.index("Source_Line")
        i_cur = header.index("Crcy")
        totals: dict[str, Decimal] = {}
        invoiced: dict[str, Decimal] = {}

        def dec(raw: str) -> Decimal:
            text = raw.strip().replace(",", "")
            if not text:
                return Decimal("0")
            if text.endswith("-"):
                return -Decimal(text[:-1])
            return Decimal(text)

        i_del = header.index("To be del. (2)")
        i_inv = header.index("To be inv. (2)")
        for row in rows:
            if row[i_line].strip() in REJECTED_SOURCE_LINES:
                continue
            code = row[i_cur].strip()
            totals[code] = totals.get(code, Decimal("0")) + dec(row[i_del])
            invoiced[code] = invoiced.get(code, Decimal("0")) + dec(row[i_inv])
        assert totals == EXPECTED_CURRENCY_TOTALS
        assert invoiced == EXPECTED_STILL_TO_INVOICE_TOTALS

    def test_the_rejected_rows_contribute_nothing_to_those_totals(
        self,
    ) -> None:
        """⚠ THE REASON THE DEFECT SURVIVED, stated as a test.

        All six carry 0 in both reconciled columns, so the totals match
        with OR without them. A reconciliation that passes because the
        suspect rows sum to zero has not tested them - and it must not
        be read as evidence that they are sound.
        """
        header, rows = self._read()
        i_line = header.index("Source_Line")
        i_del = header.index("To be del. (2)")
        i_inv = header.index("To be inv. (2)")
        for row in rows:
            if row[i_line].strip() not in REJECTED_SOURCE_LINES:
                continue
            assert Decimal(row[i_del].strip().replace(",", "")) == 0
            assert Decimal(row[i_inv].strip().replace(",", "")) == 0

    def test_the_dropped_columns_really_have_no_clean_values(self) -> None:
        """The claim that justifies dropping all 23."""
        header, rows = self._read()
        i_line = header.index("Source_Line")
        clean = [
            r for r in rows
            if r[i_line].strip() not in REJECTED_SOURCE_LINES
        ]
        for dropped in NOT_STORED:
            idx = header.index(dropped)
            populated = sum(1 for r in clean if r[idx].strip())
            assert populated == 0, (
                f"{dropped!r} holds {populated} real value(s); dropping it "
                f"would be silent field loss"
            )

    def test_the_plant_is_a_single_value_and_no_company_code_exists(
        self,
    ) -> None:
        header, rows = self._read()
        idx = header.index("Plnt")
        assert {r[idx].strip() for r in rows} == {"1885"}
        assert not [h for h in header if "ompany" in h]

    def test_the_date_form_is_month_first(self) -> None:
        """Proven by the field maxima, as `DateForm` requires: there is
        no "slash" member, because a day-first misread is SILENT for
        days 1-12."""
        header, rows = self._read()
        idx = header.index("Doc. Date")
        firsts = [int(r[idx][:2]) for r in rows]
        seconds = [int(r[idx][3:5]) for r in rows]
        assert max(firsts) <= 12
        assert max(seconds) == 31
        assert sum(1 for v in seconds if v > 12) > 0

    def test_the_source_line_column_is_not_the_record_counter(self) -> None:
        """They are different facts: `Source_Line` addresses SAP's
        export and is NOT contiguous, because the per-PO subtotal rows
        occupy line numbers too."""
        header, rows = self._read()
        idx = header.index("Source_Line")
        values = [int(r[idx]) for r in rows]
        assert len(set(values)) == len(values)
        assert values != list(range(1, len(values) + 1))
        assert values != list(range(values[0], values[0] + len(values)))


class TestTheReconciledColumnIsNeverHardcodedAgain:
    """The §4a defect, pinned so it cannot return silently.

    ⚠ `measure_database_totals` was called with
    `amount_column="net_order_value_amount"` HARDCODED, so ME2N_1885's
    first full import summed that column and compared the result against
    SAP's grand total for `value_still_to_deliver` - two different
    financial meanings (R-68). The load was correct; the verdict was
    not, and it read as a data defect.

    Cross-checked 2026-12-07 against the other three chains, which do
    NOT have this trap: FI measures `REAL_FI_AMOUNT_COLUMN` and sums the
    same column; `controlling_import` iterates
    `dataset.expected_amounts` and passes `amount_column=col` with that
    column's own currency column; `logistics_import` takes both
    `quantity_columns` and `expected_quantities` from the dataset.
    """

    def test_no_importer_hardcodes_an_amount_column(self) -> None:
        """Pinned against the sources, because the fix is one token.

        A literal in a DATASET SPEC is correct - that is the declaration.
        A literal at the `measure_database_totals` call site is the
        defect, because it cannot vary with the dataset being measured.
        """
        import pathlib
        import re

        for path in sorted(pathlib.Path("app/importer").glob("*.py")):
            code = re.sub(r"#.*", "", path.read_text(encoding="utf-8"))
            hits = re.findall(r'amount_column\s*=\s*"[^"]+"', code)
            assert hits == [], (
                f"{path}: {hits} hardcodes the reconciled amount column. "
                f"It must come from the dataset, or a dataset whose SAP "
                f"control total covers a different column will be "
                f"reconciled against the wrong one - a correct load "
                f"reported as an AMOUNT_DIFFERENCE."
            )

    def test_the_default_preserves_the_published_datasets(self) -> None:
        """⚠ ME2K_6400 and ME2N_6400 are PUBLISHED against
        `net_order_value_amount`. Changing the default would silently
        re-point their reconciliation at another column."""
        from app.datasets.me2n_sources import ME2N_6400
        from app.datasets.purchasing_sources import ME2K_6400

        for dataset in (ME2K_6400, ME2N_6400):
            assert (
                dataset.reconciled_amount_column == "net_order_value_amount"
            ), dataset.dataset_id

    def test_me2n_1885_reconciles_what_sap_gave_a_total_for(self) -> None:
        assert ME2N_1885.reconciled_amount_column == "value_still_to_deliver"
        assert (
            ME2N_1885.reconciled_amount_column
            not in UNRECONCILED_AMOUNT_COLUMNS
        )

    def test_the_expectation_counts_stored_rows_not_delivered_ones(
        self,
    ) -> None:
        """The §4b defect. `measured_rows` is what the file HOLDS."""
        assert ME2N_1885.expected_stored_records == 8713
        assert ME2N_1885.measured_rows == 8719

    def test_a_dataset_with_no_rejections_is_unaffected(self) -> None:
        """The subtraction must be a no-op where nothing is rejected."""
        from app.datasets.me2n_sources import ME2N_6400
        from app.datasets.purchasing_sources import ME2K_6400

        for dataset in (ME2K_6400, ME2N_6400):
            assert (
                dataset.expected_stored_records == dataset.measured_rows
            ), dataset.dataset_id
