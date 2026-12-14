"""Register and publish a dataset version for an API fixture.

WHY THIS EXISTS

Retrieval is now scoped to the PUBLISHED dataset version (owner §7:
*"Unpublished records remain inaccessible."*). Before that scoping, the
API-contract suites seeded rows straight into the pilot table and
queried them; afterwards those rows are correctly invisible, because
they belong to no import run and no published version.

The fix is NOT to exempt the fixtures from the control. It is to give
them a real registered-and-published version and stamp their rows with
it - so each of those suites now exercises the version predicate
instead of bypassing it, and a regression that drops the predicate
shows up as rows appearing from an unpublished version.

WHAT THIS IS NOT

This is for the pre-existing API-CONTRACT suites, whose subject is
pagination, filters, headers, totals and export formatting. It
deliberately does NOT serve the §3/§16 acceptance demonstration: §6
forbids *"manually insert[ing] unrelated fixture records into the
retrieval table to demonstrate success"*, and §8 forbids pre-seeded
fixtures in the final acceptance run. That demonstration imports real
files through the real engine - see
`tests/integration/test_source_to_browser.py`.
"""
from __future__ import annotations

from typing import Any

from app.columns.registry_seed import SYNTHETIC_DATASET_ID
from app.datasets.catalogue_store import (
    DatasetRegistration,
    publish_version,
    published_version_for,
    record_import_result,
    register_dataset,
    register_version,
    set_version_state,
)
from app.datasets.publication import DatasetVersion, PublicationRequirement
from app.datasets.registry import get as completeness_for
from app.importer.loading import LoadState

#: Matches `app/contract/catalogue.py`'s FBL1N@6400-SYNTHETIC entry.
#:
#: This was `FBL1N_6400` - the REAL dataset's id - justified as *"so
#: the route resolves this version for that T-Code"*. It published
#: synthetic fixture rows under the identity of the 1,392,252-record
#: real dataset, and `sap_config.dataset` then recorded `FBL1N_6400`
#: as `is_synthetic=true` with `business_table` pointing at the
#: fixture table. Note the giveaway two lines below: `completeness`
#: already read `FBL1N_6400_SYNTHETIC` while the dataset id did not,
#: so the file itself held both answers.
#:
#: Owner requirement, 2026-12-06: *"Never silently convert an
#: unavailable or unverified dataset into a synthetic dataset."*
FIXTURE_DATASET_ID = SYNTHETIC_DATASET_ID
FIXTURE_VERSION_ID = "fixture-v1"
FIXTURE_TABLE = "sap_synthetic.fbl1n_line_item_synthetic"


def ensure_published_fixture_version(
    conn: Any, *, row_count: int
) -> str:
    """Register, import-record and publish one fixture version.

    Idempotent: a module-scoped fixture may call it per test, and the
    second call returns the already-published version rather than
    raising, because publishing twice is correctly refused.

    Returns the published `dataset_version_id`.
    """
    with conn.cursor() as cur:
        # If a version is already published for this dataset - a
        # leftover demonstration run, say - the fixture rows must be
        # stamped with THAT version, not with one this helper would have
        # created. Returning early without stamping left the rows
        # unstamped while a published version existed, so retrieval
        # correctly returned nothing and the suite failed with an empty
        # grid rather than an error.
        existing = published_version_for(cur, FIXTURE_DATASET_ID)
        if existing is not None:
            _stamp_unversioned_rows(cur, existing)
            conn.commit()
            return existing

        register_dataset(
            cur,
            DatasetRegistration(
                dataset_id=FIXTURE_DATASET_ID,
                t_code="FBL1N",
                source_system="SYNTH",
                company_code="6400",
                business_table=FIXTURE_TABLE,
                title="Vendor Line Items",
                module="Financial Accounting",
                supports_date_range=True,
                supports_fiscal_period=True,
                is_synthetic=True,
            ),
        )
        version = DatasetVersion(
            dataset_version_id=FIXTURE_VERSION_ID,
            dataset_id=FIXTURE_DATASET_ID,
            mapping_version="synthetic-v1",
            required_requirements=frozenset(PublicationRequirement),
            satisfied_requirements=frozenset(PublicationRequirement),
            layout_verified=True,
            source_manifest_verified=True,
            mapping_approved=True,
            quarantine_policy_approved=True,
            import_acknowledged=True,
            reconciled=True,
            checkpoint_consistent=True,
        )
        register_version(
            cur, version,
            dataset_id=FIXTURE_DATASET_ID,
            extraction_run="fixture-run-1",
            source_manifest="api-contract-fixture",
            source_checksum="f" * 64,
            layout_fingerprint="a" * 64,
            import_run_id=FIXTURE_VERSION_ID,
            actor="test-fixture",
        )
        set_version_state(
            cur, FIXTURE_VERSION_ID, LoadState.IMPORTING,
            actor="test-fixture",
        )
        record_import_result(
            cur, FIXTURE_VERSION_ID,
            source_records=row_count,
            loaded_records=row_count,
            quarantined_records=0,
            reconciled=True,
            checkpoint_consistent=True,
            acknowledged=True,
            target=LoadState.LOADED,
            actor="test-fixture",
        )
        set_version_state(
            cur, FIXTURE_VERSION_ID, LoadState.VALIDATING,
            actor="test-fixture",
        )
        set_version_state(
            cur, FIXTURE_VERSION_ID, LoadState.READY_FOR_APPROVAL,
            actor="test-fixture",
        )
        publish_version(
            cur, FIXTURE_VERSION_ID, actor="test-fixture",
            completeness=completeness_for(SYNTHETIC_DATASET_ID),
        )

        _stamp_unversioned_rows(cur, FIXTURE_VERSION_ID)
    conn.commit()
    return FIXTURE_VERSION_ID


def _stamp_unversioned_rows(cur: Any, version_id: str) -> None:
    """Attribute the seeded rows to `version_id`.

    ONLY rows that are currently unstamped. A row belonging to a real
    import run must never be re-attributed to a fixture version: that
    would make provenance a fiction, and provenance is the only thing
    that can prove a displayed record came from a given import.
    """
    cur.execute(
        f"UPDATE {FIXTURE_TABLE} "  # noqa: S608 - module constant
        "   SET dataset_version_id = %s, import_run_id = %s, "
        "       source_file_id = %s, mapping_version = %s "
        " WHERE dataset_version_id IS NULL",
        (version_id, version_id, "api-contract-fixture", "synthetic-v1"),
    )


def reset_published_fixture(conn: Any) -> None:
    """Remove EVERY version of the fixture dataset so a module can
    start clean.

    Uses a superuser connection by design: `sap_worker` holds no DELETE
    on these tables, which is the production guarantee. A test helper
    must not be the reason that grant gets widened.

    ⚠ This deleted only `FIXTURE_VERSION_ID` until 2026-12-06, which
    made it a NO-OP whenever another version was published for the same
    dataset - a `scripts/provision_demonstration.py` run, say, whose
    version is `dsv-DEMO…`. The reset then removed nothing,
    `ensure_published_fixture_version` took its early-return path, and
    two module fixtures silently shared a version whose row count
    neither controlled.

    Measured: `test_retrieval_api_db.py` passes **69** alone and
    `test_keyset_pagination_totality.py` passes **13** alone, while the
    two together failed **6** - and WHICH six moved between runs,
    because it depended on which module seeded last. Each truncates the
    shared table and seeds its own rows, so a leftover published
    version is what let one module's teardown-less state reach the
    other's assertions.

    Scoped to the dataset, not to one version id: a reset that names
    the row it expects cannot clear the row it did not expect, and the
    row it did not expect is the whole hazard.
    """
    with conn.cursor() as cur:
        cur.execute(
            "DELETE FROM sap_config.dataset_version_history "
            " WHERE dataset_version_id IN ("
            "   SELECT dataset_version_id FROM sap_config.dataset_version"
            "    WHERE dataset_id = %s)",
            (FIXTURE_DATASET_ID,),
        )
        cur.execute(
            "DELETE FROM sap_config.dataset_version WHERE dataset_id = %s",
            (FIXTURE_DATASET_ID,),
        )
    conn.commit()
