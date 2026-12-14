"""Wave C4 - typed conversion into approved English business values.

C3 hands this module positional strings. C4 turns a string into the type
the Global Business Column Registry declares for that business column -
`text`, `date`, `integer` or `numeric(23,2)` - or QUARANTINES the value
with a reason. It never coerces, never guesses and never repairs.

The four registry types are not a type system invented here; they are
read from `BusinessColumn.data_type`, so a column's type has exactly one
owner.

What this module refuses to do is the point of it:

* **It never repairs a value.** Measured in FBL1N_6400 (all 1,392,252
  rows, 2026-12-05): 139 date values carry an impossible year that looks
  like a typing slip - `1010-06-17` in a row whose Document Date is
  `06/17/2010`, `0201-02-13` where the Posting Date is `03/16/2011`,
  `1011-02-21` where it is `05/01/2011`. Every one has a valid month and
  day, so "correct the year from a sibling column" is temptingly easy
  and would be **inventing a business fact**. They are quarantined.
* **It never applies an unverified date format.** `ParsingConfig
  .date_formats` is empty until a format is verified FOR THAT COLUMN,
  and conversion of a date column refuses while it is empty rather than
  falling back to a common format. Measured justification: in
  FBL1N_6400 the slash form is `MM/DD/YYYY` - proven, because across
  400,000 rows the first field never exceeds 12 while the second
  reaches 31 in 250,870 rows - so reading it as `DD/MM/YYYY` would
  silently transpose every date whose day is 12 or below and be
  invisible on the rest.
* **It never produces a float for money.** Amounts become `Decimal`.
  `numeric(23,2)` past 2^53 cents stops being exactly representable as
  a float, and an amount that is wrong only for large values is the
  hardest kind of wrong to notice.
* **It never emits an SAP technical field name.** Output is keyed by
  `business_column_id`, and the name attached to a converted value is
  the registry's `canonical_name` (Q17).
* **It never resolves its own mappings.** It is given resolved columns
  by `RegistryResolver`, so an unapproved or blocked mapping cannot be
  converted at all - which is why no FBL1N vendor column can reach this
  module while Q20 is open.

Provenance is preserved per value: every converted value carries the
source position and the raw text it came from, so a quarantine can be
explained and a conversion can be audited without re-reading the file.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Final, Protocol

from app.columns.resolution import ResolvedColumn

#: The registry's declared types. Read from `BusinessColumn.data_type`
#: rather than restated, so this module cannot drift from the registry.
TEXT: Final[str] = "text"
DATE: Final[str] = "date"
INTEGER: Final[str] = "integer"
NUMERIC_23_2: Final[str] = "numeric(23,2)"

SUPPORTED_TYPES: Final[frozenset[str]] = frozenset(
    {TEXT, DATE, INTEGER, NUMERIC_23_2}
)

#: `numeric(23,2)` allows 21 integral digits. A value past this cannot be
#: stored, so it is quarantined rather than rounded.
MAX_NUMERIC_INTEGRAL_DIGITS: Final[int] = 21
NUMERIC_SCALE: Final[int] = 2

#: Beyond 2^53 cents a float can no longer represent every value of
#: `numeric(23,2)` exactly. Decimal is used throughout; this constant
#: exists so the boundary is documented where money is handled rather
#: than living only in a test.
FLOAT_EXACT_CENT_LIMIT: Final[int] = 2**53

#: SAP's null date. Rendered as year 0001 in this archive; measured
#: 4,056 values across FBL1N_6400's six date columns. It means "no
#: date", NOT "1 January 0001", so it is recorded as absent-by-sentinel
#: rather than converted or silently emptied.
SAP_NULL_DATE_YEARS: Final[frozenset[str]] = frozenset({"0000", "0001"})

#: A posting cannot plausibly predate commercial computing or postdate
#: the archive. Used only to QUARANTINE, never to correct.
#:
#: The upper bound was 2100 and let exactly ONE real row through:
#: FBL1N document 5100003937, posted 2011-03-30, carries a source
#: Document Date of `01/03/2100` - a typing slip for 2011 - and 2100
#: satisfied an INCLUSIVE `<= 2100`, so it loaded as a valid date
#: while the other 76 slips of the same kind were quarantined. A
#: boundary that admits the value it exists to catch is not a bound.
#:
#: 2050 is deliberately well past the archive's end (the latest real
#: posting date is 2024-03-31) and well short of the four-digit slips
#: observed in the data (2100, 2111, 2201, 2209, 2212, 2912). It is a
#: QUARANTINE threshold, so a false positive costs a reported gap, not
#: a lost record - and the record is always kept either way.
MIN_PLAUSIBLE_YEAR: Final[int] = 1900
MAX_PLAUSIBLE_YEAR: Final[int] = 2050

_ISO_DATE: Final = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_SAP_COMPACT_DATE: Final = re.compile(r"^(\d{4})(\d{2})(\d{2})$")
_INTEGER: Final = re.compile(r"^[+-]?\d+$")


class ValueStatus(str, Enum):
    """The outcome for ONE value.

    `ABSENT` and `QUARANTINED` are deliberately distinct: an empty
    source field is not a data-quality problem, and conflating the two
    would make the quarantine count meaningless.
    """

    CONVERTED = "CONVERTED"
    ABSENT = "ABSENT"
    QUARANTINED = "QUARANTINED"


class QuarantineReason(str, Enum):
    """Why one value was quarantined. One member per cause, because a
    single `BAD_VALUE` reason cannot be acted on."""

    DATE_FORMAT_NOT_ESTABLISHED = "DATE_FORMAT_NOT_ESTABLISHED"
    DATE_UNRECOGNISED_FORM = "DATE_UNRECOGNISED_FORM"
    DATE_IMPLAUSIBLE_YEAR = "DATE_IMPLAUSIBLE_YEAR"
    DATE_INVALID_CALENDAR = "DATE_INVALID_CALENDAR"
    DATE_AMBIGUOUS_FORMAT = "DATE_AMBIGUOUS_FORMAT"
    NUMERIC_UNPARSEABLE = "NUMERIC_UNPARSEABLE"
    NUMERIC_TOO_MANY_DIGITS = "NUMERIC_TOO_MANY_DIGITS"
    NUMERIC_EXCESS_PRECISION = "NUMERIC_EXCESS_PRECISION"
    INTEGER_UNPARSEABLE = "INTEGER_UNPARSEABLE"
    TEXT_CONTROL_CHARACTERS = "TEXT_CONTROL_CHARACTERS"
    UNSUPPORTED_TARGET_TYPE = "UNSUPPORTED_TARGET_TYPE"


class AbsenceKind(str, Enum):
    """How a value came to be absent.

    CLAUDE.md requires distinguishing `NULL`, empty string, whitespace,
    zero, sentinel and genuinely absent. Collapsing these to one NULL
    discards the distinction between "SAP had no date" and "the field
    was blank in the extract".
    """

    EMPTY_STRING = "EMPTY_STRING"
    WHITESPACE_ONLY = "WHITESPACE_ONLY"
    SENTINEL_NULL_DATE = "SENTINEL_NULL_DATE"
    COLUMN_NOT_PRESENT = "COLUMN_NOT_PRESENT"


class DateForm(str, Enum):
    """A verified date form, named so a config states which it means.

    There is no `SLASH_AMBIGUOUS` member on purpose: a config must name
    `MM_DD_YYYY` or `DD_MM_YYYY`, never "slashes".
    """

    MM_DD_YYYY = "MM/DD/YYYY"
    DD_MM_YYYY = "DD/MM/YYYY"
    DD_DOT_MM_YYYY = "DD.MM.YYYY"
    ISO_YYYY_MM_DD = "YYYY-MM-DD"
    SAP_COMPACT_YYYYMMDD = "YYYYMMDD"


_SLASH_FORMS: Final[frozenset[DateForm]] = frozenset(
    {DateForm.MM_DD_YYYY, DateForm.DD_MM_YYYY}
)


@dataclass(frozen=True)
class ConvertedValue:
    """One value, converted or not, with its provenance.

    `raw` is retained even on success: a reconciliation dispute is
    settled by comparing the stored value against the exact source text,
    and re-reading a 7 GiB file to recover it is not a plan.
    """

    business_column_id: int
    canonical_name: str
    source_position: int
    raw: str
    status: ValueStatus
    value: str | int | Decimal | date | None = None
    reason: QuarantineReason | None = None
    absence: AbsenceKind | None = None
    detail: str = ""

    def __post_init__(self) -> None:
        if self.status is ValueStatus.CONVERTED and self.value is None:
            raise ValueError(
                f"{self.canonical_name!r}: status CONVERTED with value "
                f"None. A converted value that is None is indistinguish"
                f"able from an absent one downstream, which is how a "
                f"silently dropped field looks like a successful import."
            )
        if self.status is ValueStatus.QUARANTINED and self.reason is None:
            raise ValueError(
                f"{self.canonical_name!r}: status QUARANTINED without a "
                f"reason. An unexplained quarantine cannot be reported, "
                f"and 'never silently discard' requires the reason."
            )
        if self.status is ValueStatus.ABSENT and self.absence is None:
            raise ValueError(
                f"{self.canonical_name!r}: status ABSENT without an "
                f"AbsenceKind. NULL, empty, whitespace and sentinel are "
                f"required to stay distinguishable."
            )
        if self.status is not ValueStatus.QUARANTINED and self.reason:
            raise ValueError(
                f"{self.canonical_name!r}: reason set on a "
                f"{self.status.value} value"
            )

    @property
    def is_quarantined(self) -> bool:
        return self.status is ValueStatus.QUARANTINED


@dataclass(frozen=True)
class ColumnConversion:
    """How to convert ONE resolved column.

    `date_form` is `None` by default and conversion of a date column
    refuses while it is None. That is the whole R-02 mitigation: the
    archive carries at least three date forms varying PER COLUMN, so a
    module-wide default would be wrong somewhere and invisible.
    """

    column: ResolvedColumn
    date_form: DateForm | None = None
    #: Additional forms accepted for this column, tried after
    #: `date_form`. Measured need: FBL1N_6400's `Document Date` holds
    #: 199,973 `MM/DD/YYYY` values AND 40 ISO-form values, so one form
    #: per column is not always enough.
    additional_date_forms: tuple[DateForm, ...] = ()
    #: True when leading zeros carry meaning and must survive. CLAUDE.md:
    #: `lifnr` is stored unpadded and a zero-padded query returns 0 rows.
    preserve_leading_zeros: bool = False
    thousands_separator: str | None = ","
    decimal_separator: str = "."

    def __post_init__(self) -> None:
        if self.column.data_type not in SUPPORTED_TYPES:
            raise ValueError(
                f"{self.column.canonical_name!r}: registry declares type "
                f"{self.column.data_type!r}, which C4 does not convert. "
                f"Supported: {sorted(SUPPORTED_TYPES)}. A type this "
                f"module cannot convert must be added deliberately, not "
                f"coerced to text."
            )
        if self.thousands_separator == self.decimal_separator:
            raise ValueError(
                f"{self.column.canonical_name!r}: thousands and decimal "
                f"separator are both {self.decimal_separator!r}; no "
                f"amount can be parsed unambiguously"
            )
        if self.column.data_type != DATE and (
            self.date_form or self.additional_date_forms
        ):
            raise ValueError(
                f"{self.column.canonical_name!r}: a date form is set on a "
                f"{self.column.data_type} column"
            )

    @property
    def date_forms(self) -> tuple[DateForm, ...]:
        if self.date_form is None:
            return self.additional_date_forms
        return (self.date_form, *self.additional_date_forms)

    @property
    def date_parsing_established(self) -> bool:
        return self.column.data_type != DATE or self.date_form is not None


@dataclass
class ConversionStats:
    """Counters plus a bounded sample.

    Counters are exact and unbounded; samples are capped, because a
    7 GiB file with a systematic defect would otherwise accumulate
    millions of samples and exhaust the memory C3 proved flat. There is
    deliberately no `success` flag: callers must look at the counts.
    """

    MAX_SAMPLES: Final[int] = 50

    rows: int = 0
    converted: int = 0
    absent: int = 0
    quarantined: int = 0
    by_reason: dict[QuarantineReason, int] = field(default_factory=dict)
    by_column: dict[str, int] = field(default_factory=dict)
    by_absence: dict[AbsenceKind, int] = field(default_factory=dict)
    samples: list[ConvertedValue] = field(default_factory=list)

    def record(self, cv: ConvertedValue) -> None:
        if cv.status is ValueStatus.CONVERTED:
            self.converted += 1
            return
        if cv.status is ValueStatus.ABSENT:
            self.absent += 1
            if cv.absence is not None:
                self.by_absence[cv.absence] = (
                    self.by_absence.get(cv.absence, 0) + 1
                )
            return
        self.quarantined += 1
        if cv.reason is not None:
            self.by_reason[cv.reason] = self.by_reason.get(cv.reason, 0) + 1
        self.by_column[cv.canonical_name] = (
            self.by_column.get(cv.canonical_name, 0) + 1
        )
        if len(self.samples) < self.MAX_SAMPLES:
            self.samples.append(cv)

    @property
    def values_seen(self) -> int:
        return self.converted + self.absent + self.quarantined


class ConversionError(ValueError):
    """Conversion was refused for a whole column, not one value."""


#: The value a converter may produce.
BusinessValue = str | int | Decimal | date


class _Emit(Protocol):
    """The `out` callback each converter uses to build a ConvertedValue.

    Typed as a Protocol rather than suppressed with `type: ignore`: a
    bare ignore here would also hide a genuine signature mistake, and
    CLAUDE.md records that a `# type: ignore` was once masking a crash.
    """

    def __call__(
        self,
        status: ValueStatus,
        *,
        value: BusinessValue | None = ...,
        reason: QuarantineReason | None = ...,
        absence: AbsenceKind | None = ...,
        detail: str = ...,
    ) -> ConvertedValue: ...


def _classify_absence(raw: str) -> AbsenceKind | None:
    if raw == "":
        return AbsenceKind.EMPTY_STRING
    if not raw.strip():
        return AbsenceKind.WHITESPACE_ONLY
    return None


def _normalise_text(raw: str) -> str:
    """NFKC-fold and strip the BOM, matching C2's header handling.

    Measured 2026-12-05: `.csv` deliverables begin `ef bb bf` and `.txt`
    ones do not, so a BOM can lead a first-column VALUE as well as a
    header. NFKC does not remove it and `str.split()` does not treat it
    as whitespace, so it is stripped explicitly.
    """
    return unicodedata.normalize("NFKC", raw).lstrip("﻿")


#: Control characters that survive BOTH export formats intact, so a
#: value containing one is not a data-quality defect.
#:
#: This is not a judgement call. It is XML 1.0's legal character set
#: restricted to C0, and it was MEASURED rather than assumed
#: (2026-12-05):
#:
#: * `csv.writer` uses QUOTE_MINIMAL, so a field holding one of these is
#:   automatically quoted and `csv.reader` returns it as ONE row with
#:   the text byte-identical. Verified by round-trip.
#: * `openpyxl.cell.cell.ILLEGAL_CHARACTERS_RE` is
#:   `[\000-\010]|[\013-\014]|[\016-\037]` - it accepts exactly 0x09,
#:   0x0A and 0x0D of the C0 range and raises `IllegalCharacterError`
#:   for every other one. Verified by writing each to a real worksheet.
#:
#: Checking the set against the export layers' own behaviour rather than
#: asserting it is deliberate: a hand-written list drifts the moment an
#: export format changes, and that failure mode is a silently corrupted
#: download. `tests/unit/test_importer_conversion.py` re-measures both.
_EXPORT_SAFE_CONTROL_CHARACTERS: Final[frozenset[str]] = frozenset(
    {"\t", "\n", "\r"}
)


def _has_control_characters(text: str) -> bool:
    """True for C0/C1 control characters that no export format carries.

    A control character inside a text value survives conversion silently
    and then corrupts a CSV export or an Excel cell much later, where it
    is far harder to trace back to a source row. Measured: `\x00` and
    `\x1b` are written RAW and unquoted into CSV, and openpyxl refuses
    them outright.

    Tab, newline and carriage return are EXEMPT, and the newline
    exemption is load-bearing rather than a convenience. This project
    has a measured fact that a quoted source field may legitimately
    contain a newline - it is why `iter_delimited` uses `csv.reader` and
    why "a naive line count over-counts records". Quarantining such a
    value made a legitimate multiline SAP text arrive as NULL, which is
    **silent field loss dressed as a quarantine**: the record loaded,
    the text did not, and the field is in the NULLABLE set so nothing
    refused it. The grid showed a blank cell.

    The distinction is between a character the archive genuinely
    contains and both export formats carry (keep it), and one that would
    corrupt the artefact a user downloads (quarantine and report it).
    """
    return any(
        unicodedata.category(ch) == "Cc"
        and ch not in _EXPORT_SAFE_CONTROL_CHARACTERS
        for ch in text
    )


def _parse_date_parts(
    raw: str, form: DateForm
) -> tuple[int, int, int] | None:
    """Return (year, month, day) for `form`, or None if `raw` is not in it.

    Returns None rather than raising so the caller can try the column's
    next verified form; a value matching no form is quarantined, never
    guessed at.
    """
    if form is DateForm.ISO_YYYY_MM_DD:
        m = _ISO_DATE.match(raw)
        if not m:
            return None
        return int(m.group(1)), int(m.group(2)), int(m.group(3))

    if form is DateForm.SAP_COMPACT_YYYYMMDD:
        m = _SAP_COMPACT_DATE.match(raw)
        if not m:
            return None
        return int(m.group(1)), int(m.group(2)), int(m.group(3))

    sep = "." if form is DateForm.DD_DOT_MM_YYYY else "/"
    parts = raw.split(sep)
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return None
    a, b, c = (int(p) for p in parts)
    if len(parts[2]) != 4:
        return None
    if form is DateForm.MM_DD_YYYY:
        return c, a, b
    # DD_MM_YYYY and DD_DOT_MM_YYYY are both day-first.
    return c, b, a


def _sentinel_year(raw: str) -> bool:
    """True for SAP's null date, in either ISO or compact rendering."""
    m = _ISO_DATE.match(raw) or _SAP_COMPACT_DATE.match(raw)
    if m is None:
        return False
    return m.group(1) in SAP_NULL_DATE_YEARS


def convert_value(
    raw: str, conv: ColumnConversion, *, source_position: int | None = None
) -> ConvertedValue:
    """Convert ONE source string to its registry type, or quarantine it."""
    col = conv.column
    pos = (
        source_position
        if source_position is not None
        else _position_of(col)
    )

    def out(
        status: ValueStatus,
        *,
        value: str | int | Decimal | date | None = None,
        reason: QuarantineReason | None = None,
        absence: AbsenceKind | None = None,
        detail: str = "",
    ) -> ConvertedValue:
        return ConvertedValue(
            business_column_id=col.business_column_id,
            canonical_name=col.canonical_name,
            source_position=pos,
            raw=raw,
            status=status,
            value=value,
            reason=reason,
            absence=absence,
            detail=detail,
        )

    absence = _classify_absence(raw)
    if absence is not None:
        return out(ValueStatus.ABSENT, absence=absence)

    text = _normalise_text(raw).strip()
    if text == "":
        # Normalisation removed everything - a lone BOM, for instance.
        return out(
            ValueStatus.ABSENT, absence=AbsenceKind.WHITESPACE_ONLY
        )

    if col.data_type == TEXT:
        return _convert_text(text, conv, out)
    if col.data_type == DATE:
        return _convert_date(text, conv, out)
    if col.data_type == INTEGER:
        return _convert_integer(text, conv, out)
    if col.data_type == NUMERIC_23_2:
        return _convert_numeric(text, conv, out)

    return out(
        ValueStatus.QUARANTINED,
        reason=QuarantineReason.UNSUPPORTED_TARGET_TYPE,
        detail=f"registry type {col.data_type!r}",
    )


def _position_of(col: ResolvedColumn) -> int:
    """A ResolvedColumn carries no position; -1 marks "not supplied".

    Deliberately not 0: position 0 is a real column (FBL1N's company
    code), and a default that collides with a real position would make
    provenance misleading rather than missing.
    """
    return -1


def _convert_text(
    text: str, conv: ColumnConversion, out: _Emit
) -> ConvertedValue:
    if _has_control_characters(text):
        return out(
            ValueStatus.QUARANTINED,
            reason=QuarantineReason.TEXT_CONTROL_CHARACTERS,
            detail="control character in text value",
        )
    # Leading zeros are preserved either way: `text` is never
    # re-numbered. `preserve_leading_zeros` documents the intent and is
    # asserted by tests, so a future "tidy up identifiers" change has to
    # confront it.
    return out(ValueStatus.CONVERTED, value=text)


def _convert_date(
    text: str, conv: ColumnConversion, out: _Emit
) -> ConvertedValue:
    if _sentinel_year(text):
        # SAP's null date means "no date". Recorded as a sentinel
        # absence, not quarantined: it is not a data-quality defect, and
        # counting 4,056 of them as defects would bury the 139 that are.
        return out(
            ValueStatus.ABSENT, absence=AbsenceKind.SENTINEL_NULL_DATE
        )

    if not conv.date_parsing_established:
        return out(
            ValueStatus.QUARANTINED,
            reason=QuarantineReason.DATE_FORMAT_NOT_ESTABLISHED,
            detail=(
                "no verified date form for this column; a default form "
                "would transpose day and month invisibly (R-02)"
            ),
        )

    for form in conv.date_forms:
        parts = _parse_date_parts(text, form)
        if parts is None:
            continue
        year, month, day = parts
        if not MIN_PLAUSIBLE_YEAR <= year <= MAX_PLAUSIBLE_YEAR:
            return out(
                ValueStatus.QUARANTINED,
                reason=QuarantineReason.DATE_IMPLAUSIBLE_YEAR,
                detail=(
                    f"year {year:04d} outside "
                    f"{MIN_PLAUSIBLE_YEAR}-{MAX_PLAUSIBLE_YEAR}; NOT "
                    f"corrected from a sibling column"
                ),
            )
        try:
            return out(
                ValueStatus.CONVERTED, value=date(year, month, day)
            )
        except ValueError as exc:
            return out(
                ValueStatus.QUARANTINED,
                reason=QuarantineReason.DATE_INVALID_CALENDAR,
                detail=str(exc),
            )

    return out(
        ValueStatus.QUARANTINED,
        reason=QuarantineReason.DATE_UNRECOGNISED_FORM,
        detail=(
            "matches none of: "
            + ", ".join(f.value for f in conv.date_forms)
        ),
    )


def _strip_grouping(text: str, conv: ColumnConversion) -> str:
    """Remove thousands separators and normalise the decimal point."""
    if conv.thousands_separator:
        text = text.replace(conv.thousands_separator, "")
    if conv.decimal_separator != ".":
        text = text.replace(conv.decimal_separator, ".")
    return text.replace(" ", "")


def _convert_integer(
    text: str, conv: ColumnConversion, out: _Emit
) -> ConvertedValue:
    cleaned = _strip_grouping(text, conv)
    if not _INTEGER.match(cleaned):
        return out(
            ValueStatus.QUARANTINED,
            reason=QuarantineReason.INTEGER_UNPARSEABLE,
            detail=f"not an integer: {text!r}",
        )
    return out(ValueStatus.CONVERTED, value=int(cleaned))


def _convert_numeric(
    text: str, conv: ColumnConversion, out: _Emit
) -> ConvertedValue:
    cleaned = _strip_grouping(text, conv)
    # SAP renders a trailing-minus for some outputs; accept it rather
    # than reading `100.00-` as unparseable, but never as `+100.00`.
    if cleaned.endswith("-"):
        cleaned = "-" + cleaned[:-1]
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        return out(
            ValueStatus.QUARANTINED,
            reason=QuarantineReason.NUMERIC_UNPARSEABLE,
            detail=f"not a decimal: {text!r}",
        )
    if not value.is_finite():
        return out(
            ValueStatus.QUARANTINED,
            reason=QuarantineReason.NUMERIC_UNPARSEABLE,
            detail=f"non-finite: {text!r}",
        )

    exponent = value.as_tuple().exponent
    scale = -int(exponent) if isinstance(exponent, int) else 0
    if scale > NUMERIC_SCALE:
        # Rounding here would change a financial figure. The protected
        # reference sum is exact to the cent; a module that quietly
        # rounds is a module that can break it.
        return out(
            ValueStatus.QUARANTINED,
            reason=QuarantineReason.NUMERIC_EXCESS_PRECISION,
            detail=(
                f"{scale} decimal places exceeds numeric(23,2); NOT "
                f"rounded"
            ),
        )

    integral = len(value.as_tuple().digits) - scale
    if integral > MAX_NUMERIC_INTEGRAL_DIGITS:
        return out(
            ValueStatus.QUARANTINED,
            reason=QuarantineReason.NUMERIC_TOO_MANY_DIGITS,
            detail=(
                f"{integral} integral digits exceeds "
                f"numeric(23,2)'s {MAX_NUMERIC_INTEGRAL_DIGITS}"
            ),
        )

    # Normalise to exactly two places so stored values compare equal
    # regardless of source rendering (`5` and `5.00`). Quantize cannot
    # lose precision here: excess scale was already quarantined.
    return out(
        ValueStatus.CONVERTED, value=value.quantize(Decimal("0.01"))
    )


@dataclass(frozen=True)
class ConvertedRow:
    """One source row as business values, keyed by `business_column_id`.

    Keyed by id, never by name: a rename must not orphan a row, and a
    duplicate source LABEL must not collapse two columns into one (the
    FBL1N `vendor`-at-27-and-83 case).
    """

    values: tuple[ConvertedValue, ...]
    source_line: int

    def by_id(self) -> Mapping[int, ConvertedValue]:
        return {v.business_column_id: v for v in self.values}

    @property
    def quarantined(self) -> tuple[ConvertedValue, ...]:
        return tuple(v for v in self.values if v.is_quarantined)

    @property
    def has_quarantine(self) -> bool:
        return any(v.is_quarantined for v in self.values)


class RowConverter:
    """Converts C3 rows into typed business rows.

    A row with a quarantined value is still RETURNED, with the defect
    recorded. Dropping it would discard a source record, and the other
    176 columns of an FBL1N row are not suspect because one date was
    mistyped in SAP in 2010.
    """

    def __init__(
        self,
        conversions: Sequence[ColumnConversion],
        *,
        positions: Mapping[int, int],
    ) -> None:
        """`positions` maps `business_column_id` -> source position.

        Required and not derived: a position must come from a verified
        layout (C2), never be inferred here. FBL1N_6400 and FBL1N_1885
        agree positionally at 1 of 177, so a module that guessed
        positions would produce confident nonsense.
        """
        if not conversions:
            raise ConversionError(
                "no columns to convert; an import that converts nothing "
                "must not report success"
            )
        seen: set[int] = set()
        for c in conversions:
            bid = c.column.business_column_id
            if bid in seen:
                raise ConversionError(
                    f"business column {bid} "
                    f"({c.column.canonical_name!r}) appears twice; one "
                    f"concept binds to one physical column per dataset"
                )
            seen.add(bid)
            if bid not in positions:
                raise ConversionError(
                    f"no source position for business column {bid} "
                    f"({c.column.canonical_name!r}); positions come from "
                    f"a verified layout and are never inferred"
                )
            if positions[bid] < 0:
                raise ConversionError(
                    f"negative source position {positions[bid]} for "
                    f"{c.column.canonical_name!r}"
                )
        self._conversions = tuple(conversions)
        self._positions = dict(positions)
        self.stats = ConversionStats()

    @property
    def conversions(self) -> tuple[ColumnConversion, ...]:
        return self._conversions

    @property
    def unestablished_date_columns(self) -> tuple[str, ...]:
        """Columns whose date form is not yet verified.

        Exposed so a caller can refuse an import up front rather than
        discover it one quarantine at a time.
        """
        return tuple(
            c.column.canonical_name
            for c in self._conversions
            if not c.date_parsing_established
        )

    def convert_row(
        self, cells: Sequence[str], *, source_line: int = 0
    ) -> ConvertedRow:
        values: list[ConvertedValue] = []
        for conv in self._conversions:
            bid = conv.column.business_column_id
            pos = self._positions[bid]
            if pos >= len(cells):
                # A short row: C3 pads and reports, but a row shorter
                # than a mapped position is recorded as absent-because-
                # missing rather than as an empty value.
                cv = ConvertedValue(
                    business_column_id=bid,
                    canonical_name=conv.column.canonical_name,
                    source_position=pos,
                    raw="",
                    status=ValueStatus.ABSENT,
                    absence=AbsenceKind.COLUMN_NOT_PRESENT,
                    detail=(
                        f"row has {len(cells)} cells; position {pos} "
                        f"not present"
                    ),
                )
            else:
                cv = convert_value(
                    cells[pos], conv, source_position=pos
                )
            values.append(cv)
            self.stats.record(cv)
        self.stats.rows += 1
        return ConvertedRow(
            values=tuple(values), source_line=source_line
        )

    def convert_rows(
        self, rows: Iterable[Sequence[str]]
    ) -> Iterable[ConvertedRow]:
        """Stream rows. A generator, so memory stays flat (C3 measured
        0.19 MiB peak on a 890 MiB file; materialising here would throw
        that away)."""
        for n, cells in enumerate(rows, start=1):
            yield self.convert_row(cells, source_line=n)
