"""Import ONE ME2M dataset from the processed package into `materials_management.me2m`.

Owner 2026-12-09: *"next me2m"*. Modelled on `me2j_package_import`:

* **Several files per dataset**, read in the catalogue's fixed order; each refused
  unless its sha256 is the measured one. Record numbers run on across the files, so
  the claim's checkpoint is one position and an interrupted import resumes.
* Every row must be this dataset's company and carry the package's constant
  `t_code`, `dataset_id`, `extraction_run_id` and SAP system label; a row that does
  not is REJECTED with durable evidence, never stored.
* **Names are translated** (`me2m_package.PACKAGE_NAME_TO_COLUMN`); the EKKO/EKPO
  fields with no approved name go VERBATIM into `unnamed_source_fields_json`, keyed
  by SAP table-field, only where non-empty - nothing is dropped.
* The vendor / supplying-plant split is computed in the database after the load,
  fenced with the run's token, by the SQL test-pinned to revision 0071.
* **Reconciled in the DATABASE**, scoped to the run, against targets measured from
  the files: rows per record source, company, currency-less rows, net order value,
  EKPO net value, still-to-deliver / -invoice values per currency, order quantity,
  RMB rows, the vendor / plant split and the number of held cells.

It NEVER publishes.
"""
from __future__ import annotations

import csv
import hashlib
import json
import uuid
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

from psycopg import sql

from app.datasets import me2m_package as P
from app.datasets.me2m_package import (
    COMPANY_COLUMN,
    HELD_FIELDS,
    HELD_JSON_COLUMN,
    MAPPING_VERSION,
    NOT_STORED,
    PACKAGE_NAME_TO_COLUMN,
    SCHEMA,
    TABLE,
    Me2mDataset,
)

__all__ = [
    "Me2mImportRefused",
    "Me2mImportReport",
    "import_me2m_package",
    "plan_columns",
]

WORKER_ID: Final = "me2m-package-import"

_SPINE_WRITTEN: Final = (
    "t_code", "source_system", "company_code", "dataset_version_id",
    "import_run_id", "source_file_id", "mapping_version", "source_record_number",
)
_SPINE: Final = frozenset({*_SPINE_WRITTEN, "fact_id", "created_at"})
_REJECTION_SAMPLE: Final = 20
#: The package columns whose values go into the held JSON.
_HELD_PACKAGE_COLUMNS: Final[tuple[str, ...]] = tuple(f[1] for f in HELD_FIELDS)


class Me2mImportRefused(RuntimeError):
    """Refused before or during the import. Committed batches stay committed and
    are resumable; nothing is half-written inside a batch."""


@dataclass
class Me2mImportReport:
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
    """Every non-spine, non-derived column of the live table, in table order
    (the held JSON included: it is filled by the importer, not from one column)."""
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
    held: tuple[str, ...] = _HELD_PACKAGE_COLUMNS,
) -> list[int]:
    """Header position of each table column (-1 for the held JSON), or refuse. Pure."""
    if len(set(header)) != len(header):
        dupes = sorted(h for h, n in Counter(header).items() if n > 1)
        raise Me2mImportRefused(f"package header repeats column(s) {dupes}")
    for required in NOT_STORED:
        if required not in header:
            raise Me2mImportRefused(f"package header has no {required} column")
    missing_held = sorted(set(held) - set(header))
    if missing_held:
        raise Me2mImportRefused(f"package header lacks held field column(s) {missing_held}")
    stored = [h for h in header if h not in NOT_STORED and h not in held]
    unknown = sorted(h for h in stored if h not in renames)
    if unknown:
        raise Me2mImportRefused(
            f"package columns with no table column (loading them nowhere would be "
            f"silent field loss): {unknown}"
        )
    translated = {renames[h]: i for i, h in enumerate(header)
                  if h not in NOT_STORED and h not in held}
    translated[HELD_JSON_COLUMN] = -1
    unfilled = sorted(set(table_columns) - set(translated))
    unstored = sorted(set(translated) - set(table_columns))
    if unfilled or unstored:
        raise Me2mImportRefused(
            f"package and table disagree. Package columns with no table column: "
            f"{unstored}. Table columns the package does not fill: {unfilled}."
        )
    return [translated[c] for c in table_columns]


def import_me2m_package(
    conn: Any,
    dataset: Me2mDataset,
    *,
    data_root: Path,
    database: str,
    actor: str,
    batch_size: int = 10_000,
) -> Me2mImportReport:
    """Claim, load and reconcile one ME2M dataset from its package files. Never publishes."""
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
    from app.selection import registry as selection_registry

    # --- 1-3: refusals before any write. --------------------------------
    if database in PROTECTED_DATABASES:
        raise Me2mImportRefused(f"refusing to import into protected database {database!r}")
    sources = [data_root / rel for rel, _sha, _n in dataset.files]
    for source in sources:
        if not source.is_file():
            raise Me2mImportRefused(f"source not found: {source}")

    report = Me2mImportReport(dataset_id=dataset.dataset_id)
    header: list[str] | None = None
    for source, (_rel, expected, _n) in zip(sources, dataset.files, strict=True):
        got = _sha256(source)
        if got != expected:
            raise Me2mImportRefused(
                f"{dataset.dataset_id}: {source} has sha256 {got}, but the measured "
                f"bytes are {expected}. Only the verified files may be imported."
            )
        with source.open(encoding="utf-8", newline="") as fh:
            this = next(csv.reader(fh))
        if this and this[0].startswith("\ufeff"):
            raise Me2mImportRefused(f"{source} begins with a byte-order mark; not the package layout")
        if header is None:
            header = this
        elif this != header:
            raise Me2mImportRefused(f"{source}: header differs from {sources[0]}")
    assert header is not None
    # One identity for the whole dataset: the manifest of (path, sha256) in load order.
    manifest = "".join(f"{rel}\t{sha}\n" for rel, sha, _n in dataset.files)
    sha256 = hashlib.sha256(manifest.encode("utf-8")).hexdigest()
    report.source_sha256 = sha256

    with conn.cursor() as cur:
        table_columns = _table_columns(cur)
    conn.rollback()
    positions = plan_columns(header, table_columns)
    company_at = header.index(COMPANY_COLUMN)
    held_at = [(sap, header.index(pkg)) for sap, pkg, _a, _b in HELD_FIELDS]
    expected_constants = {
        header.index("t_code"): dataset.t_code,
        header.index("dataset_id"): dataset.dataset_id,
        header.index("extraction_run_id"): dataset.extraction_run,
        header.index("source_system"): dataset.package_source_system,
    }
    width = len(header)

    rel = f"ME2M/data/{dataset.company_code}"
    run_name = "ME2M-package"
    layout_fingerprint = hashlib.sha256("\x1f".join(header).encode("utf-8")).hexdigest()

    # --- 4: claim, register, IMPORTING. ---------------------------------
    with conn.cursor() as cur:
        existing = already_imported(
            cur, dataset_id=dataset.dataset_id, extraction_run=run_name, checksum=sha256
        )
        interrupted = existing is not None and is_interrupted_import(cur, existing)
    if existing is not None and not interrupted:
        raise Me2mImportRefused(
            f"{dataset.dataset_id}: these exact bytes were already imported as "
            f"version {existing}; importing again would duplicate every record."
        )

    run_id = "ME2M" + uuid.uuid4().hex[:10].upper()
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
            raise Me2mImportRefused(
                f"{dataset.dataset_id}: interrupted version {existing} exists but the "
                f"claim resolved to {version_id} without a takeover; refusing to load "
                f"a second copy beside it."
            )
        if resumed_from and not interrupted:
            conn.rollback()
            raise Me2mImportRefused(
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
            raise Me2mImportRefused(f"{dataset.dataset_id}: {exc}") from None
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
        # Every ME2M rejection is a whole record, which names no business
        # column, so no column id space is claimed.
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
            raise Me2mImportRefused(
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
    for source, (_rel, file_sha, _n) in zip(sources, dataset.files, strict=True):
        source_file_id = f"sf-{file_sha[:16]}"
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
                held_json = json.dumps(
                    {sap: row[i] for sap, i in held_at if row[i] != ""},
                    ensure_ascii=False, separators=(",", ":"), sort_keys=True,
                )
                batch.append((
                    dataset.t_code, dataset.source_system, dataset.company_code,
                    version_id, run_id, source_file_id, MAPPING_VERSION,
                    record_number,
                    *(held_json if p < 0 else (row[p] if row[p] != "" else None)
                      for p in positions),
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
    scope = f"FROM {SCHEMA}.{TABLE} WHERE dataset_version_id = %s AND import_run_id = %s"
    items = scope + f" AND {P.RECORD_SOURCE_COLUMN} = '{P.ME2M_RECORD_SOURCE}'"

    def per_currency(cur: Any, column: str) -> dict[str, Decimal]:
        # S608: fixed constant identifiers from the catalogue; values bound.
        cur.execute(
            f"SELECT document_currency_code, sum({column}) {items} GROUP BY 1",  # noqa: S608
            (version_id, run_id),
        )
        return {str(c or ""): Decimal(str(v)) for c, v in cur.fetchall() if v is not None}

    def exact(a: dict[str, Decimal], b: Any) -> bool:
        keys = set(a) | set(b)
        return all(a.get(k, Decimal("0")) == b.get(k, Decimal("0")) for k in keys)

    db = report.database
    with conn.cursor() as cur:
        db["net order value"] = per_currency(cur, dataset.reconciled_amount_column)
        db["EKPO net value"] = per_currency(cur, "item_net_order_value_amount")
        db["still to deliver"] = per_currency(cur, "value_still_to_deliver")
        db["still to invoice"] = per_currency(cur, "value_still_to_invoice")
        cur.execute(
            f"SELECT {P.RECORD_SOURCE_COLUMN}, count(*) {scope} GROUP BY 1",  # noqa: S608
            (version_id, run_id),
        )
        db["rows by source"] = {str(s): int(n) for s, n in cur.fetchall()}
        cur.execute(
            "SELECT count(*) FILTER (WHERE company_code <> %s), "  # noqa: S608
            "count(*) FILTER (WHERE source_document_currency_code = 'RMB'), "
            f"count(*) FILTER (WHERE document_currency_code IS NULL AND "
            f"{P.RECORD_SOURCE_COLUMN} = '{P.ME2M_RECORD_SOURCE}'), "
            f"count(*) FILTER (WHERE {P.RECORD_SOURCE_COLUMN} = '{P.CONTRACT_RECORD_SOURCE}' "
            "AND net_order_value_amount IS NOT NULL), "
            f"coalesce(sum(order_quantity) FILTER (WHERE {P.RECORD_SOURCE_COLUMN} = "
            f"'{P.ME2M_RECORD_SOURCE}'), 0), "
            "count(vendor_code_and_name), count(supplying_plant_code_and_name), "
            f"coalesce(sum((SELECT count(*) FROM json_object_keys({HELD_JSON_COLUMN}::json))), 0) "
            + scope,
            (dataset.company_code, version_id, run_id),
        )
        wrong, rmb, nocur, contract_valued, qty, vendors, plants, held_cells = cur.fetchone()
        cur.execute(
            "SELECT records_committed FROM sap_config.import_run_claim WHERE import_run_id = %s",
            (run_id,),
        )
        claim_row = cur.fetchone()
    conn.rollback()
    n_rows = sum(db["rows by source"].values())
    db["rows"], db["order quantity"] = n_rows, Decimal(str(qty))
    db["RMB rows"], db["vendor rows"], db["supplying plant rows"] = int(rmb), int(vendors), int(plants)
    db["held cells"] = int(held_cells)

    report.checks = {
        "no record rejected": report.rejected == 0,
        "rows == package files == target": (
            n_rows == report.file_records == dataset.rows
            == sum(n for _r, _s, n in dataset.files)),
        "rows per record source == target": db["rows by source"] == dict(dataset.rows_by_source),
        "every row is this dataset's company": int(wrong) == 0,
        "ME2M rows without a currency == target": int(nocur) == dataset.no_currency_rows,
        "contract items carry no net order value": int(contract_valued) == 0,
        "net order value per currency == target": exact(
            db["net order value"], dataset.net_order_value),
        "EKPO net value per currency == target": exact(
            db["EKPO net value"], dataset.item_net_order_value),
        "still-to-deliver value per currency == target": exact(
            db["still to deliver"], dataset.value_still_to_deliver),
        "still-to-invoice value per currency == target": exact(
            db["still to invoice"], dataset.value_still_to_invoice),
        "order quantity == target": db["order quantity"] == dataset.order_quantity,
        "RMB rows (kept as evidence) == target": db["RMB rows"] == dataset.rmb_rows,
        "vendor / supplying plant split == target": (
            (db["vendor rows"], db["supplying plant rows"])
            == (dataset.vendor_rows, dataset.supplying_plant_rows)),
        "held cells stored == target": db["held cells"] == dataset.held_cells,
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
            reason=f"ME2M package import; reconciled={report.reconciled}; not published",
        )
    conn.commit()
    return report

