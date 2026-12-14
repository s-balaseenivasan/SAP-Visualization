"""Historical fiscal-variant transitions and per-dataset period gating.

Requirement 6: "historical fiscal variant transitions, dataset-specific
period gating". Requirement 1: the 6400 mapping must NOT be applied
globally to other companies, source systems, ledgers or datasets.
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

pytestmark = [pytest.mark.unit]

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.selection.fiscal import (  # noqa: E402
    FiscalConfigError,
    FiscalYearVariant,
    fiscal_period_key,
)
from app.selection.modes import (  # noqa: E402
    SelectionCriteria,
    SelectionMode,
    SelectionValidationError,
    validate,
)
from app.selection.registry import SEED  # noqa: E402
from app.selection.registry import get as reg_get  # noqa: E402

A, B, C = SelectionMode.DATE_RANGE, SelectionMode.FISCAL_PERIOD_RANGE, SelectionMode.COMBINED
CUTOVER = date(2017, 10, 1)

# Effective-dated variant timeline for company 6400 (requirement 1).
TIMELINE_6400 = (
    FiscalYearVariant("K4", 1, 0, valid_from=date(2009, 7, 1), valid_to=CUTOVER),
    FiscalYearVariant("V3", 10, 1, valid_from=CUTOVER, valid_to=None),
)


def variant_for(d: date, timeline=TIMELINE_6400) -> FiscalYearVariant:
    for v in timeline:
        if v.covers(d):
            return v
    raise LookupError(f"no fiscal variant covers {d}")


class TestEffectiveDatedVariantResolution:
    @pytest.mark.parametrize("d,code", [
        (date(2009, 7, 1), "K4"), (date(2015, 6, 30), "K4"),
        (date(2017, 9, 30), "K4"),            # last day of old regime
        (date(2017, 10, 1), "V3"),            # first day of new regime
        (date(2020, 1, 1), "V3"), (date(2024, 3, 31), "V3"),
    ])
    def test_correct_variant_selected_by_date(self, d, code):
        assert variant_for(d).code == code

    def test_validity_window_is_half_open(self):
        k4, v3 = TIMELINE_6400
        assert k4.covers(date(2017, 9, 30)) and not k4.covers(CUTOVER)
        assert v3.covers(CUTOVER) and not v3.covers(date(2017, 9, 30))

    def test_no_gap_or_overlap_in_timeline(self):
        for earlier, later in zip(TIMELINE_6400, TIMELINE_6400[1:], strict=False):
            assert earlier.valid_to == later.valid_from

    def test_date_before_coverage_raises(self):
        with pytest.raises(LookupError):
            variant_for(date(2000, 1, 1))


class TestTransitionBoundary:
    """The exact measured cutover rows (docs/fiscal-calendar.md)."""

    @pytest.mark.parametrize("d,gjahr,monat", [
        (date(2017, 9, 30), 2017, 9),
        (date(2017, 10, 1), 2018, 1),
        (date(2017, 11, 15), 2018, 2),
        (date(2017, 12, 31), 2018, 3),
        (date(2018, 1, 1), 2018, 4),
        (date(2018, 9, 30), 2018, 12),
        (date(2018, 10, 1), 2019, 1),
    ])
    def test_measured_values_reproduced(self, d, gjahr, monat):
        v = variant_for(d)
        assert v.fiscal_year_of(d) == gjahr
        assert v.period_of(d) == monat

    def test_fiscal_year_jumps_at_cutover(self):
        before, after = date(2017, 9, 30), CUTOVER
        assert variant_for(before).fiscal_year_of(before) == 2017
        assert variant_for(after).fiscal_year_of(after) == 2018

    def test_keys_remain_monotonic_across_the_transition(self):
        """FY2017/P09 must sort before FY2018/P01 despite the variant change."""
        b, a = date(2017, 9, 30), CUTOVER
        kb = fiscal_period_key(variant_for(b).fiscal_year_of(b), variant_for(b).period_of(b))
        ka = fiscal_period_key(variant_for(a).fiscal_year_of(a), variant_for(a).period_of(a))
        assert kb < ka, f"{kb} must precede {ka}"

    def test_no_period_collision_across_regimes(self):
        """Sep-2017 and Oct-2017 must not map to the same fiscal key."""
        b, a = date(2017, 9, 1), date(2017, 10, 1)
        kb = fiscal_period_key(variant_for(b).fiscal_year_of(b), variant_for(b).period_of(b))
        ka = fiscal_period_key(variant_for(a).fiscal_year_of(a), variant_for(a).period_of(a))
        assert kb != ka


class TestMappingIsNotGlobal:
    """Requirement 1: do not apply the 6400 mapping to anything else."""

    def test_variant_requires_explicit_validity_range(self):
        v = FiscalYearVariant("V3", 10, 1)
        assert v.valid_from is None and v.covers(date(1999, 1, 1)), (
            "an unscoped variant must not silently claim a date range"
        )

    def test_other_company_is_profiled_on_its_own_rows_not_by_inheritance(self):
        """1885 must not INHERIT 6400's cutover - which is not the same as
        1885 never having the same cutover.

        ⚠ THIS TEST ASSERTED `sap_period_filtering_enabled is False` FOR
        FBL3N@1885, AND IT WAS RIGHT TO FAIL on 2026-12-07 when that
        dataset was profiled. But the assertion it used could no longer
        express its own requirement: once a dataset is legitimately
        enabled, "enabled" looks identical whether its calendar was
        MEASURED or COPIED from 6400. Flipping the expected value to
        `True` would have deleted the protection entirely.

        So it now asserts what inheritance would actually look like: a
        dataset that copied 6400's profile would also carry 6400's
        coverage bounds. Measured 2026-12-07, company 1885's three FI
        datasets do not - each carries its own, and FBL5N's differ from
        both siblings' by 15 months. A `dataclasses.replace` of
        FBL1N@6400 (the mechanism that produced exactly this defect for
        the synthetic fixture, recorded in `registry.py`) could not
        produce that.

        The measurement itself is in
        `docs/reports/fiscal-profile-company-1885-2026-12-07.md`: every
        row of all three obeys one stated rule, 0 unexplained, and
        FY2017's nine-month stub is observed in 1885's own postings.
        """
        six = reg_get("FBL1N", "FBL1N_6400")
        for t_code, dataset in (
            ("FBL1N", "FBL1N_1885"),
            ("FBL3N", "FBL3N_1885"),
            ("FBL5N", "FBL5N_1885"),
        ):
            cfg = reg_get(t_code, dataset)
            assert (cfg.coverage_from, cfg.coverage_to) != (
                six.coverage_from,
                six.coverage_to,
            ), (
                f"{dataset} carries FBL1N@6400's exact coverage bounds "
                f"({six.coverage_from}..{six.coverage_to}). That is what "
                "inheriting the 6400 profile looks like. Measure this "
                "dataset's own min/max posting_date instead - requirement 1 "
                "forbids applying the 6400 mapping to another company."
            )
            assert cfg.fiscal_coverage_from is not None, (
                f"{dataset} enables period filtering without measured "
                "fiscal coverage bounds"
            )

    def test_invalid_variant_config_rejected(self):
        with pytest.raises(FiscalConfigError):
            FiscalYearVariant("X", 13, 0)
        with pytest.raises(FiscalConfigError):
            FiscalYearVariant("X", 1, 5)


#: Every dataset whose SAP posting-period semantics are still unprofiled,
#: DERIVED from the registry rather than listed.
#:
#: ⚠ IT WAS A HARDCODED LIST, REPEATED FOUR TIMES, AND PROFILING THREE
#: DATASETS BROKE ALL FOUR COPIES. Worse than the breakage: a literal list
#: of "unprofiled" datasets goes stale silently in the OTHER direction
#: too - enable one and these tests keep asserting it is gated, passing
#: for a dataset that is no longer the thing they describe. Deriving it
#: means the gated-behaviour tests always run against exactly the gated
#: datasets, and the enabled ones are covered by the positive tests below.
#: ⚠ SCOPED TO DATASETS THAT HAVE A POSTING PERIOD AT ALL, measured from
#: the config rather than assumed. The first version of this derivation
#: included MB51@6400 and ME2N@6400, which refuse mode B with *"does not
#: support selection mode"* - a refusal from the mode list, not from the
#: R-48 gate. A refusal not attributable to the control is not evidence
#: for the control, so they are excluded here and asserted separately by
#: `test_tcodes_without_periods_hide_the_fields`.
GATED = sorted(
    k
    for k, c in SEED.items()
    if not c.sap_period_filtering_enabled
    and c.fiscal_period_column_id is not None
    and B in c.supported_modes
)

#: And the enabled ones, likewise derived.
ENABLED = sorted(k for k, c in SEED.items() if c.sap_period_filtering_enabled)


class TestDatasetSpecificGating:
    """Requirement 1: an unprofiled dataset stays disabled."""

    def test_enabling_requires_a_recorded_fiscal_profile(self):
        """The gate, stated as a property instead of a literal set.

        `test_selection_engine.py` holds R-48's evidence ledger
        (`FISCAL_PROFILE_EVIDENCE`) and enforces that an enabled dataset
        appears in it with a report that exists on disk. This asserts the
        same requirement from here, so neither file can be edited alone
        to enable a dataset: the previous version asserted
        `enabled == {"FBL1N@6400", "KE5Z@6400"}`, a literal that is
        satisfied by editing the literal.
        """
        from test_selection_engine import FISCAL_PROFILE_EVIDENCE

        unevidenced = set(ENABLED) - set(FISCAL_PROFILE_EVIDENCE)
        assert unevidenced == set(), (
            f"{sorted(unevidenced)} enable SAP period filtering with no "
            "recorded fiscal profile (R-48)"
        )

    def test_some_datasets_are_still_gated(self):
        """A derived list must not quietly become empty.

        If every dataset were enabled, the four parametrized tests below
        would silently collect ZERO cases and report a pass - a skip in
        place of a measurement. Measured 2026-12-07: KSB1@1885, CJI3@6400
        and the synthetic fixture remain unprofiled.
        """
        assert GATED, (
            "no dataset is gated, so the gating tests below measure "
            "nothing. If that is genuinely correct, replace them with an "
            "explicit statement that R-48 is fully closed."
        )
        assert ENABLED, "no dataset enables period filtering"

    def test_the_measured_datasets_are_the_ones_actually_enabled(self):
        """The anchor the derived lists cannot provide.

        ⚠ MUTATION-TESTED, AND THIS TEST EXISTS BECAUSE THE MUTATION
        EXPOSED A HOLE. Re-gating company 1885's three FI datasets failed
        5 tests in `test_selection_engine.py` and `test_contract_fields.py`
        and **ZERO in this file**: `GATED` and `ENABLED` are derived from
        the registry, so they move WITH the regression. That is right for
        the behaviour tests above - a gated dataset should refuse mode B
        whichever datasets are gated - but it means nothing here notices
        which bucket a dataset sits in. A self-adapting assertion is the
        same failure shape as a self-cleaning fixture undoing a mutation.

        So this one names the datasets whose fiscal calendars were
        measured, and fails if any of them is gated again. It is a claim
        about a measurement (`docs/reports/
        fiscal-profile-company-1885-2026-12-07.md`), not a convenience
        list: re-gating one of these means either the measurement was
        wrong - in which case correct the report - or a regression.
        """
        measured = {
            "FBL1N@6400",   # CLAUDE.md, 1,392,252 rows, zero violations
            "KE5Z@6400",    # ADR-024, 17-file posting-month windows
            "FBL1N@1885",   # 11,688 rows, 0 unexplained, 2026-12-07
            "FBL3N@1885",   # 126,874 rows, 0 unexplained, 2026-12-07
            "FBL5N@1885",   # 830 rows, 0 unexplained, 2026-12-07
        }
        regressed = measured - set(ENABLED)
        assert regressed == set(), (
            f"{sorted(regressed)} have MEASURED fiscal calendars but no "
            "longer enable SAP period filtering. The owner's report was "
            "that fiscal year filtering worked for FBL1N@6400 only; this "
            "is the assertion that stops that returning silently."
        )

    @pytest.mark.parametrize("key", GATED)
    def test_unprofiled_dataset_blocks_mode_b(self, key):
        cfg = SEED[key]
        crit = SelectionCriteria(B, fy_from=2018, period_from=1, fy_to=2018, period_to=12)
        with pytest.raises(SelectionValidationError, match="not yet enabled"):
            validate(crit, cfg)

    @pytest.mark.parametrize("key", GATED)
    def test_unprofiled_dataset_blocks_mode_c(self, key):
        cfg = SEED[key]
        crit = SelectionCriteria(C, start_date=date(2018, 1, 1), end_date=date(2018, 12, 31),
                                 fy_from=2018, period_from=1, fy_to=2018, period_to=12)
        with pytest.raises(SelectionValidationError, match="not yet enabled"):
            validate(crit, cfg)

    @pytest.mark.parametrize("key", GATED)
    def test_date_mode_still_available_while_gated(self, key):
        """Gating a dataset must not remove its date-range capability."""
        cfg = SEED[key]
        crit = SelectionCriteria(A, start_date=date(2018, 1, 1), end_date=date(2018, 12, 31))
        assert validate(crit, cfg).mode is A

    @pytest.mark.parametrize("key", ENABLED)
    def test_profiled_dataset_accepts_a_fiscal_range(self, key):
        """The positive direction, over EVERY enabled dataset.

        The owner's report was that fiscal year filtering worked for
        FBL1N@6400 and nothing else; this is the assertion that would
        have caught that, and it now covers each enabled dataset rather
        than one hand-picked example.
        """
        crit = SelectionCriteria(B, fy_from=2019, period_from=1, fy_to=2019, period_to=12)
        out = validate(crit, SEED[key])
        assert out.fiscal_key_from == 201901 and out.fiscal_key_to == 201912

    def test_enabled_dataset_permits_mode_b(self):
        cfg = reg_get("FBL1N", "FBL1N_6400")
        crit = SelectionCriteria(B, fy_from=2018, period_from=10, fy_to=2019, period_to=3)
        out = validate(crit, cfg)
        assert out.fiscal_key_from == 201810 and out.fiscal_key_to == 201903

    def test_gated_datasets_show_disabled_not_hidden(self):
        """Users must see the capability exists and is pending, not absent.

        `GATED` already excludes datasets with no posting period, whose
        fields are correctly HIDDEN rather than DISABLED - see
        `test_tcodes_without_periods_hide_the_fields`.
        """
        from app.selection.modes import FieldState
        for key in GATED:
            cfg = SEED[key]
            assert cfg.fiscal_field_state is FieldState.DISABLED, (
                f"{key} is gated but its fiscal fields are "
                f"{cfg.fiscal_field_state.value}; a gated dataset must show "
                "the capability as pending, not absent"
            )

    def test_enabled_datasets_offer_their_fiscal_fields(self):
        """The counterpart - enabling the filter must also expose it.

        A dataset could pass every validation test above and still render
        its fiscal inputs greyed out, which is the owner's original
        complaint: the filter exists and the screen will not let you
        reach it.
        """
        from app.selection.modes import FieldState
        for key in ENABLED:
            assert SEED[key].fiscal_field_state is FieldState.OPTIONAL, (
                f"{key} enables period filtering but its fiscal fields are "
                f"{SEED[key].fiscal_field_state.value} - the user cannot "
                "reach a filter the backend accepts"
            )

    def test_tcodes_without_periods_hide_the_fields(self):
        from app.selection.modes import FieldState
        for key in ("MB51@6400", "ME2N@6400"):
            assert SEED[key].fiscal_field_state is FieldState.HIDDEN
