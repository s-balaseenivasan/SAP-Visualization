"""Import ONE verified FBL package file into its per-T-Code table.

Owner 2026-12-09: *"not use old import process each tcode create new import
and import properly"*. This is the new importer for FBL1N, FBL3N and FBL5N.
The three T-Codes share one package format, so one module serves them; each
dataset is still imported, reconciled and reported on its own.

WHAT IT DOES, IN ORDER (nothing is written before step 4)
--------------------------------------------------------
1. Refuses a protected database, an unknown dataset, or a missing file.
2. Hashes the file and REFUSES unless it is byte-for-byte the file the
   verification session cleared (`fbl_package_sources`).
3. Reads the header and the live table, and REFUSES unless every package
   column has exactly one table column of the same name, and every table
   column is filled by the package. Three package columns are not stored,
   for stated reasons (`NOT_STORED`). Anything else unmatched is silent
   field loss, so the import stops.
4. Claims the run (UNIQUE constraint; a stale claim is taken over with a
   fencing-token increment), registers the dataset and an IMPORTING
   version, and commits.
5. Streams the file. Each record is checked for width and for company code.
   A failing record is REJECTED with durable evidence, never truncated or
   guessed. Accepted records are COPYed in fenced batches. Rows, evidence,
   counters and checkpoint commit in ONE transaction per batch.
6. Marks the claim LOADED, then reconciles AGAINST THE DATABASE, scoped to
   this run. Rows are checked against the file and the verifier's count.
   Local-currency totals are checked against the parsed file AND the
   verifier, and document-currency totals against the verifier. All
   comparisons are exact Decimal, with no tolerance.
7. Records the result and leaves the version LOADED. It NEVER publishes:
   publication is the owner's decision.

VALUES ARE PASSED THROUGH, NOT RE-PARSED
-----------------------------------------
The package is already typed, and it was profiled on 2026-12-09 over every
row. There were 0 values outside their declared type, 0 leading zeros in
integer columns and 0 stray whitespace. So each cell goes to COPY as the
package wrote it, with `""` stored as NULL, and PostgreSQL's typed input is
the check. A value it cannot take fails the batch loudly, so nothing is
silently coerced. Amounts for the totals are parsed with `Decimal`, never
`float`.
"""
from __future__ import annotations

import csv
import hashlib
import uuid
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

from psycopg import sql

from app.datasets.fbl_package_sources import FblPackageDataset
from app.datasets.fbl_tables import (
    PACKAGE_NAME_TO_COLUMN,
    PER_TCODE_MAPPING_VERSION,
    SCHEMA,
    TABLE_OF_TCODE,
)

__all__ = [
    "NOT_STORED",
    "FblImportRefused",
    "FblImportReport",
    "import_fbl_package",
]

WORKER_ID: Final = "fbl-package-import"

#: Spine columns this importer writes, in COPY order.
_SPINE_WRITTEN: Final = (
    "t_code", "source_system", "company_code", "dataset_version_id",
    "import_run_id", "source_file_id", "mapping_version", "source_record_number",
)
_SPINE: Final = frozenset({*_SPINE_WRITTEN, "fact_id", "created_at"})

#: Package columns deliberately not stored, with the reason. Declared here so
#: an omission is a decision a reader can see, never an accident.
NOT_STORED: Final[dict[str, str]] = {
    "id": "a per-FILE row counter (both FBL1N files restart at 1), so it "
          "identifies nothing; source_file_name + source_row_number do",
    "created_at": "the package build timestamp, not SAP data; the table's "
                  "own created_at records when the row was loaded",
}
#: Stored in the spine, not as a business column.
_COMPANY: Final = "company_code"

_REJECTION_SAMPLE: Final = 20


class FblImportRefused(RuntimeError):
    """Refused before or during the import. Committed batches stay committed
    and are resumable; nothing is half-written inside a batch."""


@dataclass
class FblImportReport:
    """What the import did, as MEASURED."""

    dataset_id: str
    table: str
    source_sha256: str = ""
    import_run_id: str = ""
    dataset_version_id: str = ""
    resumed_from: int = 0
    source_records: int = 0
    loaded: int = 0
    rejected: int = 0
    rejection_reasons: Counter[str] = field(default_factory=Counter)
    rejected_record_numbers: list[int] = field(default_factory=list)
    evidence_rows_persisted: int = 0
    rows_with_anomalous_dates: int = 0
    parser_local_totals: dict[str, Decimal] = field(default_factory=dict)
    database_count: int = 0
    database_local_totals: dict[str, Decimal] = field(default_factory=dict)
    database_document_totals: dict[str, Decimal] = field(default_factory=dict)
    checks: dict[str, bool] = field(default_factory=dict)
    reconciliation: str = ""

    @property
    def reconciled(self) -> bool:
        return bool(self.checks) and all(self.checks.values())

    def describe(self) -> str:
        lines = [
            f"dataset            : {self.dataset_id} -> {SCHEMA}.{self.table}",
            f"source sha256      : {self.source_sha256}",
            f"import run         : {self.import_run_id}",
            f"dataset version    : {self.dataset_version_id}",
            f"resumed from       : {self.resumed_from:,}",
            f"source records     : {self.source_records:,}",
            f"loaded             : {self.loaded:,}",
            f"rejected           : {self.rejected:,} {dict(self.rejection_reasons)}",
            f"evidence rows      : {self.evidence_rows_persisted:,}",
            f"rows w/ anomalous dates (package evidence kept in-row): "
            f"{self.rows_with_anomalous_dates:,}",
            f"database count     : {self.database_count:,}",
            "database local totals    : "
            + ", ".join(f"{k} {v}" for k, v in sorted(self.database_local_totals.items())),
            "database document totals : "
            + ", ".join(f"{k} {v}" for k, v in sorted(self.database_document_totals.items())),
            "checks:",
            *(f"  {'PASS' if ok else 'FAIL'}  {name}" for name, ok in self.checks.items()),
            f"RECONCILED         : {self.reconciled}",
        ]
        return "\n".join(lines)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _table_columns(cur: Any, table: str) -> list[str]:
    """Every non-spine column of the live table, in table order."""
    cur.execute(
        "SELECT attname FROM pg_attribute WHERE attrelid = %s::regclass "
        "AND attnum > 0 AND NOT attisdropped ORDER BY attnum",
        (f"{SCHEMA}.{table}",),
    )
    return [str(r[0]) for r in cur.fetchall() if r[0] not in _SPINE]


def plan_columns(
    header: list[str],
    table_columns: list[str],
    renames: dict[str, str] = PACKAGE_NAME_TO_COLUMN,
) -> list[int]:
    """Header position of each table column, or refuse.

    Package names are first translated through `renames` (0062's approved
    names), so a package term maps to exactly one table column. Pure, so
    it is testable without a database.
    """
    if set(renames.values()) & set(header):
        clash = sorted(set(renames.values()) & set(header))
        raise FblImportRefused(
            f"package header already carries approved name(s) {clash}; translating "
            f"would give two package columns one table column"
        )
    header = [renames.get(h, h) for h in header]
    if len(set(header)) != len(header):
        dupes = sorted(h for h, n in Counter(header).items() if n > 1)
        raise FblImportRefused(f"package header repeats column(s) {dupes}")
    if _COMPANY not in header:
        raise FblImportRefused("package header has no company_code column")
    expected = set(header) - set(NOT_STORED) - {_COMPANY}
    unstored = sorted(expected - set(table_columns))
    unfilled = sorted(set(table_columns) - set(header))
    if unstored or unfilled:
        raise FblImportRefused(
            f"package and table disagree. Package columns with no table column "
            f"(loading them nowhere would be silent field loss): {unstored}. "
            f"Table columns the package does not fill: {unfilled}."
        )
    index = {name: i for i, name in enumerate(header)}
    return [index[c] for c in table_columns]


def import_fbl_package(
    conn: Any,
    dataset: FblPackageDataset,
    *,
    data_root: Path,
    database: str,
    actor: str,
    batch_size: int = 10_000,
) -> FblImportReport:
    """Claim, load and reconcile one cleared FBL package file. Never publishes."""
    from app.datasets.catalogue_store import (
        DatasetRegistration,
        already_imported,
        is_interrupted_import,
        record_import_result,
        register_dataset,
        register_version,
        resumable_prior_rows,
        set_version_state,
    )
    from app.datasets.publication import DatasetVersion
    from app.db.migration_safety import PROTECTED_DATABASES
    from app.importer.claims import ClaimStore, ConcurrentImportRefused, current_token
    from app.importer.identity import SourceVersion
    from app.importer.loading import (
        LoadState,
        QuarantineClassification,
        QuarantineEvent,
        QuarantineLevel,
        RowOutcome,
        qualified_table,
    )
    from app.importer.quarantine_store import (
        EvidenceContext,
        QuarantineStore,
        counter_delta_for,
    )
    from app.importer.registration import PublicationRequirement
    from app.reconciliation.engine import CountIdentity, measure_database_totals, reconcile
    from app.selection import registry as selection_registry

    # --- 1-3: refusals before any write. --------------------------------
    if database in PROTECTED_DATABASES:
        raise FblImportRefused(f"refusing to import into protected database {database!r}")
    table = TABLE_OF_TCODE.get(dataset.t_code)
    if table is None:
        raise FblImportRefused(f"{dataset.t_code} has no per-T-Code table")
    source = data_root / dataset.relative_path
    if not source.is_file():
        raise FblImportRefused(f"source not found: {source}")

    report = FblImportReport(dataset_id=dataset.dataset_id, table=table)
    sha256 = _sha256(source)
    report.source_sha256 = sha256
    if sha256 != dataset.sha256:
        raise FblImportRefused(
            f"{dataset.dataset_id}: {source} has sha256 {sha256}, but the cleared "
            f"bytes are {dataset.sha256}. Only the verified file may be imported."
        )

    with source.open(encoding="utf-8", newline="") as fh:
        header = next(csv.reader(fh))
    if header and header[0].startswith("﻿"):
        raise FblImportRefused(f"{source} begins with a byte-order mark; not the verified layout")
    with conn.cursor() as cur:
        table_columns = _table_columns(cur, table)
    conn.rollback()
    positions = plan_columns(header, table_columns)
    company_at = header.index(_COMPANY)
    local_amount_at = header.index(dataset.local_amount_column)
    local_code_at = header.index(dataset.local_currency_column)
    anomalous_at = header.index("anomalous_date_fields_json") if "anomalous_date_fields_json" in header else None
    width = len(header)

    rel = dataset.relative_path
    run_name = rel.split("/", 1)[0] + "-package"
    layout_fingerprint = hashlib.sha256("\x1f".join(header).encode("utf-8")).hexdigest()

    # --- 4: claim, register, IMPORTING. ---------------------------------
    with conn.cursor() as cur:
        existing = already_imported(
            cur, dataset_id=dataset.dataset_id, extraction_run=run_name, checksum=sha256
        )
        interrupted = existing is not None and is_interrupted_import(cur, existing)
    if existing is not None and not interrupted:
        raise FblImportRefused(
            f"{dataset.dataset_id}: these exact bytes were already imported as "
            f"version {existing}; importing again would duplicate every record."
        )

    run_id = "FBL" + uuid.uuid4().hex[:10].upper()
    store = ClaimStore()
    version = SourceVersion(
        dataset_id=dataset.dataset_id,
        extraction_run=run_name,
        relative_path=rel,
        content_sha256=sha256,
        mapping_version=PER_TCODE_MAPPING_VERSION,
        layout_fingerprint=layout_fingerprint,
    )
    resumed_from: int | None = None
    with conn.cursor() as cur:
        try:
            with conn.transaction():
                store.claim(cur, version, import_run_id=run_id, worker_id=WORKER_ID)
        except ConcurrentImportRefused:
            # PostgreSQL decides whether the lease lapsed; a LIVE run is never
            # taken over. The token increments, fencing out the dead worker.
            run_id, _tok, resumed_from = store.take_over_stale(
                cur, version, worker_id=WORKER_ID
            )
        # Derived AFTER the claim: the claim is the authority on the run id.
        version_id = f"dsv-{dataset.dataset_id.lower()}-{run_id.lower()}"
        if interrupted and (resumed_from is None or version_id != existing):
            conn.rollback()
            raise FblImportRefused(
                f"{dataset.dataset_id}: interrupted version {existing} exists but the "
                f"claim resolved to {version_id} without a takeover; refusing to load "
                f"a second copy beside it."
            )
        if resumed_from and not interrupted:
            conn.rollback()
            raise FblImportRefused(
                f"{dataset.dataset_id}: took over a claim with {resumed_from:,} "
                f"committed record(s) but no IMPORTING version to resume into."
            )
        try:
            prior_rows = resumable_prior_rows(
                cur, table_sql=qualified_table(SCHEMA, table), import_run_id=run_id,
                dataset_version_id=version_id, resumed_from=resumed_from or 0,
            )
        except ValueError as exc:
            conn.rollback()
            raise FblImportRefused(f"{dataset.dataset_id}: {exc}") from None
        cur.execute(
            "SELECT count(*) FROM sap_config.import_quarantine_event WHERE import_run_id = %s",
            (run_id,),
        )
        prior_evidence = int(cur.fetchone()[0])
        resumed_from = resumed_from or 0
        token = current_token(cur, run_id)
        store.declare_token(cur, fencing_token=token)
        try:
            cfg = selection_registry.get(dataset.t_code, dataset.dataset_id)
            coverage = (cfg.coverage_from, cfg.coverage_to)
        except KeyError:
            coverage = (None, None)
        register_dataset(cur, DatasetRegistration(
            dataset_id=dataset.dataset_id,
            t_code=dataset.t_code,
            source_system=dataset.source_system,
            company_code=dataset.company_code,
            business_table=f"{SCHEMA}.{table}",
            title=f"{dataset.t_code} line items",
            module="Financial Accounting",
            coverage_start=coverage[0],
            coverage_end=coverage[1],
            supports_date_range=True,
            supports_fiscal_period=True,
            is_synthetic=False,
        ))
        if not interrupted:
            register_version(
                cur,
                DatasetVersion(
                    dataset_version_id=version_id,
                    dataset_id=dataset.dataset_id,
                    mapping_version=PER_TCODE_MAPPING_VERSION,
                    required_requirements=frozenset(PublicationRequirement),
                    satisfied_requirements=frozenset(PublicationRequirement),
                    layout_verified=True,
                    source_manifest_verified=True,
                    # Owner approval is NOT recorded by an import. These tables
                    # and names are new (0061); approval is the owner's act.
                    mapping_approved=False,
                    quarantine_policy_approved=False,
                ),
                dataset_id=dataset.dataset_id,
                extraction_run=run_name,
                source_manifest=rel,
                source_checksum=sha256,
                layout_fingerprint=layout_fingerprint,
                import_run_id=run_id,
                actor=actor,
            )
            set_version_state(cur, version_id, LoadState.IMPORTING, actor=actor)
    conn.commit()
    report.import_run_id = run_id
    report.dataset_version_id = version_id
    report.resumed_from = resumed_from

    # --- 5: stream and load. ---------------------------------------------
    evidence = QuarantineStore(EvidenceContext(
        dataset_id=dataset.dataset_id,
        source_checksum=sha256,
        processing_policy_version=PER_TCODE_MAPPING_VERSION,
        business_column_id_space="REAL_FI",
    ))
    source_file_id = f"sf-{sha256[:16]}"
    copy_sql = sql.SQL("COPY {} ({}) FROM STDIN").format(
        sql.Identifier(SCHEMA, table),
        sql.SQL(", ").join(sql.Identifier(c) for c in (*_SPINE_WRITTEN, *table_columns)),
    )
    batch: list[tuple[Any, ...]] = []
    outcomes: list[RowOutcome] = []
    pending: list[QuarantineEvent] = []
    consumed = checkpointed = resumed_from
    accepted_before = events_before = 0
    prior_verified = resumed_from == 0

    def verify_prior() -> None:
        nonlocal prior_verified
        if (accepted_before, events_before) != (prior_rows, prior_evidence):
            raise FblImportRefused(
                f"{dataset.dataset_id}: run {run_id} committed {prior_rows:,} row(s) "
                f"and {prior_evidence:,} evidence row(s) before record {resumed_from:,}, "
                f"but re-reading that range gives {accepted_before:,} and "
                f"{events_before:,}. Refusing to resume over data that does not "
                f"match its source."
            )
        report.loaded = prior_rows
        report.evidence_rows_persisted = prior_evidence
        prior_verified = True

    def flush() -> None:
        nonlocal checkpointed
        if not batch and not pending and consumed == checkpointed:
            return
        with conn.cursor() as cur:
            store.validate_ownership(cur, import_run_id=run_id, fencing_token=token)
            store.declare_token(cur, fencing_token=token)
            if batch:
                with cur.copy(copy_sql) as copy:
                    for values in batch:
                        copy.write_row(values)
            report.evidence_rows_persisted += evidence.persist_events(
                cur, pending, dataset_version_id=version_id,
                source_file_id=source_file_id,
                mapping_version=PER_TCODE_MAPPING_VERSION, import_run_id=run_id,
            )
            evidence.advance_counters(cur, counter_delta_for(outcomes), import_run_id=run_id)
            store.advance(
                cur, import_run_id=run_id, fencing_token=token,
                records=consumed - checkpointed,
            )
        conn.commit()
        checkpointed = consumed
        report.loaded += len(batch)
        batch.clear()
        outcomes.clear()
        pending.clear()

    totals: dict[str, Decimal] = {}
    with source.open(encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        next(reader)
        for record_number, row in enumerate(reader, start=1):
            report.source_records += 1
            consumed = record_number
            reason: str | None = None
            raw: str | None = None
            if len(row) != width:
                reason, raw = "ROW_WIDTH", ",".join(row)[:4000]
            elif row[company_at] != dataset.company_code:
                reason, raw = "COMPANY_MISMATCH", row[company_at]
            if reason is not None:
                report.rejected += 1
                report.rejection_reasons[reason] += 1
                if len(report.rejected_record_numbers) < _REJECTION_SAMPLE:
                    report.rejected_record_numbers.append(record_number)
                if record_number <= resumed_from:
                    events_before += 1
                    continue
                event = QuarantineEvent(
                    source_record_number=record_number,
                    classification=QuarantineClassification.ROW_LEVEL_REJECTION,
                    validation_reason_code=reason,
                    applied_handling_policy="RECORD_NOT_LOADED",
                    business_column_name="(whole record)",
                    source_line=record_number + 1,
                    field_criticality="REQUIRED",
                    original_source_value=raw,
                    source_system=dataset.source_system,
                )
                pending.append(event)
                outcomes.append(RowOutcome(
                    source_record_number=record_number, loaded=False,
                    level=QuarantineLevel.ROW, reasons=(reason,), events=(event,),
                ))
                continue

            code = row[local_code_at]
            totals[code] = totals.get(code, Decimal("0")) + Decimal(row[local_amount_at] or "0")
            if anomalous_at is not None and row[anomalous_at]:
                report.rows_with_anomalous_dates += 1
            if record_number <= resumed_from:
                accepted_before += 1
                continue
            if not prior_verified:
                verify_prior()
            batch.append((
                dataset.t_code, dataset.source_system, dataset.company_code,
                version_id, run_id, source_file_id, PER_TCODE_MAPPING_VERSION,
                record_number,
                *(row[p] if row[p] != "" else None for p in positions),
            ))
            outcomes.append(RowOutcome(source_record_number=record_number, loaded=True))
            if len(batch) >= batch_size:
                flush()
    if not prior_verified:
        verify_prior()
    flush()
    report.parser_local_totals = totals

    with conn.cursor() as cur:
        store.declare_token(cur, fencing_token=token)
        store.set_state(cur, import_run_id=run_id, fencing_token=token,
                        state=LoadState.LOADED.value)
        store.acknowledge(cur, import_run_id=run_id, fencing_token=token)
    conn.commit()

    # --- 6: reconcile against the DATABASE, scoped to this run. ---------
    with conn.cursor() as cur:
        local = measure_database_totals(
            cur, schema=SCHEMA, table=table,
            amount_column=dataset.local_amount_column,
            currency_column=dataset.local_currency_column,
            dataset_version_id=version_id, import_run_id=run_id,
        )
        document = measure_database_totals(
            cur, schema=SCHEMA, table=table,
            amount_column=dataset.document_amount_column,
            currency_column=dataset.document_currency_column,
            dataset_version_id=version_id, import_run_id=run_id,
        )
        cur.execute(
            "SELECT records_committed FROM sap_config.import_run_claim WHERE import_run_id = %s",
            (run_id,),
        )
        claim_row = cur.fetchone()
    conn.rollback()

    report.database_count = local.record_count
    report.database_local_totals = dict(local.amounts.by_currency)
    report.database_document_totals = dict(document.amounts.by_currency)
    outcome = reconcile(
        counts=CountIdentity(
            source_records=report.source_records,
            accepted_clean=report.source_records - report.rejected,
            accepted_with_field_quarantine=0,
            rejected_row_level=report.rejected,
        ),
        database=local,
        expected_amounts=totals,
    )
    report.reconciliation = outcome.describe()

    def exact(a: dict[str, Decimal], b: Any) -> bool:
        keys = set(a) | set(b)
        return all(a.get(k, Decimal("0")) == b.get(k, Decimal("0")) for k in keys)

    report.checks = {
        "file rows == verifier rows": report.source_records == dataset.rows,
        "no record rejected": report.rejected == 0,
        "database rows == file rows": local.record_count == report.source_records,
        "database local totals == parsed file (engine)": bool(outcome.reconciled),
        "database local totals == verifier": exact(report.database_local_totals, dataset.local_totals),
        "database document totals == verifier": exact(
            report.database_document_totals, dataset.document_totals
        ),
        "no NULL amount or currency": (
            local.amounts.unparseable_count == 0 and local.amounts.absent_currency_rows == 0
            and document.amounts.absent_currency_rows == 0
        ),
        "checkpoint == records consumed": (
            claim_row is not None and int(claim_row[0]) == report.source_records
        ),
    }

    # --- 7: record, leave LOADED. Never publish. -------------------------
    with conn.cursor() as cur:
        record_import_result(
            cur, version_id,
            source_records=report.source_records,
            loaded_records=local.record_count,
            quarantined_records=report.rejected,
            reconciled=report.reconciled,
            checkpoint_consistent=report.checks["checkpoint == records consumed"],
            acknowledged=True,
            target=LoadState.LOADED,
            actor=actor,
            reason=f"package import; reconciled={report.reconciled}; not published",
        )
    conn.commit()
    return report
