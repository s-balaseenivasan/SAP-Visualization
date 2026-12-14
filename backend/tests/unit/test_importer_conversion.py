"""Wave C4 - typed conversion.

The tests that matter here are the REFUSALS. A converter that parses
`06/17/2010` is easy; one that refuses to repair `1010-06-17` into
`2010-06-17` is the requirement, because the repair is plausible,
tempting and would be inventing a business fact.

Every "measured" figure cited below came from streaming the real
FBL1N_6400 deliverable on 2026-12-05 and is recorded in
`docs/reports/fbl1n-date-conversion-evidence-2026-12-05.md`.
"""
from __future__ import annotations

import csv
import io
from datetime import date
from decimal import Decimal

import pytest
from openpyxl import Workbook
from openpyxl.utils.exceptions import IllegalCharacterError

from app.columns.resolution import ResolutionSource, ResolvedColumn

# `_EXPORT_SAFE_CONTROL_CHARACTERS` is imported deliberately as the
# module's OWN set, not re-declared here: the tests in
# TestControlCharacterExemptionMatchesTheExportLayers exist to prove
# that set matches what the export layers really carry, and a local
# duplicate would pass while the two drifted apart.
from app.importer.conversion import (  # noqa: PLC2701
    _EXPORT_SAFE_CONTROL_CHARACTERS,
    DATE,
    FLOAT_EXACT_CENT_LIMIT,
    INTEGER,
    MAX_NUMERIC_INTEGRAL_DIGITS,
    NUMERIC_23_2,
    SAP_NULL_DATE_YEARS,
    SUPPORTED_TYPES,
    TEXT,
    AbsenceKind,
    ColumnConversion,
    ConversionError,
    ConversionStats,
    ConvertedRow,
    ConvertedValue,
    DateForm,
    QuarantineReason,
    RowConverter,
    ValueStatus,
    convert_value,
)


def col(
    data_type: str,
    *,
    bid: int = 1002,
    name: str = "posting_date",
) -> ResolvedColumn:
    return ResolvedColumn(
        business_column_id=bid,
        canonical_name=name,
        physical_column=name,
        dataset_id="FBL1N@6400",
        data_type=data_type,
        source=ResolutionSource.SYNTHETIC_FIXTURE,
    )


def date_conv(
    form: DateForm | None = DateForm.MM_DD_YYYY,
    *,
    extra: tuple[DateForm, ...] = (),
) -> ColumnConversion:
    return ColumnConversion(
        column=col(DATE), date_form=form, additional_date_forms=extra
    )


class TestTheRegistryOwnsTheTypeSystem:
    def test_only_the_four_registry_types_are_supported(self) -> None:
        assert sorted(SUPPORTED_TYPES) == [
            "date",
            "integer",
            "numeric(23,2)",
            "text",
        ]

    def test_every_registry_type_is_convertible(self) -> None:
        """A type the registry declares but C4 cannot convert is a hole:
        the column would silently never load."""
        from app.columns.registry_seed import BUSINESS_COLUMNS

        declared = {b.data_type for b in BUSINESS_COLUMNS.values()}
        assert declared <= SUPPORTED_TYPES, (
            f"registry declares {declared - SUPPORTED_TYPES} which C4 "
            f"cannot convert"
        )

    def test_an_unsupported_type_is_refused_at_construction(self) -> None:
        """Not coerced to text. A surprise type is a decision for a
        human, not a silent downgrade."""
        with pytest.raises(ValueError, match="which C4 does not convert"):
            ColumnConversion(column=col("jsonb"))


class TestTheMeasuredSlashFormIsMMDDYYYY:
    """Measured over 400,000 real FBL1N_6400 rows: the first field never
    exceeds 12; the second reaches 31 in 250,870 rows. So the form is
    MM/DD/YYYY, proven rather than assumed."""

    def test_mm_dd_yyyy_reads_the_real_sample(self) -> None:
        cv = convert_value("06/17/2010", date_conv())
        assert cv.status is ValueStatus.CONVERTED
        assert cv.value == date(2010, 6, 17)

    def test_reading_the_same_value_as_dd_mm_would_transpose(self) -> None:
        """Why the format cannot be defaulted: the SAME string parses
        cleanly under both forms and yields a DIFFERENT date. No error,
        no warning - just a wrong date for every day below 13."""
        mm = convert_value("06/17/2010", date_conv(DateForm.MM_DD_YYYY))
        dd = convert_value("11/08/2010", date_conv(DateForm.DD_MM_YYYY))
        assert mm.value == date(2010, 6, 17)
        assert dd.value == date(2010, 8, 11)
        both = convert_value("11/08/2010", date_conv(DateForm.MM_DD_YYYY))
        assert both.status is ValueStatus.CONVERTED
        assert both.value == date(2010, 11, 8)
        assert both.value != dd.value

    def test_a_day_above_12_fails_under_the_wrong_form(self) -> None:
        """`06/17/2010` under DD/MM has month 17 - caught. This is the
        only part of the ambiguity that IS self-detecting, which is
        exactly why it cannot be relied on."""
        cv = convert_value("06/17/2010", date_conv(DateForm.DD_MM_YYYY))
        assert cv.is_quarantined
        assert cv.reason is QuarantineReason.DATE_INVALID_CALENDAR


class TestTheMistypedYearsAreNeverRepaired:
    """Measured in all 1,392,252 FBL1N_6400 rows: 139 values carry an
    impossible year with a VALID month and day, in rows whose sibling
    columns make the intended year obvious.

    `1010-06-17` sits in a row whose Document Date is `06/17/2010`.
    `0201-02-13` where the Posting Date is `03/16/2011`.
    `1011-02-21` where the Posting Date is `05/01/2011`.

    Repairing them is a one-line change and would be fabricating a
    business fact. These tests exist to make that change fail."""

    @pytest.mark.parametrize(
        "raw", ["1010-06-17", "0201-02-13", "1011-02-21", "0214-05-05"]
    )
    def test_an_implausible_year_is_quarantined(self, raw: str) -> None:
        cv = convert_value(
            raw, date_conv(DateForm.ISO_YYYY_MM_DD)
        )
        assert cv.is_quarantined
        assert cv.reason is QuarantineReason.DATE_IMPLAUSIBLE_YEAR
        assert cv.value is None

    def test_the_month_and_day_are_valid_so_only_the_year_catches_it(
        self,
    ) -> None:
        """All 139 measured values have a valid month and day. A
        calendar check alone would pass every one of them."""
        cv = convert_value("1010-06-17", date_conv(DateForm.ISO_YYYY_MM_DD))
        assert cv.is_quarantined
        assert cv.reason is QuarantineReason.DATE_IMPLAUSIBLE_YEAR
        # Proof the month/day really are valid:
        assert date(2010, 6, 17).isoformat() == "2010-06-17"

    def test_the_quarantine_detail_says_it_was_not_corrected(self) -> None:
        cv = convert_value("1010-06-17", date_conv(DateForm.ISO_YYYY_MM_DD))
        assert "NOT corrected" in cv.detail

    def test_the_raw_value_survives_for_audit(self) -> None:
        """A quarantine has to be explainable later without re-reading a
        7 GiB file."""
        cv = convert_value("1010-06-17", date_conv(DateForm.ISO_YYYY_MM_DD))
        assert cv.raw == "1010-06-17"


class TestTheSapNullDateIsAbsentNotDefective:
    """Measured: 4,056 values with year 0001 across FBL1N_6400's six
    date columns. That is SAP's "no date", not a data-quality defect.
    Counting them as quarantines would bury the 139 that are real."""

    @pytest.mark.parametrize("raw", ["0001-01-01", "00010101"])
    def test_sentinel_is_recorded_as_a_sentinel_absence(
        self, raw: str
    ) -> None:
        cv = convert_value(
            raw,
            date_conv(
                DateForm.ISO_YYYY_MM_DD,
                extra=(DateForm.SAP_COMPACT_YYYYMMDD,),
            ),
        )
        assert cv.status is ValueStatus.ABSENT
        assert cv.absence is AbsenceKind.SENTINEL_NULL_DATE
        assert not cv.is_quarantined

    def test_the_sentinel_is_distinguishable_from_an_empty_field(
        self,
    ) -> None:
        """"SAP had no date" and "the extract was blank" are different
        facts. Collapsing both to NULL loses the difference."""
        sentinel = convert_value("0001-01-01", date_conv(DateForm.ISO_YYYY_MM_DD))
        empty = convert_value("", date_conv())
        blank = convert_value("   ", date_conv())
        kinds = {sentinel.absence, empty.absence, blank.absence}
        assert kinds == {
            AbsenceKind.SENTINEL_NULL_DATE,
            AbsenceKind.EMPTY_STRING,
            AbsenceKind.WHITESPACE_ONLY,
        }

    def test_sentinel_years_are_pinned(self) -> None:
        assert sorted(SAP_NULL_DATE_YEARS) == ["0000", "0001"]

    def test_the_sentinel_is_recognised_before_the_format_check(
        self,
    ) -> None:
        """A sentinel in a column with no verified form is still a
        sentinel; it needs no format to be recognised as "no date"."""
        cv = convert_value("0001-01-01", date_conv(None))
        assert cv.status is ValueStatus.ABSENT
        assert cv.absence is AbsenceKind.SENTINEL_NULL_DATE


class TestADateColumnWithNoVerifiedFormRefuses:
    """R-02: the archive carries at least three date forms, varying PER
    COLUMN. A module-wide default would be wrong somewhere, invisibly."""

    def test_conversion_refuses_while_the_form_is_unestablished(
        self,
    ) -> None:
        cv = convert_value("06/17/2010", date_conv(None))
        assert cv.is_quarantined
        assert cv.reason is QuarantineReason.DATE_FORMAT_NOT_ESTABLISHED

    def test_the_converter_names_unestablished_columns_up_front(
        self,
    ) -> None:
        """So a caller can refuse an import before converting a million
        rows one quarantine at a time."""
        rc = RowConverter([date_conv(None)], positions={1002: 0})
        assert rc.unestablished_date_columns == ("posting_date",)

    def test_an_established_column_is_not_listed(self) -> None:
        rc = RowConverter([date_conv()], positions={1002: 0})
        assert rc.unestablished_date_columns == ()

    def test_a_non_date_column_is_never_listed(self) -> None:
        rc = RowConverter(
            [
                ColumnConversion(
                    column=col(TEXT, bid=1001, name="company_code")
                )
            ],
            positions={1001: 0},
        )
        assert rc.unestablished_date_columns == ()


class TestMultipleFormsInOneColumn:
    """Measured: FBL1N_6400's `Document Date` holds 199,973 MM/DD/YYYY
    values AND 40 ISO-form values. One form per column is not enough."""

    def test_both_measured_forms_convert_in_one_column(self) -> None:
        conv = date_conv(
            DateForm.MM_DD_YYYY, extra=(DateForm.ISO_YYYY_MM_DD,)
        )
        a = convert_value("06/17/2010", conv)
        b = convert_value("2010-06-17", conv)
        assert a.value == b.value == date(2010, 6, 17)

    def test_forms_are_tried_in_declared_order(self) -> None:
        assert date_conv(
            DateForm.MM_DD_YYYY, extra=(DateForm.ISO_YYYY_MM_DD,)
        ).date_forms == (
            DateForm.MM_DD_YYYY,
            DateForm.ISO_YYYY_MM_DD,
        )

    def test_a_value_matching_no_form_is_quarantined(self) -> None:
        cv = convert_value("17 June 2010", date_conv())
        assert cv.is_quarantined
        assert cv.reason is QuarantineReason.DATE_UNRECOGNISED_FORM
        assert "MM/DD/YYYY" in cv.detail

    def test_there_is_no_ambiguous_slash_form_to_choose(self) -> None:
        """A config must name MM_DD_YYYY or DD_MM_YYYY. "Slashes" is not
        a format."""
        assert not any(
            "SLASH" in f.name or "AMBIG" in f.name for f in DateForm
        )

    def test_dd_dot_mm_is_day_first(self) -> None:
        """KE5Z's form. Distinct from the MM/DD slash form."""
        cv = convert_value(
            "17.06.2010",
            ColumnConversion(
                column=col(DATE), date_form=DateForm.DD_DOT_MM_YYYY
            ),
        )
        assert cv.value == date(2010, 6, 17)

    def test_a_two_digit_year_is_never_expanded(self) -> None:
        """`06/17/10` could be 1910 or 2010. Expanding it is a guess."""
        cv = convert_value("06/17/10", date_conv())
        assert cv.is_quarantined
        assert cv.reason is QuarantineReason.DATE_UNRECOGNISED_FORM


class TestMoneyNeverBecomesAFloat:
    def test_an_amount_converts_to_decimal(self) -> None:
        cv = convert_value(
            "-1,091,062.25",
            ColumnConversion(
                column=col(NUMERIC_23_2, name="amount_company_currency")
            ),
        )
        assert cv.status is ValueStatus.CONVERTED
        assert isinstance(cv.value, Decimal)
        assert cv.value == Decimal("-1091062.25")

    def test_the_result_is_never_a_float(self) -> None:
        cv = convert_value(
            "100.00",
            ColumnConversion(column=col(NUMERIC_23_2, name="amt")),
        )
        assert not isinstance(cv.value, float)

    def test_the_float_boundary_is_real_past_2_to_the_53_cents(
        self,
    ) -> None:
        """The hazard is MAGNITUDE, not round-tripping: `repr(float)`
        round-trips, so a naive check passes. Past 2^53 cents a float
        cannot represent every value of numeric(23,2), and the error is
        silent."""
        assert FLOAT_EXACT_CENT_LIMIT == 9_007_199_254_740_992
        just_past = Decimal("90071992547409.93")
        assert Decimal(repr(float(just_past))) != just_past

    def test_the_protected_reference_sum_survives_conversion_exactly(
        self,
    ) -> None:
        """sum(dmshb) = -1,091,062,891.25 over 1,392,252 rows. This
        asserts C4 preserves it to the cent."""
        cv = convert_value(
            "-1,091,062,891.25",
            ColumnConversion(column=col(NUMERIC_23_2, name="amt")),
        )
        assert cv.value == Decimal("-1091062891.25")

    def test_scales_are_normalised_so_values_compare_equal(self) -> None:
        a = convert_value(
            "5", ColumnConversion(column=col(NUMERIC_23_2, name="amt"))
        )
        b = convert_value(
            "5.00", ColumnConversion(column=col(NUMERIC_23_2, name="amt"))
        )
        assert a.value == b.value == Decimal("5.00")
        assert str(a.value) == str(b.value) == "5.00"

    def test_excess_precision_is_quarantined_not_rounded(self) -> None:
        """Rounding changes a financial figure. The protected reference
        is exact to the cent."""
        cv = convert_value(
            "100.005",
            ColumnConversion(column=col(NUMERIC_23_2, name="amt")),
        )
        assert cv.is_quarantined
        assert cv.reason is QuarantineReason.NUMERIC_EXCESS_PRECISION
        assert "NOT" in cv.detail

    def test_too_many_integral_digits_is_quarantined(self) -> None:
        cv = convert_value(
            "1" * (MAX_NUMERIC_INTEGRAL_DIGITS + 1) + ".00",
            ColumnConversion(column=col(NUMERIC_23_2, name="amt")),
        )
        assert cv.is_quarantined
        assert cv.reason is QuarantineReason.NUMERIC_TOO_MANY_DIGITS

    def test_the_largest_storable_amount_converts(self) -> None:
        cv = convert_value(
            "9" * MAX_NUMERIC_INTEGRAL_DIGITS + ".99",
            ColumnConversion(column=col(NUMERIC_23_2, name="amt")),
        )
        assert cv.status is ValueStatus.CONVERTED

    def test_a_trailing_minus_is_read_as_negative(self) -> None:
        """SAP renders some outputs with the sign trailing. Reading
        `100.00-` as positive would flip a credit to a debit."""
        cv = convert_value(
            "100.00-",
            ColumnConversion(column=col(NUMERIC_23_2, name="amt")),
        )
        assert cv.value == Decimal("-100.00")

    def test_a_non_numeric_amount_is_quarantined(self) -> None:
        cv = convert_value(
            "n/a", ColumnConversion(column=col(NUMERIC_23_2, name="amt"))
        )
        assert cv.is_quarantined
        assert cv.reason is QuarantineReason.NUMERIC_UNPARSEABLE

    @pytest.mark.parametrize("raw", ["NaN", "Infinity", "-Infinity"])
    def test_decimal_special_values_are_quarantined(self, raw: str) -> None:
        """`Decimal("NaN")` constructs happily and would poison every
        later aggregate."""
        cv = convert_value(
            raw, ColumnConversion(column=col(NUMERIC_23_2, name="amt"))
        )
        assert cv.is_quarantined
        assert cv.reason is QuarantineReason.NUMERIC_UNPARSEABLE

    def test_identical_separators_are_refused(self) -> None:
        with pytest.raises(ValueError, match="no amount can be parsed"):
            ColumnConversion(
                column=col(NUMERIC_23_2, name="amt"),
                thousands_separator=".",
                decimal_separator=".",
            )

    def test_a_european_rendering_is_supported_when_configured(
        self,
    ) -> None:
        cv = convert_value(
            "1.091.062,25",
            ColumnConversion(
                column=col(NUMERIC_23_2, name="amt"),
                thousands_separator=".",
                decimal_separator=",",
            ),
        )
        assert cv.value == Decimal("1091062.25")


class TestLeadingZerosSurvive:
    """CLAUDE.md: `lifnr` is stored unpadded and a zero-padded query
    returns 0 rows. Conversion must not change either rendering."""

    def test_a_leading_zero_is_preserved_in_text(self) -> None:
        cv = convert_value(
            "0000123456",
            ColumnConversion(
                column=col(TEXT, name="vendor_code"),
                preserve_leading_zeros=True,
            ),
        )
        assert cv.value == "0000123456"

    def test_an_unpadded_value_is_left_unpadded(self) -> None:
        cv = convert_value(
            "123456",
            ColumnConversion(
                column=col(TEXT, name="vendor_code"),
                preserve_leading_zeros=True,
            ),
        )
        assert cv.value == "123456"

    def test_an_identifier_is_never_numeric(self) -> None:
        """Converting an identifier to int would destroy the padding and
        make the two renderings indistinguishable."""
        cv = convert_value(
            "0000123456",
            ColumnConversion(column=col(TEXT, name="vendor_code")),
        )
        assert isinstance(cv.value, str)


class TestTextConversion:
    def test_a_bom_leading_a_value_is_stripped(self) -> None:
        """Measured: `.csv` deliverables begin ef bb bf. A BOM can lead
        a first-column VALUE too, and `\\ufeff0006400` never equals
        `0006400`."""
        cv = convert_value(
            "﻿6400",
            ColumnConversion(column=col(TEXT, name="company_code")),
        )
        assert cv.value == "6400"

    def test_a_lone_bom_is_absent_not_a_value(self) -> None:
        cv = convert_value(
            "﻿",
            ColumnConversion(column=col(TEXT, name="company_code")),
        )
        assert cv.status is ValueStatus.ABSENT

    def test_a_control_character_is_quarantined(self) -> None:
        """It survives conversion silently and corrupts an export much
        later, where tracing it back is far harder."""
        cv = convert_value(
            "AB\x01CD", ColumnConversion(column=col(TEXT, name="text"))
        )
        assert cv.is_quarantined
        assert cv.reason is QuarantineReason.TEXT_CONTROL_CHARACTERS

    def test_a_tab_inside_text_is_allowed(self) -> None:
        """The MB51 long rows are caused by exactly this. The TAB is
        real source content, so quarantining it would discard data."""
        cv = convert_value(
            "AB\tCD", ColumnConversion(column=col(TEXT, name="text"))
        )
        assert cv.status is ValueStatus.CONVERTED

    def test_a_newline_inside_quoted_text_is_allowed(self) -> None:
        """A quoted source field may legitimately contain a newline -
        that measured fact is why `iter_delimited` uses `csv.reader` and
        why a naive line count over-counts records.

        Quarantining it put the record in the table with the text as
        NULL, because the field is NULLABLE. That is silent field loss
        dressed as a quarantine, and the grid showed a blank cell.
        """
        cv = convert_value(
            "line one\nline two",
            ColumnConversion(column=col(TEXT, name="line_item_text")),
        )
        assert cv.status is ValueStatus.CONVERTED
        assert cv.value == "line one\nline two"

    def test_a_carriage_return_inside_text_is_allowed(self) -> None:
        """A CRLF source file read as text can leave a lone CR inside a
        quoted field. Both export formats carry it."""
        cv = convert_value(
            "line one\rline two",
            ColumnConversion(column=col(TEXT, name="line_item_text")),
        )
        assert cv.status is ValueStatus.CONVERTED

    @pytest.mark.parametrize("ch", ["\x00", "\x1b", "\x01", "\x0b", "\x1f"])
    def test_an_export_breaking_control_character_is_quarantined(
        self, ch: str
    ) -> None:
        """These are written RAW and unquoted into CSV and are refused
        outright by openpyxl, so the artefact a user downloads is
        corrupt or unwritable."""
        cv = convert_value(
            f"AB{ch}CD", ColumnConversion(column=col(TEXT, name="text"))
        )
        assert cv.is_quarantined
        assert cv.reason is QuarantineReason.TEXT_CONTROL_CHARACTERS


class TestControlCharacterExemptionMatchesTheExportLayers:
    """The exemption set is only correct while the export layers really
    carry those characters. These tests MEASURE that rather than
    asserting it, so the set cannot drift silently when an export format
    changes - the failure mode being a corrupted user download.
    """

    def test_every_exempt_character_round_trips_through_csv(self) -> None:
        """`csv.writer` uses QUOTE_MINIMAL, so a field containing one of
        these is quoted automatically and comes back as ONE row."""
        for ch in _EXPORT_SAFE_CONTROL_CHARACTERS:
            buf = io.StringIO()
            csv.writer(
                buf, delimiter=",", quotechar='"', lineterminator="\r\n"
            ).writerow(["0000000115", f"a{ch}b", "100.00"])
            rows = list(csv.reader(io.StringIO(buf.getvalue())))
            assert len(rows) == 1, f"{ch!r} split one record into {rows}"
            assert rows[0][1] == f"a{ch}b", f"{ch!r} did not survive"

    def test_every_exempt_character_is_accepted_by_openpyxl(self) -> None:
        for ch in _EXPORT_SAFE_CONTROL_CHARACTERS:
            ws = Workbook().active
            assert ws is not None
            ws["A1"] = f"a{ch}b"  # raises IllegalCharacterError if not

    def test_no_quarantined_control_character_is_accepted_by_openpyxl(
        self,
    ) -> None:
        """The other half of the control: the set must not be too
        narrow either. Every C0 character we quarantine must be one
        openpyxl genuinely refuses."""
        refused = 0
        for code in range(0x20):
            ch = chr(code)
            if ch in _EXPORT_SAFE_CONTROL_CHARACTERS:
                continue
            ws = Workbook().active
            assert ws is not None
            with pytest.raises(IllegalCharacterError):
                ws["A1"] = f"a{ch}b"
            refused += 1
        assert refused == 29, f"expected 29 refused C0 chars, got {refused}"


class TestIntegerConversion:
    def test_a_posting_period_converts(self) -> None:
        cv = convert_value(
            "9",
            ColumnConversion(column=col(INTEGER, name="fiscal_period")),
        )
        assert cv.value == 9
        assert isinstance(cv.value, int)

    def test_a_grouped_integer_converts(self) -> None:
        """Measured: FBL1N's `Arrears after net due date` renders
        `40,405`."""
        cv = convert_value(
            "40,405",
            ColumnConversion(column=col(INTEGER, name="arrears_days")),
        )
        assert cv.value == 40405

    def test_a_decimal_is_not_silently_truncated(self) -> None:
        cv = convert_value(
            "9.5",
            ColumnConversion(column=col(INTEGER, name="fiscal_period")),
        )
        assert cv.is_quarantined
        assert cv.reason is QuarantineReason.INTEGER_UNPARSEABLE

    def test_a_negative_integer_converts(self) -> None:
        cv = convert_value(
            "-9",
            ColumnConversion(column=col(INTEGER, name="arrears_days")),
        )
        assert cv.value == -9


class TestConvertedValueInvariants:
    def test_converted_with_a_none_value_is_refused(self) -> None:
        """Indistinguishable from absent downstream - which is exactly
        how a dropped field looks like a successful import."""
        with pytest.raises(ValueError, match="CONVERTED with value"):
            ConvertedValue(
                business_column_id=1,
                canonical_name="x",
                source_position=0,
                raw="1",
                status=ValueStatus.CONVERTED,
            )

    def test_quarantined_without_a_reason_is_refused(self) -> None:
        with pytest.raises(ValueError, match="without a"):
            ConvertedValue(
                business_column_id=1,
                canonical_name="x",
                source_position=0,
                raw="1",
                status=ValueStatus.QUARANTINED,
            )

    def test_absent_without_a_kind_is_refused(self) -> None:
        with pytest.raises(ValueError, match="without an AbsenceKind"):
            ConvertedValue(
                business_column_id=1,
                canonical_name="x",
                source_position=0,
                raw="",
                status=ValueStatus.ABSENT,
            )

    def test_a_reason_on_a_converted_value_is_refused(self) -> None:
        with pytest.raises(ValueError, match="reason set on a"):
            ConvertedValue(
                business_column_id=1,
                canonical_name="x",
                source_position=0,
                raw="1",
                status=ValueStatus.CONVERTED,
                value="1",
                reason=QuarantineReason.NUMERIC_UNPARSEABLE,
            )

    def test_every_value_keeps_its_raw_text(self) -> None:
        cv = convert_value("06/17/2010", date_conv())
        assert cv.raw == "06/17/2010"
        assert cv.status is ValueStatus.CONVERTED


class TestNoSapFieldNameIsEverEmitted:
    """Q17: no SAP technical field name may be application-facing."""

    def test_output_carries_the_canonical_name(self) -> None:
        cv = convert_value("06/17/2010", date_conv())
        assert cv.canonical_name == "posting_date"

    def test_the_module_contains_no_sap_field_name(self) -> None:
        """A source scan, because a name baked into a message would leak
        to a UI or an export."""
        import ast
        import pathlib

        import app.importer.conversion as mod

        src = pathlib.Path(mod.__file__).read_text(encoding="utf-8")
        tree = ast.parse(src)
        # Only EXECUTABLE strings: docstrings legitimately cite SAP
        # names as provenance evidence (Q17 allows provenance).
        docstrings = set()
        for node in ast.walk(tree):
            if isinstance(
                node,
                (
                    ast.Module,
                    ast.ClassDef,
                    ast.FunctionDef,
                    ast.AsyncFunctionDef,
                ),
            ):
                ds = ast.get_docstring(node, clean=False)
                if ds:
                    docstrings.add(ds)
        code_strings = [
            n.value
            for n in ast.walk(tree)
            if isinstance(n, ast.Constant)
            and isinstance(n.value, str)
            and n.value not in docstrings
        ]
        forbidden = {
            "BUKRS",
            "LIFNR",
            "KOSTL",
            "WERKS",
            "BUDAT",
            "BELNR",
            "DMSHB",
            "FAEDT",
            "AUGBL",
        }
        for s in code_strings:
            upper = s.upper()
            hits = {f for f in forbidden if f in upper}
            assert not hits, f"SAP field name {hits} in code string {s!r}"

    def test_the_scan_would_catch_a_real_leak(self) -> None:
        """Non-vacuity: proves the assertion above can fail."""
        forbidden = {"BUKRS", "LIFNR"}
        leak = "select BUKRS from t"
        assert {f for f in forbidden if f in leak.upper()}


class TestRowConversion:
    def make(self) -> RowConverter:
        return RowConverter(
            [
                ColumnConversion(
                    column=col(TEXT, bid=1001, name="company_code")
                ),
                date_conv(),
                ColumnConversion(
                    column=col(
                        NUMERIC_23_2,
                        bid=1009,
                        name="amount_company_currency",
                    )
                ),
            ],
            positions={1001: 0, 1009: 2, 1002: 1},
        )

    def test_a_row_converts_by_business_column_id(self) -> None:
        rc = self.make()
        row = rc.convert_row(["6400", "06/17/2010", "-1,091.25"])
        by = row.by_id()
        assert by[1001].value == "6400"
        assert by[1002].value == date(2010, 6, 17)
        assert by[1009].value == Decimal("-1091.25")

    def test_rows_are_keyed_by_id_not_by_name(self) -> None:
        """FBL1N has `vendor` at BOTH position 27 and 83. Keying by
        source label would collapse two distinct columns into one."""
        rc = self.make()
        row = rc.convert_row(["6400", "06/17/2010", "1.00"])
        assert set(row.by_id()) == {1001, 1002, 1009}

    def test_a_row_with_one_bad_value_is_still_returned(self) -> None:
        """Dropping it would discard a source record. The other columns
        are not suspect because one date was mistyped in SAP in 2010."""
        rc = self.make()
        row = rc.convert_row(["6400", "1010-06-17", "-1,091.25"])
        assert row.has_quarantine
        assert len(row.quarantined) == 1
        assert row.by_id()[1001].value == "6400"
        assert row.by_id()[1009].value == Decimal("-1091.25")

    def test_a_short_row_records_the_column_as_not_present(self) -> None:
        rc = self.make()
        row = rc.convert_row(["6400"])
        amt = row.by_id()[1009]
        assert amt.status is ValueStatus.ABSENT
        assert amt.absence is AbsenceKind.COLUMN_NOT_PRESENT
        assert "not present" in amt.detail

    def test_not_present_differs_from_empty(self) -> None:
        """"the row was too short" and "the field was blank" are
        different source facts."""
        rc = self.make()
        short = rc.convert_row(["6400"]).by_id()[1009]
        blank = rc.convert_row(["6400", "06/17/2010", ""]).by_id()[1009]
        assert short.absence is AbsenceKind.COLUMN_NOT_PRESENT
        assert blank.absence is AbsenceKind.EMPTY_STRING

    def test_an_extra_cell_is_ignored_not_fatal(self) -> None:
        """C3 keeps LONG rows whole and reports them; 202 real MB51 rows
        are wider than their header. Conversion reads mapped positions
        and leaves the overflow to the layout report."""
        rc = self.make()
        row = rc.convert_row(["6400", "06/17/2010", "1.00", "overflow"])
        assert not row.has_quarantine

    def test_streaming_is_a_generator(self) -> None:
        """Materialising would throw away C3's flat 0.19 MiB peak."""
        import types

        rc = self.make()
        out = rc.convert_rows([["6400", "06/17/2010", "1.00"]])
        assert isinstance(out, types.GeneratorType)

    def test_source_line_is_recorded(self) -> None:
        rc = self.make()
        rows = list(
            rc.convert_rows(
                [["6400", "06/17/2010", "1.00"]] * 3
            )
        )
        assert [r.source_line for r in rows] == [1, 2, 3]


class TestPositionsComeFromAVerifiedLayout:
    """FBL1N_6400 and FBL1N_1885 agree positionally at 1 of 177. A
    module that inferred positions would produce confident nonsense."""

    def test_a_missing_position_is_refused(self) -> None:
        with pytest.raises(ConversionError, match="never inferred"):
            RowConverter([date_conv()], positions={})

    def test_a_negative_position_is_refused(self) -> None:
        with pytest.raises(ConversionError, match="negative source"):
            RowConverter([date_conv()], positions={1002: -1})

    def test_a_duplicate_business_column_is_refused(self) -> None:
        with pytest.raises(ConversionError, match="appears twice"):
            RowConverter(
                [date_conv(), date_conv()], positions={1002: 0}
            )

    def test_converting_nothing_is_refused(self) -> None:
        """An import that converts no columns must not report success."""
        with pytest.raises(ConversionError, match="converts nothing"):
            RowConverter([], positions={})


class TestStats:
    def test_counts_are_exact_while_samples_are_capped(self) -> None:
        rc = RowConverter([date_conv()], positions={1002: 0})
        bad = ConversionStats.MAX_SAMPLES * 4
        for _ in range(bad):
            rc.convert_row(["1010-06-17"])
        assert rc.stats.quarantined == bad
        assert len(rc.stats.samples) == ConversionStats.MAX_SAMPLES

    def test_reasons_and_columns_are_tallied(self) -> None:
        """The ISO form must be CONFIGURED for the implausible-year
        check to fire. With only MM/DD/YYYY accepted, `1010-06-17` is
        simply unrecognised - a different reason, and the measured
        consequence is that FBL1N's `Document Date` needs BOTH forms
        configured or its 40 ISO values report the wrong cause."""
        rc = RowConverter(
            [date_conv(extra=(DateForm.ISO_YYYY_MM_DD,))],
            positions={1002: 0},
        )
        rc.convert_row(["1010-06-17"])
        rc.convert_row(["not a date"])
        assert rc.stats.by_reason == {
            QuarantineReason.DATE_IMPLAUSIBLE_YEAR: 1,
            QuarantineReason.DATE_UNRECOGNISED_FORM: 1,
        }
        assert rc.stats.by_column == {"posting_date": 2}

    def test_an_iso_value_is_unrecognised_when_only_slash_is_configured(
        self,
    ) -> None:
        """Pins the distinction the test above depends on."""
        rc = RowConverter([date_conv()], positions={1002: 0})
        rc.convert_row(["1010-06-17"])
        assert rc.stats.by_reason == {
            QuarantineReason.DATE_UNRECOGNISED_FORM: 1
        }

    def test_absences_are_tallied_by_kind(self) -> None:
        rc = RowConverter([date_conv()], positions={1002: 0})
        rc.convert_row([""])
        rc.convert_row(["0001-01-01"])
        assert rc.stats.by_absence == {
            AbsenceKind.EMPTY_STRING: 1,
            AbsenceKind.SENTINEL_NULL_DATE: 1,
        }

    def test_absent_is_not_counted_as_quarantined(self) -> None:
        """Conflating them makes the quarantine count meaningless: 4,056
        sentinels would swamp the 139 real defects."""
        rc = RowConverter([date_conv()], positions={1002: 0})
        rc.convert_row(["0001-01-01"])
        assert rc.stats.absent == 1
        assert rc.stats.quarantined == 0

    def test_there_is_no_success_flag(self) -> None:
        """A `success` attribute invites trusting a boolean over the
        counts. Owner §8: do not rely on PASS labels or success
        messages."""
        assert not hasattr(ConversionStats(), "success")

    def test_values_seen_accounts_for_every_value(self) -> None:
        rc = RowConverter(
            [
                date_conv(),
                ColumnConversion(
                    column=col(TEXT, bid=1001, name="company_code")
                ),
            ],
            positions={1001: 1, 1002: 0},
        )
        for cells in (
            ["06/17/2010", "6400"],
            ["1010-06-17", ""],
            ["", "6400"],
        ):
            rc.convert_row(cells)
        assert rc.stats.values_seen == 6
        assert rc.stats.rows == 3


class TestConvertedRowHelpers:
    def test_an_all_clean_row_reports_no_quarantine(self) -> None:
        row = ConvertedRow(
            values=(
                ConvertedValue(
                    business_column_id=1,
                    canonical_name="x",
                    source_position=0,
                    raw="1",
                    status=ValueStatus.CONVERTED,
                    value="1",
                ),
            ),
            source_line=1,
        )
        assert not row.has_quarantine
        assert row.quarantined == ()


class TestThePlausibleYearBoundIsNotSatisfiedByItsOwnLimit:
    """The upper bound was 2100, INCLUSIVE, and let one real row through.

    Measured on the real archive: FBL1N document 5100003937, posted
    2011-03-30, carries a source Document Date of `01/03/2100` - a
    typing slip for 2011 of exactly the kind the rule exists to catch.
    Because `<= 2100` was inclusive, it loaded as a VALID date
    (`document_date = 2100-01-03`, `document_date_quarantined = false`)
    while the other 76 slips were quarantined.

    A boundary that admits the value it exists to catch is not a bound.
    Nothing failed: 2,839 tests passed, and no test referenced the
    constant at all - which is why it survived.
    """

    def test_the_bound_excludes_the_value_that_escaped(self) -> None:
        from app.importer.conversion import MAX_PLAUSIBLE_YEAR

        assert MAX_PLAUSIBLE_YEAR < 2100, (
            "2100 is a year observed as a typing slip in the real "
            "archive; it must not be inside the plausible range"
        )

    def test_the_bound_still_admits_the_whole_archive(self) -> None:
        """The latest real posting date is 2024-03-31. A bound that
        quarantined genuine archive dates would be the opposite defect.
        """
        from app.importer.conversion import (
            MAX_PLAUSIBLE_YEAR,
            MIN_PLAUSIBLE_YEAR,
        )

        assert MIN_PLAUSIBLE_YEAR <= 2009  # earliest real data: 2009-07
        assert MAX_PLAUSIBLE_YEAR >= 2024  # latest real data: 2024-03

    def test_every_four_digit_slip_seen_in_the_data_is_excluded(
        self,
    ) -> None:
        """The slip years actually observed in FBL1N_6400. Each must
        fall outside the bound, or a real corrupt date loads clean."""
        from app.importer.conversion import MAX_PLAUSIBLE_YEAR

        observed_slips = (2100, 2111, 2201, 2209, 2212, 2912)
        for year in observed_slips:
            assert year > MAX_PLAUSIBLE_YEAR, year

