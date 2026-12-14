"""Phase D2: import identity, replay protection and duplicate classes.

The tests that matter most here are the ones asserting a REFUSAL, and
the ones asserting that nothing is dropped. A duplicate-detection module
that silently works is indistinguishable from one that silently deletes,
so the no-drop property is pinned explicitly rather than assumed.
"""
from __future__ import annotations

import pytest

from app.importer.identity import (
    NEVER_DROP,
    BusinessKey,
    DuplicateClass,
    DuplicateFinding,
    IdentityError,
    ImportClaim,
    ReplayVerdict,
    SourceVersion,
    classify_duplicates,
    decide_replay,
    row_digest,
)

_SHA_A = "a" * 64
_SHA_B = "b" * 64


def version(
    *,
    run: str = "RUN_1",
    path: str = "deliverables/csv/x.csv",
    sha: str = _SHA_A,
    mapping: str = "v1",
    layout: str = "fp1",
    dataset: str = "DS",
) -> SourceVersion:
    return SourceVersion(
        dataset_id=dataset,
        extraction_run=run,
        relative_path=path,
        content_sha256=sha,
        mapping_version=mapping,
        layout_fingerprint=layout,
    )


def claim(
    v: SourceVersion,
    *,
    run_id: str = "run-1",
    worker: str = "w1",
    state: str = "IMPORTING",
    expires: float = 1_000.0,
    token: int = 1,
) -> ImportClaim:
    return ImportClaim(
        version_key=v.version_key,
        import_run_id=run_id,
        worker_id=worker,
        claimed_at=0.0,
        lease_expires_at=expires,
        heartbeat_at=0.0,
        state=state,
        fencing_token=token,
    )


class TestSourceVersionIdentity:
    def test_every_component_is_required(self) -> None:
        for field_name in (
            "dataset_id",
            "extraction_run",
            "relative_path",
            "content_sha256",
            "mapping_version",
            "layout_fingerprint",
        ):
            with pytest.raises(IdentityError, match=field_name):
                version(**{_ARG[field_name]: ""})  # type: ignore[arg-type]

    def test_a_blank_component_is_refused_not_defaulted(self) -> None:
        with pytest.raises(IdentityError, match="extraction_run"):
            version(run="   ")

    def test_identical_identity_gives_an_identical_key(self) -> None:
        assert version().version_key == version().version_key

    def test_changed_content_changes_the_version_key(self) -> None:
        assert version(sha=_SHA_A).version_key != version(
            sha=_SHA_B
        ).version_key

    def test_changed_content_keeps_the_same_file_id(self) -> None:
        """A re-extraction is the same FILE, a different VERSION."""
        a, b = version(sha=_SHA_A), version(sha=_SHA_B)
        assert a.source_file_id == b.source_file_id
        assert a.same_file_as(b)

    def test_changed_mapping_changes_the_version_key(self) -> None:
        assert version(mapping="v1").version_key != version(
            mapping="v2"
        ).version_key

    def test_changed_layout_changes_the_version_key(self) -> None:
        assert version(layout="fp1").version_key != version(
            layout="fp2"
        ).version_key


class TestTheKe5zRunScopingDefectCannotRecur:
    """The measured 6,328,349-row near-miss, pinned.

    `KE5Z_final_FY2019.csv` exists in three places across two extraction
    runs. Keying identity on anything that ignores the run marks run 2's
    half of FY2019 as already imported and discards it.
    """

    PATH = "deliverables/csv/KE5Z_final_FY2019.csv"

    def run1(self) -> SourceVersion:
        return version(
            dataset="KE5Z_6400",
            run="KE5Z_6400_20090701_20190331",
            path=self.PATH,
        )

    def run2(self) -> SourceVersion:
        return version(
            dataset="KE5Z_6400",
            run="KE5Z_6400_20190401_20240331",
            path=self.PATH,
        )

    def test_the_same_filename_in_two_runs_is_two_versions(self) -> None:
        assert self.run1().version_key != self.run2().version_key

    def test_the_same_filename_in_two_runs_is_two_files(self) -> None:
        assert self.run1().source_file_id != self.run2().source_file_id
        assert not self.run1().same_file_as(self.run2())

    def test_importing_run_1_does_not_block_run_2(self) -> None:
        loaded = claim(self.run1(), run_id="run-a", state="LOADED")
        decision = decide_replay(
            self.run2(),
            prior_claims=[loaded],
            prior_versions=[self.run1()],
            now=10.0,
        )
        assert decision.verdict is ReplayVerdict.PROCEED
        assert decision.may_import

    def test_replaying_run_1_itself_is_refused(self) -> None:
        loaded = claim(self.run1(), run_id="run-a", state="LOADED")
        decision = decide_replay(
            self.run1(), prior_claims=[loaded], now=10.0
        )
        assert decision.verdict is ReplayVerdict.ALREADY_IMPORTED
        assert (
            decision.duplicate_class
            is DuplicateClass.EXACT_SOURCE_REPLAY
        )
        assert not decision.may_import


class TestReplayVerdicts:
    def test_no_history_proceeds(self) -> None:
        d = decide_replay(version(), now=0.0)
        assert d.verdict is ReplayVerdict.PROCEED

    def test_a_live_claim_blocks_a_second_worker(self) -> None:
        v = version()
        d = decide_replay(
            v, prior_claims=[claim(v, expires=1_000.0)], now=10.0
        )
        assert d.verdict is ReplayVerdict.HELD_BY_ANOTHER_WORKER
        assert not d.may_import
        assert "duplicates every" in d.reason

    def test_a_lapsed_claim_resumes_rather_than_restarting(self) -> None:
        v = version()
        d = decide_replay(
            v, prior_claims=[claim(v, expires=5.0)], now=100.0
        )
        assert d.verdict is ReplayVerdict.RESUME_EXISTING
        assert d.may_import
        assert d.existing_run_id == "run-1"

    @pytest.mark.parametrize(
        "state",
        ["LOADED", "VALIDATING", "READY_FOR_APPROVAL", "PUBLISHED"],
    )
    def test_a_completed_run_refuses_a_replay(self, state: str) -> None:
        v = version()
        d = decide_replay(
            v, prior_claims=[claim(v, state=state)], now=10.0
        )
        assert d.verdict is ReplayVerdict.ALREADY_IMPORTED

    def test_changed_content_refuses_silent_continuation(self) -> None:
        d = decide_replay(
            version(sha=_SHA_B),
            prior_versions=[version(sha=_SHA_A)],
            now=0.0,
        )
        assert d.verdict is ReplayVerdict.REFUSED_IDENTITY_CHANGED
        assert not d.may_import
        assert "content" in d.reason

    def test_changed_mapping_refuses_silent_continuation(self) -> None:
        d = decide_replay(
            version(mapping="v2"),
            prior_versions=[version(mapping="v1")],
            now=0.0,
        )
        assert d.verdict is ReplayVerdict.REFUSED_IDENTITY_CHANGED
        assert "mapping" in d.reason

    def test_a_live_claim_outranks_a_changed_identity(self) -> None:
        """Order matters: concurrency is the more urgent refusal."""
        v = version()
        d = decide_replay(
            v,
            prior_claims=[claim(v, expires=1_000.0)],
            prior_versions=[version(sha=_SHA_B)],
            now=1.0,
        )
        assert d.verdict is ReplayVerdict.HELD_BY_ANOTHER_WORKER

    def test_an_unrelated_claim_is_ignored(self) -> None:
        other = version(path="other.csv")
        d = decide_replay(
            version(), prior_claims=[claim(other)], now=0.0
        )
        assert d.verdict is ReplayVerdict.PROCEED


class TestImportClaimInvariants:
    def test_a_lease_cannot_predate_its_claim(self) -> None:
        with pytest.raises(IdentityError, match="expire before"):
            ImportClaim(
                version_key="k",
                import_run_id="r",
                worker_id="w",
                claimed_at=100.0,
                lease_expires_at=50.0,
                heartbeat_at=100.0,
            )

    def test_fencing_tokens_start_at_one(self) -> None:
        with pytest.raises(IdentityError, match="fencing"):
            ImportClaim(
                version_key="k",
                import_run_id="r",
                worker_id="w",
                claimed_at=0.0,
                lease_expires_at=1.0,
                heartbeat_at=0.0,
                fencing_token=0,
            )

    def test_liveness_is_evaluated_against_a_given_now(self) -> None:
        c = claim(version(), expires=100.0)
        assert c.is_live(now=99.0)
        assert c.is_stale(now=101.0)
        assert c.is_live(now=99.0) is not c.is_stale(now=99.0)


class TestBusinessKeyDeclaration:
    def test_an_empty_key_is_refused(self) -> None:
        with pytest.raises(IdentityError, match="no columns"):
            BusinessKey(dataset_id="DS", columns=())

    def test_a_repeated_column_is_refused(self) -> None:
        with pytest.raises(IdentityError, match="repeats"):
            BusinessKey(dataset_id="DS", columns=("a", "a"))

    def test_uniqueness_requires_evidence(self) -> None:
        with pytest.raises(IdentityError, match="without evidence"):
            BusinessKey(
                dataset_id="DS", columns=("a",), unique=True
            )

    def test_legitimacy_requires_evidence(self) -> None:
        with pytest.raises(IdentityError, match="without evidence"):
            BusinessKey(
                dataset_id="DS",
                columns=("a",),
                duplicates_legitimate=True,
            )

    def test_uniqueness_defaults_to_false(self) -> None:
        """Measured: EBELN covers two BSTYP document types, so an
        assumed-unique key would reject 25,255 real rows."""
        assert BusinessKey(dataset_id="DS", columns=("a",)).unique is False

    def test_a_missing_key_column_raises_rather_than_defaults(
        self,
    ) -> None:
        key = BusinessKey(dataset_id="DS", columns=("doc", "line"))
        with pytest.raises(IdentityError, match="missing business key"):
            key.key_of({"doc": "1"})

    def test_null_and_empty_do_not_collide(self) -> None:
        key = BusinessKey(dataset_id="DS", columns=("a",))
        assert key.key_of({"a": None}) != key.key_of({"a": ""})


class TestDuplicateClassification:
    def test_same_key_different_values_keeps_everything(self) -> None:
        rows = [
            {"doc": "1", "amt": "10"},
            {"doc": "1", "amt": "20"},
        ]
        key = BusinessKey(dataset_id="DS", columns=("doc",))
        (finding,) = classify_duplicates(rows, key=key)
        assert (
            finding.duplicate_class
            is DuplicateClass.SAME_KEY_OTHER_VALUES
        )
        assert finding.record_numbers == (1, 2)
        assert not finding.drops_records

    def test_identical_rows_are_a_possible_duplicate_posting(
        self,
    ) -> None:
        rows = [{"doc": "1", "amt": "10"}, {"doc": "1", "amt": "10"}]
        key = BusinessKey(dataset_id="DS", columns=("doc",))
        (finding,) = classify_duplicates(rows, key=key)
        assert (
            finding.duplicate_class
            is DuplicateClass.POSSIBLE_DUPLICATE_POSTING
        )
        assert "legitimate in SAP" in finding.detail

    def test_declared_legitimate_duplicates_are_labelled_so(
        self,
    ) -> None:
        rows = [{"doc": "1", "amt": "10"}, {"doc": "1", "amt": "10"}]
        key = BusinessKey(
            dataset_id="DS",
            columns=("doc",),
            duplicates_legitimate=True,
            evidence="owner-approved finding 2026-12-05",
        )
        (finding,) = classify_duplicates(rows, key=key)
        assert (
            finding.duplicate_class
            is DuplicateClass.LEGITIMATE_DUPLICATE_VALUES
        )
        assert "owner-approved" in finding.detail

    def test_without_a_key_the_relationship_is_unresolved(self) -> None:
        rows = [{"doc": "1"}, {"doc": "1"}]
        (finding,) = classify_duplicates(rows, key=None)
        assert (
            finding.duplicate_class
            is DuplicateClass.UNRESOLVED_DUPLICATE_RELATIONSHIP
        )
        assert "not established" in finding.detail

    def test_unique_rows_produce_no_findings(self) -> None:
        rows = [{"doc": "1"}, {"doc": "2"}, {"doc": "3"}]
        key = BusinessKey(dataset_id="DS", columns=("doc",))
        assert classify_duplicates(rows, key=key) == ()

    def test_record_numbers_honour_the_batch_offset(self) -> None:
        rows = [{"doc": "1"}, {"doc": "1"}]
        key = BusinessKey(dataset_id="DS", columns=("doc",))
        (finding,) = classify_duplicates(
            rows, key=key, first_record_number=5_001
        )
        assert finding.record_numbers == (5_001, 5_002)

    def test_findings_are_ordered_by_first_record(self) -> None:
        rows = [
            {"doc": "9"},
            {"doc": "1"},
            {"doc": "1"},
            {"doc": "9"},
        ]
        key = BusinessKey(dataset_id="DS", columns=("doc",))
        findings = classify_duplicates(rows, key=key)
        firsts = [f.record_numbers[0] for f in findings]
        assert firsts == sorted(firsts)

    def test_three_way_groups_are_reported_whole(self) -> None:
        rows = [{"doc": "1"}] * 3
        key = BusinessKey(dataset_id="DS", columns=("doc",))
        (finding,) = classify_duplicates(rows, key=key)
        assert finding.record_numbers == (1, 2, 3)

    def test_compare_columns_narrow_the_value_comparison(self) -> None:
        """Two rows differing ONLY outside the compared columns are
        treated as value-identical - which is how the KE5Z `SGTXT` case
        must be handled, since the 88 rows are the same event."""
        rows = [
            {"doc": "1", "amt": "10", "note": "x"},
            {"doc": "1", "amt": "10", "note": "y"},
        ]
        key = BusinessKey(dataset_id="DS", columns=("doc",))
        (wide,) = classify_duplicates(rows, key=key)
        assert (
            wide.duplicate_class
            is DuplicateClass.SAME_KEY_OTHER_VALUES
        )
        (narrow,) = classify_duplicates(
            rows, key=key, compare_columns=("doc", "amt")
        )
        assert (
            narrow.duplicate_class
            is DuplicateClass.POSSIBLE_DUPLICATE_POSTING
        )


class TestNothingIsEverDropped:
    """§8: *"Do not silently delete legitimate SAP records."*"""

    def test_every_business_record_class_is_in_never_drop(self) -> None:
        business = {
            DuplicateClass.SAME_KEY_OTHER_VALUES,
            DuplicateClass.POSSIBLE_DUPLICATE_POSTING,
            DuplicateClass.LEGITIMATE_DUPLICATE_VALUES,
            DuplicateClass.UNRESOLVED_DUPLICATE_RELATIONSHIP,
        }
        assert business <= NEVER_DROP

    def test_a_finding_never_reports_dropping_records(self) -> None:
        rows = [{"doc": "1"}, {"doc": "1"}, {"doc": "2"}, {"doc": "2"}]
        key = BusinessKey(dataset_id="DS", columns=("doc",))
        findings = classify_duplicates(rows, key=key)
        assert findings
        assert all(not f.drops_records for f in findings)

    def test_classification_reports_every_input_record(self) -> None:
        rows = [{"doc": "1"}, {"doc": "1"}, {"doc": "1"}]
        key = BusinessKey(dataset_id="DS", columns=("doc",))
        (finding,) = classify_duplicates(rows, key=key)
        assert len(finding.record_numbers) == len(rows)

    def test_the_module_contains_no_delete_statement(self) -> None:
        """A grep-style guard: this module must not learn to delete."""
        from pathlib import Path

        import app.importer.identity as mod

        text = Path(mod.__file__).read_text(encoding="utf-8").upper()
        for forbidden in ("DELETE FROM", "TRUNCATE ", "DROP TABLE"):
            assert forbidden not in text, (
                f"{forbidden} appeared in the duplicate classifier; "
                f"this module reports, it does not act"
            )


class TestDuplicateFindingInvariants:
    def test_a_single_record_is_not_a_duplicate(self) -> None:
        with pytest.raises(IdentityError, match="at least two"):
            DuplicateFinding(
                duplicate_class=(
                    DuplicateClass.POSSIBLE_DUPLICATE_POSTING
                ),
                key=("1",),
                record_numbers=(1,),
                detail="x",
            )


class TestRowDigestIsNotTheKey:
    def test_the_digest_is_stable_across_key_order(self) -> None:
        assert row_digest({"a": "1", "b": "2"}) == row_digest(
            {"b": "2", "a": "1"}
        )

    def test_the_digest_distinguishes_null_from_empty(self) -> None:
        assert row_digest({"a": None}) != row_digest({"a": ""})

    def test_a_missing_compared_column_is_treated_as_null(self) -> None:
        assert row_digest({}, ("a",)) == row_digest({"a": None}, ("a",))

    def test_the_digest_is_not_used_as_a_group_key_when_one_exists(
        self,
    ) -> None:
        """With a declared key, grouping is by KEY, so rows differing in
        a non-key column still land in one group. That is what makes
        SAME_KEY_OTHER_VALUES reachable at all."""
        rows = [{"doc": "1", "x": "a"}, {"doc": "1", "x": "b"}]
        key = BusinessKey(dataset_id="DS", columns=("doc",))
        findings = classify_duplicates(rows, key=key)
        assert len(findings) == 1


class TestSevenClassificationsExist:
    def test_all_seven_required_classes_are_defined(self) -> None:
        """§8 enumerates seven; a missing one would be silently
        unclassifiable."""
        assert {c.value for c in DuplicateClass} == {
            "EXACT_SOURCE_REPLAY",
            "DUPLICATE_SOURCE_REPRESENTATION",
            "SAME_KEY_OTHER_VALUES",
            "POSSIBLE_DUPLICATE_POSTING",
            "LEGITIMATE_DUPLICATE_VALUES",
            "SUPERSEDED_EXTRACTION",
            "UNRESOLVED_DUPLICATE_RELATIONSHIP",
        }


#: Maps a dataclass field to the keyword `version()` takes for it.
_ARG = {
    "dataset_id": "dataset",
    "extraction_run": "run",
    "relative_path": "path",
    "content_sha256": "sha",
    "mapping_version": "mapping",
    "layout_fingerprint": "layout",
}
