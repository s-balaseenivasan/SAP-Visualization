"""Import ONE ME2J dataset from the processed package into `materials_management.me2j`.

Owner 2026-12-09: *"next start me2j"*; *"all verfication is done by another session
now only import process data"*. Modelled on `me2n_package_import`:

* **One file per dataset.** Each company's CSV is refused unless its sha256 is the
  one the package recorded. Every row must be this dataset's company, and carry the
  package's constant `t_code`, `dataset_id`, `extraction_run_id` and SAP system
  label; a row that does not is REJECTED with durable evidence, never stored.
* **Names are translated** to ME2K's names for the same SAP fields
  (`me2j_package.PACKAGE_NAME_TO_COLUMN`).
* **Derived columns** (item net value counted once per item; vendor / supplying
  plant) are computed in the database after the load, fenced with the run's token,
  by the SQL test-pinned to revision 0070's rules.
* **Reconciled in the DATABASE**, scoped to the run: rows, wrong-company rows, the
  account-assignment net value and the still-to-deliver / still-to-invoice values per
  currency, order quantity, RMB rows, the counted item net value per currency and its
  bases, and the vendor / plant split - all against the targets measured from the file.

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

from app.datasets import me2j_package as P
from app.datasets.me2j_package import (
    COMPANY_COLUMN,
    MAPPING_VERSION,
    NOT_STORED,
    PACKAGE_NAME_TO_COLUMN,
    SCHEMA,
    TABLE,
    Me2jDataset,
)

__all__ = [
    "Me2jImportRefused",
    "Me2jImportReport",
    "import_me2j_package",
    "plan_columns",
]

WORKER_ID: Final = "me2j-package-import"

_SPINE_WRITTEN: Final = (
    "t_code", "source_system", "company_code", "dataset_version_id",
    "import_run_id", "source_file_id", "mapping_version", "source_record_number",
)
_SPINE: Final = frozenset({*_SPINE_WRITTEN, "fact_id", "created_at"})
_REJECTION_SAMPLE: Final = 20


class Me2jImportRefused(RuntimeError):
    """Refused before or during the import. Committed batches stay committed and
    are resumable; nothing is half-written inside a batch."""


@dataclass
class Me2jImportReport:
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
            if r[0] not in _SPINE and r[0] not in P.DERIVED_COLUMNS]


def plan_columns(
    header: list[str],
    table_columns: list[str],
    renames: dict[str, str] = PACKAGE_NAME_TO_COLUMN,
) -> list[int]:
    """Header position of each table column, or refuse. Pure, so testable without a DB."""
    if len(set(header)) != len(header):
        dupes = sorted(h for h, n in Counter(header).items() if n > 1)
        raise Me2jImportRefused(f"package header repeats column(s) {dupes}")
    for required in NOT_STORED:
        if required not in header:
            raise Me2jImportRefused(f"package header has no {required} column")
    stored = [h for h in header if h not in NOT_STORED]
    unknown = sorted(h for h in stored if h not in renames)
    if unknown:
        raise Me2jImportRefused(
            f"package columns with no table column (loading them nowhere would be "
            f"silent field loss): {unknown}"
        )
    translated = {renames[h]: i for i, h in enumerate(header) if h not in NOT_STORED}
    unfilled = sorted(set(table_columns) - set(translated))
    unstored = sorted(set(translated) - set(table_columns))
    if unfilled or unstored:
        raise Me2jImportRefused(
            f"package and table disagree. Package columns with no table column: "
            f"{unstored}. Table columns the package does not fill: {unfilled}."
        )
    return [translated[c] for c in table_columns]


def import_me2j_package(
    conn: Any,
    dataset: Me2jDataset,
    *,
    data_root: Path,
    database: str,
    actor: str,
    batch_size: int = 10_000,
) -> Me2jImportReport:
    """Claim, load and reconcile one ME2J dataset from its package file. Never publishes."""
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
    from app.reconciliation.engine import measure_database_totals
    from app.selection import registry as selection_registry

    # --- 1-3: refusals before any write. --------------------------------
    if database in PROTECTED_DATABASES:
        raise Me2jImportRefused(f"refusing to import into protected database {database!r}")
    source = data_root / dataset.relative_path
    if not source.is_file():
        raise Me2jImportRefused(f"source not found: {source}")

    report = Me2jImportReport(dataset_id=dataset.dataset_id)
    sha256 = _sha256(source)
    report.source_sha256 = sha256
    if sha256 != dataset.sha256:
        raise Me2jImportRefused(
            f"{dataset.dataset_id}: {source} has sha256 {sha256}, but the cleared "
            f"bytes are {dataset.sha256}. Only the verified file may be imported."
        )

    with source.open(encoding="utf-8", newline="") as fh:
        header = next(csv.reader(fh))
    if header and header[0].startswith("\ufeff"):
        raise Me2jImportRefused(f"{source} begins with a byte-order mark; not the package layout")
    with conn.cursor() as cur:
        table_columns = _table_columns(cur)
    conn.rollback()
    positions = plan_columns(header, table_columns)
    company_at = header.index(COMPANY_COLUMN)
    expected_constants = {
        header.index("t_code"): dataset.t_code,
        header.index("dataset_id"): dataset.dataset_id,
        header.index("extraction_run_id"): dataset.extraction_run,
        header.index("source_system"): dataset.package_source_system,
    }
    width = len(header)

    rel = dataset.relative_path
    run_name = "ME2J-package"
    layout_fingerprint = hashlib.sha256("\x1f".join(header).encode("utf-8")).hexdigest()

    # --- 4: claim, register, IMPORTING. ---------------------------------
    with conn.cursor() as cur:
        existing = already_imported(
            cur, dataset_id=dataset.dataset_id, extraction_run=run_name, checksum=sha256
        )
        interrupted = existing is not None and is_interrupted_import(cur, existing)
    if existing is not None and not interrupted:
        raise Me2jImportRefused(
            f"{dataset.dataset_id}: these exact bytes were already imported as "
            f"version {existing}; importing again would duplicate every record."
        )

    run_id = "ME2J" + uuid.uuid4().hex[:10].upper()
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
            raise Me2jImportRefused(
                f"{dataset.dataset_id}: interrupted version {existing} exists but the "
                f"claim resolved to {version_id} without a takeover; refusing to load "
                f"a second copy beside it."
            )
        if resumed_from and not interrupted:
            conn.rollback()
            raise Me2jImportRefused(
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
            raise Me2jImportRefused(f"{dataset.dataset_id}: {exc}") from None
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
        # Every ME2J rejection is a whole record, which names no business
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
            raise Me2jImportRefused(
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

    with source.open(encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        next(reader)
        for record_number, row in enumerate(reader, start=1):
            report.file_records += 1
            consumed = record_number
            reason: str | None = None
            raw: str | None = None
            if len(row) != width:
                reason, raw = "ROW_WIDTH", ",".join(row)[:4000]
            elif row[company_at] != dataset.company_code:
                reason, raw = "OTHER_COMPANY", row[company_at]
            elif any(row[i] != v for i, v in expected_constants.items()):
                reason = "PACKAGE_CONSTANT_DIFFERS"
                raw = ",".join(row[i] for i in expected_constants)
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
                *(row[p] if row[p] != "" else None for p in positions),
            ))
            outcomes.append(RowOutcome(source_record_number=record_number, loaded=True))
            if len(batch) >= batch_size:
                flush()
    if not prior_verified:
        verify_prior()
    flush()

    # The derived columns, fenced like every other write of this run.
    with conn.cursor() as cur:
        store.declare_token(cur, fencing_token=token)
        for derive in P.DERIVE_SQLS:
            cur.execute(derive.replace("/*VERSION*/", "AND dataset_version_id = %s"),
                        (version_id,))
    conn.commit()

    with conn.cursor() as cur:
        store.declare_token(cur, fencing_token=token)
        store.set_state(cur, import_run_id=run_id, fencing_token=token,
                        state=LoadState.LOADED.value)
        store.acknowledge(cur, import_run_id=run_id, fencing_token=token)
    conn.commit()

    # --- 6: reconcile against the DATABASE, scoped to this run. ---------
    def per_currency(cur: Any, column: str) -> dict[str, Decimal]:
        # S608: fixed constant identifiers from the catalogue; values bound.
        cur.execute(
            f"SELECT document_currency_code, sum({column}) FROM {SCHEMA}.{TABLE} "  # noqa: S608
            "WHERE dataset_version_id = %s AND import_run_id = %s GROUP BY 1",
            (version_id, run_id),
        )
        return {str(c or ""): Decimal(str(v)) for c, v in cur.fetchall() if v is not None}

    def exact(a: dict[str, Decimal], b: Any) -> bool:
        keys = set(a) | set(b)
        return all(a.get(k, Decimal("0")) == b.get(k, Decimal("0")) for k in keys)

    db = report.database
    with conn.cursor() as cur:
        measured = measure_database_totals(
            cur, schema=SCHEMA, table=TABLE,
            amount_column=dataset.reconciled_amount_column,
            currency_column=dataset.currency_column,
            dataset_version_id=version_id, import_run_id=run_id,
        )
        db["account assignment net value"] = dict(measured.amounts.by_currency)
        db["still to deliver"] = per_currency(cur, "value_still_to_deliver")
        db["still to invoice"] = per_currency(cur, "value_still_to_invoice")
        db["counted item net value"] = per_currency(cur, P.COUNTED_AMOUNT_COLUMN)
        cur.execute(
            f"SELECT count(*), coalesce(sum(order_quantity), 0), "  # noqa: S608
            "count(*) FILTER (WHERE company_code <> %s), "
            "count(*) FILTER (WHERE source_document_currency_code = 'RMB'), "
            "count(*) FILTER (WHERE document_currency_code IS NULL), "
            "count(vendor_code_and_name), count(supplying_plant_code_and_name) "
            f"FROM {SCHEMA}.{TABLE} WHERE dataset_version_id = %s AND import_run_id = %s",
            (dataset.company_code, version_id, run_id),
        )
        n_rows, qty, wrong, rmb, nocur, vendors, plants = cur.fetchone()
        cur.execute(
            f"SELECT {P.COUNTED_BASIS_COLUMN}, count(*) FROM {SCHEMA}.{TABLE} "  # noqa: S608
            "WHERE dataset_version_id = %s AND import_run_id = %s GROUP BY 1",
            (version_id, run_id),
        )
        db["counted basis rows"] = {str(b): int(n) for b, n in cur.fetchall()}
        cur.execute(
            "SELECT records_committed FROM sap_config.import_run_claim WHERE import_run_id = %s",
            (run_id,),
        )
        claim_row = cur.fetchone()
    conn.rollback()
    db["rows"], db["order quantity"] = int(n_rows), Decimal(str(qty))
    db["RMB rows"], db["vendor rows"], db["supplying plant rows"] = int(rmb), int(vendors), int(plants)

    report.checks = {
        "no record rejected": report.rejected == 0,
        "rows == package file == target": (
            db["rows"] == report.file_records == dataset.rows),
        "every row is this dataset's company": int(wrong) == 0,
        "no row without a currency": int(nocur) == 0,
        "no NULL amount": measured.amounts.unparseable_count == 0,
        "account-assignment net value per currency == target": exact(
            db["account assignment net value"], dataset.account_assignment_net_value),
        "still-to-deliver value per currency == target": exact(
            db["still to deliver"], dataset.value_still_to_deliver),
        "still-to-invoice value per currency == target": exact(
            db["still to invoice"], dataset.value_still_to_invoice),
        "order quantity == target": db["order quantity"] == dataset.order_quantity,
        "RMB rows (kept as evidence) == target": db["RMB rows"] == dataset.rmb_rows,
        "counted item net value per currency == target": exact(
            db["counted item net value"], dataset.counted_item_net_value),
        "counted item net value bases == target": (
            db["counted basis rows"] == dict(dataset.counted_basis_rows)),
        "vendor / supplying plant split == target": (
            (db["vendor rows"], db["supplying plant rows"])
            == (dataset.vendor_rows, dataset.supplying_plant_rows)),
        "checkpoint == records consumed": (
            claim_row is not None and int(claim_row[0]) == report.file_records
        ),
    }

    # --- 7: record, leave LOADED. Never publish. -------------------------
    with conn.cursor() as cur:
        record_import_result(
            cur, version_id,
            source_records=report.file_records,
            loaded_records=measured.record_count,
            quarantined_records=report.rejected,
            reconciled=report.reconciled,
            checkpoint_consistent=report.checks["checkpoint == records consumed"],
            acknowledged=True,
            target=LoadState.LOADED,
            actor=actor,
            reason=f"ME2J package import; reconciled={report.reconciled}; not published",
        )
    conn.commit()
    return report

