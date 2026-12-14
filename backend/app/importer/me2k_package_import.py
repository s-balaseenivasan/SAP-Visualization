"""Import ONE ME2K dataset into `materials_management.me2k` (+ `me2k_unassigned_item` for 1885).

Owner 2026-12-09: *"then start me2k import"*, *"Keep all populated columns"*, and the
name rulings recorded in `app.datasets.me2k_package`. Modelled on
`me2n_package_import`; the differences come from ME2K's sources:

* **Two package files, two tables, one version.** `me2k_account_assignment.csv`
  (both companies) loads `me2k`; for 1885, `me2k_unassigned_po_item.csv` then loads
  `me2k_unassigned_item`. Both streams run under ONE claim and ONE dataset version.
  The claim's checkpoint counts records consumed across both files in order
  (assigned file first), so a resume knows which file it stopped in;
  `source_record_number` is the record's number in ITS OWN file.
* **Columns the package dropped come from the 1885 originals.** Each 1885 package
  row names its source file and data row; that row is read from the original
  extract and its document and item number must equal the package's, or the import
  REFUSES. Source values are converted by the column's type: DD.MM.YYYY dates, ","
  thousands separators and SAP's trailing minus. A value that does not convert
  REFUSES the import (profiled over the full population: none does).
* **Held fields are kept, not named.** Populated values of fields with no approved
  name go, verbatim, into `unnamed_source_fields_json`.

WHAT IT DOES, IN ORDER (nothing is written before step 4)
--------------------------------------------------------
1. Refuses a protected database or a missing file.
2. Hashes every file it reads and REFUSES unless each is byte-for-byte the recorded one.
3. Reads the headers and live tables and REFUSES unless every package column has
   exactly one table column, every source column exists, and every table column is filled.
4. Claims the run (fenced), registers the dataset and an IMPORTING version, commits.
5. Streams the files; rows, evidence, counters and checkpoint commit in ONE
   transaction per batch.
6. Marks the claim LOADED and reconciles against the DATABASE, scoped to this run,
   against figures measured from the ORIGINAL SAP extracts.
7. Records the result and leaves the version LOADED. It NEVER publishes.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import uuid
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Final

from psycopg import sql

from app.datasets import me2k_package as P

__all__ = [
    "Me2kImportRefused",
    "Me2kImportReport",
    "convert_source_value",
    "import_me2k_package",
    "plan_columns",
]

WORKER_ID: Final = "me2k-package-import"
_SPINE_WRITTEN: Final = (
    "t_code", "source_system", "company_code", "dataset_version_id",
    "import_run_id", "source_file_id", "mapping_version", "source_record_number",
)
_SPINE: Final = frozenset({*_SPINE_WRITTEN, "fact_id", "created_at"})
_REJECTION_SAMPLE: Final = 20
_DMY: Final = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")
_TIME: Final = re.compile(r"^\d{2}:\d{2}:\d{2}$")
#: The document/item cells that pair a package row with its source row.
_PAIR_KEYS: Final[dict[str, tuple[str, str]]] = {
    P.TABLE: ("Purchasing Doc.", "Item (EBELP)"),
    P.UNASSIGNED_TABLE: ("EKPO-EBELN", "EKPO-EBELP"),
}

ColumnSpec = tuple[str, str, str, str, str, int, int]


class Me2kImportRefused(RuntimeError):
    """Refused before or during the import. Committed batches stay committed and
    are resumable; nothing is half-written inside a batch."""


@dataclass
class Me2kImportReport:
    """What the import did, as MEASURED."""

    dataset_id: str
    source_sha256: str = ""
    import_run_id: str = ""
    dataset_version_id: str = ""
    resumed_from: int = 0
    file_records: int = 0
    other_dataset_records: int = 0
    source_records: dict[str, int] = field(default_factory=dict)
    loaded: int = 0
    rejected: int = 0
    rejection_reasons: Counter[str] = field(default_factory=Counter)
    rejected_record_numbers: list[int] = field(default_factory=list)
    evidence_rows_persisted: int = 0
    rows_with_held_fields: dict[str, int] = field(default_factory=dict)
    database: dict[str, Any] = field(default_factory=dict)
    checks: dict[str, bool] = field(default_factory=dict)

    @property
    def reconciled(self) -> bool:
        return bool(self.checks) and all(self.checks.values())

    def describe(self) -> str:
        lines = [
            f"dataset            : {self.dataset_id}",
            f"source sha256      : {self.source_sha256}",
            f"import run         : {self.import_run_id}",
            f"dataset version    : {self.dataset_version_id}",
            f"resumed from       : {self.resumed_from:,}",
            f"file records       : {self.file_records:,} "
            f"(other dataset: {self.other_dataset_records:,})",
            f"dataset records    : {self.source_records}",
            f"loaded             : {self.loaded:,}",
            f"rejected           : {self.rejected:,} {dict(self.rejection_reasons)}",
            f"evidence rows      : {self.evidence_rows_persisted:,}",
            f"rows w/ held fields: {self.rows_with_held_fields}",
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


def convert_source_value(raw: str, pg_type: str) -> str | None:
    """A source cell as PostgreSQL text input for `pg_type`, or refuse.

    `""` is NULL. Dates are DD.MM.YYYY (SAP's empty date `00.00.0000` is NULL);
    numbers drop the "," thousands separator and move SAP's trailing minus to the
    front; text is passed through untouched. Pure, so testable without a database.
    """
    if raw == "":
        return None
    if pg_type == "date":
        if raw == "00.00.0000":
            return None
        m = _DMY.match(raw)
        if not m:
            raise ValueError(f"not a DD.MM.YYYY date: {raw!r}")
        return f"{m[3]}-{m[2]}-{m[1]}"
    if pg_type == "time":
        if not _TIME.match(raw):
            raise ValueError(f"not an HH:MM:SS time: {raw!r}")
        return raw
    if pg_type.startswith("numeric") or pg_type == "integer":
        text = raw.replace(",", "")
        if text.endswith("-"):
            text = "-" + text[:-1]
        try:
            value = Decimal(text)
        except InvalidOperation:
            raise ValueError(f"not a number: {raw!r}") from None
        if not value.is_finite():
            raise ValueError(f"not a finite number: {raw!r}")
        if pg_type == "integer" and value != value.to_integral_value():
            raise ValueError(f"not an integer: {raw!r}")
        return text
    return raw


def plan_columns(
    package_header: list[str],
    source_header: list[str] | None,
    table_columns: list[str],
    columns: tuple[ColumnSpec, ...],
) -> list[tuple[str, int]]:
    """For each live table column: ("package"|"source"|"held", header index).

    Pure, so testable without a DB. Refuses a package column that would be stored
    nowhere (silent field loss), a table column nothing fills, and a source column
    absent from the source header.
    """
    if len(set(package_header)) != len(package_header):
        dupes = sorted(h for h, n in Counter(package_header).items() if n > 1)
        raise Me2kImportRefused(f"package header repeats column(s) {dupes}")
    if P.COMPANY_COLUMN not in package_header:
        raise Me2kImportRefused(f"package header has no {P.COMPANY_COLUMN} column")
    by_name = {c[0]: c for c in columns}
    catalogue_pkg = {c[2] for c in columns if not c[2].startswith("source:")}
    unknown = sorted(h for h in package_header if h not in P.NOT_STORED and h not in catalogue_pkg)
    if unknown:
        raise Me2kImportRefused(
            f"package columns with no table column (loading them nowhere would be "
            f"silent field loss): {unknown}"
        )
    unfilled = sorted(set(by_name) - set(table_columns))
    unexpected = sorted(set(table_columns) - set(by_name))
    if unfilled or unexpected:
        raise Me2kImportRefused(
            f"catalogue and table disagree. Catalogue columns the table lacks: {unfilled}. "
            f"Table columns the catalogue does not fill: {unexpected}."
        )
    plan: list[tuple[str, int]] = []
    for name in table_columns:
        origin = by_name[name][2]
        if origin == "source:held":
            plan.append(("held", -1))
        elif origin.startswith("source:"):
            cell = origin.removeprefix("source:")
            if source_header is None:
                plan.append(("source", -1))
            elif cell not in source_header:
                raise Me2kImportRefused(f"source extract has no column {cell!r} for {name}")
            else:
                plan.append(("source", source_header.index(cell)))
        else:
            if origin not in package_header:
                raise Me2kImportRefused(f"package has no column {origin!r} for {name}")
            plan.append(("package", package_header.index(origin)))
    return plan


@dataclass
class _Source:
    """One 1885 original extract, read whole (3,705 + 5,014 rows in all)."""

    header: list[str]
    rows: list[list[str]]


def _read_source(path: Path) -> _Source:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader)
        rows = list(reader)
    bad = sum(1 for r in rows if len(r) != len(header))
    if bad:
        raise Me2kImportRefused(f"{path.name}: {bad} row(s) are not {len(header)} fields wide")
    return _Source(header, rows)


@dataclass
class _Stream:
    table: str
    path: Path
    columns: tuple[ColumnSpec, ...]
    held: tuple[str, ...]
    sources: dict[str, _Source]
    file_rows: int


def _rows(stream: _Stream) -> Iterator[list[str]]:
    with stream.path.open(encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        next(reader)
        yield from reader


def _package_cell(at: int) -> Callable[[list[str], list[str] | None], str | None]:
    def get(row: list[str], _src: list[str] | None) -> str | None:
        return row[at] if row[at] != "" else None
    return get


def _source_cell(at: int, pg_type: str) -> Callable[[list[str], list[str] | None], str | None]:
    def get(_row: list[str], src: list[str] | None) -> str | None:
        return convert_source_value(src[at], pg_type) if src is not None else None
    return get


def _nothing(_row: list[str], _src: list[str] | None) -> None:
    return None


def import_me2k_package(  # noqa: C901, PLR0912, PLR0915 - one linear, audited procedure
    conn: Any,
    dataset: P.Me2kDataset,
    *,
    data_root: Path,
    database: str,
    actor: str,
    batch_size: int = 10_000,
) -> Me2kImportReport:
    """Claim, load and reconcile one ME2K dataset. Never publishes."""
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
        raise Me2kImportRefused(f"refusing to import into protected database {database!r}")
    is_1885 = dataset.unassigned_rows > 0
    files: list[tuple[str, str]] = [(P.ASSIGNED_FILE, P.ASSIGNED_SHA256)]
    if is_1885:
        files.append((P.UNASSIGNED_FILE, P.UNASSIGNED_SHA256))
        files.extend(P.SOURCE_FILES.values())
    for rel, expected in files:
        path = data_root / rel
        if not path.is_file():
            raise Me2kImportRefused(f"source not found: {path}")
        actual = _sha256(path)
        if actual != expected:
            raise Me2kImportRefused(
                f"{dataset.dataset_id}: {path} has sha256 {actual}, but the recorded bytes "
                f"are {expected}. Only the measured file may be imported."
            )
    report = Me2kImportReport(dataset_id=dataset.dataset_id)
    sha256 = hashlib.sha256("\n".join(e for _r, e in files).encode()).hexdigest()
    report.source_sha256 = sha256

    sources = {
        name: _read_source(data_root / rel) for name, (rel, _e) in P.SOURCE_FILES.items()
    } if is_1885 else {}
    assigned_sources = {k: v for k, v in sources.items() if "without" not in k}
    unassigned_sources = {k: v for k, v in sources.items() if "without" in k}
    streams = [_Stream(P.TABLE, data_root / P.ASSIGNED_FILE, P.COLUMNS, P.HELD_FIELDS,
                       assigned_sources, P.ASSIGNED_FILE_ROWS)]
    if is_1885:
        streams.append(_Stream(P.UNASSIGNED_TABLE, data_root / P.UNASSIGNED_FILE,
                               P.UNASSIGNED_COLUMNS, P.UNASSIGNED_HELD_FIELDS,
                               unassigned_sources, P.UNASSIGNED_FILE_ROWS))

    plans: dict[str, tuple[list[str], list[str], list[tuple[str, int]]]] = {}
    for st in streams:
        with st.path.open(encoding="utf-8", newline="") as fh:
            pkg_header = next(csv.reader(fh))
        if pkg_header and pkg_header[0].startswith("﻿"):
            raise Me2kImportRefused(f"{st.path} begins with a byte-order mark")
        src_headers = {tuple(s.header) for s in st.sources.values()}
        if len(src_headers) > 1:
            raise Me2kImportRefused(f"{st.table}: the source extracts' headers differ")
        src_header = list(next(iter(src_headers))) if src_headers else None
        if src_header is not None:
            missing = [f for f in st.held if f not in src_header]
            if missing:
                raise Me2kImportRefused(f"{st.table}: held fields absent from source: {missing}")
        with conn.cursor() as cur:
            cur.execute(
                "SELECT attname FROM pg_attribute WHERE attrelid = %s::regclass "
                "AND attnum > 0 AND NOT attisdropped ORDER BY attnum",
                (f"{P.SCHEMA}.{st.table}",),
            )
            # Revision 0068's derived columns are computed below, never read from a file.
            table_columns = [str(r[0]) for r in cur.fetchall()
                             if r[0] not in _SPINE and r[0] not in P.DERIVED_COLUMNS]
        conn.rollback()
        plans[st.table] = (pkg_header, table_columns,
                           plan_columns(pkg_header, src_header, table_columns, st.columns))

    run_name = "ME2K-package"
    layout_fingerprint = hashlib.sha256(
        "\x1e".join("\x1f".join(plans[st.table][0]) for st in streams).encode("utf-8")
    ).hexdigest()

    # --- 4: claim, register, IMPORTING. ---------------------------------
    with conn.cursor() as cur:
        existing = already_imported(
            cur, dataset_id=dataset.dataset_id, extraction_run=run_name, checksum=sha256
        )
        interrupted = existing is not None and is_interrupted_import(cur, existing)
    if existing is not None and not interrupted:
        raise Me2kImportRefused(
            f"{dataset.dataset_id}: these exact bytes were already imported as "
            f"version {existing}; importing again would duplicate every record."
        )
    run_id = "ME2K" + uuid.uuid4().hex[:10].upper()
    store = ClaimStore()
    version = SourceVersion(
        dataset_id=dataset.dataset_id,
        extraction_run=run_name,
        relative_path=P.ASSIGNED_FILE,
        content_sha256=sha256,
        mapping_version=P.MAPPING_VERSION,
        layout_fingerprint=layout_fingerprint,
    )
    resumed_from: int | None = None
    with conn.cursor() as cur:
        try:
            with conn.transaction():
                store.claim(cur, version, import_run_id=run_id, worker_id=WORKER_ID)
        except ConcurrentImportRefused:
            run_id, _tok, resumed_from = store.take_over_stale(
                cur, version, worker_id=WORKER_ID
            )
        version_id = f"dsv-{dataset.dataset_id.lower()}-{run_id.lower()}"
        if interrupted and (resumed_from is None or version_id != existing):
            conn.rollback()
            raise Me2kImportRefused(
                f"{dataset.dataset_id}: interrupted version {existing} exists but the "
                f"claim resolved to {version_id} without a takeover; refusing to load "
                f"a second copy beside it."
            )
        if resumed_from and not interrupted:
            conn.rollback()
            raise Me2kImportRefused(
                f"{dataset.dataset_id}: took over a claim with {resumed_from:,} "
                f"committed record(s) but no IMPORTING version to resume into."
            )
        prior_rows = 0
        try:
            for st in streams:
                prior_rows += resumable_prior_rows(
                    cur, table_sql=qualified_table(P.SCHEMA, st.table), import_run_id=run_id,
                    dataset_version_id=version_id, resumed_from=resumed_from or 0,
                )
        except ValueError as exc:
            conn.rollback()
            raise Me2kImportRefused(f"{dataset.dataset_id}: {exc}") from None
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
            business_table=f"{P.SCHEMA}.{P.TABLE}",
            title="Purchasing Documents by Cost Center",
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
                    mapping_version=P.MAPPING_VERSION,
                    required_requirements=frozenset(PublicationRequirement),
                    satisfied_requirements=frozenset(PublicationRequirement),
                    layout_verified=True,
                    source_manifest_verified=True,
                    mapping_approved=False,
                    quarantine_policy_approved=False,
                ),
                dataset_id=dataset.dataset_id,
                extraction_run=run_name,
                source_manifest=" + ".join(rel for rel, _e in files),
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
        processing_policy_version=P.MAPPING_VERSION,
        business_column_id_space="UNSPECIFIED",
    ))
    source_file_id = f"sf-{sha256[:16]}"
    batch: list[tuple[Any, ...]] = []
    outcomes: list[RowOutcome] = []
    pending: list[QuarantineEvent] = []
    consumed = checkpointed = resumed_from
    accepted_before = events_before = 0
    prior_verified = resumed_from == 0
    copy_sql: Any = None

    def verify_prior() -> None:
        nonlocal prior_verified
        if (accepted_before, events_before) != (prior_rows, prior_evidence):
            raise Me2kImportRefused(
                f"{dataset.dataset_id}: run {run_id} committed {prior_rows:,} row(s) "
                f"and {prior_evidence:,} evidence row(s) before record {resumed_from:,}, "
                f"but re-reading that range gives {accepted_before:,} and "
                f"{events_before:,}. Refusing to resume over data that does not match."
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
                mapping_version=P.MAPPING_VERSION, import_run_id=run_id,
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

    offset = 0
    for st in streams:
        pkg_header, table_columns, plan = plans[st.table]
        copy_sql = sql.SQL("COPY {} ({}) FROM STDIN").format(
            sql.Identifier(P.SCHEMA, st.table),
            sql.SQL(", ").join(sql.Identifier(c) for c in (*_SPINE_WRITTEN, *table_columns)),
        )
        types = {c[0]: c[1] for c in st.columns}
        converters: list[Callable[[list[str], list[str] | None], Any]] = []
        for name, (kind, at) in zip(table_columns, plan, strict=True):
            if kind == "package":
                converters.append(_package_cell(at))
            elif kind == "source":
                converters.append(_source_cell(at, types[name]))
            else:
                converters.append(_nothing)  # the held JSON is filled per row below
        held_at = [i for i, (k, _a) in enumerate(plan) if k == "held"]
        src_header = next(iter(st.sources.values())).header if st.sources else None
        held_idx = [(f, src_header.index(f)) for f in st.held] if src_header else []
        file_at = pkg_header.index("source_file_name")
        line_at = pkg_header.index("source_row_number")
        company_at = pkg_header.index(P.COMPANY_COLUMN)
        empty_at = [pkg_header.index(c) for c in P.MUST_BE_EMPTY if c in pkg_header]
        doc_at = pkg_header.index("purchasing_document_number")
        item_at = pkg_header.index("purchasing_document_item_number")
        width = len(pkg_header)
        report.source_records[st.table] = 0
        report.rows_with_held_fields[st.table] = 0
        n_in_file = 0
        for n_in_file, row in enumerate(_rows(st), start=1):
            report.file_records += 1
            global_no = offset + n_in_file
            consumed = global_no
            if len(row) == width and row[company_at] != dataset.company_code:
                report.other_dataset_records += 1
                if len(batch) >= batch_size:
                    flush()
                continue
            report.source_records[st.table] += 1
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
                    report.rejected_record_numbers.append(global_no)
                if global_no <= resumed_from:
                    events_before += 1
                    continue
                event = QuarantineEvent(
                    source_record_number=n_in_file,
                    classification=QuarantineClassification.ROW_LEVEL_REJECTION,
                    validation_reason_code=reason,
                    applied_handling_policy="RECORD_NOT_LOADED",
                    business_column_name="(whole record)",
                    source_line=n_in_file + 1,
                    field_criticality="REQUIRED",
                    original_source_value=raw,
                    source_system=dataset.source_system,
                )
                pending.append(event)
                outcomes.append(RowOutcome(
                    source_record_number=n_in_file, loaded=False,
                    level=QuarantineLevel.ROW, reasons=(reason,), events=(event,),
                ))
                continue

            src_row: list[str] | None = None
            if st.sources:
                source = st.sources.get(row[file_at])
                line = int(row[line_at])
                if source is None or not 1 <= line <= len(source.rows):
                    raise Me2kImportRefused(
                        f"{st.table} record {n_in_file}: no source row "
                        f"{row[file_at]}:{row[line_at]}"
                    )
                src_row = source.rows[line - 1]
                doc_cell, item_cell = _PAIR_KEYS[st.table]
                if (src_row[source.header.index(doc_cell)] != row[doc_at]
                        or src_row[source.header.index(item_cell)].lstrip("0")
                        != row[item_at].lstrip("0")):
                    raise Me2kImportRefused(
                        f"{st.table} record {n_in_file}: package document/item "
                        f"{row[doc_at]}/{row[item_at]} is not the source row's"
                    )
            if global_no <= resumed_from:
                accepted_before += 1
                continue
            if not prior_verified:
                verify_prior()
            try:
                values = [conv(row, src_row) for conv in converters]
            except ValueError as exc:
                raise Me2kImportRefused(
                    f"{st.table} record {n_in_file}: {exc}; refusing rather than "
                    f"storing a value that is not the source's"
                ) from None
            if src_row is not None and held_at:
                kept = {f: src_row[i] for f, i in held_idx if src_row[i] != ""}
                if kept:
                    report.rows_with_held_fields[st.table] += 1
                for i in held_at:
                    values[i] = json.dumps(kept, ensure_ascii=False) if kept else None
            batch.append((
                dataset.t_code, dataset.source_system, dataset.company_code,
                version_id, run_id, source_file_id, P.MAPPING_VERSION,
                n_in_file, *values,
            ))
            outcomes.append(RowOutcome(source_record_number=n_in_file, loaded=True))
            if len(batch) >= batch_size:
                flush()
        if n_in_file != st.file_rows:
            raise Me2kImportRefused(
                f"{st.path.name}: read {n_in_file:,} records, the recorded file has "
                f"{st.file_rows:,}"
            )
        if not prior_verified and consumed > resumed_from:
            verify_prior()
        flush()
        offset += n_in_file
    if not prior_verified:
        verify_prior()
    flush()

    # Revision 0068: the item net value, counted once per item. Fenced like every
    # other write of this run; the SQL is the revision's own (test-pinned).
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
    def per_currency(cur: Any, table: str, column: str) -> dict[str, Decimal]:
        # S608: fixed constant identifiers from the catalogue; values bound.
        cur.execute(
            f"SELECT document_currency_code, sum({column}) FROM {P.SCHEMA}.{table} "  # noqa: S608
            "WHERE dataset_version_id = %s AND import_run_id = %s GROUP BY 1",
            (version_id, run_id),
        )
        # A currency whose every value is NULL has no total; it is left out, never 0.
        return {str(c or ""): Decimal(str(v)) for c, v in cur.fetchall() if v is not None}

    def exact(a: dict[str, Decimal], b: Any) -> bool:
        keys = set(a) | set(b)
        return all(a.get(k, Decimal("0")) == b.get(k, Decimal("0")) for k in keys)

    db = report.database
    with conn.cursor() as cur:
        measured = measure_database_totals(
            cur, schema=P.SCHEMA, table=P.TABLE,
            amount_column=dataset.reconciled_amount_column,
            currency_column=dataset.currency_column,
            dataset_version_id=version_id, import_run_id=run_id,
        )
        db["me2k net order value"] = dict(measured.amounts.by_currency)
        db["me2k still to deliver"] = per_currency(cur, P.TABLE, "value_still_to_deliver")
        db["me2k still to invoice"] = per_currency(cur, P.TABLE, "value_still_to_invoice")
        cur.execute(
            f"SELECT count(*), coalesce(sum(order_quantity), 0), "  # noqa: S608
            "count(*) FILTER (WHERE company_code <> %s), "
            "count(*) FILTER (WHERE source_document_currency_code = 'RMB'), "
            "count(*) FILTER (WHERE document_currency_code IS NULL) "
            f"FROM {P.SCHEMA}.{P.TABLE} WHERE dataset_version_id = %s AND import_run_id = %s",
            (dataset.company_code, version_id, run_id),
        )
        a_rows, a_qty, a_wrong, a_rmb, a_nocur = cur.fetchone()
        db["me2k rows"], db["me2k order quantity"] = int(a_rows), Decimal(str(a_qty))
        db["me2k RMB rows"] = int(a_rmb)
        db["counted item net value"] = per_currency(cur, P.TABLE, P.COUNTED_AMOUNT_COLUMN)
        cur.execute(
            f"SELECT {P.COUNTED_BASIS_COLUMN}, count(*) FROM {P.SCHEMA}.{P.TABLE} "  # noqa: S608
            "WHERE dataset_version_id = %s AND import_run_id = %s GROUP BY 1",
            (version_id, run_id),
        )
        db["counted basis rows"] = {str(b): int(n) for b, n in cur.fetchall()}
        cur.execute(
            f"SELECT count(vendor_code_and_name), count(supplying_plant_code_and_name) "  # noqa: S608
            f"FROM {P.SCHEMA}.{P.TABLE} WHERE dataset_version_id = %s AND import_run_id = %s",
            (version_id, run_id),
        )
        db["vendor rows"], db["supplying plant rows"] = cur.fetchone()
        if is_1885:
            db["unassigned item net value"] = per_currency(
                cur, P.UNASSIGNED_TABLE, "item_net_order_value_amount")
            cur.execute(
                f"SELECT count(*), coalesce(sum(order_quantity), 0), "  # noqa: S608
                "count(*) FILTER (WHERE company_code <> %s) "
                f"FROM {P.SCHEMA}.{P.UNASSIGNED_TABLE} "
                "WHERE dataset_version_id = %s AND import_run_id = %s",
                (dataset.company_code, version_id, run_id),
            )
            u_rows, u_qty, u_wrong = cur.fetchone()
            db["unassigned rows"] = int(u_rows)
            db["unassigned order quantity"] = Decimal(str(u_qty))
        cur.execute(
            "SELECT records_committed FROM sap_config.import_run_claim WHERE import_run_id = %s",
            (run_id,),
        )
        claim_row = cur.fetchone()
    conn.rollback()

    checks = {
        "no record rejected": report.rejected == 0,
        "me2k rows == rows in the original extract": (
            db["me2k rows"] == report.source_records[P.TABLE] == dataset.assigned_rows
        ),
        "every row is this dataset's company": int(a_wrong) == 0,
        "no row without a currency": int(a_nocur) == 0,
        "net order value per currency == original extract": exact(
            db["me2k net order value"], dataset.net_order_value),
        "still-to-deliver value per currency == original extract": exact(
            db["me2k still to deliver"], dataset.value_still_to_deliver),
        "still-to-invoice value per currency == original extract": exact(
            db["me2k still to invoice"], dataset.value_still_to_invoice),
        "order quantity == original extract": db["me2k order quantity"] == dataset.order_quantity,
        "RMB rows (kept as evidence) == original extract": db["me2k RMB rows"] == dataset.rmb_rows,
        "no NULL amount": measured.amounts.unparseable_count == 0,
        "counted item net value per currency == original extract": exact(
            {k: v for k, v in db["counted item net value"].items() if k},
            dataset.counted_item_net_value),
        "counted item net value bases == original extract": (
            db["counted basis rows"] == dict(dataset.counted_basis_rows)),
        "vendor / supplying plant split == original extract": (
            (db["vendor rows"], db["supplying plant rows"])
            == (dataset.vendor_rows, dataset.supplying_plant_rows)),
    }
    if is_1885:
        checks.update({
            "unassigned rows == rows in the original extract": (
                db["unassigned rows"] == report.source_records[P.UNASSIGNED_TABLE]
                == dataset.unassigned_rows
            ),
            "unassigned rows are this dataset's company": int(u_wrong) == 0,
            "unassigned item net value per currency == original extract": exact(
                db["unassigned item net value"], dataset.unassigned_item_net_value),
            "unassigned order quantity == original extract": (
                db["unassigned order quantity"] == dataset.unassigned_order_quantity),
        })
    checks["checkpoint == records consumed"] = (
        claim_row is not None and int(claim_row[0]) == report.file_records
    )
    report.checks = checks

    # --- 7: record, leave LOADED. Never publish. -------------------------
    loaded_total = db["me2k rows"] + db.get("unassigned rows", 0)
    with conn.cursor() as cur:
        record_import_result(
            cur, version_id,
            source_records=sum(report.source_records.values()),
            loaded_records=loaded_total,
            quarantined_records=report.rejected,
            reconciled=report.reconciled,
            checkpoint_consistent=checks["checkpoint == records consumed"],
            acknowledged=True,
            target=LoadState.LOADED,
            actor=actor,
            reason=f"ME2K package + 1885 source import; reconciled={report.reconciled}; "
                   "not published",
        )
    conn.commit()
    return report
