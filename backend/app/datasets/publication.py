"""Phase D4: controlled dataset-version publication.

WHAT THIS REUSES, AND WHY THAT MATTERS
--------------------------------------
§12: *"Reuse the existing dataset-version lifecycle and completeness
architecture."* Three things already exist and are referenced, not
restated:

* `app.importer.loading.LoadState` - the ten lifecycle states. This
  module imports that enum. A second copy would drift, and a drifted
  copy of a state machine means two components disagreeing about whether
  data is visible.
* `app.datasets.completeness.DatasetCompleteness` - the seven
  independent dimensions. §12: *"Do not introduce a single misleading
  is_complete flag."* This module reads the dimensions and never
  collapses them.
* `app.importer.registration.PublicationRequirement` - the requirement
  vocabulary. A publication decision cites those, not prose.

So what is genuinely new here is only the TRANSITION RULES and the
VERIFICATION GATE.

WHY TRANSITIONS ARE A TABLE, NOT `if` STATEMENTS
------------------------------------------------
`_ALLOWED` is explicit and total. Every state names its legal
successors, so an illegal transition is impossible to express rather
than merely unlikely to be written. The states that matter most are the
ones with NO successors: `PUBLISHED` can only go to `SUPERSEDED`, and
`SUPERSEDED` goes nowhere. A published version cannot quietly re-enter
`IMPORTING` and start mutating under live retrieval.

WHY THERE IS NO FORCE-PUBLISH
-----------------------------
§11: *"Do not provide a generic force-publish bypass."* `publish()` has
no `force` parameter. An exceptional publication goes through
`ExceptionalPublication`, which requires a named authorizer, a reason,
and the specific limitations being accepted - and those limitations are
then carried into the user-visible notices. The difference is not
cosmetic: a `force=True` flag publishes silently, while this records WHO
accepted WHAT and shows it to every reader.

WHY A FAILED PUBLICATION LEAVES THE PREVIOUS VERSION SERVING
------------------------------------------------------------
§12. `PublicationLedger.publish` computes the new pointer and only then
swaps it, so a refusal raises before anything moves. The previously
published version keeps serving throughout, which is why the pointer is
a single value rather than a flag on each version - two flags can both
be true for a moment, and in that moment totals double.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Final

from app.datasets.completeness import (
    DatasetCompleteness,
)
from app.importer.loading import LoadState
from app.importer.registration import PublicationRequirement

__all__ = [
    "ExceptionalPublication",
    "PublicationError",
    "PublicationLedger",
    "PublicationVerification",
    "DatasetVersion",
    "assert_transition_allowed",
    "verify_publishable",
]


class PublicationError(RuntimeError):
    """Raised when a transition or publication is not permitted."""


#: Legal successors for every state. Total by construction: a state
#: missing from this table raises rather than defaulting to permissive.
_ALLOWED: Final[Mapping[LoadState, frozenset[LoadState]]] = {
    LoadState.REGISTERED: frozenset({
        LoadState.IMPORTING, LoadState.FAILED, LoadState.SUPERSEDED,
    }),
    LoadState.IMPORTING: frozenset({
        LoadState.IMPORTING, LoadState.INTERRUPTED, LoadState.FAILED,
        LoadState.LOADED,
    }),
    LoadState.INTERRUPTED: frozenset({
        LoadState.IMPORTING, LoadState.FAILED, LoadState.SUPERSEDED,
    }),
    LoadState.FAILED: frozenset({
        # A failed run may be retried from scratch or abandoned. It may
        # NOT go straight to LOADED: the owner's section 7 requires a
        # diagnosis, and a failed run's records are of unknown extent.
        LoadState.REGISTERED, LoadState.SUPERSEDED,
    }),
    LoadState.LOADED: frozenset({
        LoadState.VALIDATING, LoadState.FAILED, LoadState.SUPERSEDED,
    }),
    LoadState.VALIDATING: frozenset({
        LoadState.READY_FOR_APPROVAL, LoadState.RECONCILIATION_FAILED,
        LoadState.FAILED,
    }),
    LoadState.RECONCILIATION_FAILED: frozenset({
        # Investigation may clear it (back to VALIDATING for a re-measure)
        # or it may be abandoned. It may NOT go directly to PUBLISHED:
        # that would be the force-publish bypass section 11 forbids.
        LoadState.VALIDATING, LoadState.SUPERSEDED, LoadState.FAILED,
    }),
    LoadState.READY_FOR_APPROVAL: frozenset({
        LoadState.PUBLISHED, LoadState.RECONCILIATION_FAILED,
        LoadState.SUPERSEDED,
    }),
    LoadState.PUBLISHED: frozenset({LoadState.SUPERSEDED}),
    LoadState.SUPERSEDED: frozenset(),
}

#: States whose records must never be visible to ordinary retrieval.
#: Everything that is not PUBLISHED, stated positively so a new state
#: added to the enum is hidden by default rather than exposed.
VISIBLE_STATES: Final[frozenset[LoadState]] = frozenset({
    LoadState.PUBLISHED
})


def assert_transition_allowed(
    current: LoadState, target: LoadState
) -> None:
    """Refuse an illegal lifecycle transition."""
    try:
        allowed = _ALLOWED[current]
    except KeyError as exc:  # pragma: no cover - enum is exhaustive
        raise PublicationError(
            f"state {current.value} has no transition rule; a state "
            f"without one must not default to permissive"
        ) from exc
    if target not in allowed:
        raise PublicationError(
            f"transition {current.value} -> {target.value} is not "
            f"permitted. Allowed from {current.value}: "
            f"{sorted(s.value for s in allowed) or 'none (terminal)'}."
        )


@dataclass(frozen=True)
class ExceptionalPublication:
    """An owner-authorized publication with known limitations.

    Not a bypass. A bypass hides what it skipped; this records it and
    carries it into `notices()`, so every reader of the data sees the
    same limitations the authorizer accepted.
    """

    authorized_by: str
    reason: str
    accepted_limitations: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.authorized_by.strip():
            raise PublicationError(
                "an exceptional publication needs a named authorizer; "
                "'approved' with no author is not an authorization"
            )
        if not self.reason.strip():
            raise PublicationError(
                "an exceptional publication needs a stated reason"
            )
        if not self.accepted_limitations:
            raise PublicationError(
                "an exceptional publication must name the limitations "
                "being accepted. If there are none, publish normally - "
                "an exception with no named limitation is a "
                "force-publish bypass by another name."
            )


@dataclass(frozen=True)
class DatasetVersion:
    """One importable, publishable version of a dataset."""

    dataset_version_id: str
    dataset_id: str
    mapping_version: str
    state: LoadState = LoadState.REGISTERED
    completeness: DatasetCompleteness | None = None
    #: Requirements satisfied so far, cited rather than remembered.
    satisfied_requirements: frozenset[PublicationRequirement] = (
        frozenset()
    )
    required_requirements: frozenset[PublicationRequirement] = frozenset()
    reconciled: bool | None = None
    checkpoint_consistent: bool | None = None
    layout_verified: bool = False
    source_manifest_verified: bool = False
    mapping_approved: bool = False
    quarantine_policy_approved: bool = False
    import_acknowledged: bool = False
    exceptional: ExceptionalPublication | None = None

    @property
    def visible_to_retrieval(self) -> bool:
        """Whether ordinary retrieval may return this version's records.

        §12: *"Do not expose partially imported data."* Stated as a
        whitelist so an unrecognised state is hidden.
        """
        return self.state in VISIBLE_STATES

    def with_state(self, target: LoadState) -> DatasetVersion:
        assert_transition_allowed(self.state, target)
        return replace(self, state=target)


@dataclass(frozen=True)
class PublicationVerification:
    """The nine §12 verifications, each pass/fail with a reason."""

    checks: tuple[tuple[str, bool, str], ...]

    @property
    def passed(self) -> bool:
        return all(ok for _, ok, _ in self.checks)

    @property
    def failures(self) -> tuple[str, ...]:
        return tuple(
            f"{name}: {why}" for name, ok, why in self.checks if not ok
        )

    def describe(self) -> str:
        return "\n".join(
            f"{'PASS' if ok else 'FAIL'} {name} — {why}"
            for name, ok, why in self.checks
        )


def verify_publishable(
    version: DatasetVersion,
) -> PublicationVerification:
    """Run the nine verifications §12 requires before publication.

    Returns evidence rather than a boolean, so a refusal can say which
    requirement failed. Nothing here mutates the version.
    """
    checks: list[tuple[str, bool, str]] = []

    checks.append((
        "authoritative_source_manifest",
        version.source_manifest_verified,
        "source manifest verified"
        if version.source_manifest_verified
        else "no verified manifest: which files were imported is not "
             "established",
    ))
    checks.append((
        "approved_mapping_version",
        version.mapping_approved,
        f"mapping {version.mapping_version} approved"
        if version.mapping_approved
        else f"mapping {version.mapping_version} is not approved; a "
             f"successful conversion is not a mapping approval",
    ))
    checks.append((
        "verified_layout",
        version.layout_verified,
        "layout verified against the delivered header"
        if version.layout_verified
        else "layout not verified; a column map is not proof of the "
             "delivered layout, and a map describes one extraction run "
             "(measured: KSB1_6400's two runs carry the same 139 columns "
             "with only 57/139 positions equal)",
    ))
    completed = version.state in (
        LoadState.LOADED,
        LoadState.VALIDATING,
        LoadState.READY_FOR_APPROVAL,
    )
    checks.append((
        "completed_import",
        completed,
        f"import reached {version.state.value}"
        if completed
        else f"state {version.state.value} is not a completed import",
    ))
    checks.append((
        "valid_checkpoint_state",
        version.checkpoint_consistent is True,
        "checkpoint matches persisted records"
        if version.checkpoint_consistent is True
        else "checkpoint consistency not established; a checkpoint "
             "ahead of committed records would hide missing rows",
    ))
    checks.append((
        "reconciliation_evidence",
        version.reconciled is True,
        "reconciliation measured and balanced"
        if version.reconciled is True
        else (
            "reconciliation difference recorded"
            if version.reconciled is False
            else "reconciliation not measured; absence of a measurement "
                 "is not a pass"
        ),
    ))
    checks.append((
        "approved_quarantine_policy",
        version.quarantine_policy_approved,
        "quarantine policy approved for this dataset"
        if version.quarantine_policy_approved
        else "quarantine policy not approved; field-level null "
             "substitution must be approved per dataset, never by "
             "default",
    ))

    missing = version.required_requirements - version.satisfied_requirements
    checks.append((
        "completeness_evidence",
        not missing and version.completeness is not None,
        "all declared publication requirements satisfied"
        if not missing and version.completeness is not None
        else (
            "no completeness record"
            if version.completeness is None
            else "unsatisfied requirements: "
                 + ", ".join(sorted(r.value for r in missing))
        ),
    ))

    blocking: tuple[str, ...] = ()
    if version.completeness is not None:
        blocking = version.completeness.blocking_dimensions
    authorized = (
        not blocking or version.exceptional is not None
    )
    checks.append((
        "authorized_publication_decision",
        authorized,
        (
            f"exceptional publication authorized by "
            f"{version.exceptional.authorized_by}"
            if blocking and version.exceptional is not None
            else "no blocking completeness dimension"
        )
        if authorized
        else f"blocking completeness dimension(s) {list(blocking)} "
             f"require explicit owner authorization",
    ))

    return PublicationVerification(checks=tuple(checks))


class PublicationLedger:
    """Which version of each dataset is published, and its history.

    One pointer per dataset, so retrieval, counts, totals, attachments
    and exports all resolve the SAME version (§12). Two independent
    "published" flags could both be true momentarily, and in that moment
    a total double-counts.
    """

    def __init__(self) -> None:
        self._published: dict[str, str] = {}
        self._versions: dict[str, DatasetVersion] = {}
        self._history: list[tuple[str, str, str, str]] = []

    def register(self, version: DatasetVersion) -> None:
        if version.dataset_version_id in self._versions:
            raise PublicationError(
                f"version {version.dataset_version_id} is already "
                f"registered; a re-registration would discard its "
                f"lifecycle history"
            )
        self._versions[version.dataset_version_id] = version
        self._history.append((
            version.dataset_version_id,
            "",
            version.state.value,
            "registered",
        ))

    def get(self, dataset_version_id: str) -> DatasetVersion:
        try:
            return self._versions[dataset_version_id]
        except KeyError as exc:
            raise PublicationError(
                f"unknown dataset version {dataset_version_id!r}"
            ) from exc

    def transition(
        self, dataset_version_id: str, target: LoadState, *, note: str = ""
    ) -> DatasetVersion:
        current = self.get(dataset_version_id)
        moved = current.with_state(target)
        self._versions[dataset_version_id] = moved
        self._history.append((
            dataset_version_id,
            current.state.value,
            target.value,
            note,
        ))
        return moved

    def published_version_id(self, dataset_id: str) -> str | None:
        return self._published.get(dataset_id)

    def published_version(
        self, dataset_id: str
    ) -> DatasetVersion | None:
        vid = self._published.get(dataset_id)
        return None if vid is None else self._versions[vid]

    def publish(self, dataset_version_id: str) -> DatasetVersion:
        """Verify, then atomically swap the dataset's published pointer.

        No `force` parameter, by §11. Verification runs BEFORE anything
        moves, so a refusal leaves the previously published version
        serving untouched.
        """
        version = self.get(dataset_version_id)

        # Checked FIRST, before verification and before the transition
        # guard. Both of those would otherwise fire on an already-
        # published version and report it as unverifiable or as an
        # illegal transition - true but misleading, because the real
        # answer is that there is nothing to do. A confusing diagnostic
        # on a no-op invites a retry with force.
        if self._published.get(version.dataset_id) == dataset_version_id:
            raise PublicationError(
                f"version {dataset_version_id} is already the published "
                f"version of {version.dataset_id}; publishing it again "
                f"would be a no-op"
            )

        verification = verify_publishable(version)
        if not verification.passed:
            raise PublicationError(
                f"version {dataset_version_id} is not publishable:\n"
                + "\n".join(f"  - {f}" for f in verification.failures)
                + "\n\nThere is no force-publish option. An exceptional "
                "publication requires an ExceptionalPublication naming "
                "the authorizer, the reason and the accepted limitations."
            )
        assert_transition_allowed(version.state, LoadState.PUBLISHED)

        previous = self._published.get(version.dataset_id)

        # Single assignment = the atomic swap. Supersede the old version
        # only after the pointer moves, so no interval has two published.
        self._published[version.dataset_id] = dataset_version_id
        self._versions[dataset_version_id] = replace(
            version, state=LoadState.PUBLISHED
        )
        self._history.append((
            dataset_version_id,
            version.state.value,
            LoadState.PUBLISHED.value,
            f"published (previous: {previous or 'none'})",
        ))
        if previous is not None:
            old = self._versions[previous]
            self._versions[previous] = replace(
                old, state=LoadState.SUPERSEDED
            )
            self._history.append((
                previous,
                old.state.value,
                LoadState.SUPERSEDED.value,
                f"superseded by {dataset_version_id}",
            ))
        return self._versions[dataset_version_id]

    def history(
        self, dataset_version_id: str | None = None
    ) -> tuple[tuple[str, str, str, str], ...]:
        """Audit trail. Append-only: nothing here removes an entry."""
        if dataset_version_id is None:
            return tuple(self._history)
        return tuple(
            h for h in self._history if h[0] == dataset_version_id
        )

    def visible_version_ids(self) -> frozenset[str]:
        """Exactly the version ids ordinary retrieval may read."""
        return frozenset(
            vid
            for vid, v in self._versions.items()
            if v.visible_to_retrieval
        )

    def notices_for(self, dataset_id: str) -> tuple[str, ...]:
        """User-visible completeness notices for the published version.

        An exceptional publication's accepted limitations are included,
        so a reader sees what the authorizer accepted.
        """
        version = self.published_version(dataset_id)
        if version is None:
            return (
                f"No published version of {dataset_id}: no records are "
                f"retrievable.",
            )
        out: list[str] = []
        if version.completeness is not None:
            out.extend(version.completeness.notices())
        if version.exceptional is not None:
            out.append(
                f"EXCEPTIONAL PUBLICATION authorized by "
                f"{version.exceptional.authorized_by}: "
                f"{version.exceptional.reason}"
            )
            out.extend(
                f"Accepted limitation — {lim}"
                for lim in version.exceptional.accepted_limitations
            )
        return tuple(out)
