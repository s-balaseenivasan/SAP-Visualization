"""MB51_6400 and KSB1_1885 are reachable, and their reason was false.

Owner, 2026-12-08: *"wire MB51_6400 and KSB1_1885 properly"*, after
`BLOCKED_REASONS` was found telling users both *"cannot be executed as a
report yet: it has no approved source mapping"* - which production
contradicted, recording `mapping_approved = true` and
`layout_verified = true` for both.

⚠ WHAT I ASSUMED, AND WHAT WAS ACTUALLY MISSING. I expected to need the
three-part COOIS treatment (report module + selection config + classify
branch) and started writing two report modules. Both datasets ALREADY had
a catalogue entry AND a working selection configuration - `ruff` caught
my duplicate `SEED` keys, which is how I found out. The configs resolve
their base date to the SHARED FI `posting_date` concept (registry id
1002), so no per-dataset report module was ever required. The two modules
I wrote had NO CALLER, so they were deleted rather than committed as dead
code.

So ONE branch in `classify` was the whole defect, and the false blocked
reason was a symptom of its absence.
"""
from __future__ import annotations

from datetime import date
from typing import Any, cast

import pytest

from app.contract.catalogue import CATALOGUE
from app.datasets.controlling_sources import EXECUTABLE_CONTROLLING_DATASETS
from app.datasets.execution_class import (
    BLOCKED_REASONS,
    ExecutionClass,
    classify,
)
from app.datasets.material_document_sources import (
    EXECUTABLE_MATERIAL_DOCUMENT_DATASETS,
)
from app.selection import registry as selection_registry


class TestClassifyConsultsEveryImportAllowList:
    """An allow-list its importer honours and `classify` ignores is not a
    control: it gates writing and leaves reading to fall through."""

    def test_the_material_document_list_is_consulted(self) -> None:
        assert "MB51_6400" in EXECUTABLE_MATERIAL_DOCUMENT_DATASETS
        assert classify("MB51_6400") is ExecutionClass.REAL_APPROVED

    def test_the_controlling_list_is_consulted(self) -> None:
        assert "KSB1_1885" in EXECUTABLE_CONTROLLING_DATASETS
        assert classify("KSB1_1885") is ExecutionClass.REAL_APPROVED

    def test_the_other_half_of_each_pair_is_also_reached(self) -> None:
        """Both lists hold two datasets, and the branch serves both.

        `MB51_1885` and `KSB1_6400` were UNCLASSIFIED - two of QG-5's
        loaded-but-unreachable datasets - and are fixed by the same
        branch. Pinned so a narrowing to one company would fail.
        """
        assert classify("MB51_1885") is ExecutionClass.REAL_APPROVED
        assert classify("KSB1_6400") is ExecutionClass.REAL_APPROVED

    def test_an_unlisted_dataset_is_not_approved(self) -> None:
        """The refusing direction: membership is required, not the prefix."""
        assert classify("MB51_9999") is not ExecutionClass.REAL_APPROVED
        assert classify("KSB1_9999") is not ExecutionClass.REAL_APPROVED


class TestTheFalseBlockedReasonsAreGone:
    def test_neither_carries_a_blocked_reason(self) -> None:
        assert "MB51_6400" not in BLOCKED_REASONS
        assert "KSB1_1885" not in BLOCKED_REASONS

    def test_no_approved_dataset_claims_an_unapproved_mapping(self) -> None:
        """The general rule, not just the two instances.

        A dataset in ANY execution allow-list must not also carry a
        blocked reason saying it has no approved mapping - that sentence
        would be false, and `classify`'s branch order would be the only
        thing deciding which answer a user gets.
        """
        from app.datasets.logistics_sources import (
            EXECUTABLE_LOGISTICS_DATASETS,
        )
        from app.datasets.production_order_sources import (
            EXECUTABLE_PRODUCTION_ORDER_DATASETS,
        )
        from app.datasets.purchasing_sources import (
            EXECUTABLE_PURCHASING_DATASETS,
        )
        from app.datasets.real_fi_report import EXECUTABLE_REAL_DATASETS

        approved = (
            set(EXECUTABLE_REAL_DATASETS)
            | set(EXECUTABLE_LOGISTICS_DATASETS)
            | set(EXECUTABLE_PURCHASING_DATASETS)
            | set(EXECUTABLE_PRODUCTION_ORDER_DATASETS)
            | set(EXECUTABLE_MATERIAL_DOCUMENT_DATASETS)
            | set(EXECUTABLE_CONTROLLING_DATASETS)
        )
        wrong = sorted(approved & set(BLOCKED_REASONS))
        assert wrong == [], wrong

    def test_ke5z_has_approved_report_mappings_for_both_companies(self) -> None:
        for dataset in ("KE5Z_1885", "KE5Z_6400"):
            assert dataset not in BLOCKED_REASONS
            assert classify(dataset) is ExecutionClass.REAL_APPROVED


class TestBothAreReachableEndToEnd:
    """Catalogue entry + selection config + execution class, together."""

    def test_each_is_catalogued_and_executable(self) -> None:
        for key, dataset_id in (("MB51@6400", "MB51_6400"),
                                ("MB51@1885", "MB51_1885"),
                                ("KSB1@1885", "KSB1_1885")):
            entry = CATALOGUE[key]
            assert entry.dataset_id == dataset_id
            cfg = selection_registry.get(entry.t_code, entry.dataset_id)
            assert cfg.dataset_id == dataset_id
            assert classify(dataset_id) is ExecutionClass.REAL_APPROVED

    def test_mb51_base_date_resolves_in_the_report_registry(self) -> None:
        from app.datasets.material_document_report import MATERIAL_DOCUMENT_RESOLVER

        for key in ("MB51@6400", "MB51@1885"):
            cfg = selection_registry.SEED[key]
            column = MATERIAL_DOCUMENT_RESOLVER.resolve(
                business_column_id=cfg.business_date_column_id, dataset_id=cfg.dataset_id,
            )
            assert column.physical_column == "posting_date"

    def test_ksb1_base_date_uses_the_shared_posting_date_concept(self) -> None:
        from app.datasets.controlling_report import column_id

        for key in ("KSB1@1885", "KSB1@6400"):
            assert selection_registry.SEED[key].business_date_column_id == column_id("posting_date")

    @pytest.mark.parametrize("key", ["MB51@1885", "MB51@6400"])
    def test_mb51_quantity_totals_use_selection_filters(
        self, monkeypatch: pytest.MonkeyPatch, key: str,
    ) -> None:
        from app.api.v1 import retrieval_routes as routes

        monkeypatch.setattr(routes, "_require_entry", lambda _auth, report: CATALOGUE[report])
        body = routes.ExecuteRequest(
            mode="A", start_date=date(2018, 1, 1), end_date=date(2018, 1, 2),
            filters=[
                routes.FilterSpec(field="material_document_year", operator="in", value=[2018]),
                routes.FilterSpec(field="document_date", operator="gte", value="2018-01-01"),
            ],
        )
        prepared = routes._prepare(cast(Any, None), key, body, cast(Any, None))
        filters = routes._parse_filters(body.filters, prepared)
        query = routes._totals_query(
            prepared.cfg, prepared.criteria, prepared, filters=filters,
            version_id="mb51-test", attachment_states=(),
        )
        assert filters[0].value == [2018]
        assert filters[1].value == date(2018, 1, 1)
        assert "posting_date BETWEEN" in query.sql
        assert "material_document_year = ANY(" in query.sql
        assert "document_date >=" in query.sql
        assert "sum(quantity)" in query.sql
        assert "GROUP BY base_unit_of_measure" in query.sql


class TestCoverageIsMeasuredNotNominal:
    """A coverage range is a claim about what the archive HOLDS."""

    def test_mb51_starts_at_the_first_real_posting(self) -> None:
        """2009-07-27, not the extraction window's nominal 2009-07-01."""
        from datetime import date

        cfg = selection_registry.SEED["MB51@6400"]
        assert cfg.coverage_from == date(2009, 7, 27)
        assert cfg.coverage_to == date(2024, 3, 31)

    def test_ksb1_coverage_is_stated_at_all(self) -> None:
        """It was `None`/`None`, which advertises nothing.

        With no range a user cannot tell an empty result from an
        out-of-range request - the FBL5N@1885 coverage defect in the
        opposite direction.
        """
        from datetime import date

        cfg = selection_registry.SEED["KSB1@1885"]
        assert cfg.coverage_from == date(2010, 12, 31)
        assert cfg.coverage_to == date(2024, 3, 31)


class TestKsb1PeriodFilteringStaysGated:
    """R-48: KSB1@1885's fiscal semantics are UNPROFILED.

    All 37,535 rows carry a non-NULL `fiscal_year` and the table has four
    fiscal columns, so enabling period filtering is one argument away.
    Company 1885's Oct-Sep variant was measured for FBL1N/FBL3N/FBL5N
    only; `fiscal-calendar.md` 6 forbids assuming it elsewhere.
    """

    def test_sap_period_filtering_is_disabled(self) -> None:
        cfg = selection_registry.SEED["KSB1@1885"]
        assert cfg.sap_period_filtering_enabled is False

    def test_the_fiscal_field_is_disabled(self) -> None:
        from app.selection.modes import FieldState

        cfg = selection_registry.SEED["KSB1@1885"]
        assert cfg.fiscal_field_state is FieldState.DISABLED
