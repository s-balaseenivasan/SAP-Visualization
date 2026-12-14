"""Wave C2: verify a delivered file against its registered schema.

How this differs from `app.columns.layout_validation`
-----------------------------------------------------
That module answers a different question and must not be duplicated: it
decides what a COLUMN MAP licenses for an extract (R-67 - positional
transfer only for a `POSITION_VERIFIED` map, verified per extraction run).
Its verdicts are about map-vs-extract.

C2 answers: **does the file on disk still match the layout we approved?**
A dataset can pass that check and still have no approved mappings, and it
can have a `POSITION_VERIFIED` map and a layout that has since changed.
Both checks are needed, and this module calls into that one rather than
reimplementing its judgement.

The owner's §5 list, and where each item is handled
---------------------------------------------------
| required check | here |
|---|---|
| actual header positions | `observed.headers`, compared positionally |
| header count | `COLUMN_COUNT_MISMATCH` |
| duplicate and blank headers | `duplicate_headers()` / `blank_header_positions()`, reported not failed |
| technical field identity where available | `HeaderConvention` classification |
| column-definition Excel files | caller supplies `MapEntry` tuples to `layout_validation` |
| source schema version | `schema_version` recorded in every result |
| business meaning | **NOT here** - the registry owns it |
| data type | **NOT here** - C4 |
| layout fingerprint | `fingerprint()` |
| mapping approval | **NOT here** - the registry owns it |

The two prohibitions that shape the code:

    "Do not assume that different extraction-tool versions generate
     identical layouts."
    "Do not transfer column positions across incompatible source
     layouts."

So the fingerprint is computed over the **normalised header sequence**,
and a mismatch is `FAIL_CLOSED` - never "probably fine". The measured
KE5Z case is why: two files with the SAME column count (98) and the same
header row still differed in content because a different parser version
wrote them. A count check alone would have passed both.
"""
from __future__ import annotations

import hashlib
import unicodedata
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from app.importer.registration import SourceSchema


class HeaderConvention(str, Enum):
    """What a delivered header row actually carries.

    `LABEL_ONLY` is why Q20 exists: FBL1N_6400's extract has no technical
    names, so three distinct SAP fields collapse onto one shared label
    each and no amount of inspection of that file alone can separate them.
    """

    #: Business labels only, no SAP field names. Q20's situation.
    LABEL_ONLY = "LABEL_ONLY"
    #: Bare SAP technical names.
    BARE_TECH = "BARE_TECH"
    #: Both, e.g. "Vendor (LIFNR)". FBL1N_1885's situation.
    LABEL_AND_TECH = "LABEL_AND_TECH"
    #: Some of each across columns.
    MIXED = "MIXED"
    #: No header row, or it could not be read.
    UNKNOWN = "UNKNOWN"


class LayoutStatus(str, Enum):
    """The outcome of a C2 verification."""

    #: Delivered headers match the approved schema exactly, in order.
    VERIFIED = "VERIFIED"
    #: A difference was found. The dataset must not be imported.
    FAIL_CLOSED = "FAIL_CLOSED"
    #: No approved schema to compare against.
    NO_SCHEMA = "NO_SCHEMA"
    #: The file's header could not be read.
    UNREADABLE = "UNREADABLE"


class LayoutFinding(str, Enum):
    """One specific difference or observation.

    Separated from `LayoutStatus` because several findings can coexist,
    and because some are observations that do NOT fail the check:
    duplicate and blank headers are measured facts about this archive
    (ME2N_6400 has 14 duplicate-label groups; SAP inserts blank-headed
    columns when a TAB splits a field) and failing on them would block
    datasets that are correctly delivered.
    """

    COLUMN_COUNT_MISMATCH = "COLUMN_COUNT_MISMATCH"
    HEADER_TEXT_MISMATCH = "HEADER_TEXT_MISMATCH"
    HEADER_ORDER_MISMATCH = "HEADER_ORDER_MISMATCH"
    FINGERPRINT_MISMATCH = "FINGERPRINT_MISMATCH"
    SCHEMA_HAS_NO_FINGERPRINT = "SCHEMA_HAS_NO_FINGERPRINT"
    #: Observations, not failures.
    DUPLICATE_HEADERS_PRESENT = "DUPLICATE_HEADERS_PRESENT"
    BLANK_HEADERS_PRESENT = "BLANK_HEADERS_PRESENT"
    NO_TECHNICAL_FIELD_NAMES = "NO_TECHNICAL_FIELD_NAMES"
    BYTE_ORDER_MARK_IN_HEADER = "BYTE_ORDER_MARK_IN_HEADER"


#: Findings that are observations rather than failures. A caller must be
#: able to tell "this layout has duplicate labels, as expected" from
#: "this layout is not the one we approved".
NON_FATAL_FINDINGS: frozenset[LayoutFinding] = frozenset({
    LayoutFinding.DUPLICATE_HEADERS_PRESENT,
    LayoutFinding.BLANK_HEADERS_PRESENT,
    LayoutFinding.NO_TECHNICAL_FIELD_NAMES,
    LayoutFinding.BYTE_ORDER_MARK_IN_HEADER,
})


def normalise_header(text: str) -> str:
    """Canonical form of one header cell, for comparison only.

    Deliberately conservative. It folds case, collapses internal
    whitespace and applies NFKC so a non-breaking space or a full-width
    character cannot read as a different column. It does NOT strip
    punctuation or SAP decorations: `Document Date` and `Document Date
    (BEDAT)` are different headers carrying different evidence, and
    treating them as equal is how the Q27 confusion would be baked in.

    The normalised form is never stored as a column name - it exists to
    compare two header rows.

    IT STRIPS A LEADING BOM, and that is not cosmetic. MEASURED
    2026-12-05 on the real archive:

        FBL1N_6400_....csv   ef bb bf 43 6f 6d   -> BOM present
        ME2N_6400_....csv    ef bb bf 52 65 6c   -> BOM present
        job1021_MB51.txt     50 6c 61 6e 74 09   -> NO BOM

    So the BOM varies PER FILE, exactly as the date formats do. Left in,
    FBL1N's first column is named `﻿Company Code`, which never
    matches `Company Code` - and that column carries COMPANY IDENTITY,
    the basis of authorization under Q3. The failure would be silent: a
    column that simply never resolves.

    `﻿` is `ZERO WIDTH NO-BREAK SPACE`, which NFKC does not remove
    and `str.split()` does not treat as whitespace, so it has to be
    handled explicitly.
    """
    folded = unicodedata.normalize("NFKC", text)
    folded = folded.lstrip("﻿")
    return " ".join(folded.split()).casefold()


def fingerprint(headers: tuple[str, ...]) -> str:
    """A stable digest of a header sequence.

    Over the NORMALISED sequence, so trivial whitespace differences do
    not raise a false alarm, and positional, so a reordering is caught.

    This is the check that distinguishes layouts a column count cannot:
    the measured KE5Z pair has 98 columns in both members. A fingerprint
    over the header row is also, by itself, NOT proof the data matches -
    those two files have identical headers and different content. C2
    verifies the layout; reconciliation (D3) verifies the data.
    """
    joined = "\u001f".join(normalise_header(h) for h in headers)
    digest = hashlib.sha256(joined.encode("utf-8")).hexdigest()
    return f"sha256:{digest}"


def classify_convention(
    headers: tuple[str, ...],
    *,
    known_technical_names: frozenset[str] = frozenset(),
) -> HeaderConvention:
    """Classify what the header row carries.

    `known_technical_names` must be supplied by the caller from real
    evidence (a column-definition file, the extraction tool's field
    definitions). This function does NOT guess that an all-caps token is
    an SAP field: CLAUDE.md is explicit that nothing may be inferred from
    a name's shape, and `U_`-prefix reasoning has already been proven
    unreliable.
    """
    if not headers:
        return HeaderConvention.UNKNOWN
    if not known_technical_names:
        return HeaderConvention.LABEL_ONLY

    upper = {n.upper() for n in known_technical_names}
    tech = 0
    both = 0
    for h in headers:
        stripped = h.strip().upper()
        if not stripped:
            continue
        exact = stripped in upper
        contains = any(f"({n})" in stripped for n in upper)
        if exact and not contains:
            tech += 1
        elif contains:
            both += 1

    labelled = len([h for h in headers if h.strip()]) - tech - both
    if both and not tech:
        return HeaderConvention.LABEL_AND_TECH
    if tech and not both and not labelled:
        return HeaderConvention.BARE_TECH
    if tech or both:
        return HeaderConvention.MIXED
    return HeaderConvention.LABEL_ONLY


@dataclass(frozen=True)
class ObservedLayout:
    """What was actually read from the delivered file's header row."""

    relative_path: str
    headers: tuple[str, ...]
    #: True when the row was read from the file rather than assumed.
    header_read: bool = True

    @property
    def column_count(self) -> int:
        return len(self.headers)

    @property
    def layout_fingerprint(self) -> str:
        return fingerprint(self.headers)

    def duplicate_headers(self) -> dict[str, tuple[int, ...]]:
        seen: dict[str, list[int]] = {}
        for i, h in enumerate(self.headers):
            seen.setdefault(normalise_header(h), []).append(i)
        return {h: tuple(v) for h, v in seen.items() if len(v) > 1}

    def blank_header_positions(self) -> tuple[int, ...]:
        return tuple(i for i, h in enumerate(self.headers) if not h.strip())

    def bom_header_positions(self) -> tuple[int, ...]:
        """Positions whose RAW header still carries a BOM.

        Reported rather than silently absorbed. Comparison tolerates it
        (see `normalise_header`), but a BOM must never reach a stored
        column name, so onboarding has to see that the raw header carries
        one. Measured: present in the archive's `.csv` deliverables and
        absent from its `.txt` ones.
        """
        return tuple(
            i for i, h in enumerate(self.headers) if "﻿" in h
        )


@dataclass(frozen=True)
class LayoutVerification:
    """The C2 result for one delivered file."""

    relative_path: str
    dataset_id: str
    schema_id: str | None
    schema_version: str | None
    status: LayoutStatus
    findings: tuple[LayoutFinding, ...]
    convention: HeaderConvention
    observed_fingerprint: str | None
    expected_fingerprint: str | None
    observed_column_count: int | None
    expected_column_count: int | None
    duplicate_header_groups: int
    blank_header_positions: tuple[int, ...]
    detail: str
    notes: tuple[str, ...] = field(default=())

    @property
    def verified(self) -> bool:
        return self.status is LayoutStatus.VERIFIED

    @property
    def fatal_findings(self) -> tuple[LayoutFinding, ...]:
        return tuple(f for f in self.findings if f not in NON_FATAL_FINDINGS)

    @property
    def permits_positional_transfer(self) -> bool:
        """Only a VERIFIED layout licenses reading a column by position.

        "Do not transfer column positions across incompatible source
        layouts." Measured: FBL1N_6400 vs FBL1N_1885 agree positionally
        at 1 of 177. Duplicate headers do not revoke the licence - the
        layout is still the approved one - but an unverified layout does.
        """
        return self.status is LayoutStatus.VERIFIED

    def to_row(self) -> dict[str, Any]:
        return {
            "relative_path": self.relative_path,
            "dataset_id": self.dataset_id,
            "schema_id": self.schema_id,
            "schema_version": self.schema_version,
            "status": self.status.value,
            "findings": [f.value for f in self.findings],
            "fatal_findings": [f.value for f in self.fatal_findings],
            "convention": self.convention.value,
            "observed_fingerprint": self.observed_fingerprint,
            "expected_fingerprint": self.expected_fingerprint,
            "observed_column_count": self.observed_column_count,
            "expected_column_count": self.expected_column_count,
            "duplicate_header_groups": self.duplicate_header_groups,
            "blank_header_positions": list(self.blank_header_positions),
            "verified": self.verified,
            "permits_positional_transfer": (
                self.permits_positional_transfer
            ),
            "detail": self.detail,
            "notes": list(self.notes),
        }


def verify_layout(
    *,
    observed: ObservedLayout | None,
    schema: SourceSchema | None,
    dataset_id: str,
    known_technical_names: frozenset[str] = frozenset(),
) -> LayoutVerification:
    """Verify one delivered file against its registered schema.

    Fails closed. §5 and C2 both require it: "Fail closed when the layout
    does not match the approved mapping."
    """
    if observed is None or not observed.header_read:
        return LayoutVerification(
            relative_path=(
                observed.relative_path if observed else "<unknown>"
            ),
            dataset_id=dataset_id,
            schema_id=schema.schema_id if schema else None,
            schema_version=schema.schema_version if schema else None,
            status=LayoutStatus.UNREADABLE,
            findings=(),
            convention=HeaderConvention.UNKNOWN,
            observed_fingerprint=None,
            expected_fingerprint=(
                schema.layout_fingerprint if schema else None
            ),
            observed_column_count=None,
            expected_column_count=schema.column_count if schema else None,
            duplicate_header_groups=0,
            blank_header_positions=(),
            detail=(
                "the delivered file's header row could not be read, so "
                "nothing can be verified against it. The deliverable is "
                "the authority on its own layout; without its header "
                "there is no authority to consult."
            ),
        )

    findings: list[LayoutFinding] = []
    notes: list[str] = []

    dups = observed.duplicate_headers()
    blanks = observed.blank_header_positions()
    if dups:
        findings.append(LayoutFinding.DUPLICATE_HEADERS_PRESENT)
        notes.append(
            f"{len(dups)} duplicate header group(s). Measured and "
            "expected in this archive (ME2N_6400 has 14, `item_category` "
            "three times). Resolvable only with a verified map or "
            "technical names - this is what created Q20."
        )
    if blanks:
        findings.append(LayoutFinding.BLANK_HEADERS_PRESENT)
        notes.append(
            f"{len(blanks)} blank header(s) at {list(blanks)}. SAP "
            "inserts blank-headed columns when a TAB splits a text "
            "field, so these carry data and must not be dropped."
        )

    boms = observed.bom_header_positions()
    if boms:
        findings.append(LayoutFinding.BYTE_ORDER_MARK_IN_HEADER)
        notes.append(
            f"{len(boms)} header(s) at {list(boms)} carry a UTF-8 BOM. "
            "Measured: present in this archive's .csv deliverables, "
            "absent from its .txt ones, so it varies per file. It must be "
            "stripped before a column name is stored - otherwise FBL1N's "
            "first column is named '﻿Company Code', never matches "
            "'Company Code', and the column carrying COMPANY IDENTITY "
            "silently fails to resolve."
        )

    convention = classify_convention(
        observed.headers, known_technical_names=known_technical_names
    )
    if convention is HeaderConvention.LABEL_ONLY:
        findings.append(LayoutFinding.NO_TECHNICAL_FIELD_NAMES)
        notes.append(
            "LABEL_ONLY: the delivered header carries no SAP technical "
            "names, so two distinct source fields sharing a label cannot "
            "be told apart from this file alone."
        )

    if schema is None:
        return LayoutVerification(
            relative_path=observed.relative_path,
            dataset_id=dataset_id,
            schema_id=None, schema_version=None,
            status=LayoutStatus.NO_SCHEMA,
            findings=tuple(findings),
            convention=convention,
            observed_fingerprint=observed.layout_fingerprint,
            expected_fingerprint=None,
            observed_column_count=observed.column_count,
            expected_column_count=None,
            duplicate_header_groups=len(dups),
            blank_header_positions=blanks,
            detail=(
                "no approved source schema is registered for this "
                "dataset, so there is nothing to verify against. The "
                "observed fingerprint is recorded as a candidate "
                "baseline; recording it is not approving it."
            ),
            notes=tuple(notes),
        )

    if schema.layout_fingerprint is None:
        findings.append(LayoutFinding.SCHEMA_HAS_NO_FINGERPRINT)

    if observed.column_count != schema.column_count:
        findings.append(LayoutFinding.COLUMN_COUNT_MISMATCH)
        notes.append(
            f"observed {observed.column_count} columns, schema declares "
            f"{schema.column_count}. Measured precedent: FBL1N_1885's "
            "columns.tsv describes 177 while its deliverable has 182."
        )

    if schema.headers:
        obs_norm = tuple(normalise_header(h) for h in observed.headers)
        exp_norm = tuple(normalise_header(h) for h in schema.headers)
        if obs_norm != exp_norm:
            if sorted(obs_norm) == sorted(exp_norm):
                findings.append(LayoutFinding.HEADER_ORDER_MISMATCH)
                notes.append(
                    "the same headers appear in a DIFFERENT ORDER. Every "
                    "position-based read would take the wrong column, "
                    "while a column-count check would pass."
                )
            else:
                findings.append(LayoutFinding.HEADER_TEXT_MISMATCH)
                only_obs = sorted(set(obs_norm) - set(exp_norm))[:5]
                only_exp = sorted(set(exp_norm) - set(obs_norm))[:5]
                notes.append(
                    f"headers differ. Only in file: {only_obs}. "
                    f"Only in schema: {only_exp}."
                )

    expected_fp = schema.layout_fingerprint
    observed_fp = observed.layout_fingerprint
    if expected_fp is not None and expected_fp != observed_fp:
        findings.append(LayoutFinding.FINGERPRINT_MISMATCH)
        notes.append(
            "layout fingerprint differs from the approved schema. "
            "Different extraction-tool versions do not necessarily "
            "generate identical layouts, so this is treated as a "
            "different layout, never as a tolerable variation."
        )

    fatal = [f for f in findings if f not in NON_FATAL_FINDINGS]
    if fatal:
        status = LayoutStatus.FAIL_CLOSED
        detail = (
            f"{len(fatal)} fatal finding(s): "
            f"{', '.join(f.value for f in fatal)}. The dataset must not "
            "be imported under this schema. Fail closed."
        )
    else:
        status = LayoutStatus.VERIFIED
        detail = (
            "the delivered header matches the approved schema exactly, "
            "in order. This verifies the LAYOUT only - identical headers "
            "do not prove identical content (the measured KE5Z pair "
            "shares a header row and differs in 88 rows), so "
            "reconciliation remains required."
        )

    return LayoutVerification(
        relative_path=observed.relative_path,
        dataset_id=dataset_id,
        schema_id=schema.schema_id,
        schema_version=schema.schema_version,
        status=status,
        findings=tuple(findings),
        convention=convention,
        observed_fingerprint=observed_fp,
        expected_fingerprint=expected_fp,
        observed_column_count=observed.column_count,
        expected_column_count=schema.column_count,
        duplicate_header_groups=len(dups),
        blank_header_positions=blanks,
        detail=detail,
        notes=tuple(notes),
    )


def candidate_schema(
    observed: ObservedLayout, *, schema_id: str, schema_version: str
) -> SourceSchema:
    """Build a schema FROM an observed layout, for review.

    Used during onboarding to propose a schema, never to approve one.
    `business_column_ids` is all-`None` deliberately: the physical layout
    is observable, the business meaning is not, and filling those in from
    a header would be inventing a mapping.
    """
    return SourceSchema(
        schema_id=schema_id,
        schema_version=schema_version,
        column_count=observed.column_count,
        headers=observed.headers,
        business_column_ids=tuple(None for _ in observed.headers),
        layout_fingerprint=observed.layout_fingerprint,
    )
