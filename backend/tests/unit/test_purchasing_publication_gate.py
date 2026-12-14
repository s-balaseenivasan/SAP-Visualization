"""The publication gate must block for real reasons only.

⚠ Measured 2026-12-07: ME2K_6400 imported 626,621 records with money
and quantities both RECONCILED, and publication was still refused -
listing `monetary reconciliation outcome
ReconciliationOutcome.RECONCILED` as the blocker. The SUCCESSFUL
outcome was reported as its own obstacle.

Cause: the report stored `str(money.outcome)`.
`ReconciliationOutcome` is a `(str, Enum)`, so the member compares
equal to `'RECONCILED'` but its `str()` is
`'ReconciliationOutcome.RECONCILED'`. `QuantityOutcome` is a plain
class of string constants, where `str()` IS the bare value - so the
identical idiom was correct for one type and wrong for the other,
which is why nothing looked out of place.

A gate that always blocks is as broken as one that never does: the
first time it mattered, publication would have been refused and the
message would have sent someone looking at the reconciliation, which
was perfect.
"""
from __future__ import annotations

import pytest

from app.reconciliation.engine import ReconciliationOutcome
from app.reconciliation.quantities import QuantityOutcome


class TestTheEnumsDifferInStrButNotInEquality:
    """The measurement that explains the defect, kept executable."""

    def test_the_monetary_outcome_is_a_str_enum(self) -> None:
        assert issubclass(ReconciliationOutcome, str)

    def test_its_str_is_not_its_value(self) -> None:
        """This is the whole defect in one assertion."""
        member = ReconciliationOutcome.RECONCILED
        assert str(member) == "ReconciliationOutcome.RECONCILED"
        assert member.value == "RECONCILED"
        assert str(member) != member.value

    def test_the_member_itself_compares_equal_to_the_bare_string(self) -> None:
        """So comparing the MEMBER is safe; comparing its `str()` is not."""
        assert ReconciliationOutcome.RECONCILED == "RECONCILED"

    def test_the_quantity_outcome_is_a_plain_string_constant(self) -> None:
        """Where the same idiom is harmless - hence the invisibility."""
        assert QuantityOutcome.RECONCILED == "RECONCILED"
        assert str(QuantityOutcome.RECONCILED) == "RECONCILED"


class TestTheGateBlocksOnTheRightSide:
    """Both directions. A gate is only a control if it can do both."""

    @staticmethod
    def _blockers(money_outcome: str) -> list[str]:
        """The gate's own expression, applied to a stored outcome."""
        blockers: list[str] = []
        if money_outcome != "RECONCILED":
            blockers.append(f"monetary reconciliation outcome {money_outcome}")
        return blockers

    def test_a_reconciled_outcome_does_not_block(self) -> None:
        stored = ReconciliationOutcome.RECONCILED.value
        assert self._blockers(stored) == []

    @pytest.mark.parametrize(
        "member",
        [
            ReconciliationOutcome.COUNT_DIFFERENCE,
            ReconciliationOutcome.AMOUNT_DIFFERENCE,
            ReconciliationOutcome.COUNT_AND_AMOUNT_DIFFERENCE,
        ],
    )
    def test_every_difference_kind_still_blocks(
        self, member: ReconciliationOutcome
    ) -> None:
        """There is no bare `DIFFERENCE` member, deliberately.

        The engine separates a COUNT difference from an AMOUNT one, so a
        verdict says which measurement disagreed. All three must block,
        and they are listed by name rather than derived from the enum -
        a derived list would shrink silently if a member were removed.
        """
        assert self._blockers(member.value) == [
            f"monetary reconciliation outcome {member.value}"
        ]

    def test_every_non_reconciled_member_blocks(self) -> None:
        """The completeness check on the test above.

        Named members catch a removal; this catches an ADDITION - a new
        outcome must not default to publishable.
        """
        for member in ReconciliationOutcome:
            blocked = self._blockers(member.value) != []
            assert blocked is (member is not ReconciliationOutcome.RECONCILED), (
                f"{member.name} is on the wrong side of the gate"
            )

    def test_an_unmeasured_outcome_still_blocks(self) -> None:
        """`NOT_MEASURED` must never pass for a reconciliation."""
        stored = ReconciliationOutcome.NOT_MEASURED.value
        assert self._blockers(stored) != []

    def test_the_defective_form_would_have_blocked_a_success(self) -> None:
        """The regression, stated as the thing that must not come back."""
        defective = str(ReconciliationOutcome.RECONCILED)
        assert self._blockers(defective) != [], (
            "storing str(outcome) must be recognised as the defect: it "
            "blocks publication of a perfectly reconciled import"
        )


class TestRegistrationConsultsTheAllowListRatherThanAsserting:
    """The approval must come from the owner's recorded decision.

    ⚠ `EXECUTABLE_PURCHASING_DATASETS` held `{"ME2K_6400"}` from the
    owner's approval of the 122 business column names and was **never
    consulted** by `register_version`, which passed a hardcoded
    `mapping_approved=False`. So an approved dataset could not be
    published, and the only ways out were both wrong: an `UPDATE` of the
    flag (owner section 7's *"manually toggle database flags to bypass
    the publication workflow"*) or hardcoding `True` (which makes a
    successful conversion its own approval).

    Reading the allow-list is the pattern `real_fi_import` already uses.
    """

    def test_an_unapproved_dataset_registers_as_unapproved(self) -> None:
        """The refusing direction, which is what makes it a control.

        Evaluated as the registration does: membership of the
        allow-list. If this ever returned True for an unlisted dataset,
        the gate would pass for a mapping nobody approved.
        """
        from app.datasets.purchasing_sources import (
            EXECUTABLE_PURCHASING_DATASETS,
        )

        # ⚠ `ME2N_6400` WAS IN THIS LIST AND WAS REMOVED ON 2026-12-07,
        # when the owner approved its business column names. That is a
        # change in the FACT, not a weakening of the control: the
        # remaining three are still unapproved, so the refusing
        # direction is still exercised. Lifting a gate must not delete
        # its proof - re-point the refusal at a still-gated subject.
        #
        # The per-company control: a dataset whose T-Code IS approved must
        # not inherit approval for another company. `ME2K_1885` played that
        # role until the owner approved it 2026-12-09; `ME2K_9999`, a
        # company with no approval, keeps the control exercised.
        for unapproved in ("ME2L_6400", "ME2M_6400", "ME2K_9999"):
            assert (unapproved in EXECUTABLE_PURCHASING_DATASETS) is False

    def test_the_approved_datasets_register_as_approved(self) -> None:
        from app.datasets.purchasing_sources import (
            EXECUTABLE_PURCHASING_DATASETS,
        )

        assert ("ME2K_6400" in EXECUTABLE_PURCHASING_DATASETS) is True
        # ME2N_6400 approved 2026-12-07 (business column names, one
        # column per twin pair, its own table `purchasing.me2n`).
        assert ("ME2N_6400" in EXECUTABLE_PURCHASING_DATASETS) is True
        # ME2N_1885 approved 2026-12-07: 46 names REUSED from
        # ME2N_6400's approved vocabulary, company code by owner ruling
        # (the extract carries a plant, not a company code), 6
        # column-shifted rows quarantined whole.
        assert ("ME2N_1885" in EXECUTABLE_PURCHASING_DATASETS) is True

    def test_the_allow_list_is_exactly_what_the_owner_approved(self) -> None:
        """Pinned by EQUALITY, not membership.

        Two membership tests cannot notice a third dataset appearing.
        An allow-list that grows by accident is the whole hazard here,
        so the set is asserted in full.
        """
        from app.datasets.purchasing_sources import (
            EXECUTABLE_PURCHASING_DATASETS,
        )

        # ME2J_1885/ME2J_6400 added 2026-12-08 on the owner's approval (holds ME2J-3).
        # ME2K_1885 added 2026-12-09 ("then start me2k import" + name rulings).
        approved = frozenset(
            {"ME2K_6400", "ME2K_1885", "ME2N_6400", "ME2N_1885", "ME2J_1885", "ME2J_6400"}
        )
        assert approved == EXECUTABLE_PURCHASING_DATASETS
