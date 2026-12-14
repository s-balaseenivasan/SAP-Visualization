"""The registry seed is the single naming authority - so it is validated.

Owner instruction 2026-12-05 section 5: the business schema, API, frontend,
filters, reports and exports must use English business names, and SAP
technical names must not survive as application business dependencies.

These tests execute the project's own validators over EVERY seed row. A new
concept that fails any of them cannot be merged, which is the point: the
naming authority must not be able to authorise a bad name.
"""
from __future__ import annotations

import pytest

from app.columns.registry_seed import (
    BLOCKED_FOR_FBL1N_6400,
    BUSINESS_COLUMNS,
    EXPECTED_SAP_FIELDS,
    SEMANTIC_DOMAIN,
    VENDOR_CODE,
)
from app.columns.validation import (
    SAP_TECHNICAL_FIELD_NAMES,
    detect_semantic_collisions,
    validate_canonical_name,
    validate_name_against_sap_field,
    validate_semantic_explicitness,
)

ALL_IDS = sorted(BUSINESS_COLUMNS)


@pytest.mark.parametrize("cid", ALL_IDS)
class TestEverySeedRowIsValid:
    def test_canonical_name_passes(self, cid):
        col = BUSINESS_COLUMNS[cid]
        assert validate_canonical_name(col.canonical_name) == []

    def test_name_is_not_its_own_sap_field(self, cid):
        """A business name may never equal an SAP technical name."""
        col = BUSINESS_COLUMNS[cid]
        for field in EXPECTED_SAP_FIELDS.get(cid, ()):
            assert validate_name_against_sap_field(
                col.canonical_name, field
            ) == []

    def test_name_is_not_on_the_sap_blocklist(self, cid):
        """Q17 at the registry boundary, case-insensitively."""
        name = BUSINESS_COLUMNS[cid].canonical_name
        assert name.strip().lower() not in SAP_TECHNICAL_FIELD_NAMES

    def test_semantics_are_explicit(self, cid):
        col = BUSINESS_COLUMNS[cid]
        assert validate_semantic_explicitness(
            canonical_name=col.canonical_name,
            semantic_domain=SEMANTIC_DOMAIN[cid],
            currency_column=col.currency_basis_column,
            unit_column=col.quantity_basis_column,
        ) == []

    def test_has_a_semantic_domain(self, cid):
        """An unclassified concept would skip explicitness validation."""
        assert cid in SEMANTIC_DOMAIN


class TestRegistryIntegrity:
    def test_ids_are_internally_consistent(self):
        for cid, col in BUSINESS_COLUMNS.items():
            assert col.business_column_id == cid

    def test_canonical_names_are_unique_case_insensitively(self):
        names = [c.canonical_name.lower() for c in BUSINESS_COLUMNS.values()]
        assert len(names) == len(set(names))

    def test_no_semantic_collisions(self):
        rows = [
            (c.canonical_name, SEMANTIC_DOMAIN[cid], c.data_type)
            for cid, c in BUSINESS_COLUMNS.items()
        ]
        assert detect_semantic_collisions(rows) == []

    def test_every_amount_references_its_currency_column(self):
        """An amount without its currency is a correctness defect."""
        names = {c.canonical_name for c in BUSINESS_COLUMNS.values()}
        for cid, col in BUSINESS_COLUMNS.items():
            if SEMANTIC_DOMAIN[cid] != "amount":
                continue
            assert col.currency_basis_column is not None
            # and the referenced column must actually exist
            assert col.currency_basis_column in names

    def test_amounts_do_not_share_one_name_across_currency_bases(self):
        """`DMSHB` and `WRSHB` are different financial meanings (R-68).
        They must never collapse onto one concept."""
        amounts = {
            BUSINESS_COLUMNS[cid].canonical_name
            for cid, d in SEMANTIC_DOMAIN.items()
            if d == "amount"
        }
        assert len(amounts) >= 2
        assert "amount" not in amounts


class TestQ20ContainmentIsDataNotCode:
    def test_vendor_concept_exists_but_is_blocked_for_fbl1n(self):
        """`vendor_code` is owner-approved as a CONCEPT, while the FBL1N
        SOURCE mapping stays unresolved (Q20). Both facts must hold."""
        assert VENDOR_CODE in BUSINESS_COLUMNS
        assert BUSINESS_COLUMNS[VENDOR_CODE].canonical_name == "vendor_code"
        assert VENDOR_CODE in BLOCKED_FOR_FBL1N_6400

    def test_the_block_is_a_set_every_consumer_can_read(self):
        """Kept as data, not as a condition inside one handler, so a new
        consumer cannot forget it."""
        assert isinstance(BLOCKED_FOR_FBL1N_6400, frozenset)
        assert BLOCKED_FOR_FBL1N_6400


class TestDocumentUniversesAreNotMerged:
    """One ALV label, two document universes - must stay two concepts.

    Measured 2026-12-05: KE5Z_6400's own column map
    (`work/columns.tsv`) labels `DOCNR` 'Document Number', and the
    delivered KE5Z_1885 CSV carries a 'Document Number' column at
    position 12. FBL1N labels `BELNR` 'Document Number' too.

    `BELNR` (FI) and `DOCNR` (EC-PCA) have different number ranges and
    belong to different document universes. A single `document_number`
    concept would imply they are joinable
    (`docs/architecture/column-matching-engine-plan.md` 2.1), which is a
    correctness defect, not a cosmetic one: a report could join an FI
    document to an unrelated profit-centre document with the same number.
    """

    def test_fi_and_ecpca_documents_are_separate_concepts(self):
        from app.columns.registry_seed import (
            ACCOUNTING_DOCUMENT_NUMBER,
            PROFIT_CENTER_DOCUMENT_NUMBER,
        )
        assert ACCOUNTING_DOCUMENT_NUMBER != PROFIT_CENTER_DOCUMENT_NUMBER
        a = BUSINESS_COLUMNS[ACCOUNTING_DOCUMENT_NUMBER]
        b = BUSINESS_COLUMNS[PROFIT_CENTER_DOCUMENT_NUMBER]
        assert a.canonical_name != b.canonical_name
        assert EXPECTED_SAP_FIELDS[ACCOUNTING_DOCUMENT_NUMBER] == ("BELNR",)
        assert EXPECTED_SAP_FIELDS[PROFIT_CENTER_DOCUMENT_NUMBER] == ("DOCNR",)

    def test_no_bare_document_number_concept_exists(self):
        """The ambiguous name itself must not come back."""
        names = {c.canonical_name for c in BUSINESS_COLUMNS.values()}
        assert "document_number" not in names

    def test_each_document_concept_names_exactly_one_sap_field(self):
        """`fiscal_year` legitimately spans GJAHR and RYEAR because their
        equivalence is verified. The document concepts must not: that is
        the distinction this test protects."""
        from app.columns.registry_seed import (
            ACCOUNTING_DOCUMENT_NUMBER,
            PROFIT_CENTER_DOCUMENT_NUMBER,
        )
        for cid in (ACCOUNTING_DOCUMENT_NUMBER, PROFIT_CENTER_DOCUMENT_NUMBER):
            assert len(EXPECTED_SAP_FIELDS[cid]) == 1


class TestQ27PurchaseOrderDateStaysUnbound:
    """Naming approved; source mapping and semantics still PENDING.

    Measured 2026-12-05 over all 1,198,981 ME2N_6400 rows: the label
    'Document Date' appears at positions 9 (`BLDAT`) and 30 (`BEDAT`),
    both populated in every row and EQUAL in every row.

    Equality is not equivalence - the same rule that keeps
    `LIFNR`/`U_LIFNR` pending. So the concept exists and is named, but no
    real ME2N column may bind to it, and it must never collapse into
    `document_date`.
    """

    def test_purchase_order_date_is_distinct_from_document_date(self):
        from app.columns.registry_seed import DOCUMENT_DATE, PURCHASE_ORDER_DATE
        assert DOCUMENT_DATE != PURCHASE_ORDER_DATE
        assert (BUSINESS_COLUMNS[DOCUMENT_DATE].canonical_name
                != BUSINESS_COLUMNS[PURCHASE_ORDER_DATE].canonical_name)

    def test_no_synthetic_mapping_binds_purchase_order_date(self):
        """The synthetic FBL1N slice must not carry it: FBL1N has no
        purchasing document date, and binding it would fabricate a
        mapping that no evidence supports."""
        from app.columns.registry_seed import (
            PURCHASE_ORDER_DATE,
            SYNTHETIC_MAPPINGS,
        )
        bound = {m.business_column_id for m in SYNTHETIC_MAPPINGS}
        assert PURCHASE_ORDER_DATE not in bound
