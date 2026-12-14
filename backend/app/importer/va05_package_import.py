"""Import the VA05 report list from the processed package into `sales_distribution.va05`.

Owner 2026-12-09: *"start import VA05"*, "Report list first", names approved,
"Count each item once". Modelled on `mkvz_package_import`:

* ONE file, refused unless its sha256 is the cleared one.
* **Names are translated** (`va05_package.PACKAGE_NAME_TO_COLUMN`); every package
  column has a table column, so nothing is dropped. The two columns not stored are
  CHECKED on every row instead: the package `id` must equal the row number and
  `created_at` must be the package's one timestamp. A row that breaks either, or
  has the wrong width, is REJECTED with durable evidence, never stored.
* The DERIVED `counted_item_net_value_amount` (item value on one schedule line per
  item) is filled in the database after the load, fenced with the run's token.
* **Reconciled in the DATABASE**, scoped to the run, against targets measured from
  the file: rows, rows per currency, the counted item net value per currency, items,
  counted rows == items, sales orders, customers, RMB rows, populated rows per
  column, and the (order, item, schedule line) key being unique.

It NEVER publishes.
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

from app.datasets.va05_package import (
    BUSINESS_COLUMNS,
    COUNTED_COLUMN,
    DERIVE_COUNTED_SQL,
    DERIVED_COLUMNS,
    MAPPING_VERSION,
    NOT_STORED,
    PACKAGE_NAME_TO_COLUMN,
    PACKAGE_TIMESTAMP_COLUMN,
    POPULATED,
    ROW_ID_COLUMN,
    SCHEMA,
    TABLE,
    Va05Dataset,
)

__all__ = [
    "Va05ImportRefused",
    "Va05ImportReport",
    "import_va05_package",
    "plan_columns",
]

WORKER_ID: Final = "va05-package-import"

_SPINE_WRITTEN: Final = (
    "t_code", "source_system", "company_code", "dataset_version_id",
    "import_run_id", "source_file_id", "mapping_version", "source_record_number",
)
_SPINE: Final = frozenset({*_SPINE_WRITTEN, "fact_id", "created_at"})
_REJECTION_SAMPLE: Final = 20


class Va05ImportRefused(RuntimeError):
    """Refused before or during the import. Committed batches stay committed and
    are resumable; nothing is half-written inside a batch."""


@dataclass
class Va05ImportReport:
    """What the import did, as MEASURED."""

    dataset_id: str
    source_sha256: str = ""
    import_run_id: str = ""
    dataset_version_id: str = ""
    resumed_from: int = 0
    file_records: int = 0
    loaded: int = 0
    rejected: int = 0
    rejection_reasons: Counter[str] = field(default_factory=Counter)
    rejected_record_numbers: list[int] = field(default_factory=list)
    evidence_rows_persisted: int = 0
    database: dict[str, Any] = field(default_factory=dict)
    checks: dict[str, bool] = field(default_factory=dict)

    @property
    def reconciled(self) -> bool:
        return bool(self.checks) and all(self.checks.values())

    def describe(self) -> str:
        lines = [
            f"dataset            : {self.dataset_id} -> {SCHEMA}.{TABLE}",
            f"source sha256      : {self.source_sha256}",
            f"import run         : {self.import_run_id}",
            f"dataset version    : {self.dataset_version_id}",
            f"resumed from       : {self.resumed_from:,}",
            f"file records       : {self.file_records:,}",
            f"loaded             : {self.loaded:,}",
            f"rejected           : {self.rejected:,} {dict(self.rejection_reasons)}",
            *(f"database {k}: {v}" for k, v in self.database.items()),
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


def _table_columns(cur: Any) -> list[str]:
    """Every non-spine, non-derived column of the live table, in table order."""
    cur.execute(
        "SELECT attname FROM pg_attribute WHERE attrelid = %s::regclass "
        "AND attnum > 0 AND NOT attisdropped ORDER BY attnum",
        (f"{SCHEMA}.{TABLE}",),
    )
    return [str(r[0]) for r in cur.fetchall()
            if r[0] not in _SPINE and r[0] not in DERIVED_COLUMNS]


def plan_columns(
    header: list[str],
    table_columns: list[str],
    renames: dict[str, str] = PACKAGE_NAME_TO_COLUMN,
) -> list[int]:
    """Header position of each table column, or refuse. Pure."""
    if len(set(header)) != len(header):
        dupes = sorted(h for h, n in Counter(header).items() if n > 1)
        raise Va05ImportRefused(f"package header repeats column(s) {dupes}")
    for required in NOT_STORED:
        if required not in header:
            raise Va05ImportRefused(f"package header has no {required} column")
    stored = [h for h in header if h not in NOT_STORED]
    unknown = sorted(h for h in stored if h not in renames)
    if unknown:
        raise Va05ImportRefused(
            f"package columns with no table column (loading them nowhere would be "
            f"silent field loss): {unknown}"
        )
    translated = {renames[h]: i for i, h in enumerate(header) if h not in NOT_STORED}
    unfilled = sorted(set(table_columns) - set(translated))
    unstored = sorted(set(translated) - set(table_columns))
    if unfilled or unstored:
        raise Va05ImportRefused(
            f"package and table disagree. Package columns with no table column: "
            f"{unstored}. Table columns the package does not fill: {unfilled}."
        )
    return [translated[c] for c in table_columns]


def import_va05_package(
    conn: Any,
    dataset: Va05Dataset,
    *,
    data_root: Path,
    database: str,
    actor: str,
    batch_size: int = 10_000,
) -> Va05ImportReport:
    """Claim, load and reconcile the VA05 report list. Never publishes."""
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

    # --- 1-3: refusals before any write. --------------------------------
    if database in PROTECTED_DATABASES:
        raise Va05ImportRefused(f"refusing to import into protected database {database!r}")
    rel, expected_sha, expected_rows = dataset.file
    source = data_root / rel
    if not source.is_file():
        raise Va05ImportRefused(f"source not found: {source}")
    report = Va05ImportReport(dataset_id=dataset.dataset_id)
    sha256 = _sha256(source)
    if sha256 != expected_sha:
        raise Va05ImportRefused(
            f"{dataset.dataset_id}: {source} has sha256 {sha256}, but the cleared "
            f"bytes are {expected_sha}. Only the verified file may be imported."
        )
    report.source_sha256 = sha256
    with source.open(encoding="utf-8", newline="") as fh:
        header = next(csv.reader(fh))
    if header and header[0].startswith("﻿"):
        raise Va05ImportRefused(f"{source} begins with a byte-order mark; not the package layout")

    with conn.cursor() as cur:
        table_columns = _table_columns(cur)
    conn.rollback()
    positions = plan_columns(header, table_columns)
    id_at = header.index(ROW_ID_COLUMN)
    stamp_at = header.index(PACKAGE_TIMESTAMP_COLUMN)
    width = len(header)

    run_name = "VA05-package"
    layout_fingerprint = hashlib.sha256("\x1f".join(header).encode("utf-8")).hexdigest()

    # --- 4: claim, register, IMPORTING. ---------------------------------
    with conn.cursor() as cur:
        existing = already_imported(
            cur, dataset_id=dataset.dataset_id, extraction_run=run_name, checksum=sha256
        )
        interrupted = existing is not None and is_interrupted_import(cur, existing)
    if existing is not None and not interrupted:
        raise Va05ImportRefused(
            f"{dataset.dataset_id}: these exact bytes were already imported as "
            f"version {existing}; importing again would duplicate every record."
        )

    run_id = "VA05" + uuid.uuid4().hex[:10].upper()
    store = ClaimStore()
    version = SourceVersion(
        dataset_id=dataset.dataset_id,
        extraction_run=run_name,
        relative_path=rel,
        content_sha256=sha256,
        mapping_version=MAPPING_VERSION,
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
            raise Va05ImportRefused(
                f"{dataset.dataset_id}: interrupted version {existing} exists but the "
                f"claim resolved to {version_id} without a takeover; refusing to load "
                f"a second copy beside it."
            )
        if resumed_from and not interrupted:
            conn.rollback()
            raise Va05ImportRefused(
                f"{dataset.dataset_id}: took over a claim with {resumed_from:,} "
                f"committed record(s) but no IMPORTING version to resume into."
            )
        try:
            prior_rows = resumable_prior_rows(
                cur, table_sql=qualified_table(SCHEMA, TABLE), import_run_id=run_id,
                dataset_version_id=version_id, resumed_from=resumed_from or 0,
            )
        except ValueError as exc:
            conn.rollback()
            raise Va05ImportRefused(f"{dataset.dataset_id}: {exc}") from None
        cur.execute(
            "SELECT count(*) FROM sap_config.import_quarantine_event WHERE import_run_id = %s",
            (run_id,),
        )
        prior_evidence = int(cur.fetchone()[0])
        resumed_from = resumed_from or 0
        token = current_token(cur, run_id)
        store.declare_token(cur, fencing_token=token)
        register_dataset(cur, DatasetRegistration(
            dataset_id=dataset.dataset_id,
            t_code=dataset.t_code,
            source_system=dataset.source_system,
            company_code=dataset.company_code,
            business_table=f"{SCHEMA}.{TABLE}",
            title=f"{dataset.t_code} sales orders",
            module="Sales and Distribution",
            coverage_start=None,
            coverage_end=None,
            supports_date_range=False,
            supports_fiscal_period=False,
            is_synthetic=False,
        ))
        if not interrupted:
            register_version(
                cur,
                DatasetVersion(
                    dataset_version_id=version_id,
                    dataset_id=dataset.dataset_id,
                    mapping_version=MAPPING_VERSION,
                    required_requirements=frozenset(PublicationRequirement),
                    satisfied_requirements=frozenset(PublicationRequirement),
                    layout_verified=True,
                    source_manifest_verified=True,
                    # Owner approval is NOT recorded by an import.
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
    source_file_id = f"sf-{sha256[:16]}"
    evidence = QuarantineStore(EvidenceContext(
        dataset_id=dataset.dataset_id,
        source_checksum=sha256,
        processing_policy_version=MAPPING_VERSION,
        # Every VA05 rejection is a whole record, which names no business column.
        business_column_id_space="UNSPECIFIED",
    ))
    copy_sql = sql.SQL("COPY {} ({}) FROM STDIN").format(
        sql.Identifier(SCHEMA, TABLE),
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
            raise Va05ImportRefused(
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
                mapping_version=MAPPING_VERSION, import_run_id=run_id,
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

    record_number = 0
    with source.open(encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        next(reader)
        for row in reader:
            record_number += 1
            report.file_records += 1
            consumed = record_number
            reason: str | None = None
            raw: str | None = None
            if len(row) != width:
                reason, raw = "ROW_WIDTH", ",".join(row)[:4000]
            elif row[id_at] != str(record_number):
                reason, raw = "PACKAGE_ROW_ID_NOT_ROW_NUMBER", row[id_at]
            elif row[stamp_at] != dataset.package_timestamp:
                reason, raw = "PACKAGE_TIMESTAMP_DIFFERS", row[stamp_at]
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
            if record_number <= resumed_from:
                accepted_before += 1
                continue
            if not prior_verified:
                verify_prior()
            batch.append((
                dataset.t_code, dataset.source_system, dataset.company_code,
                version_id, run_id, source_file_id, MAPPING_VERSION,
                record_number,
                *((row[p] if row[p] != "" else None) for p in positions),
            ))
            outcomes.append(RowOutcome(source_record_number=record_number, loaded=True))
            if len(batch) >= batch_size:
                flush()
    if not prior_verified:
        verify_prior()
    flush()

    # The counted item value (revision 0078), fenced like every other write of this run.
    with conn.cursor() as cur:
        store.declare_token(cur, fencing_token=token)
        cur.execute(DERIVE_COUNTED_SQL.replace("/*VERSION*/", "AND dataset_version_id = %s"),
                    (version_id,))
    conn.commit()

    with conn.cursor() as cur:
        store.declare_token(cur, fencing_token=token)
        store.set_state(cur, import_run_id=run_id, fencing_token=token,
                        state=LoadState.LOADED.value)
        store.acknowledge(cur, import_run_id=run_id, fencing_token=token)
    conn.commit()

    # --- 6: reconcile against the DATABASE, scoped to this run. ---------
    scope = f"FROM {SCHEMA}.{TABLE} WHERE dataset_version_id = %s AND import_run_id = %s"
    args = (version_id, run_id)
    db = report.database
    with conn.cursor() as cur:
        # S608: fixed constant identifiers from the catalogue; values bound.
        cur.execute(f"SELECT document_currency_code, count(*), sum({COUNTED_COLUMN}) {scope} "  # noqa: S608
                    "GROUP BY 1", args)
        found = cur.fetchall()
        db["rows by currency"] = {str(k or ""): int(n) for k, n, _v in found}
        db["counted item net value"] = {
            str(k or ""): Decimal(str(v)) for k, _n, v in found if v is not None}
        cur.execute(
            "SELECT count(*), count(DISTINCT (sales_document_number, sales_document_item)), "  # noqa: S608
            f"count({COUNTED_COLUMN}), count(DISTINCT sales_document_number), "
            "count(DISTINCT customer_code), "
            "count(DISTINCT (sales_document_number, sales_document_item, schedule_line_number)), "
            "count(*) FILTER (WHERE source_document_currency_code = 'RMB'), "
            "count(*) FILTER (WHERE company_code <> %s), "
            + ", ".join(f"count({c})" for c in BUSINESS_COLUMNS)
            + " " + scope,
            (dataset.company_code, *args),
        )
        got = cur.fetchone()
        cur.execute(
            "SELECT records_committed FROM sap_config.import_run_claim WHERE import_run_id = %s",
            (run_id,),
        )
        claim_row = cur.fetchone()
    conn.rollback()
    n_rows, items, counted, orders, customers, keys, rmb, wrong = (int(v) for v in got[:8])
    populated = {c: int(v) for c, v in zip(BUSINESS_COLUMNS, got[8:], strict=True)}
    db["rows"], db["items"], db["counted rows"] = n_rows, items, counted
    db["sales orders"], db["customers"], db["RMB rows"] = orders, customers, rmb
    expected_populated = {c: POPULATED[c] for c in BUSINESS_COLUMNS}
    db["columns whose populated count differs"] = {
        c: (populated[c], expected_populated[c])
        for c in BUSINESS_COLUMNS if populated[c] != expected_populated[c]
    }

    def exact(a: dict[str, Decimal], b: Any) -> bool:
        return all(a.get(k, Decimal(0)) == b.get(k, Decimal(0)) for k in set(a) | set(b))

    report.checks = {
        "no record rejected": report.rejected == 0,
        "rows == file == target": n_rows == report.file_records == expected_rows,
        "rows per currency == target": db["rows by currency"] == dict(dataset.rows_by_currency),
        "counted item net value per currency == target": exact(
            db["counted item net value"], dict(dataset.counted_item_net_value)),
        "items == target": items == dataset.items,
        "each item counted exactly once": counted == items,
        "sales orders == target": orders == dataset.sales_orders,
        "customers == target": customers == dataset.customers,
        "order x item x schedule line unique": keys == n_rows,
        "RMB rows (kept as evidence) == target": rmb == dataset.rmb_rows,
        "every row carries the extraction scope company": wrong == 0,
        "populated rows per column == measured": populated == expected_populated,
        "checkpoint == records consumed": (
            claim_row is not None and int(claim_row[0]) == report.file_records
        ),
    }

    # --- 7: record, leave LOADED. Never publish. -------------------------
    with conn.cursor() as cur:
        record_import_result(
            cur, version_id,
            source_records=report.file_records,
            loaded_records=n_rows,
            quarantined_records=report.rejected,
            reconciled=report.reconciled,
            checkpoint_consistent=report.checks["checkpoint == records consumed"],
            acknowledged=True,
            target=LoadState.LOADED,
            actor=actor,
            reason=f"VA05 package import; reconciled={report.reconciled}; not published",
        )
    conn.commit()
    return report
