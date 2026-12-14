"""Import ONE ME2N dataset from the cleared ME2N package into `materials_management.me2n`.

Owner 2026-12-09: *"me2n start import"* (rebuild like FI, one date column). Modelled
on `fbl_package_import`, with three differences that come from the package:

* **One file, two datasets.** `Data/ME2N/data/me2n_purchase_order_item.csv` holds
  6400 and 1885. A dataset takes only the rows whose `source_company_code` is its
  own; the other company's rows are counted as OTHER_DATASET, never rejected and
  never written. `source_record_number` is the record's number in the FILE, so it
  identifies the row whichever dataset loads it.
* **Two kinds of total.** `net_order_value_amount` per `document_currency_code`
  (after RMB->CNY) and `order_quantity` per dataset, both re-measured in the
  DATABASE, scoped to this run, against the verifier's figures. The 19 6400 rows
  with no currency are checked as their own group (19 rows, 0.00), never given a
  code.
* **Names are translated.** Package names become the table's approved English
  names through `me2n_package.PACKAGE_NAME_TO_COLUMN`; `NOT_STORED` lists the three
  package columns that are not kept, and ICON_PO_HIST must be empty in every row.

WHAT IT DOES, IN ORDER (nothing is written before step 4)
--------------------------------------------------------
1. Refuses a protected database or a missing file.
2. Hashes the file and REFUSES unless it is byte-for-byte the cleared file.
3. Reads the header and the live table, and REFUSES unless every package column
   has exactly one table column and every table column is filled.
4. Claims the run (UNIQUE constraint; a stale claim is taken over with a fencing
   token increment), registers the dataset and an IMPORTING version, commits.
5. Streams the file. A record of this dataset is checked for width and for an
   empty ICON_PO_HIST; a failing record is REJECTED with durable evidence. Accepted
   records are COPYed in fenced batches; rows, evidence, counters and checkpoint
   commit in ONE transaction per batch.
6. Marks the claim LOADED and reconciles against the database.
7. Records the result and leaves the version LOADED. It NEVER publishes.

Values are passed through as the package wrote them (profiled 2026-12-09 over all
1,207,700 rows: 0 type violations, 0 leading zeros, 0 stray whitespace), `""`
stored as NULL; PostgreSQL's typed input is the check. Totals use `Decimal`.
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

from app.datasets.me2n_package import (
    COMPANY_COLUMN,
    FILE_ROWS,
    MAPPING_VERSION,
    MUST_BE_EMPTY,
    NOT_STORED,
    PACKAGE_NAME_TO_COLUMN,
    SCHEMA,
    TABLE,
    Me2nPackageDataset,
)

__all__ = [
    "Me2nImportRefused",
    "Me2nImportReport",
    "import_me2n_package",
    "plan_columns",
]

WORKER_ID: Final = "me2n-package-import"
AMOUNT_COLUMN: Final = "net_order_value_amount"
CURRENCY_COLUMN: Final = "document_currency_code"
QUANTITY_COLUMN: Final = "order_quantity"

_SPINE_WRITTEN: Final = (
    "t_code", "source_system", "company_code", "dataset_version_id",
    "import_run_id", "source_file_id", "mapping_version", "source_record_number",
)
_SPINE: Final = frozenset({*_SPINE_WRITTEN, "fact_id", "created_at"})
_REJECTION_SAMPLE: Final = 20


class Me2nImportRefused(RuntimeError):
    """Refused before or during the import. Committed batches stay committed and
    are resumable; nothing is half-written inside a batch."""


@dataclass
class Me2nImportReport:
    """What the import did, as MEASURED."""

    dataset_id: str
    source_sha256: str = ""
    import_run_id: str = ""
    dataset_version_id: str = ""
    resumed_from: int = 0
    file_records: int = 0
    other_dataset_records: int = 0
    source_records: int = 0
    loaded: int = 0
    rejected: int = 0
    rejection_reasons: Counter[str] = field(default_factory=Counter)
    rejected_record_numbers: list[int] = field(default_factory=list)
    evidence_rows_persisted: int = 0
    rows_with_anomalous_dates: int = 0
    rows_with_source_currency: int = 0
    parser_totals: dict[str, Decimal] = field(default_factory=dict)
    parser_blank_currency_rows: int = 0
    parser_blank_currency_total: Decimal = Decimal("0")
    parser_quantity: Decimal = Decimal("0")
    database_count: int = 0
    database_totals: dict[str, Decimal] = field(default_factory=dict)
    database_blank_currency_rows: int = 0
    database_blank_currency_total: Decimal = Decimal("0")
    database_quantity: Decimal = Decimal("0")
    checks: dict[str, bool] = field(default_factory=dict)
    reconciliation: str = ""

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
            f"file records       : {self.file_records:,} "
            f"(other dataset: {self.other_dataset_records:,})",
            f"dataset records    : {self.source_records:,}",
            f"loaded             : {self.loaded:,}",
            f"rejected           : {self.rejected:,} {dict(self.rejection_reasons)}",
            f"evidence rows      : {self.evidence_rows_persisted:,}",
            f"rows w/ anomalous dates (package evidence kept in-row): "
            f"{self.rows_with_anomalous_dates:,}",
            f"rows w/ source currency code (RMB kept as evidence): "
            f"{self.rows_with_source_currency:,}",
            f"database count     : {self.database_count:,}",
            "database net order value : "
            + ", ".join(f"{k} {v}" for k, v in sorted(self.database_totals.items())),
            f"database no-currency rows: {self.database_blank_currency_rows:,} "
            f"totalling {self.database_blank_currency_total}",
            f"database order quantity  : {self.database_quantity}",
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
    """Every non-spine column of the live table, in table order."""
    cur.execute(
        "SELECT attname FROM pg_attribute WHERE attrelid = %s::regclass "
        "AND attnum > 0 AND NOT attisdropped ORDER BY attnum",
        (f"{SCHEMA}.{TABLE}",),
    )
    return [str(r[0]) for r in cur.fetchall() if r[0] not in _SPINE]


def plan_columns(
    header: list[str],
    table_columns: list[str],
    renames: dict[str, str] = PACKAGE_NAME_TO_COLUMN,
) -> list[int]:
    """Header position of each table column, or refuse. Pure, so testable without a DB."""
    if len(set(header)) != len(header):
        dupes = sorted(h for h, n in Counter(header).items() if n > 1)
        raise Me2nImportRefused(f"package header repeats column(s) {dupes}")
    for required in (COMPANY_COLUMN, *MUST_BE_EMPTY):
        if required not in header:
            raise Me2nImportRefused(f"package header has no {required} column")
    stored = [h for h in header if h not in NOT_STORED]
    unknown = sorted(h for h in stored if h not in renames)
    if unknown:
        raise Me2nImportRefused(
            f"package columns with no table column (loading them nowhere would be "
            f"silent field loss): {unknown}"
        )
    translated = {renames[h]: i for i, h in enumerate(header) if h not in NOT_STORED}
    unfilled = sorted(set(table_columns) - set(translated))
    unstored = sorted(set(translated) - set(table_columns))
    if unfilled or unstored:
        raise Me2nImportRefused(
            f"package and table disagree. Package columns with no table column: "
            f"{unstored}. Table columns the package does not fill: {unfilled}."
        )
    return [translated[c] for c in table_columns]


def import_me2n_package(
    conn: Any,
    dataset: Me2nPackageDataset,
    *,
    data_root: Path,
    database: str,
    actor: str,
    batch_size: int = 10_000,
) -> Me2nImportReport:
    """Claim, load and reconcile one ME2N dataset from the cleared file. Never publishes."""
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
        raise Me2nImportRefused(f"refusing to import into protected database {database!r}")
    source = data_root / dataset.relative_path
    if not source.is_file():
        raise Me2nImportRefused(f"source not found: {source}")

    report = Me2nImportReport(dataset_id=dataset.dataset_id)
    sha256 = _sha256(source)
    report.source_sha256 = sha256
    if sha256 != dataset.sha256:
        raise Me2nImportRefused(
            f"{dataset.dataset_id}: {source} has sha256 {sha256}, but the cleared "
            f"bytes are {dataset.sha256}. Only the verified file may be imported."
        )

    with source.open(encoding="utf-8", newline="") as fh:
        header = next(csv.reader(fh))
    if header and header[0].startswith("﻿"):
        raise Me2nImportRefused(f"{source} begins with a byte-order mark; not the verified layout")
    with conn.cursor() as cur:
        table_columns = _table_columns(cur)
    conn.rollback()
    positions = plan_columns(header, table_columns)
    company_at = header.index(COMPANY_COLUMN)
    empty_at = [header.index(c) for c in MUST_BE_EMPTY]
    amount_at = header.index("net_order_value")
    currency_at = header.index("currency_code")
    quantity_at = header.index("order_quantity")
    anomalous_at = header.index("anomalous_date_fields_json")
    source_currency_at = header.index("source_currency_code")
    width = len(header)

    rel = dataset.relative_path
    run_name = "ME2N-package"
    layout_fingerprint = hashlib.sha256("\x1f".join(header).encode("utf-8")).hexdigest()

    # --- 4: claim, register, IMPORTING. ---------------------------------
    with conn.cursor() as cur:
        existing = already_imported(
            cur, dataset_id=dataset.dataset_id, extraction_run=run_name, checksum=sha256
        )
        interrupted = existing is not None and is_interrupted_import(cur, existing)
    if existing is not None and not interrupted:
        raise Me2nImportRefused(
            f"{dataset.dataset_id}: these exact bytes were already imported as "
            f"version {existing}; importing again would duplicate every record."
        )

    run_id = "ME2N" + uuid.uuid4().hex[:10].upper()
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
            raise Me2nImportRefused(
                f"{dataset.dataset_id}: interrupted version {existing} exists but the "
                f"claim resolved to {version_id} without a takeover; refusing to load "
                f"a second copy beside it."
            )
        if resumed_from and not interrupted:
            conn.rollback()
            raise Me2nImportRefused(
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
            raise Me2nImportRefused(f"{dataset.dataset_id}: {exc}") from None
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
            business_table=f"{SCHEMA}.{TABLE}",
            title=f"{dataset.t_code} purchasing documents",
            module="Materials Management",
            coverage_start=coverage[0],
            coverage_end=coverage[1],
            supports_date_range=True,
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
    evidence = QuarantineStore(EvidenceContext(
        dataset_id=dataset.dataset_id,
        source_checksum=sha256,
        processing_policy_version=MAPPING_VERSION,
        # Every ME2N rejection is a whole record, which names no business
        # column, so no column id space is claimed.
        business_column_id_space="UNSPECIFIED",
    ))
    source_file_id = f"sf-{sha256[:16]}"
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
            raise Me2nImportRefused(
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

    totals: dict[str, Decimal] = {}
    with source.open(encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        next(reader)
        for record_number, row in enumerate(reader, start=1):
            report.file_records += 1
            consumed = record_number
            if len(row) == width and row[company_at] != dataset.company_code:
                report.other_dataset_records += 1
                if len(batch) >= batch_size:
                    flush()
                continue
            report.source_records += 1
            reason: str | None = None
            raw: str | None = None
            if len(row) != width:
                reason, raw = "ROW_WIDTH", ",".join(row)[:4000]
            elif any(row[i] for i in empty_at):
                reason, raw = "NOT_STORED_COLUMN_HAS_VALUE", ",".join(row[i] for i in empty_at)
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

            code = row[currency_at]
            amount = Decimal(row[amount_at] or "0")
            if code:
                totals[code] = totals.get(code, Decimal("0")) + amount
            else:
                report.parser_blank_currency_rows += 1
                report.parser_blank_currency_total += amount
            report.parser_quantity += Decimal(row[quantity_at] or "0")
            if row[anomalous_at]:
                report.rows_with_anomalous_dates += 1
            if row[source_currency_at]:
                report.rows_with_source_currency += 1
            if record_number <= resumed_from:
                accepted_before += 1
                continue
            if not prior_verified:
                verify_prior()
            batch.append((
                dataset.t_code, dataset.source_system, dataset.company_code,
                version_id, run_id, source_file_id, MAPPING_VERSION,
                record_number,
                *(row[p] if row[p] != "" else None for p in positions),
            ))
            outcomes.append(RowOutcome(source_record_number=record_number, loaded=True))
            if len(batch) >= batch_size:
                flush()
    if not prior_verified:
        verify_prior()
    flush()
    report.parser_totals = totals

    with conn.cursor() as cur:
        store.declare_token(cur, fencing_token=token)
        store.set_state(cur, import_run_id=run_id, fencing_token=token,
                        state=LoadState.LOADED.value)
        store.acknowledge(cur, import_run_id=run_id, fencing_token=token)
    conn.commit()

    # --- 6: reconcile against the DATABASE, scoped to this run. ---------
    with conn.cursor() as cur:
        measured = measure_database_totals(
            cur, schema=SCHEMA, table=TABLE,
            amount_column=AMOUNT_COLUMN, currency_column=CURRENCY_COLUMN,
            dataset_version_id=version_id, import_run_id=run_id,
        )
        # S608: fixed constant identifiers; both values are bound.
        cur.execute(
            f"SELECT coalesce(sum({QUANTITY_COLUMN}), 0), "  # noqa: S608
            f"count(*) FILTER (WHERE company_code <> %s) "
            f"FROM {SCHEMA}.{TABLE} WHERE dataset_version_id = %s AND import_run_id = %s",
            (dataset.company_code, version_id, run_id),
        )
        quantity_row = cur.fetchone()
        cur.execute(
            "SELECT records_committed FROM sap_config.import_run_claim WHERE import_run_id = %s",
            (run_id,),
        )
        claim_row = cur.fetchone()
    conn.rollback()

    report.database_count = measured.record_count
    report.database_totals = dict(measured.amounts.by_currency)
    report.database_blank_currency_rows = measured.amounts.absent_currency_rows
    report.database_blank_currency_total = measured.amounts.absent_currency_total
    report.database_quantity = Decimal(str(quantity_row[0]))
    wrong_company = int(quantity_row[1])
    outcome = reconcile(
        counts=CountIdentity(
            source_records=report.source_records,
            accepted_clean=report.source_records - report.rejected,
            accepted_with_field_quarantine=0,
            rejected_row_level=report.rejected,
        ),
        database=measured,
        expected_amounts=totals,
    )
    report.reconciliation = outcome.describe()

    def exact(a: dict[str, Decimal], b: Any) -> bool:
        keys = set(a) | set(b)
        return all(a.get(k, Decimal("0")) == b.get(k, Decimal("0")) for k in keys)

    verifier_totals = {k: v for k, v in dataset.net_order_value_totals.items() if k}
    report.checks = {
        "file is the cleared file (rows)": report.file_records == FILE_ROWS,
        "dataset rows == verifier rows": report.source_records == dataset.rows,
        "no record rejected": report.rejected == 0,
        "database rows == dataset rows": measured.record_count == report.source_records,
        "every database row is this dataset's company": wrong_company == 0,
        "net order value: database == parsed file (engine)": bool(outcome.reconciled),
        "net order value: database == verifier": exact(report.database_totals, verifier_totals),
        "no-currency rows: database == verifier, total 0.00": (
            report.database_blank_currency_rows == dataset.blank_currency_rows
            == report.parser_blank_currency_rows
            and report.database_blank_currency_total == Decimal("0")
        ),
        "order quantity: database == parsed file == verifier": (
            report.database_quantity == report.parser_quantity == dataset.order_quantity_total
        ),
        "no NULL amount": measured.amounts.unparseable_count == 0,
        "checkpoint == records consumed": (
            claim_row is not None and int(claim_row[0]) == report.file_records
        ),
    }

    # --- 7: record, leave LOADED. Never publish. -------------------------
    with conn.cursor() as cur:
        record_import_result(
            cur, version_id,
            source_records=report.source_records,
            loaded_records=measured.record_count,
            quarantined_records=report.rejected,
            reconciled=report.reconciled,
            checkpoint_consistent=report.checks["checkpoint == records consumed"],
            acknowledged=True,
            target=LoadState.LOADED,
            actor=actor,
            reason=f"ME2N package import; reconciled={report.reconciled}; not published",
        )
    conn.commit()
    return report

