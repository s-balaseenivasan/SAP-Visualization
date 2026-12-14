"""Q17 on EVERY application-facing surface, not just the one we remembered.

Owner instruction 2026-12-05 §3. The motivating measurement: a mutation
making the contract layer emit `BLART` as a display label left all 1,412
backend tests passing, because enforcement covered `canonical_name` and
nothing else. One guarded path plus one unguarded path is the same as no
guard.

These tests check the checker itself. The surface-by-surface mutation
proofs - showing that a technical name injected into each real output
path is actually detected - are in
`tests/unit/test_naming_mutation_paths.py`.
"""
from __future__ import annotations

import pytest

from app.columns.conformance import (
    SURFACES,
    Violation,
    check_many,
    check_name,
    normalise,
    registry_vocabulary,
)
from app.columns.registry_seed import synthetic_resolver
from app.columns.validation import SAP_TECHNICAL_FIELD_NAMES

RESOLVER = synthetic_resolver()
NAMES, LABELS = registry_vocabulary(RESOLVER)


def _check(value: str, surface: str = "display_label") -> Violation | None:
    return check_name(
        value, surface=surface, approved_names=NAMES, approved_labels=LABELS
    )


class TestTheRegistryIsTheAuthority:
    def test_the_vocabulary_is_not_empty(self) -> None:
        """Guards the guard: empty sets would make every check vacuous."""
        assert len(NAMES) > 10
        assert len(LABELS) > 10

    def test_an_approved_canonical_name_passes(self) -> None:
        assert _check("company_code", "canonical_name") is None

    def test_an_approved_display_label_passes(self) -> None:
        assert _check("Company Code", "display_label") is None

    def test_an_invented_name_is_rejected_even_though_it_is_english(
        self,
    ) -> None:
        """§3: reject unapproved or substituted metadata.

        "Vendor Account Number" is perfectly good English and is NOT
        approved, so it fails. The registry decides, not plausibility.
        """
        violation = _check("Vendor Account Number", "table_header")
        assert violation is not None
        assert "not an approved name or label" in violation.reason

    def test_the_vocabulary_comes_from_the_resolver_not_a_constant(
        self,
    ) -> None:
        """A hard-coded copy would be the forbidden second dictionary."""
        concepts = RESOLVER.all_concepts()
        assert {c.canonical_name for c in concepts} == set(NAMES)
        assert {c.display_label for c in concepts} == set(LABELS)


class TestKnownSapNamesAreRejectedOnEverySurface:
    @pytest.mark.parametrize("surface", SURFACES)
    def test_a_blocklisted_name_fails_on_each_surface(
        self, surface: str
    ) -> None:
        """Enumerated over SURFACES so a new surface cannot be added
        without this test covering it."""
        violation = _check("BLART", surface)
        assert violation is not None
        assert violation.surface == surface

    @pytest.mark.parametrize(
        "name", ["BUKRS", "BELNR", "LIFNR", "KOSTL", "WERKS", "BUDAT", "HKONT"]
    )
    def test_the_owner_prescribed_names_are_all_rejected(
        self, name: str
    ) -> None:
        assert _check(name, "table_header") is not None

    def test_lowercase_is_caught_too(self) -> None:
        assert _check("blart", "api_field") is not None

    def test_a_u_prefixed_name_is_caught(self) -> None:
        """`U_` proves nothing about provenance, but `U_LIFNR` is still
        an SAP name reaching a surface."""
        assert _check("U_LIFNR", "api_field") is not None


class TestEvasions:
    """A check that only compares raw strings misses most of these."""

    @pytest.mark.parametrize(
        "evasion", ["B L A R T", "(BLART)", "BLART:", "- BUKRS", "blart.", " BLART "]
    )
    def test_punctuation_and_spacing_do_not_hide_a_technical_name(
        self, evasion: str
    ) -> None:
        assert _check(evasion, "excel_header") is not None

    def test_normalise_reduces_to_the_comparable_token(self) -> None:
        assert normalise("B L A R T") == "blart"
        assert normalise("(BLART)") == "blart"
        assert normalise("Company Code") == "companycode"


class TestTheShapeHeuristicBacksUpTheBlocklist:
    """§3: do not rely solely on SAP_TECHNICAL_FIELD_NAMES.

    That set holds 119 names; this archive has 1,105 distinct SAP fields
    and every customer adds more. The shape check catches an unlisted
    one with a useful message.
    """

    def test_an_unlisted_sap_shaped_name_is_rejected(self) -> None:
        assert "zzcust" not in SAP_TECHNICAL_FIELD_NAMES
        violation = _check("ZZCUST", "table_header")
        assert violation is not None

    def test_a_legitimate_multiword_label_is_not_mistaken_for_one(
        self,
    ) -> None:
        assert _check("Posting Date", "table_header") is None

    def test_a_currency_code_is_not_mistaken_for_a_field_name(self) -> None:
        """`INR` is all-caps and three letters, and is legitimate."""
        violation = check_name("INR", surface="table_header")
        assert violation is None, "ISO 4217 codes must survive the heuristic"


class TestDiagnosticsAreActionable:
    def test_the_violation_names_the_surface_and_the_value(self) -> None:
        violation = _check("BLART", "csv_header")
        assert violation is not None
        assert violation.surface == "csv_header"
        assert violation.value == "BLART"
        assert "Q17" in violation.reason

    def test_check_many_reports_every_violation_not_just_the_first(
        self,
    ) -> None:
        """Fixing one name, the caller wants to know about the other three."""
        violations = check_many(
            {"col1": "BUKRS", "col2": "Company Code", "col3": "BELNR",
             "col4": "LIFNR"},
            surface="api_field", approved_names=NAMES, approved_labels=LABELS,
        )
        assert len(violations) == 3
        assert {v.context for v in violations} == {"col1", "col3", "col4"}

    def test_an_unknown_surface_is_a_programming_error(self) -> None:
        with pytest.raises(ValueError, match="unknown surface"):
            check_name("x", surface="not_a_surface")


class TestEmptyAndDegenerateNames:
    def test_an_empty_name_is_a_violation(self) -> None:
        violation = _check("", "table_header")
        assert violation is not None
        assert "empty" in violation.reason

    def test_a_whitespace_only_name_is_a_violation(self) -> None:
        assert _check("   ", "table_header") is not None

    def test_a_punctuation_only_name_is_a_violation(self) -> None:
        assert _check("---", "table_header") is not None
