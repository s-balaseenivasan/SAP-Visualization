"""Phase D4: controlled publication.

Two properties carry the weight here:

* **Nothing but PUBLISHED is visible.** Asserted over the whole
  `LoadState` enum, so adding a state later cannot quietly expose
  partially imported data.
* **A failed publication leaves the previous version serving.** Asserted
  by publishing a good version, then attempting a bad one, then checking
  the pointer did not move.
"""
from __future__ import annotations

import inspect

import pytest

from app.datasets.completeness import (
    CompletenessState,
    DatasetCompleteness,
    DimensionStatus,
)
from app.datasets.publication import (
    VISIBLE_STATES,
    DatasetVersion,
    ExceptionalPublication,
    PublicationError,
    PublicationLedger,
    assert_transition_allowed,
    verify_publishable,
)
from app.importer.loading import LoadState
from app.importer.registration import PublicationRequirement


def completeness(
    *, reconciliation: DimensionStatus | None = None
) -> DatasetCompleteness:
    verified = DimensionStatus(
        CompletenessState.VERIFIED_COMPLETE, "measured 2026-12-05"
    )
    return DatasetCompleteness(
        dataset_id="DS",
        t_code="FBL1N",
        company_code="6400",
        transaction_records=verified,
        source_layout_verification=verified,
        column_mapping_approval=verified,
        reconciliation=reconciliation or verified,
        attachment_availability=verified,
        import_processing=verified,
        publication_readiness=verified,
    )


def ready(
    *,
    vid: str = "v1",
    dataset: str = "DS",
    state: LoadState = LoadState.READY_FOR_APPROVAL,
    comp: DatasetCompleteness | None = None,
    exceptional: ExceptionalPublication | None = None,
) -> DatasetVersion:
    """A version satisfying every verification."""
    return DatasetVersion(
        dataset_version_id=vid,
        dataset_id=dataset,
        mapping_version="m1",
        state=state,
        completeness=comp if comp is not None else completeness(),
        reconciled=True,
        checkpoint_consistent=True,
        layout_verified=True,
        source_manifest_verified=True,
        mapping_approved=True,
        quarantine_policy_approved=True,
        import_acknowledged=True,
        exceptional=exceptional,
    )


class TestLifecycleTransitions:
    @pytest.mark.parametrize(
        ("current", "target"),
        [
            (LoadState.REGISTERED, LoadState.IMPORTING),
            (LoadState.IMPORTING, LoadState.INTERRUPTED),
            (LoadState.INTERRUPTED, LoadState.IMPORTING),
            (LoadState.IMPORTING, LoadState.LOADED),
            (LoadState.LOADED, LoadState.VALIDATING),
            (LoadState.VALIDATING, LoadState.READY_FOR_APPROVAL),
            (LoadState.VALIDATING, LoadState.RECONCILIATION_FAILED),
            (LoadState.RECONCILIATION_FAILED, LoadState.VALIDATING),
            (LoadState.READY_FOR_APPROVAL, LoadState.PUBLISHED),
            (LoadState.PUBLISHED, LoadState.SUPERSEDED),
        ],
    )
    def test_legal_transitions_are_permitted(
        self, current: LoadState, target: LoadState
    ) -> None:
        assert_transition_allowed(current, target)

    @pytest.mark.parametrize(
        ("current", "target"),
        [
            # A published version must not re-enter import and mutate
            # under live retrieval.
            (LoadState.PUBLISHED, LoadState.IMPORTING),
            (LoadState.PUBLISHED, LoadState.LOADED),
            # This one would BE the force-publish bypass.
            (LoadState.RECONCILIATION_FAILED, LoadState.PUBLISHED),
            # A failed run needs diagnosis, not promotion.
            (LoadState.FAILED, LoadState.LOADED),
            (LoadState.FAILED, LoadState.PUBLISHED),
            # Skipping validation entirely.
            (LoadState.LOADED, LoadState.PUBLISHED),
            (LoadState.IMPORTING, LoadState.PUBLISHED),
            (LoadState.REGISTERED, LoadState.PUBLISHED),
            # Terminal.
            (LoadState.SUPERSEDED, LoadState.PUBLISHED),
            (LoadState.SUPERSEDED, LoadState.IMPORTING),
        ],
    )
    def test_illegal_transitions_are_refused(
        self, current: LoadState, target: LoadState
    ) -> None:
        with pytest.raises(PublicationError, match="not permitted"):
            assert_transition_allowed(current, target)

    def test_every_state_has_a_transition_rule(self) -> None:
        """A state missing from the table must not default to
        permissive, so the table is checked for totality."""
        for state in LoadState:
            try:
                assert_transition_allowed(state, state)
            except PublicationError as exc:
                assert "no transition rule" not in str(exc), state

    def test_superseded_is_terminal(self) -> None:
        for target in LoadState:
            with pytest.raises(PublicationError):
                assert_transition_allowed(LoadState.SUPERSEDED, target)

    def test_with_state_refuses_an_illegal_move(self) -> None:
        v = ready(state=LoadState.PUBLISHED)
        with pytest.raises(PublicationError):
            v.with_state(LoadState.IMPORTING)


class TestOnlyPublishedIsVisible:
    """§12: *"Do not expose partially imported data."*"""

    def test_exactly_one_state_is_visible(self) -> None:
        assert frozenset({LoadState.PUBLISHED}) == VISIBLE_STATES

    @pytest.mark.parametrize("state", list(LoadState))
    def test_visibility_matches_the_whitelist(
        self, state: LoadState
    ) -> None:
        v = ready(state=state)
        assert v.visible_to_retrieval == (state is LoadState.PUBLISHED)

    def test_an_importing_version_is_not_visible(self) -> None:
        assert not ready(state=LoadState.IMPORTING).visible_to_retrieval

    def test_a_reconciliation_failed_version_is_not_visible(
        self,
    ) -> None:
        assert not ready(
            state=LoadState.RECONCILIATION_FAILED
        ).visible_to_retrieval

    def test_the_ledger_lists_only_visible_ids(self) -> None:
        led = PublicationLedger()
        led.register(ready(vid="v1", dataset="A"))
        led.register(ready(vid="v2", dataset="B"))
        assert led.visible_version_ids() == frozenset()
        led.publish("v1")
        assert led.visible_version_ids() == frozenset({"v1"})


class TestTheNineVerifications:
    def test_a_fully_verified_version_passes(self) -> None:
        assert verify_publishable(ready()).passed

    def test_there_are_nine_checks(self) -> None:
        assert len(verify_publishable(ready()).checks) == 9

    def test_a_bare_version_fails_every_substantive_check(self) -> None:
        bare = DatasetVersion(
            dataset_version_id="v1",
            dataset_id="DS",
            mapping_version="m1",
            state=LoadState.READY_FOR_APPROVAL,
        )
        v = verify_publishable(bare)
        assert not v.passed
        assert len(v.failures) == 7

    def test_an_unmeasured_reconciliation_is_not_a_pass(self) -> None:
        import dataclasses

        v = verify_publishable(
            dataclasses.replace(ready(), reconciled=None)
        )
        assert not v.passed
        assert any("not measured" in f for f in v.failures)

    def test_a_reconciliation_difference_fails(self) -> None:
        import dataclasses

        v = verify_publishable(
            dataclasses.replace(ready(), reconciled=False)
        )
        assert not v.passed
        assert any("difference recorded" in f for f in v.failures)

    def test_an_unapproved_mapping_fails(self) -> None:
        import dataclasses

        v = verify_publishable(
            dataclasses.replace(ready(), mapping_approved=False)
        )
        assert not v.passed
        assert any("not approved" in f for f in v.failures)

    def test_an_unverified_layout_fails(self) -> None:
        import dataclasses

        v = verify_publishable(
            dataclasses.replace(ready(), layout_verified=False)
        )
        assert not v.passed
        # The refusal must cite a MEASUREMENT, not just say no. It cited
        # "KSB1_1885 agrees at 36/130" until 2026-12-07, when that figure was
        # re-measured and found stale (POSITION_VERIFIED 132/132 and 130/130).
        assert any("not proof" in f and "57/139" in f for f in v.failures)

    def test_an_unapproved_quarantine_policy_fails(self) -> None:
        import dataclasses

        v = verify_publishable(
            dataclasses.replace(
                ready(), quarantine_policy_approved=False
            )
        )
        assert not v.passed

    def test_unsatisfied_requirements_are_named(self) -> None:
        import dataclasses

        v = verify_publishable(
            dataclasses.replace(
                ready(),
                required_requirements=frozenset({
                    PublicationRequirement.OWNER_APPROVAL_RECORDED
                }),
            )
        )
        assert not v.passed
        assert any("owner_approval_recorded" in f for f in v.failures)

    def test_a_blocking_dimension_needs_authorization(self) -> None:
        blocked = completeness(
            reconciliation=DimensionStatus(
                CompletenessState.RECONCILIATION_DIFFERENCE,
                "difference of 2 records measured",
            )
        )
        v = verify_publishable(ready(comp=blocked))
        assert not v.passed
        assert any("owner authorization" in f for f in v.failures)

    def test_an_authorized_exception_satisfies_that_check(self) -> None:
        blocked = completeness(
            reconciliation=DimensionStatus(
                CompletenessState.RECONCILIATION_DIFFERENCE,
                "difference of 2 records measured",
            )
        )
        v = verify_publishable(
            ready(
                comp=blocked,
                exceptional=ExceptionalPublication(
                    authorized_by="project owner",
                    reason="historical gap accepted",
                    accepted_limitations=("2 records missing",),
                ),
            )
        )
        assert v.passed

    def test_the_description_shows_pass_and_fail(self) -> None:
        text = verify_publishable(ready()).describe()
        assert "PASS" in text
        assert "FAIL" not in text


class TestThereIsNoForcePublish:
    def test_publish_takes_no_force_parameter(self) -> None:
        params = set(
            inspect.signature(PublicationLedger.publish).parameters
        )
        for forbidden in ("force", "override", "skip_checks", "bypass"):
            assert forbidden not in params

    def test_an_exception_must_name_an_authorizer(self) -> None:
        with pytest.raises(PublicationError, match="named authorizer"):
            ExceptionalPublication(
                authorized_by="  ",
                reason="r",
                accepted_limitations=("x",),
            )

    def test_an_exception_must_state_a_reason(self) -> None:
        with pytest.raises(PublicationError, match="stated reason"):
            ExceptionalPublication(
                authorized_by="owner",
                reason="",
                accepted_limitations=("x",),
            )

    def test_an_exception_with_no_limitations_is_a_bypass(self) -> None:
        with pytest.raises(
            PublicationError, match="force-publish bypass"
        ):
            ExceptionalPublication(
                authorized_by="owner",
                reason="r",
                accepted_limitations=(),
            )

    def test_an_unverified_version_cannot_be_published(self) -> None:
        led = PublicationLedger()
        led.register(
            DatasetVersion(
                dataset_version_id="v1",
                dataset_id="DS",
                mapping_version="m1",
                state=LoadState.READY_FOR_APPROVAL,
            )
        )
        with pytest.raises(
            PublicationError, match="no force-publish option"
        ):
            led.publish("v1")


class TestAtomicPublication:
    def test_publishing_moves_the_pointer(self) -> None:
        led = PublicationLedger()
        led.register(ready(vid="v1"))
        assert led.published_version_id("DS") is None
        led.publish("v1")
        assert led.published_version_id("DS") == "v1"

    def test_publishing_supersedes_the_previous_version(self) -> None:
        led = PublicationLedger()
        led.register(ready(vid="v1"))
        led.register(ready(vid="v2"))
        led.publish("v1")
        led.publish("v2")
        assert led.published_version_id("DS") == "v2"
        assert led.get("v1").state is LoadState.SUPERSEDED
        assert led.get("v2").state is LoadState.PUBLISHED

    def test_only_one_version_is_ever_published_per_dataset(
        self,
    ) -> None:
        led = PublicationLedger()
        led.register(ready(vid="v1"))
        led.register(ready(vid="v2"))
        led.register(ready(vid="v3"))
        led.publish("v1")
        led.publish("v2")
        led.publish("v3")
        published = [
            vid
            for vid in ("v1", "v2", "v3")
            if led.get(vid).state is LoadState.PUBLISHED
        ]
        assert published == ["v3"]

    def test_a_failed_publication_leaves_the_previous_serving(
        self,
    ) -> None:
        """§12: *"A failed publication must leave the previous valid
        published version available."*"""
        led = PublicationLedger()
        led.register(ready(vid="good"))
        led.publish("good")
        led.register(
            DatasetVersion(
                dataset_version_id="bad",
                dataset_id="DS",
                mapping_version="m1",
                state=LoadState.READY_FOR_APPROVAL,
            )
        )
        with pytest.raises(PublicationError):
            led.publish("bad")
        assert led.published_version_id("DS") == "good"
        assert led.get("good").state is LoadState.PUBLISHED
        assert led.get("bad").state is LoadState.READY_FOR_APPROVAL

    def test_republishing_the_same_version_is_refused(self) -> None:
        led = PublicationLedger()
        led.register(ready(vid="v1"))
        led.publish("v1")
        with pytest.raises(PublicationError, match="already the published"):
            led.publish("v1")

    def test_two_datasets_publish_independently(self) -> None:
        led = PublicationLedger()
        led.register(ready(vid="a1", dataset="A"))
        led.register(ready(vid="b1", dataset="B"))
        led.publish("a1")
        assert led.published_version_id("A") == "a1"
        assert led.published_version_id("B") is None

    def test_a_double_registration_is_refused(self) -> None:
        led = PublicationLedger()
        led.register(ready(vid="v1"))
        with pytest.raises(PublicationError, match="already registered"):
            led.register(ready(vid="v1"))

    def test_an_unknown_version_is_refused(self) -> None:
        with pytest.raises(PublicationError, match="unknown dataset"):
            PublicationLedger().get("nope")


class TestAuditHistory:
    def test_registration_and_publication_are_recorded(self) -> None:
        led = PublicationLedger()
        led.register(ready(vid="v1"))
        led.publish("v1")
        history = led.history("v1")
        assert len(history) == 2
        assert history[0][3] == "registered"
        assert "published" in history[1][3]

    def test_supersession_is_recorded_for_the_old_version(self) -> None:
        led = PublicationLedger()
        led.register(ready(vid="v1"))
        led.register(ready(vid="v2"))
        led.publish("v1")
        led.publish("v2")
        assert any(
            "superseded by v2" in h[3] for h in led.history("v1")
        )

    def test_history_is_append_only(self) -> None:
        led = PublicationLedger()
        # REGISTERED, so the two moves below are legal ones. A version
        # in READY_FOR_APPROVAL cannot return to IMPORTING, which the
        # transition table correctly refuses.
        led.register(ready(vid="v1", state=LoadState.REGISTERED))
        before = len(led.history())
        led.transition("v1", LoadState.IMPORTING, note="start")
        led.transition("v1", LoadState.INTERRUPTED, note="stop")
        assert len(led.history()) == before + 2

    def test_a_refused_transition_records_nothing(self) -> None:
        led = PublicationLedger()
        led.register(ready(vid="v1", state=LoadState.PUBLISHED))
        before = len(led.history())
        with pytest.raises(PublicationError):
            led.transition("v1", LoadState.IMPORTING)
        assert len(led.history()) == before


class TestUserVisibleNotices:
    def test_an_unpublished_dataset_says_so(self) -> None:
        led = PublicationLedger()
        led.register(ready(vid="v1"))
        notices = led.notices_for("DS")
        assert any("No published version" in n for n in notices)

    def test_accepted_limitations_reach_the_reader(self) -> None:
        blocked = completeness(
            reconciliation=DimensionStatus(
                CompletenessState.RECONCILIATION_DIFFERENCE,
                "2 records unaccounted for",
            )
        )
        led = PublicationLedger()
        led.register(
            ready(
                vid="v1",
                comp=blocked,
                exceptional=ExceptionalPublication(
                    authorized_by="project owner",
                    reason="accepted known gap",
                    accepted_limitations=(
                        "2 records are not retrievable",
                    ),
                ),
            )
        )
        led.publish("v1")
        notices = led.notices_for("DS")
        assert any("EXCEPTIONAL PUBLICATION" in n for n in notices)
        assert any("project owner" in n for n in notices)
        assert any("2 records are not retrievable" in n for n in notices)

    def test_a_clean_published_dataset_has_no_blocking_notice(
        self,
    ) -> None:
        led = PublicationLedger()
        led.register(ready(vid="v1"))
        led.publish("v1")
        notices = led.notices_for("DS")
        assert not any("EXCEPTIONAL" in n for n in notices)


class TestNoCompetingStateModel:
    def test_the_lifecycle_enum_is_the_loading_one(self) -> None:
        """§12: *"Reuse existing lifecycle definitions where available
        rather than creating competing state models."*"""
        import app.datasets.publication as pub

        assert pub.LoadState is LoadState

    def test_there_is_no_single_is_complete_flag(self) -> None:
        """§12 forbids it, and `DatasetCompleteness` deliberately has
        none - so neither may a version."""
        assert not hasattr(ready(), "is_complete")
        assert not hasattr(completeness(), "is_complete")
