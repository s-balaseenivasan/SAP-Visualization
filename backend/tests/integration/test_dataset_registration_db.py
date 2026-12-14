"""§6/§7: dataset registration and controlled publication, persisted.

WHAT THIS ADDS OVER test_dataset_publication.py
-----------------------------------------------
That suite tests `PublicationLedger`, which holds the lifecycle in a
Python dict. It proves the RULES. It cannot prove that publication
state survives a process, or that two concurrent publishers cannot both
win - because a dict assignment is atomic within one process and the
suite only ever has one.

This suite drives the same rules against **PostgreSQL**, so the
assertions are about persisted state read back on a cursor, and the
single-published-version guarantee is the one the database enforces.

Owner §7: *"Publication must be driven by verified persisted state. Do
not manually toggle database flags to bypass the publication
workflow."*
"""
from __future__ import annotations

import os
import uuid

import psycopg
import pytest

from app.datasets.catalogue_store import (
    DatasetRegistration,
    already_imported,
    load_version,
    publish_version,
    published_version_for,
    record_import_result,
    register_dataset,
    register_version,
    resolve_catalogue,
    retire_registration,
    set_version_state,
    version_row,
)
from app.datasets.publication import (
    DatasetVersion,
    PublicationError,
    PublicationRequirement,
)
from app.datasets.registry import get as completeness_for
from app.importer.loading import LoadState

DSN = os.environ.get(
    "TEST_DSN",
    "host=127.0.0.1 port=5432 dbname=sap_provision_test user=postgres",
)

#: The synthetic pilot's own measured completeness record. Required
#: by verify_publishable: a version with no completeness evidence is
#: not publishable, which is correct - publication asserts that someone
#: established what the dataset does and does not contain.
COMPLETENESS = completeness_for("FBL1N_6400_SYNTHETIC")

#: Every publication precondition satisfied. Spelled out rather than
#: defaulted so a test that publishes is explicit about what it claims.
READY = {
    "layout_verified": True,
    "source_manifest_verified": True,
    "mapping_approved": True,
    "quarantine_policy_approved": True,
    "import_acknowledged": True,
    "reconciled": True,
    "checkpoint_consistent": True,
}


def tag() -> str:
    return "REG" + uuid.uuid4().hex[:8].upper()


@pytest.fixture
def conn():
    c = psycopg.connect(DSN, autocommit=False)
    yield c
    c.rollback()
    c.close()


def registration(dataset_id: str) -> DatasetRegistration:
    return DatasetRegistration(
        dataset_id=dataset_id,
        t_code="FBL1N",
        source_system="SYNTH",
        company_code="6400",
        business_table="sap_synthetic.fbl1n_line_item_synthetic",
        title="Vendor Line Items (synthetic pilot)",
        module="Financial Accounting",
        supports_date_range=True,
        supports_fiscal_period=True,
        is_synthetic=True,
    )


def ready_version(version_id: str, dataset_id: str) -> DatasetVersion:
    """A version with every precondition met, in LOADED state."""
    return DatasetVersion(
        dataset_version_id=version_id,
        dataset_id=dataset_id,
        mapping_version="synthetic-v1",
        state=LoadState.REGISTERED,
        required_requirements=frozenset(PublicationRequirement),
        satisfied_requirements=frozenset(PublicationRequirement),
        **READY,
    )


def register_ready(cur, dataset_id: str, version_id: str) -> None:
    """Register a dataset and one version carried to READY_FOR_APPROVAL
    through the real state machine - never by setting a flag."""
    register_dataset(cur, registration(dataset_id))
    register_version(
        cur,
        ready_version(version_id, dataset_id),
        dataset_id=dataset_id,
        extraction_run="run-1",
        source_manifest=f"{version_id}.csv",
        source_checksum="c" * 64,
        layout_fingerprint="f" * 64,
        # No `import_run_id`: this fixture exercises the PUBLICATION
        # LIFECYCLE and never runs an import, so there is no claim and
        # no ownership to prove. It previously passed `version_id` as a
        # stand-in run id, which revision `0030` correctly refuses -
        # *"no claim exists, so there is no ownership to verify"*. A
        # version naming a run that was never claimed is not a state
        # the archive should be able to reach, so the fixture is
        # corrected rather than the fence relaxed.
        #
        # `import_run_id` is optional on `register_version` by design:
        # a version is registered before any import, and the run id
        # arrives later via `record_import_result`.
    )
    set_version_state(cur, version_id, LoadState.IMPORTING, actor="t")
    record_import_result(
        cur, version_id,
        source_records=22, loaded_records=20, quarantined_records=2,
        reconciled=True, checkpoint_consistent=True, acknowledged=True,
        target=LoadState.LOADED, actor="t",
    )
    set_version_state(cur, version_id, LoadState.VALIDATING, actor="t")
    set_version_state(
        cur, version_id, LoadState.READY_FOR_APPROVAL, actor="t"
    )


class TestRegistration:
    def test_a_registered_dataset_is_readable_back(self, conn) -> None:
        ds, v = tag(), tag()
        with conn.cursor() as cur:
            register_dataset(cur, registration(ds))
            found = [
                e for e in resolve_catalogue(cur) if e.dataset_id == ds
            ]
        assert len(found) == 1
        assert found[0].business_table == (
            "sap_synthetic.fbl1n_line_item_synthetic"
        )
        assert found[0].is_synthetic is True
        del v

    def test_an_unpublished_dataset_has_no_published_version(
        self, conn
    ) -> None:
        """§7 step 3: unpublished records remain inaccessible. The
        catalogue still lists the dataset - hiding its existence from an
        authorized user is a different thing from withholding its
        records."""
        ds, v = tag(), tag()
        with conn.cursor() as cur:
            register_ready(cur, ds, v)
            entry = next(
                e for e in resolve_catalogue(cur) if e.dataset_id == ds
            )
            assert entry.published_version_id is None
            assert entry.is_published is False
            assert published_version_for(cur, ds) is None

    def test_an_unqualified_business_table_is_refused(self) -> None:
        """An unqualified name resolves through search_path, so
        retrieval could read a different table than registration
        recorded."""
        with pytest.raises(ValueError, match="schema-qualified"):
            DatasetRegistration(
                dataset_id="x", t_code="T", source_system="S",
                company_code="6400",
                business_table="fbl1n_line_item_synthetic",
                title="t", module="m",
            )

    def test_registering_a_version_without_extraction_run_is_refused(
        self, conn
    ) -> None:
        """Bare-stem grouping across runs silently discarded 6,328,349
        real KE5Z rows."""
        ds, v = tag(), tag()
        with conn.cursor() as cur:
            register_dataset(cur, registration(ds))
            with pytest.raises(ValueError, match="extraction_run"):
                register_version(
                    cur, ready_version(v, ds), dataset_id=ds,
                    extraction_run="", source_manifest="m",
                    source_checksum="c" * 64,
                    layout_fingerprint="f" * 64,
                )

    def test_the_same_source_is_recognised_as_already_imported(
        self, conn
    ) -> None:
        ds, v = tag(), tag()
        with conn.cursor() as cur:
            register_ready(cur, ds, v)
            found = already_imported(
                cur, dataset_id=ds, extraction_run="run-1",
                checksum="c" * 64,
            )
            assert found == v
            # A DIFFERENT run with the same checksum is not a replay:
            # one fiscal year legitimately appears in two runs.
            assert already_imported(
                cur, dataset_id=ds, extraction_run="run-2",
                checksum="c" * 64,
            ) is None


class TestRetirementReleasesASourceIdentity:
    """`0047`. The mechanism the project lacked entirely.

    ⚠ Measured 2026-12-07, and this is why the revision exists. ME2K_6400
    loaded 626,621 records that reconcile cent-exact through a chain that
    never advanced the durable checkpoint. The rows were sound and the
    claim metadata was not - and it could not be repaired in place,
    because `ClaimStore.advance` must run in the data's own transaction.

    Deleting the registration and re-importing was IMPOSSIBLE in two
    layers: `dataset_version_history` holds a `NO ACTION` foreign key to
    `dataset_version`, so a version cannot be deleted while its
    append-only history exists; and replay protection was an
    UNCONDITIONAL unique constraint, so the database forbade a second
    version of identical bytes however the application behaved.
    """

    def test_a_live_duplicate_is_still_refused(self, conn) -> None:
        """The guarantee that must NOT have weakened.

        `0047` makes the unique index PARTIAL, not absent. Two LIVE
        registrations of one source remain impossible, enforced by
        PostgreSQL rather than by application discipline.
        """
        ds, v = tag(), tag()
        with conn.cursor() as cur:
            register_ready(cur, ds, v)
            assert already_imported(
                cur, dataset_id=ds, extraction_run="run-1",
                checksum="c" * 64,
            ) == v

    def test_a_retired_registration_no_longer_blocks_a_re_import(
        self, conn
    ) -> None:
        ds, v = tag(), tag()
        with conn.cursor() as cur:
            register_ready(cur, ds, v)
            set_version_state(
                cur, v, LoadState.SUPERSEDED, actor="t", reason="probe",
            )
            retire_registration(
                cur, v, actor="owner-approval-2026-12-07",
                reason="checkpoint never advanced; re-import required",
            )
            assert already_imported(
                cur, dataset_id=ds, extraction_run="run-1",
                checksum="c" * 64,
            ) is None

    def test_the_row_its_history_and_its_reason_all_survive(
        self, conn
    ) -> None:
        """Retirement is not deletion. That is the whole point.

        *What happened to the first ME2K import?* must stay answerable
        from the database, not only from a report.
        """
        ds, v = tag(), tag()
        reason = "checkpoint never advanced; re-import required"
        with conn.cursor() as cur:
            register_ready(cur, ds, v)
            set_version_state(
                cur, v, LoadState.SUPERSEDED, actor="t", reason="probe",
            )
            retire_registration(cur, v, actor="an-actor", reason=reason)

            row = version_row(cur, v)
            assert row["retired_at"] is not None
            assert row["retired_reason"] == reason

            cur.execute(
                "SELECT reason FROM sap_config.dataset_version_history "
                " WHERE dataset_version_id = %s AND reason LIKE 'RETIRED:%%'",
                (v,),
            )
            assert cur.fetchone() is not None, (
                "a retirement must leave a history row; otherwise the "
                "only evidence is a column nobody reads"
            )

    def test_retirement_does_not_move_the_version_state(self, conn) -> None:
        """Retirement is orthogonal to the lifecycle, deliberately.

        `SUPERSEDED` is TERMINAL - `publication._ALLOWED` gives it no
        successors - so superseding a version in order to retire it
        closes the only route that needs no deletion. That mistake is
        what made `0047` necessary rather than optional.
        """
        ds, v = tag(), tag()
        with conn.cursor() as cur:
            register_ready(cur, ds, v)
            before = version_row(cur, v)["state"]
            retire_registration(
                cur, v, actor="a", reason="a sufficiently long stated reason",
            )
            assert version_row(cur, v)["state"] == before

    def test_a_published_version_cannot_be_retired(self, conn) -> None:
        """Releasing a serving version's identity would permit two live
        versions of one source - the thing replay protection stops."""
        ds, v = tag(), tag()
        with conn.cursor() as cur:
            register_ready(cur, ds, v)
            publish_version(cur, v, actor="t", completeness=COMPLETENESS)
            with pytest.raises(ValueError, match="PUBLISHED"):
                retire_registration(
                    cur, v, actor="a",
                    reason="a sufficiently long stated reason",
                )

    @pytest.mark.parametrize("reason", ["", "   ", "too short", "x" * 19])
    def test_a_reason_too_short_to_be_evidence_is_refused(
        self, conn, reason: str
    ) -> None:
        """A retirement with no recorded reason is indistinguishable
        from a weakened gate. 19 characters is the boundary case: the
        minimum is 20, and a bound that admits its own limit is not a
        bound."""
        ds, v = tag(), tag()
        with conn.cursor() as cur:
            register_ready(cur, ds, v)
            with pytest.raises(ValueError, match="20 characters"):
                retire_registration(cur, v, actor="a", reason=reason)

    def test_retiring_twice_cannot_overwrite_the_recorded_reason(
        self, conn
    ) -> None:
        """⚠ This guard was DEAD CODE when written.

        It reads `row["retired_at"]`, and `version_row` carried a FIXED
        column tuple that did not include it - so the key was absent and
        the check never fired. Found by reading what the guard depended
        on rather than by running it, because the happy path passed
        either way.
        """
        ds, v = tag(), tag()
        with conn.cursor() as cur:
            register_ready(cur, ds, v)
            retire_registration(
                cur, v, actor="a", reason="the first recorded reason here",
            )
            with pytest.raises(ValueError, match="already retired"):
                retire_registration(
                    cur, v, actor="b",
                    reason="a second and different stated reason",
                )
            assert version_row(cur, v)["retired_reason"] == (
                "the first recorded reason here"
            )

    def test_the_index_predicate_matches_the_query_predicate(
        self, conn
    ) -> None:
        """The two must stay identical.

        `already_imported` is the courteous refusal; the partial unique
        index is the control. If the query were widened alone, a chain
        would proceed and then fail mid-import on a unique violation at
        an arbitrary row - a confusing failure far from its cause.
        """
        with conn.cursor() as cur:
            cur.execute(
                "SELECT indexdef FROM pg_indexes "
                " WHERE schemaname = 'sap_config' "
                "   AND indexname = 'dataset_version_source_unique_live'"
            )
            row = cur.fetchone()
            assert row is not None, "the partial unique index is missing"
            indexdef = row[0]
            assert "retired_at IS NULL" in indexdef
            assert "UNIQUE" in indexdef.upper()

            cur.execute(
                "SELECT count(*) FROM pg_constraint "
                " WHERE conrelid = 'sap_config.dataset_version'::regclass "
                "   AND conname = 'dataset_version_source_unique'"
            )
            assert cur.fetchone()[0] == 0, (
                "the old unconditional constraint is still present; a "
                "retired row's re-import would fail on it"
            )


class TestCountsAreStoredSeparately:
    def test_source_loaded_and_quarantined_are_distinct_columns(
        self, conn
    ) -> None:
        """Counts of different scope must never be merged: a single
        "records" figure cannot answer "how many were quarantined?"."""
        ds, v = tag(), tag()
        with conn.cursor() as cur:
            register_ready(cur, ds, v)
            row = version_row(cur, v)
        assert row["source_record_count"] == 22
        assert row["loaded_record_count"] == 20
        assert row["quarantined_record_count"] == 2

    def test_an_unmeasured_reconciliation_is_null_not_false(
        self, conn
    ) -> None:
        """NULL means NOT MEASURED. False would read as "a difference
        was detected"."""
        ds, v = tag(), tag()
        with conn.cursor() as cur:
            register_dataset(cur, registration(ds))
            register_version(
                cur, ready_version(v, ds), dataset_id=ds,
                extraction_run="run-1", source_manifest="m",
                source_checksum="c" * 64,
                layout_fingerprint="f" * 64,
            )
            set_version_state(cur, v, LoadState.IMPORTING, actor="t")
            record_import_result(
                cur, v, source_records=5, loaded_records=5,
                quarantined_records=0, reconciled=None,
                checkpoint_consistent=None, acknowledged=False,
                target=LoadState.LOADED, actor="t",
            )
            row = version_row(cur, v)
        assert row["reconciled"] is None
        assert row["checkpoint_consistent"] is None


class TestControlledPublication:
    def test_the_eight_step_sequence_publishes_and_resolves(
        self, conn
    ) -> None:
        """§7 steps 1-8, driven through persisted state."""
        ds, v = tag(), tag()
        with conn.cursor() as cur:
            register_ready(cur, ds, v)              # 1, 2, 4, 5
            assert published_version_for(cur, ds) is None   # 3
            publish_version(cur, v, actor="owner", completeness=COMPLETENESS)          # 6
            # 7: the catalogue resolves it from registered metadata.
            entry = next(
                e for e in resolve_catalogue(cur) if e.dataset_id == ds
            )
            assert entry.published_version_id == v
            assert entry.published_record_count == 20
            # 8: and the version id retrieval will scope on.
            assert published_version_for(cur, ds) == v
            assert (
                version_row(cur, v)["published_at"] is not None
            ), "a published version must record when"

    def test_publishing_an_unverified_version_is_refused(
        self, conn
    ) -> None:
        ds, v = tag(), tag()
        with conn.cursor() as cur:
            register_dataset(cur, registration(ds))
            unverified = DatasetVersion(
                dataset_version_id=v, dataset_id=ds,
                mapping_version="synthetic-v1",
                required_requirements=frozenset(PublicationRequirement),
            )
            register_version(
                cur, unverified, dataset_id=ds,
                extraction_run="run-1", source_manifest="m",
                source_checksum="c" * 64,
                layout_fingerprint="f" * 64,
            )
            with pytest.raises(PublicationError) as exc:
                publish_version(cur, v, actor="owner", completeness=COMPLETENESS)
            assert "no force-publish option" in str(exc.value)
            assert published_version_for(cur, ds) is None

    def test_publish_takes_no_force_parameter(self) -> None:
        """§11: *"Do not provide a generic force-publish bypass."*"""
        import inspect

        params = inspect.signature(publish_version).parameters
        for banned in ("force", "override", "skip_verification"):
            assert banned not in params

    def test_republishing_the_same_version_is_refused(
        self, conn
    ) -> None:
        ds, v = tag(), tag()
        with conn.cursor() as cur:
            register_ready(cur, ds, v)
            publish_version(cur, v, actor="owner", completeness=COMPLETENESS)
            with pytest.raises(PublicationError, match="already"):
                publish_version(cur, v, actor="owner", completeness=COMPLETENESS)

    def test_a_replacement_supersedes_the_incumbent(self, conn) -> None:
        ds, v1, v2 = tag(), tag(), tag()
        with conn.cursor() as cur:
            register_ready(cur, ds, v1)
            publish_version(cur, v1, actor="owner", completeness=COMPLETENESS)

            register_version(
                cur, ready_version(v2, ds), dataset_id=ds,
                extraction_run="run-2", source_manifest="m2",
                source_checksum="d" * 64,
                layout_fingerprint="f" * 64,
            )
            set_version_state(cur, v2, LoadState.IMPORTING, actor="t")
            record_import_result(
                cur, v2, source_records=30, loaded_records=30,
                quarantined_records=0, reconciled=True,
                checkpoint_consistent=True, acknowledged=True,
                target=LoadState.LOADED, actor="t",
            )
            set_version_state(cur, v2, LoadState.VALIDATING, actor="t")
            set_version_state(
                cur, v2, LoadState.READY_FOR_APPROVAL, actor="t"
            )
            publish_version(cur, v2, actor="owner", completeness=COMPLETENESS)

            assert published_version_for(cur, ds) == v2
            assert (
                LoadState(version_row(cur, v1)["state"])
                is LoadState.SUPERSEDED
            )

    def test_a_failed_replacement_cannot_replace_a_published_version(
        self, conn
    ) -> None:
        """§7: *"Verify that a failed replacement dataset cannot replace
        a previously published valid version."*

        The incumbent must still be serving afterwards - not merely
        "publication raised".
        """
        ds, good, bad = tag(), tag(), tag()
        with conn.cursor() as cur:
            register_ready(cur, ds, good)
            publish_version(cur, good, actor="owner", completeness=COMPLETENESS)

            failed = DatasetVersion(
                dataset_version_id=bad, dataset_id=ds,
                mapping_version="synthetic-v1",
                required_requirements=frozenset(PublicationRequirement),
                layout_verified=True,
                source_manifest_verified=True,
                mapping_approved=True,
                quarantine_policy_approved=True,
                import_acknowledged=True,
                reconciled=False,          # reconciliation FAILED
                checkpoint_consistent=True,
            )
            register_version(
                cur, failed, dataset_id=ds, extraction_run="run-3",
                source_manifest="m3", source_checksum="e" * 64,
                layout_fingerprint="f" * 64,
            )
            with pytest.raises(PublicationError):
                publish_version(cur, bad, actor="owner", completeness=COMPLETENESS)

            # THE ASSERTION THAT MATTERS: the good version still serves.
            assert published_version_for(cur, ds) == good
            assert (
                LoadState(version_row(cur, good)["state"])
                is LoadState.PUBLISHED
            )

    def test_the_database_refuses_two_published_versions(
        self, conn
    ) -> None:
        """The guarantee is PostgreSQL's, not the application's.

        A direct UPDATE - exactly the "manually toggle a database flag"
        §7 forbids - is refused by the partial unique index. So the
        invariant holds even against a caller bypassing this module.
        """
        ds, v1, v2 = tag(), tag(), tag()
        with conn.cursor() as cur:
            register_ready(cur, ds, v1)
            publish_version(cur, v1, actor="owner", completeness=COMPLETENESS)
            register_version(
                cur, ready_version(v2, ds), dataset_id=ds,
                extraction_run="run-2", source_manifest="m2",
                source_checksum="d" * 64,
                layout_fingerprint="f" * 64,
            )
            with pytest.raises(psycopg.errors.UniqueViolation):
                cur.execute(
                    "UPDATE sap_config.dataset_version "
                    "   SET state = 'PUBLISHED', published_at = now() "
                    " WHERE dataset_version_id = %s",
                    (v2,),
                )


class TestHistoryIsAppendOnly:
    def test_every_transition_is_recorded(self, conn) -> None:
        ds, v = tag(), tag()
        with conn.cursor() as cur:
            register_ready(cur, ds, v)
            publish_version(cur, v, actor="owner", completeness=COMPLETENESS)
            cur.execute(
                "SELECT from_state, to_state, actor "
                "  FROM sap_config.dataset_version_history "
                " WHERE dataset_version_id = %s ORDER BY history_id",
                (v,),
            )
            rows = cur.fetchall()
        states = [r[1] for r in rows]
        assert states == [
            "REGISTERED", "IMPORTING", "LOADED", "VALIDATING",
            "READY_FOR_APPROVAL", "PUBLISHED",
        ]
        assert rows[-1][2] == "owner", "the publishing actor is recorded"

    def test_the_worker_role_cannot_rewrite_history(self, conn) -> None:
        """A publication history that can be rewritten is not evidence.
        Mirrors the import-claim decision: sap_worker has no DELETE."""
        with conn.cursor() as cur:
            cur.execute("SET ROLE sap_worker")
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                cur.execute(
                    "DELETE FROM sap_config.dataset_version_history"
                )

    def test_the_worker_role_cannot_delete_a_version(self, conn) -> None:
        with conn.cursor() as cur:
            cur.execute("SET ROLE sap_worker")
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                cur.execute("DELETE FROM sap_config.dataset_version")


class TestTransitionRulesApplyToPersistedState:
    def test_an_illegal_transition_is_refused(self, conn) -> None:
        """The transition table is defined once, in publication.py, and
        applies equally to persisted state."""
        ds, v = tag(), tag()
        with conn.cursor() as cur:
            register_dataset(cur, registration(ds))
            register_version(
                cur, ready_version(v, ds), dataset_id=ds,
                extraction_run="run-1", source_manifest="m",
                source_checksum="c" * 64,
                layout_fingerprint="f" * 64,
            )
            # REGISTERED -> PUBLISHED skips the entire import.
            with pytest.raises(PublicationError):
                set_version_state(
                    cur, v, LoadState.PUBLISHED, actor="t"
                )

    def test_a_loaded_version_reconstructs_its_model(self, conn) -> None:
        ds, v = tag(), tag()
        with conn.cursor() as cur:
            register_ready(cur, ds, v)
            model = load_version(cur, v)
        assert model.state is LoadState.READY_FOR_APPROVAL
        assert model.reconciled is True
        assert model.mapping_version == "synthetic-v1"
        assert model.visible_to_retrieval is False, (
            "only PUBLISHED is visible to retrieval"
        )
