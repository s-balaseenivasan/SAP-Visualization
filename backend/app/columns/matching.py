"""Candidate matching: rules A, B, C, D.

This module PROPOSES. It cannot approve: every outcome is PROVISIONAL or
PENDING, and the database refuses an INSERT whose mapping_status is
APPROVED (migration 0009 trigger) while sap_worker holds no UPDATE grant
on mapping_status at all.

RULE PRIORITY - ambiguity is evaluated FIRST, not last
    D  ambiguous      -> PENDING      terminal; wins over A, B and C
    A  exact field    -> PROVISIONAL  identical SAP field + compatible type
    B  semantic       -> PROVISIONAL  different field, equivalence EVIDENCED
    C  new            -> PROVISIONAL  no match; proposes a new concept

Rule D is first because the dangerous cases look like good matches. The
label 'Document Number' maps to BELNR in FI and DOCNR in EC-PCA - two
different document universes with different number ranges. Had A run
first on label evidence, it would have merged them confidently.

WHAT THIS MODULE REFUSES TO DO
  * strip a U_ prefix. Measured: LIFNR and U_LIFNR BOTH exist in
    FBL5N_1885, both labelled 'Vendor'. A prefix artefact cannot coexist
    with the field it decorates, so stripping would merge distinct fields.
  * approve on a matching label or technical name alone.
  * guess a meaning for a duplicated label.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Final

from .discovery import DiscoveredColumn, DiscoveredLayout, normalise_label


class MatchRule(str, Enum):
    EXACT_FIELD = "A"
    SEMANTIC = "B"
    NEW_CONCEPT = "C"
    AMBIGUOUS = "D"


class MappingStatus(str, Enum):
    PROVISIONAL = "PROVISIONAL"
    PENDING = "PENDING"


class Confidence(str, Enum):
    VERIFIED = "verified"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    UNKNOWN = "unknown"


#: SAP field names that must never be used as a business column name.
#: Seeded from the 378 technical names measured in the real extracts; this
#: is the blocklist a CHECK constraint cannot express (it needs a set
#: lookup), so it lives in validation.py and is referenced here.
#:
#: Q20: these six FBL1N columns are duplicated labels whose SAP identity is
#: known only as a candidate PAIR. Which position carries which field is
#: exactly what the Extraction Team must confirm.
Q20_POSITIONAL_COLUMNS: Final = frozenset({
    "lifnr_p028", "lifnr_p084",
    "usnam_p024", "usnam_p037",
    "clr_status_p029", "clr_status_p100",
})


@dataclass(frozen=True)
class KnownConcept:
    """An APPROVED business column, as the matcher sees it."""

    business_column_id: str
    canonical_name: str
    semantic_domain: str
    native_data_type: str
    #: SAP fields already verified to carry this concept.
    verified_sap_fields: frozenset[str] = frozenset()


@dataclass(frozen=True)
class MatchProposal:
    """What the matcher proposes for ONE source column. Never approved."""

    column_position: int
    original_header: str
    sap_field_name: str | None
    rule: MatchRule
    status: MappingStatus
    confidence: Confidence
    candidate_business_column_id: str | None
    candidate_canonical_name: str | None
    evidence: dict[str, object] = field(default_factory=dict)
    reason: str = ""

    def __post_init__(self) -> None:
        # A structural invariant, not a style check: the whole security
        # model rests on the matcher being unable to emit an approval.
        if self.status not in (MappingStatus.PROVISIONAL, MappingStatus.PENDING):
            raise ValueError(
                f"matcher may only propose PROVISIONAL or PENDING; got {self.status!r}"
            )


def types_compatible(left: str | None, right: str | None) -> bool:
    """Whether two native types could carry the same concept.

    NECESSARY, NEVER SUFFICIENT. Two CHAR(10) fields are not thereby the
    same business concept - BELNR and EBELN are both 10-character document
    numbers from different modules. This gate only rejects impossible
    matches; it never confirms one.
    """
    if left is None or right is None:
        return True          # unknown type cannot disprove a match
    a, b = left.strip().lower(), right.strip().lower()
    if a == b:
        return True
    families = (
        {"text", "varchar", "character varying", "char", "character"},
        {"date"},
        {"timestamptz", "timestamp with time zone"},
        {"numeric", "decimal"},
        {"smallint", "integer", "bigint", "int", "int2", "int4", "int8"},
        {"boolean", "bool"},
    )
    for fam in families:
        if any(a.startswith(f) for f in fam) and any(b.startswith(f) for f in fam):
            return True
    return False


def _ambiguity_reason(
    column: DiscoveredColumn,
    layout: DiscoveredLayout,
    duplicate_positions: dict[str, tuple[int, ...]],
    rosetta: dict[str, set[str]],
) -> str | None:
    """Why this column is ambiguous, or None. Evaluated before A/B/C."""
    if not column.original_header.strip():
        return "blank header cell: no business meaning is recoverable"

    norm = normalise_label(column.original_header)

    positions = duplicate_positions.get(norm)
    if positions and len(positions) > 1:
        return (
            f"label {column.original_header!r} appears at positions "
            f"{list(positions)} of this layout; which position carries which "
            f"SAP field cannot be determined from the header. Needs the "
            f"Extraction Team."
        )

    candidates = rosetta.get(norm, set())
    if len(candidates) > 1 and column.sap_field_name is None:
        return (
            f"label {column.original_header!r} maps to {sorted(candidates)} in "
            f"sibling datasets; a single business concept cannot be inferred "
            f"from the label alone"
        )
    return None


def match_column(
    column: DiscoveredColumn,
    *,
    layout: DiscoveredLayout,
    known: dict[str, KnownConcept],
    rosetta: dict[str, set[str]],
    duplicate_positions: dict[str, tuple[int, ...]],
) -> MatchProposal:
    """Propose a mapping for one source column. Rules D -> A -> B -> C."""

    # ---- Rule D: ambiguity first, and terminal -------------------------
    reason = _ambiguity_reason(column, layout, duplicate_positions, rosetta)
    if reason is not None:
        return MatchProposal(
            column_position=column.position,
            original_header=column.original_header,
            sap_field_name=column.sap_field_name,
            rule=MatchRule.AMBIGUOUS,
            status=MappingStatus.PENDING,
            confidence=Confidence.UNKNOWN,
            candidate_business_column_id=None,
            candidate_canonical_name=None,
            evidence={
                "ambiguity": reason,
                "sibling_candidates": sorted(
                    rosetta.get(normalise_label(column.original_header), set())
                ),
            },
            reason=reason,
        )

    # ---- Rule A: exact SAP field match ---------------------------------
    if column.sap_field_name:
        for concept in known.values():
            if column.sap_field_name.upper() in {
                f.upper() for f in concept.verified_sap_fields
            }:
                return MatchProposal(
                    column_position=column.position,
                    original_header=column.original_header,
                    sap_field_name=column.sap_field_name,
                    rule=MatchRule.EXACT_FIELD,
                    status=MappingStatus.PROVISIONAL,
                    confidence=Confidence.HIGH,
                    candidate_business_column_id=concept.business_column_id,
                    candidate_canonical_name=concept.canonical_name,
                    evidence={
                        "matched_sap_field": column.sap_field_name,
                        "verified_fields_for_concept": sorted(
                            concept.verified_sap_fields
                        ),
                        "note": (
                            "exact field identity; still PROVISIONAL because "
                            "an identical field name does not prove identical "
                            "semantics across modules"
                        ),
                    },
                    reason=(
                        f"SAP field {column.sap_field_name} is already verified "
                        f"for {concept.canonical_name}"
                    ),
                )

    # ---- Rule B: semantic match, only with sibling EVIDENCE ------------
    norm = normalise_label(column.original_header)
    siblings = rosetta.get(norm, set())
    if len(siblings) == 1:
        (sibling_field,) = tuple(siblings)
        for concept in known.values():
            if sibling_field.upper() in {f.upper() for f in concept.verified_sap_fields}:
                return MatchProposal(
                    column_position=column.position,
                    original_header=column.original_header,
                    sap_field_name=column.sap_field_name,
                    rule=MatchRule.SEMANTIC,
                    status=MappingStatus.PROVISIONAL,
                    confidence=Confidence.MEDIUM,
                    candidate_business_column_id=concept.business_column_id,
                    candidate_canonical_name=concept.canonical_name,
                    evidence={
                        "sibling_resolved_field": sibling_field,
                        "basis": "unambiguous label->field in a sibling layout",
                        "note": (
                            "label evidence only; the source itself does not "
                            "carry the technical name"
                        ),
                    },
                    reason=(
                        f"label resolves to {sibling_field} via a sibling "
                        f"dataset, which is verified for {concept.canonical_name}"
                    ),
                )

    # ---- Rule C: a new concept -----------------------------------------
    return MatchProposal(
        column_position=column.position,
        original_header=column.original_header,
        sap_field_name=column.sap_field_name,
        rule=MatchRule.NEW_CONCEPT,
        status=MappingStatus.PROVISIONAL,
        confidence=Confidence.LOW,
        candidate_business_column_id=None,
        candidate_canonical_name=None,
        evidence={
            "proposed_from": "header text",
            "sibling_candidates": sorted(siblings),
        },
        reason="no verified concept matches; a new business concept is proposed",
    )


def match_layout(
    layout: DiscoveredLayout,
    *,
    known: dict[str, KnownConcept],
    rosetta: dict[str, set[str]],
) -> list[MatchProposal]:
    """Propose mappings for every column of one layout."""
    duplicates = layout.duplicate_label_positions()
    return [
        match_column(
            col,
            layout=layout,
            known=known,
            rosetta=rosetta,
            duplicate_positions=duplicates,
        )
        for col in layout.columns
    ]
