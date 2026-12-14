"""Selection engine tests - requirement section 8 coverage.

TEST IDs map to docs/test-plan-selection.md.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

pytestmark = [pytest.mark.unit]

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.columns.registry_seed import (  # noqa: E402
    BUSINESS_COLUMNS,
    POSTING_DATE,
    SYNTHETIC_DATASET_ID,
    synthetic_resolver,
)
from app.columns.resolution import (  # noqa: E402
    ColumnMapping,
    MappingStatus,
    RegistryResolver,
    ResolutionSource,
)
from app.selection.fiscal import (  # noqa: E402
    VARIANT_CALENDAR,
    VARIANT_OCT_SEP,
    FiscalValidationError,
    fiscal_period_key,
    validate_fiscal_range,
    validate_period,
)
from app.selection.modes import (  # noqa: E402
    FieldState,
    SelectionCriteria,
    SelectionMode,
    SelectionValidationError,
    TCodeSelectionConfig,
    validate,
)
from app.selection.query_builder import (  # noqa: E402
    QuerySpec,
    SelectionColumnUnavailableError,
    UnsafeIdentifierError,
    build_select,
    build_totals,
)
from app.selection.registry import get as reg_get  # noqa: E402

A, B, C = (SelectionMode.DATE_RANGE, SelectionMode.FISCAL_PERIOD_RANGE,
           SelectionMode.COMBINED)

import dataclasses as _dc  # noqa: E402

RESOLVER = synthetic_resolver()

#: The real FBL1N@6400 row, retargeted at the SYNTHETIC dataset. Tests must
#: never resolve against a real dataset: no real source mapping is approved.
FBL1N = _dc.replace(
    reg_get("FBL1N", "FBL1N_6400"), dataset_id=SYNTHETIC_DATASET_ID
)
FBL3N = reg_get("FBL3N", "FBL3N_1885")
MB51 = reg_get("MB51", "MB51_6400")

#: A dataset whose SAP posting-period semantics are genuinely STILL
#: unprofiled, used by the two tests that need the R-48 refusal.
#:
#: ⚠ THOSE TESTS USED `FBL3N` AND BROKE WHEN IT WAS PROFILED (2026-12-07),
#: WHICH IS THE CORRECT FAILURE. They do not assert anything about FBL3N;
#: they assert that an UNPROFILED dataset refuses mode B and renders its
#: fiscal fields disabled rather than hidden. FBL3N was merely the
#: example, and once its fiscal calendar was measured over all 126,874
#: rows it stopped being one. Relaxing the assertions would have deleted
#: the R-48 refusal from the suite; re-pointing them keeps it, exactly as
#: the project's rule for a test whose subject is fixed requires.
#:
#: CJI3@6400 is a deliberate choice: it is published FI-adjacent data with
#: no fiscal profile, and Q3 (its 5,218 other-company rows) is still the
#: owner's call, so it is not about to be profiled by accident.
UNPROFILED = reg_get("CJI3", "CJI3_6400")

#: English business names only. A4: no SAP technical name may appear in an
#: application-facing column list, including the one a report selects.
SPEC = QuerySpec(
    table="fbl1n_line_item_synthetic",
    select_columns=(
        "company_code", "document_number", "line_item_number",
        "posting_date", "amount_company_currency",
    ),
    sort_columns=(("posting_date", "asc"),),
    key_columns=("document_number", "line_item_number"),
    page_size=100,
)


# ---------------------------------------------------------------- FISCAL ---
class TestFiscalVariants:
    """SEL-FY-*: measured variant behaviour (docs/fiscal-calendar.md)."""

    def test_calendar_variant_period_equals_month(self):
        for m in range(1, 13):
            assert VARIANT_CALENDAR.period_of(date(2015, m, 15)) == m
            assert VARIANT_CALENDAR.fiscal_year_of(date(2015, m, 15)) == 2015

    @pytest.mark.parametrize("d,period,fy", [
        (date(2017, 10, 1), 1, 2018),   # measured cutover row
        (date(2017, 11, 15), 2, 2018),
        (date(2017, 12, 31), 3, 2018),
        (date(2018, 1, 1), 4, 2018),
        (date(2018, 9, 30), 12, 2018),
        (date(2018, 10, 1), 1, 2019),
    ])
    def test_oct_sep_variant(self, d, period, fy):
        assert VARIANT_OCT_SEP.period_of(d) == period
        assert VARIANT_OCT_SEP.fiscal_year_of(d) == fy

    def test_cutover_boundary_is_exact(self):
        assert VARIANT_CALENDAR.fiscal_year_of(date(2017, 9, 30)) == 2017
        assert VARIANT_CALENDAR.period_of(date(2017, 9, 30)) == 9
        assert VARIANT_OCT_SEP.fiscal_year_of(date(2017, 10, 1)) == 2018
        assert VARIANT_OCT_SEP.period_of(date(2017, 10, 1)) == 1


class TestFiscalKeyOrdering:
    """SEL-KEY-*: the composite key must be monotonic across year ends."""

    def test_key_is_monotonic_across_year_boundary(self):
        assert fiscal_period_key(2018, 12) < fiscal_period_key(2019, 1)

    def test_special_periods_sort_after_period_12(self):
        assert fiscal_period_key(2018, 12) < fiscal_period_key(2018, 13)
        assert fiscal_period_key(2018, 16) < fiscal_period_key(2019, 1)


class TestPeriodValidation:
    """SEL-VAL-PER-*: special periods 13-16."""

    @pytest.mark.parametrize("p", [1, 6, 12])
    def test_regular_periods_always_valid(self, p):
        validate_period(p)

    @pytest.mark.parametrize("p", [13, 14, 15, 16])
    def test_special_periods_rejected_unless_enabled(self, p):
        with pytest.raises(FiscalValidationError, match="not enabled"):
            validate_period(p, allow_special=False)
        validate_period(p, allow_special=True)

    @pytest.mark.parametrize("p", [0, -1, 17, 99])
    def test_out_of_range_always_rejected(self, p):
        with pytest.raises(FiscalValidationError):
            validate_period(p, allow_special=True)

    def test_reversed_range_rejected_not_reordered(self):
        with pytest.raises(FiscalValidationError, match="must not exceed"):
            validate_fiscal_range(2019, 3, 2018, 10)

    def test_single_period_is_valid(self):
        validate_fiscal_range(2018, 6, 2018, 6)


# ----------------------------------------------------------- VALIDATION ---
class TestModeValidation:
    """SEL-VAL-*: requirement section 4."""

    def test_start_after_end_rejected(self):
        c = SelectionCriteria(A, start_date=date(2020, 6, 1),
                              end_date=date(2020, 1, 1))
        with pytest.raises(SelectionValidationError, match="less than or equal"):
            validate(c, FBL1N)

    def test_single_day_allowed(self):
        c = SelectionCriteria(A, start_date=date(2020, 6, 1),
                              end_date=date(2020, 6, 1))
        assert validate(c, FBL1N).start_date == date(2020, 6, 1)

    def test_leap_day_valid(self):
        c = SelectionCriteria(A, start_date=date(2020, 2, 29),
                              end_date=date(2020, 2, 29))
        validate(c, FBL1N)

    def test_non_leap_feb_29_rejected_by_date_type(self):
        with pytest.raises(ValueError):
            date(2021, 2, 29)

    def test_missing_mandatory_date_reported(self):
        c = SelectionCriteria(A, start_date=date(2020, 1, 1))
        with pytest.raises(SelectionValidationError, match="End Date"):
            validate(c, FBL1N)

    def test_missing_mandatory_fiscal_reported(self):
        c = SelectionCriteria(B, fy_from=2018, period_from=1)
        with pytest.raises(SelectionValidationError, match="Fiscal Year To"):
            validate(c, FBL1N)

    def test_unsupported_mode_rejected(self):
        c = SelectionCriteria(B, fy_from=2018, period_from=1,
                              fy_to=2018, period_to=12)
        with pytest.raises(SelectionValidationError, match="does not support"):
            validate(c, MB51)

    def test_disabled_period_filtering_blocks_mode_b(self):
        """R-48's refusal, asserted on a dataset that is still unprofiled.

        See `UNPROFILED` for why the subject moved off FBL3N.
        """
        c = SelectionCriteria(B, fy_from=2018, period_from=1,
                              fy_to=2018, period_to=12)
        with pytest.raises(SelectionValidationError, match="not yet enabled"):
            validate(c, UNPROFILED)

    def test_profiled_dataset_accepts_mode_b(self):
        """The counterpart: enabling must actually enable.

        Without this, the suite could not tell a correctly gated dataset
        from one gated by a defect - every dataset refusing mode B would
        pass the test above. Measured 2026-12-07: FBL3N@1885's fiscal
        calendar obeys one rule over all 126,874 rows, so mode B is now
        legitimate for it and must be accepted.
        """
        c = SelectionCriteria(B, fy_from=2022, period_from=1,
                              fy_to=2022, period_to=12)
        assert validate(c, FBL3N).mode is B

    def test_special_period_accepted_where_the_data_holds_one(self):
        """FBL3N@1885 holds 26 rows in period 13; they must be reachable.

        A user asking FY2022 periods 1-13 was refused outright before the
        flag was set, and asking 1-12 silently omitted the 12 adjustment
        rows of that year.
        """
        c = SelectionCriteria(B, fy_from=2022, period_from=1,
                              fy_to=2022, period_to=13)
        assert validate(c, FBL3N).mode is B

    def test_coverage_warning_does_not_block(self):
        c = SelectionCriteria(A, start_date=date(2005, 1, 1),
                              end_date=date(2006, 1, 1))
        out = validate(c, FBL1N)
        assert any(w.code == "COVERAGE_DATE" for w in out.warnings)

    def test_conflicting_combined_selection_warns_but_executes(self):
        c = SelectionCriteria(C, start_date=date(2010, 1, 1),
                              end_date=date(2010, 12, 31),
                              fy_from=2023, period_from=1,
                              fy_to=2023, period_to=12)
        out = validate(c, FBL1N)
        assert any(w.code == "CONFLICTING_SELECTION" for w in out.warnings)

    def test_values_are_never_auto_corrected(self):
        c = SelectionCriteria(A, start_date=date(2005, 1, 1),
                              end_date=date(2030, 1, 1))
        out = validate(c, FBL1N)
        assert out.start_date == date(2005, 1, 1)
        assert out.end_date == date(2030, 1, 1)


# -------------------------------------------------------- QUERY BUILDER ---
class TestQueryBuilder:
    """SEL-SQL-*: requirement section 5."""

    def test_mode_a_emits_date_between_only(self):
        c = validate(SelectionCriteria(A, start_date=date(2018, 1, 1),
                                       end_date=date(2018, 12, 31)), FBL1N)
        q = build_select(FBL1N, c, SPEC, resolver=RESOLVER)
        assert "posting_date BETWEEN :start_date AND :end_date" in q.sql
        assert "fp_from" not in q.params
        assert q.uses_partition_pruning

    def test_mode_b_emits_composite_key_not_two_betweens(self):
        c = validate(SelectionCriteria(B, fy_from=2018, period_from=10,
                                       fy_to=2019, period_to=3), FBL1N)
        q = build_select(FBL1N, c, SPEC, resolver=RESOLVER)
        assert "((fiscal_year::int * 100) + fiscal_period::int) BETWEEN :fp_from AND :fp_to" in q.sql
        assert q.params["fp_from"] == 201810
        assert q.params["fp_to"] == 201903
        # the wrong implementation would filter the period column separately
        assert "fiscal_period BETWEEN" not in q.sql

    def test_mode_c_emits_both_conditions_with_and(self):
        c = validate(SelectionCriteria(C, start_date=date(2018, 1, 1),
                                       end_date=date(2019, 12, 31),
                                       fy_from=2018, period_from=10,
                                       fy_to=2019, period_to=3), FBL1N)
        q = build_select(FBL1N, c, SPEC, resolver=RESOLVER)
        assert "posting_date BETWEEN" in q.sql
        assert "BETWEEN :fp_from AND :fp_to" in q.sql
        assert q.sql.count(" AND ") >= 1
        for k in ("start_date", "end_date", "fp_from", "fp_to"):
            assert k in q.params

    def test_all_values_parameterised(self):
        c = validate(SelectionCriteria(C, start_date=date(2018, 1, 1),
                                       end_date=date(2019, 12, 31),
                                       fy_from=2018, period_from=10,
                                       fy_to=2019, period_to=3), FBL1N)
        q = build_select(FBL1N, c, SPEC, resolver=RESOLVER)
        assert "2018-01-01" not in q.sql and "201810" not in q.sql

    def test_total_ordering_enforced_for_keyset(self):
        c = validate(SelectionCriteria(A, start_date=date(2018, 1, 1),
                                       end_date=date(2018, 12, 31)), FBL1N)
        q = build_select(FBL1N, c, SPEC, resolver=RESOLVER)
        assert q.sql.rstrip().endswith("LIMIT :limit")
        assert ("ORDER BY posting_date ASC, document_number ASC, "
                "line_item_number ASC") in q.sql

    def test_keyset_cursor_applied(self):
        c = validate(SelectionCriteria(A, start_date=date(2018, 1, 1),
                                       end_date=date(2018, 12, 31)), FBL1N)
        spec = QuerySpec(**{**SPEC.__dict__,
                            "cursor": (date(2018, 6, 1), "0100000213", 1)})
        q = build_select(FBL1N, c, spec, resolver=RESOLVER)
        # SPEC carries a USER sort, so the NULL-safe chain is used (a row
        # comparison is NULL when a sort value is): first column strictly
        # after, or equal and the next strictly after, and so on.
        assert "(posting_date > :cur_0 OR posting_date IS NULL)" in q.sql
        assert "posting_date = :cur_0 AND document_number = :cur_1" in q.sql
        assert q.params["cur_0"] == date(2018, 6, 1)

    def test_without_a_user_sort_the_cursor_is_a_row_comparison(self):
        """Key columns are NOT NULL, so the exact, index-friendly form."""
        c = validate(SelectionCriteria(A, start_date=date(2018, 1, 1),
                                       end_date=date(2018, 12, 31)), FBL1N)
        spec = QuerySpec(**{**SPEC.__dict__, "sort_columns": (),
                            "cursor": ("0100000213", 1)})
        q = build_select(FBL1N, c, spec, resolver=RESOLVER)
        assert "(document_number, line_item_number) > (:cur_0, :cur_1)" in q.sql

    def test_a_null_cursor_value_matches_only_null_and_nothing_follows_it(self):
        c = validate(SelectionCriteria(A, start_date=date(2018, 1, 1),
                                       end_date=date(2018, 12, 31)), FBL1N)
        spec = QuerySpec(**{**SPEC.__dict__,
                            "cursor": (None, "0100000213", 1)})
        q = build_select(FBL1N, c, spec, resolver=RESOLVER)
        # Nothing sorts after NULL under ASC NULLS LAST, so the chain
        # starts at "same NULL posting date, later document".
        assert "posting_date > :cur_0" not in q.sql
        assert "posting_date IS NULL AND (document_number > :cur_1" in q.sql
        assert "cur_0" not in q.params

    def test_ordering_columns_are_sort_then_unrepeated_keys(self):
        from app.selection.query_builder import ordering_columns
        assert ordering_columns(
            (("posting_date", "asc"), ("document_number", "asc")),
            ("document_number", "line_item_number", "fact_id"),
        ) == ("posting_date", "document_number", "line_item_number", "fact_id")

    def test_descending_sort_with_a_cursor_is_refused(self):
        """A row-comparison cursor `(a, b) > (:x, :y)` is only correct for a
        uniformly ASCENDING ordering. Mixed with DESC it silently skips or
        repeats rows - no error, just wrong pages. The builder refuses it;
        nothing asserted that until the query-builder consolidation audit."""
        c = validate(SelectionCriteria(A, start_date=date(2018, 1, 1),
                                       end_date=date(2018, 12, 31)), FBL1N)
        spec = QuerySpec(**{**SPEC.__dict__,
                            "sort_columns": (("posting_date", "desc"),),
                            "cursor": (date(2018, 6, 1), "0100000213", 1)})
        with pytest.raises(ValueError, match="uniformly ascending"):
            build_select(FBL1N, c, spec, resolver=RESOLVER)

    def test_descending_sort_without_a_cursor_is_allowed(self):
        """The restriction is on paging, not on sorting: a first page may
        be ordered DESC."""
        c = validate(SelectionCriteria(A, start_date=date(2018, 1, 1),
                                       end_date=date(2018, 12, 31)), FBL1N)
        spec = QuerySpec(**{**SPEC.__dict__,
                            "sort_columns": (("posting_date", "desc"),)})
        q = build_select(FBL1N, c, spec, resolver=RESOLVER)
        assert "posting_date DESC" in q.sql
        assert ":cur_0" not in q.sql

    def test_cursor_arity_mismatch_is_refused(self):
        """A cursor shorter than the ordering cannot identify a row
        boundary, so paging would skip or repeat."""
        c = validate(SelectionCriteria(A, start_date=date(2018, 1, 1),
                                       end_date=date(2018, 12, 31)), FBL1N)
        spec = QuerySpec(**{**SPEC.__dict__,
                            "cursor": (date(2018, 6, 1),)})
        with pytest.raises(ValueError, match="arity"):
            build_select(FBL1N, c, spec, resolver=RESOLVER)

    def test_a_config_can_no_longer_carry_an_injectable_column_name(self):
        """A4 removed this attack surface structurally.

        The configuration used to hold a column NAME, so a tampered
        registry row could carry `budat; DROP TABLE users--` into the
        builder, which `_ident` then had to catch. The configuration now
        holds a stable integer id, so there is no string to inject: an
        unknown id is refused by the registry instead.
        """
        evil = TCodeSelectionConfig(
            t_code="EVIL", dataset_id=SYNTHETIC_DATASET_ID,
            supported_modes=(A,), default_mode=A,
            business_date_column_id=99_999_999,   # not a registry concept
            sap_period_filtering_enabled=True,
        )
        c = SelectionCriteria(A, start_date=date(2018, 1, 1),
                              end_date=date(2018, 12, 31))
        with pytest.raises(SelectionColumnUnavailableError) as exc:
            build_select(evil, c, SPEC, resolver=RESOLVER)
        assert exc.value.reason == "UNKNOWN_BUSINESS_COLUMN"

    def test_a_tampered_registry_row_still_cannot_inject(self):
        """Defence in depth: even if a malicious physical column name
        reached the resolver, `_ident` must still reject it."""
        tampered = RegistryResolver(
            columns=BUSINESS_COLUMNS,
            mappings=[ColumnMapping(
                business_column_id=POSTING_DATE,
                dataset_id=SYNTHETIC_DATASET_ID,
                physical_column="posting_date; DROP TABLE users--",
                source_position=1, source_header="Posting Date",
                sap_field_name="BUDAT", status=MappingStatus.APPROVED,
                provenance="tampered_fixture",
            )],
            profiled_datasets=frozenset({SYNTHETIC_DATASET_ID}),
            source=ResolutionSource.SYNTHETIC_FIXTURE,
        )
        c = SelectionCriteria(A, start_date=date(2018, 1, 1),
                              end_date=date(2018, 12, 31))
        with pytest.raises((UnsafeIdentifierError, ValueError)):
            build_select(FBL1N, c, SPEC, resolver=tampered)

    def test_injection_via_table_or_column_blocked(self):
        c = validate(SelectionCriteria(A, start_date=date(2018, 1, 1),
                                       end_date=date(2018, 12, 31)), FBL1N)
        with pytest.raises(UnsafeIdentifierError):
            build_select(FBL1N, c, QuerySpec(**{**SPEC.__dict__,
                                                "table": 'x"; DROP TABLE y--'}), resolver=RESOLVER)
        with pytest.raises(UnsafeIdentifierError):
            build_select(FBL1N, c, QuerySpec(**{**SPEC.__dict__,
                                                "select_columns": ("a, (SELECT 1)",)}),
                         resolver=RESOLVER)

    def test_page_size_bounded(self):
        c = validate(SelectionCriteria(A, start_date=date(2018, 1, 1),
                                       end_date=date(2018, 12, 31)), FBL1N)
        with pytest.raises(ValueError):
            build_select(FBL1N, c, QuerySpec(**{**SPEC.__dict__, "page_size": 100000}), resolver=RESOLVER)

    def test_totals_grouped_per_currency(self):
        c = validate(SelectionCriteria(A, start_date=date(2018, 1, 1),
                                       end_date=date(2018, 12, 31)), FBL1N)
        q = build_totals(
            FBL1N, c, table="fbl1n_line_item_synthetic",
            amount_column="amount_transaction_currency",
            currency_column="transaction_currency_code",
            resolver=RESOLVER,
        )
        assert "GROUP BY transaction_currency_code" in q.sql
        assert "sum(amount_transaction_currency)" in q.sql
        assert "limit" not in q.params


class TestRegistryConfiguration:
    """SEL-CFG-*: requirement section 2 - no hardcoded mode."""

    def test_modes_differ_across_tcodes(self):
        assert set(FBL1N.supported_modes) == {A, B, C}
        assert set(MB51.supported_modes) == {A}

    def test_purchasing_hides_fiscal_fields(self):
        assert MB51.fiscal_field_state is FieldState.HIDDEN

    def test_unvalidated_dataset_disables_rather_than_hides(self):
        """An unprofiled dataset SHOWS the fiscal fields, greyed out.

        Hiding them would say the dataset has no fiscal dimension, which
        is a different and false statement about the archive. Subject
        moved off FBL3N when it was profiled - see `UNPROFILED`.
        """
        assert UNPROFILED.fiscal_field_state is FieldState.DISABLED

    def test_a_profiled_dataset_offers_its_fiscal_fields(self):
        """And a profiled one must not stay greyed out.

        The pair is the point: `DISABLED` has to be a consequence of the
        profile's absence, not a constant.
        """
        assert FBL3N.fiscal_field_state is FieldState.OPTIONAL

    def test_config_rejects_missing_date_field_for_mode_a(self):
        with pytest.raises(ValueError, match="business_date_column_id"):
            TCodeSelectionConfig(t_code="X", dataset_id="Y",
                                 supported_modes=(A,), default_mode=A)

    def test_config_rejects_missing_fiscal_fields_for_mode_b(self):
        with pytest.raises(ValueError, match="fiscal_period_column_id"):
            TCodeSelectionConfig(t_code="X", dataset_id="Y",
                                 supported_modes=(B,), default_mode=B)

    def test_default_mode_must_be_supported(self):
        with pytest.raises(ValueError, match="default_mode"):
            TCodeSelectionConfig(t_code="X", dataset_id="Y",
                                 supported_modes=(A,), default_mode=C,
                                 business_date_column_id=POSTING_DATE)


# --------------------------------------------------------------------------
# registry lookup: the fallback path and the period-filtering gate
# --------------------------------------------------------------------------

def test_registry_resolves_by_the_at_suffix_convention():
    cfg = reg_get("FBL1N", "FBL1N_6400")
    assert cfg.t_code == "FBL1N"
    assert cfg.dataset_id == "FBL1N_6400"


def test_registry_falls_back_to_a_full_scan_when_the_key_convention_misses():
    """`get` derives its key from the last `_`-separated token. A dataset id
    that does not follow that convention must still resolve via the scan, or a
    future dataset naming change silently breaks every T-Code lookup."""
    import dataclasses

    import app.selection.registry as reg

    original = reg.SEED["MB51@6400"]
    renamed = dataclasses.replace(original, dataset_id="MB51-ARCHIVE-2024")

    reg.SEED["ODD_KEY"] = renamed
    try:
        # key would be "MB51@MB51-ARCHIVE-2024", which is not in SEED
        cfg = reg_get("MB51", "MB51-ARCHIVE-2024")
        assert cfg.dataset_id == "MB51-ARCHIVE-2024"
    finally:
        del reg.SEED["ODD_KEY"]


def test_registry_raises_for_an_unknown_tcode():
    import pytest
    with pytest.raises(KeyError) as exc:
        reg_get("ZZUNKNOWN", "NOPE_9999")
    assert "ZZUNKNOWN" in str(exc.value)


def test_registry_raises_when_tcode_matches_but_dataset_does_not():
    """A right T-Code with a wrong dataset must fail loudly rather than
    returning another company's configuration (R-03)."""
    import pytest
    with pytest.raises(KeyError):
        reg_get("FBL1N", "FBL1N_9999")


#: R-48's evidence ledger: a dataset may enable SAP posting-period
#: filtering only if the report that MEASURED its fiscal semantics is
#: named here and exists on disk.
#:
#: ⚠ THIS REPLACED A HARDCODED SET OF TWO KEYS, AND THE REASON IS THIS
#: PROJECT'S OWN RECORDED LESSON. The gate used to assert
#: `enabled == {"FBL1N@6400", "KE5Z@6400"}`, so enabling a dataset meant
#: editing one literal - *"a standard enforced by name matching is
#: satisfied by the NAME, not the intent"*. When company 1885's three FI
#: datasets were profiled on 2026-12-07 the lazy move was to append three
#: strings, which would have left the next dataset enablable with no
#: profile behind it at all.
#:
#: Now enabling a dataset requires writing down what was measured. Both
#: directions are enforced below: an enabled dataset with no entry fails,
#: and an entry naming a report that does not exist fails.
FISCAL_PROFILE_EVIDENCE: dict[str, str] = {
    # Verified against 1,392,252 real FI rows with zero violations, and
    # independently confirmed by KE5Z's 17-file posting-month windows.
    "FBL1N@6400": "CLAUDE.md#verified-sap-facts",
    "KE5Z@6400": "docs/decision-register.md",  # ADR-024
    # Company 1885, measured 2026-12-07 over the whole published
    # population: 11,688 + 126,874 + 830 rows, 0 unexplained, 0 NULL
    # fiscal_year/posting_period. FY2017 is a nine-month stub ending
    # 2017-09-30 in all three - 6400's cutover observed independently.
    "FBL1N@1885": "docs/reports/fiscal-profile-company-1885-2026-12-07.md",
    "FBL3N@1885": "docs/reports/fiscal-profile-company-1885-2026-12-07.md",
    "FBL5N@1885": "docs/reports/fiscal-profile-company-1885-2026-12-07.md",
}


def test_only_profiled_datasets_enable_sap_period_filtering():
    """R-48: period filtering stays gated off until fiscal semantics are
    measured per dataset. This test is the gate's enforcement."""
    import app.selection.registry as reg

    enabled = {k for k, v in reg.SEED.items() if v.sap_period_filtering_enabled}
    unevidenced = enabled - set(FISCAL_PROFILE_EVIDENCE)
    assert unevidenced == set(), (
        f"period filtering is enabled for {sorted(unevidenced)} with no "
        "recorded fiscal profile. R-48 requires the dataset's fiscal "
        "semantics to be MEASURED over its whole population first: write the "
        "evidence report, then add the key to FISCAL_PROFILE_EVIDENCE. Do "
        "not add the key to make this pass - the entry is a claim that a "
        "measurement exists."
    )


def test_every_claimed_fiscal_profile_report_exists():
    """The other direction: an entry must name a document that is real.

    Without this, `FISCAL_PROFILE_EVIDENCE` degrades into the hardcoded
    allow-list it replaced - any string would satisfy the test above.
    """
    repo = Path(__file__).resolve().parents[3]
    missing = [
        f"{key} -> {ref}"
        for key, ref in FISCAL_PROFILE_EVIDENCE.items()
        if not (repo / ref.split("#", 1)[0]).is_file()
    ]
    assert missing == [], (
        f"these datasets claim a fiscal profile whose report is absent: "
        f"{missing}. An evidence reference that points at nothing is not "
        "evidence."
    )


def test_special_periods_are_enabled_only_where_the_data_holds_them():
    """Measured 2026-12-07: FBL3N@1885 is the ONLY dataset with periods > 12.

    26 rows carry `posting_period = 13`, all dated 30 September - the last
    day of the Oct-Sep fiscal year - across FY2020-FY2023.

    Pinned in BOTH directions, because each is a distinct data loss:

      * flag FALSE where the data has them -> `validate_fiscal_range`
        refuses a period above 12, so FY2022 periods 1-13 is refused
        outright and 1-12 silently omits the 12 adjustment rows;
      * flag TRUE where the data has none -> the screen advertises a
        period range the dataset cannot answer.
    """
    import app.selection.registry as reg

    special = {k for k, v in reg.SEED.items() if v.supports_special_periods}
    assert special == {"FBL3N@1885"}, (
        f"special-period support is configured for {sorted(special)}, but "
        "the only dataset measured to contain periods above 12 is "
        "FBL3N@1885 (26 rows, FY2020-FY2023). See docs/reports/"
        "fiscal-profile-company-1885-2026-12-07.md section 5. If another "
        "dataset genuinely gained special periods, measure it and update "
        "that report - do not change this assertion alone."
    )


class TestIdentifierWhitelist:
    """R-16 / bandit B608: SQL identifiers are interpolated, so the whitelist
    that validates them is the injection boundary.

    `query_builder` composes SQL with f-strings for table, column and sort
    identifiers, because those cannot be bound parameters. Every value is
    bound. This corpus is the evidence behind the B608 exclusion in
    pyproject.toml - if the exclusion is ever questioned, run this.
    """

    INJECTION_CORPUS = [
        "budat; DROP TABLE financial_accounting.t_fact--",
        'budat" ; DELETE FROM x --',
        "budat' OR '1'='1",
        "budat UNION SELECT password FROM pg_shadow",
        "BUDAT",
        "financial_accounting.t_fact",
        "budat--comment",
        "budat/*x*/",
        "budat budat",
        "1budat",
        "",
        "budat\x00",
        "budat\n; drop table t",
        "pg_sleep(10)",
        "budat)",
    ]

    @pytest.mark.parametrize("hostile", INJECTION_CORPUS)
    def test_hostile_identifiers_are_rejected(self, hostile):
        from app.selection.query_builder import UnsafeIdentifierError, _ident

        with pytest.raises(UnsafeIdentifierError):
            _ident(hostile, "column")

    @pytest.mark.parametrize(
        "legit",
        ["budat", "gjahr", "company_code", "_internal", "a", "x9", "a" * 63],
    )
    def test_legitimate_identifiers_are_accepted(self, legit):
        """Over-strictness would be its own defect: real SAP column names,
        and PostgreSQL's full 63-character limit, must pass."""
        from app.selection.query_builder import _ident

        assert _ident(legit, "column") == legit

    def test_identifiers_longer_than_postgres_allows_are_rejected(self):
        from app.selection.query_builder import UnsafeIdentifierError, _ident

        with pytest.raises(UnsafeIdentifierError):
            _ident("a" * 64, "column")

    def test_non_string_input_is_rejected_not_coerced(self):
        """A config value arriving as the wrong type must fail closed."""
        from app.selection.query_builder import UnsafeIdentifierError, _ident

        for bad in (None, 1, ["budat"], {"c": "budat"}):
            with pytest.raises(UnsafeIdentifierError):
                _ident(bad, "column")


class TestCombinedConflictWarningRendering:
    """The conflict warning for mode C formats periods with `:02d`.

    That format specifier was previously reached with a
    `# type: ignore[str-format]`, which hid the fact that a None period
    would raise TypeError *inside the warning builder* - turning an
    advisory warning into a crash on a valid selection.
    """

    def _warn(self, **kw):
        from datetime import date

        from app.selection.modes import SelectionMode, _combined_conflict_warnings

        crit = SelectionCriteria(
            mode=SelectionMode.COMBINED,
            start_date=kw.pop("start_date", date(2024, 1, 1)),
            end_date=kw.pop("end_date", date(2024, 12, 31)),
            **kw,
        )
        return _combined_conflict_warnings(crit)

    def test_warns_when_ranges_cannot_overlap(self):
        w = self._warn(fy_from=2017, period_from=1, fy_to=2017, period_to=12)
        assert len(w) == 1
        assert w[0].code == "CONFLICTING_SELECTION"
        assert "2017/01" in w[0].message and "2017/12" in w[0].message

    def test_renders_without_periods_instead_of_crashing(self):
        """Periods are optional in mode C; the warning must still render."""
        w = self._warn(fy_from=2017, fy_to=2017, period_from=None, period_to=None)
        assert len(w) == 1
        assert "None" not in w[0].message, "a bare 'None' must never reach the user"
        assert "2017" in w[0].message

    def test_renders_with_only_one_period_supplied(self):
        w = self._warn(fy_from=2017, period_from=3, fy_to=2017, period_to=None)
        assert len(w) == 1
        assert "2017/03" in w[0].message
        assert "None" not in w[0].message

    def test_no_warning_when_ranges_plausibly_overlap(self):
        assert self._warn(fy_from=2024, period_from=1, fy_to=2024, period_to=12) == []

    def test_no_warning_when_any_bound_is_absent(self):
        """An incomplete selection is validated elsewhere; this check must
        not fire on it."""
        assert self._warn(fy_from=None, fy_to=None) == []
        assert self._warn(start_date=None, fy_from=2017, fy_to=2017) == []

    def test_prior_calendar_year_is_treated_as_overlapping(self):
        """A fiscal year may begin in the preceding calendar year (Oct-Sep
        from 2017-10-01, ADR-024), so FY-1 must not warn."""
        from datetime import date

        assert self._warn(
            start_date=date(2017, 11, 1), end_date=date(2017, 12, 31),
            fy_from=2018, period_from=1, fy_to=2018, period_to=3,
        ) == []


# --------------------------------------------------------- server filters ---
class TestServerSideFilterFragments:
    """Filters compile to parameterised SQL, never to interpolated text.

    The only caller-supplied text that reaches the statement is the column
    name, and it must be both a valid identifier AND one the query already
    projects. Values are always bound.
    """

    PROJECTED = ("company_code", "fiscal_year", "line_item_text", "clearing_date")

    def _frag(self, column, operator, value=None, index=0):
        from app.selection.query_builder import ColumnFilter, _filter_fragment

        return _filter_fragment(
            ColumnFilter(column, operator, value), index, self.PROJECTED
        )

    def test_equality_binds_its_value(self):
        sql, params = self._frag("company_code", "eq", "6400")
        assert sql == "company_code = :flt_0"
        assert params == {"flt_0": "6400"}
        assert "6400" not in sql, "the value must not appear in the SQL text"

    @pytest.mark.parametrize(
        ("operator", "symbol"),
        [("ne", "<>"), ("gt", ">"), ("gte", ">="), ("lt", "<"), ("lte", "<=")],
    )
    def test_each_comparison_operator(self, operator, symbol):
        sql, params = self._frag("fiscal_year", operator, 2019)
        assert sql == f"fiscal_year {symbol} :flt_0"
        assert params == {"flt_0": 2019}

    def test_in_binds_one_array_parameter(self):
        """Not one placeholder per element: the plan stays cacheable."""
        sql, params = self._frag("company_code", "in", ["6400", "1885"])
        assert sql == "company_code = ANY(:flt_0)"
        assert params == {"flt_0": ["6400", "1885"]}

    def test_in_refuses_an_empty_list(self):
        with pytest.raises(ValueError, match="non-empty"):
            self._frag("company_code", "in", [])

    def test_in_refuses_an_unbounded_list(self):
        with pytest.raises(ValueError, match="at most 1000"):
            self._frag("company_code", "in", [str(i) for i in range(1001)])

    def test_null_checks_bind_nothing(self):
        sql, params = self._frag("clearing_date", "is_null")
        assert sql == "clearing_date IS NULL"
        assert params == {}
        sql, params = self._frag("clearing_date", "is_not_null")
        assert sql == "clearing_date IS NOT NULL"
        assert params == {}

    def test_contains_is_case_insensitive_and_wrapped(self):
        sql, params = self._frag("line_item_text", "contains", "spares")
        assert "ILIKE" in sql
        assert params["flt_0"] == "%spares%"

    def test_starts_with_anchors_at_the_front(self):
        _, params = self._frag("line_item_text", "starts_with", "TRF")
        assert params["flt_0"] == "TRF%"

    def test_a_percent_in_the_value_is_matched_literally(self):
        """Otherwise a user searching "100%" gets every row."""
        _, params = self._frag("line_item_text", "contains", "100%")
        assert params["flt_0"] == "%100" + chr(92) + "%%"

    def test_an_underscore_in_the_value_is_matched_literally(self):
        _, params = self._frag("line_item_text", "contains", "a_b")
        assert params["flt_0"] == "%a" + chr(92) + "_b%"

    def test_a_backslash_in_the_value_is_escaped(self):
        _, params = self._frag("line_item_text", "contains", chr(92))
        assert params["flt_0"] == "%" + chr(92) + chr(92) + "%"

    def test_contains_requires_a_string(self):
        with pytest.raises(ValueError, match="requires a string"):
            self._frag("line_item_text", "contains", 42)

    def test_an_unknown_operator_is_refused(self):
        with pytest.raises(ValueError, match="unsupported filter operator"):
            self._frag("company_code", "; DROP TABLE x", "6400")

    def test_a_column_outside_the_projection_is_refused(self):
        """A withheld column must not be reachable through a filter.

        FBL1N@6400 withholds the vendor pair pending Q20. If a filter
        could name it, a user could probe the values it refuses to show.
        """
        from app.selection.query_builder import FilterNotPermittedError

        with pytest.raises(FilterNotPermittedError, match="not projected"):
            self._frag("vendor_code", "eq", "V1")

    def test_sql_in_the_column_name_is_refused(self):
        from app.selection.query_builder import FilterNotPermittedError

        with pytest.raises(FilterNotPermittedError):
            self._frag("company_code; DROP TABLE x", "eq", "6400")

    def test_each_filter_gets_a_distinct_parameter_name(self):
        """Two filters sharing a name would silently overwrite each other."""
        _, first = self._frag("company_code", "eq", "6400", index=0)
        _, second = self._frag("fiscal_year", "eq", 2019, index=1)
        assert set(first) != set(second)
        assert "flt_0" in first
        assert "flt_1" in second


class TestPublishedDatasetVersionScope:
    """§6: unpublished records must not reach a report.

    The retrieval path had NO version predicate at all - measured, zero
    references to `dataset_version` in `retrieval_routes.py` or the
    query builder - so a partially imported row would have appeared in
    the browser once the fact table gained provenance columns
    (migration 0020). These tests pin the scope at the builder, where
    both the grid and the totals query must honour it identically.
    """

    def _criteria(self):
        return validate(
            SelectionCriteria(A, start_date=date(2018, 1, 1),
                              end_date=date(2018, 12, 31)),
            FBL1N,
        )

    def test_a_version_scope_appears_in_the_grid_query(self):
        q = build_select(
            FBL1N, self._criteria(),
            QuerySpec(**{**SPEC.__dict__,
                         "dataset_version_id": "dsv-published-1"}),
            resolver=RESOLVER,
        )
        assert "dataset_version_id = :dataset_version_id" in q.sql
        assert q.params["dataset_version_id"] == "dsv-published-1"

    def test_omitting_the_scope_adds_no_predicate(self):
        """None means no scoping, which is only correct for a table
        with no provenance columns."""
        q = build_select(FBL1N, self._criteria(), SPEC, resolver=RESOLVER)
        assert "dataset_version_id" not in q.sql

    def test_the_totals_query_carries_the_same_scope(self):
        """A totals panel scoped differently from the grid reports a
        total over rows the user cannot see - the I8 defect, extended
        to version scope."""
        q = build_totals(
            FBL1N, self._criteria(),
            table="fbl1n_line_item_synthetic",
            amount_column="amount_transaction_currency",
            currency_column="transaction_currency_code",
            resolver=RESOLVER,
            dataset_version_id="dsv-published-1",
        )
        assert "dataset_version_id = :dataset_version_id" in q.sql
        assert q.params["dataset_version_id"] == "dsv-published-1"

    def test_the_scope_is_bound_never_interpolated(self):
        """A dataset version id is caller-supplied data."""
        nasty = "x'; DROP TABLE sap_synthetic.fbl1n_line_item_synthetic--"
        q = build_select(
            FBL1N, self._criteria(),
            QuerySpec(**{**SPEC.__dict__, "dataset_version_id": nasty}),
            resolver=RESOLVER,
        )
        assert "DROP TABLE" not in q.sql
        assert q.params["dataset_version_id"] == nasty

    def test_two_versions_produce_different_bound_values(self):
        c = self._criteria()
        a = build_select(
            FBL1N, c,
            QuerySpec(**{**SPEC.__dict__, "dataset_version_id": "v1"}),
            resolver=RESOLVER,
        )
        b = build_select(
            FBL1N, c,
            QuerySpec(**{**SPEC.__dict__, "dataset_version_id": "v2"}),
            resolver=RESOLVER,
        )
        assert a.sql == b.sql
        assert a.params["dataset_version_id"] == "v1"
        assert b.params["dataset_version_id"] == "v2"
