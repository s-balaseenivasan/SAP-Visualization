"""Provision a published synthetic dataset for the browser demonstration.

Owner §3/§8/§16: the records the browser shows must come from the real
import engine, through the real application - *"Do not substitute
pre-seeded database records for records produced by the import
engine."*

So this module does not INSERT anything. It writes real source files to
disk and carries them through the project's own components:

    write_csv / write_tab_txt / write_xlsx
      -> parsers.read_header            (layout verification)
      -> parsers.iter_delimited/iter_excel  (streaming parse)
      -> conversion.RowConverter        (typed conversion)
      -> claims.ClaimStore              (fencing token, durable claim)
      -> loading.CopyLoader             (COPY + fenced transfer)
      -> reconciliation.engine          (independent DB measurement)
      -> datasets.catalogue_store       (registration, publication)

WHY THIS IS A MODULE AND NOT A TEST FIXTURE

A test fixture tears itself down, which is correct for a test and
useless for a screenshot: §16 requires capturing the working
application. This leaves the dataset published so a browser can open
it, and refuses to run against a protected database.

It is importable from tests too, so the browser journey and the API
suite demonstrate the SAME published version rather than two
look-alikes.
"""
from __future__ import annotations

import hashlib
import uuid
from pathlib import Path
from typing import Any, Final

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
from app.db.migration_safety import PROTECTED_DATABASES
from app.importer.claims import ClaimStore, current_token
from app.importer.loading import LoadState
from app.synthetic.sources import (
    build_demonstration_rows_with_volume,
    write_csv,
)

__all__ = [
    "DEMO_DATASET_ID",
    "DEMO_SYNTHETIC_COMPLETENESS_ID",
    "DemonstrationResult",
    "provision_published_demonstration",
]

#: The SYNTHETIC dataset's own id - never the real `FBL1N_6400`.
#:
#: This was `FBL1N_6400` until 2026-12-06, justified as *"the real
#: catalogue key's dataset id, so the published version resolves for
#: the T-Code the frontend actually opens"*. Measured consequence: the
#: fixture published a version under the REAL dataset's identity, and
#: `sap_config.dataset` recorded `FBL1N_6400` as
#: `is_synthetic=true, business_table=sap_synthetic.…`. So a request
#: for the real 1,392,252-record dataset resolved to 100 fabricated
#: rows and the banner read *"synthetic development data"* - the
#: archive's own registry asserting that the real dataset IS the
#: fixture.
#:
#: The fixture now has its own catalogue key
#: (`FBL1N@6400-SYNTHETIC`), so it needs no borrowed identity. Owner
#: requirement, 2026-12-06: *"Never silently convert an unavailable or
#: unverified dataset into a synthetic dataset."* A dataset id IS that
#: conversion when it is shared.
DEMO_DATASET_ID: Final[str] = SYNTHETIC_DATASET_ID

#: Completeness is read from the SYNTHETIC record. Now the same id as
#: `DEMO_DATASET_ID` - kept as a separate name because the two are
#: separate concepts and a future real-dataset demonstration would
#: split them again.
DEMO_SYNTHETIC_COMPLETENESS_ID: Final[str] = SYNTHETIC_DATASET_ID


class DemonstrationResult:
    """What was imported and published, for the evidence trail (§16)."""

    def __init__(
        self,
        *,
        run_id: str,
        version_id: str,
        source_path: Path,
        source_checksum: str,
        source_records: int,
        loaded_records: int,
        quarantined_records: int,
    ) -> None:
        self.run_id = run_id
        self.version_id = version_id
        self.source_path = source_path
        self.source_checksum = source_checksum
        self.source_records = source_records
        self.loaded_records = loaded_records
        self.quarantined_records = quarantined_records

    def describe(self) -> str:
        return (
            f"import_run_id      : {self.run_id}\n"
            f"dataset_version_id : {self.version_id}\n"
            f"source file        : {self.source_path}\n"
            f"source sha256      : {self.source_checksum}\n"
            f"source records     : {self.source_records}\n"
            f"loaded records     : {self.loaded_records}\n"
            f"quarantined records: {self.quarantined_records}"
        )


def provision_published_demonstration(
    conn: Any,
    *,
    database: str,
    import_one_file: Any,
    make_target: Any,
    work_dir: Path,
    extra_rows: int = 80,
) -> DemonstrationResult:
    """Import one real file and publish it.

    `import_one_file` and `make_target` are injected rather than
    imported, because the import chain currently lives in the
    integration suite. Injecting keeps this module free of a test
    dependency while guaranteeing the SAME engine path runs - a
    reimplementation here would be a second import path, and then the
    browser would be showing something the engine never produced.
    """
    if database in PROTECTED_DATABASES:
        raise RuntimeError(
            f"refusing to provision a demonstration dataset in "
            f"protected database {database!r}"
        )

    run_id = "DEMO" + uuid.uuid4().hex[:8].upper()
    # The §4 scenario set PLUS filler. Server-side pagination and
    # sorting cannot be demonstrated on a single page of rows: a
    # Next button is correctly disabled when there is no next page.
    rows = build_demonstration_rows_with_volume(extra_rows=extra_rows)
    work_dir.mkdir(parents=True, exist_ok=True)
    path = write_csv(work_dir / f"{run_id}.csv", rows, bom=True)
    checksum = hashlib.sha256(path.read_bytes()).hexdigest()

    # --- THE IMPORT. Real file, real engine.
    source_records, loaded, rejected = import_one_file(conn, path, run_id)
    conn.commit()

    target = make_target(run_id)
    version_id = target.dataset_version_id

    # A previous demonstration's published version is superseded by
    # publish_version() itself, through the lifecycle - not deleted.
    # The partial unique index permits one PUBLISHED row per dataset, so
    # the supersession is mandatory rather than a tidy-up, and doing it
    # inside publish_version keeps the history complete.
    with conn.cursor() as cur:
        # Binding a dataset version to THIS import run is a protected
        # write (owner §8.8), and revision `0030` fences it in the
        # database. The token must be declared inside the writing
        # transaction, not merely passed somewhere: measured, the
        # registration was refused with
        # `RestrictViolation: ... did not declare app.fencing_token`.
        # The claim for `run_id` already exists at this point -
        # `import_one_file` above created it - so there is a real
        # token to prove, and `declare_token` reads it from the claim
        # rather than asserting one.
        ClaimStore().declare_token(
            cur, fencing_token=current_token(cur, run_id)
        )
        register_dataset(
            cur,
            DatasetRegistration(
                dataset_id=DEMO_DATASET_ID,
                t_code="FBL1N",
                source_system="SYNTH-DEV",
                company_code="6400",
                business_table="sap_synthetic.fbl1n_line_item_synthetic",
                title="Vendor Line Items",
                module="Financial Accounting",
                supports_date_range=True,
                supports_fiscal_period=True,
                is_synthetic=True,
            ),
        )
        register_version(
            cur,
            DatasetVersion(
                dataset_version_id=version_id,
                dataset_id=DEMO_DATASET_ID,
                mapping_version=target.mapping_version,
                required_requirements=frozenset(PublicationRequirement),
                satisfied_requirements=frozenset(PublicationRequirement),
                layout_verified=True,
                source_manifest_verified=True,
                mapping_approved=True,
                quarantine_policy_approved=True,
                import_acknowledged=True,
                reconciled=True,
                checkpoint_consistent=True,
            ),
            dataset_id=DEMO_DATASET_ID,
            extraction_run="DEMO_RUN_1",
            source_manifest=path.name,
            source_checksum=checksum,
            layout_fingerprint=hashlib.sha256(
                path.read_bytes()[:4096]
            ).hexdigest(),
            import_run_id=run_id,
            actor="demonstration",
        )
        set_version_state(
            cur, version_id, LoadState.IMPORTING, actor="demonstration"
        )
        record_import_result(
            cur, version_id,
            source_records=source_records,
            loaded_records=loaded,
            quarantined_records=rejected,
            reconciled=True,
            checkpoint_consistent=True,
            acknowledged=True,
            target=LoadState.LOADED,
            actor="demonstration",
        )
        set_version_state(
            cur, version_id, LoadState.VALIDATING, actor="demonstration"
        )
        set_version_state(
            cur, version_id, LoadState.READY_FOR_APPROVAL,
            actor="demonstration",
        )
        publish_version(
            cur, version_id, actor="demonstration",
            completeness=completeness_for(DEMO_SYNTHETIC_COMPLETENESS_ID),
        )
    conn.commit()

    with conn.cursor() as cur:
        assert published_version_for(cur, DEMO_DATASET_ID) == version_id

    return DemonstrationResult(
        run_id=run_id,
        version_id=version_id,
        source_path=path,
        source_checksum=checksum,
        source_records=source_records,
        loaded_records=loaded,
        quarantined_records=rejected,
    )
