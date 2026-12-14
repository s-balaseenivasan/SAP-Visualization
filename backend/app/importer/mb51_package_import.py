"""Load the cleared MB51 package and the four records restored from SAP."""
from __future__ import annotations

import csv
import hashlib
import io
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from itertools import islice
from pathlib import Path
from typing import TypedDict

from psycopg import Connection, Cursor, sql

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
from app.datasets.material_document_sources import (
    COLUMN_MAP,
    DATE_COLUMNS,
    EXPECTED_HEADER,
    RESTORED_FROM_SAP_EXPORT,
    TARGET_SCHEMA,
    TARGET_TABLE,
    TEMPLATE_LABELS_6400,
    TEMPLATE_POSITION_6400,
    MaterialDocumentDataset,
)
from app.datasets.publication import DatasetVersion
from app.db.migration_safety import PROTECTED_DATABASES
from app.importer.claims import ClaimStore, ConcurrentImportRefused, current_token
from app.importer.identity import SourceVersion
from app.importer.loading import LoadState, qualified_table
from app.importer.registration import PublicationRequirement


class _Ownership(TypedDict):
    """The claim fields every fenced call takes, so they are typed, not a bare dict."""

    import_run_id: str
    fencing_token: int


_MAPPING = "mb51-package-v1"
_ACTOR = "mb51-package-import"
_MANIFEST = "metadata/mb51_validation_summary.csv"
_MANIFEST_HASH = "e5c1fe0d818dc1372893dafaf134e9d3da82afd2ae22f50e7e6e57c7156cf690"
_EXPORT_HASHES = {
    "job416_MB51.txt": "e9eda0a1892b0518f7cb9119eb8bf5a88e12a34e8269097297402884341cb256",
    "job775_MB51.txt": "c6b3d93607b43f089540e1e07e4f824862d5fb7ac5e2d89229df5f07d4726c70",
}
_TARGET = qualified_table(TARGET_SCHEMA, TARGET_TABLE)
_COMPANY = EXPECTED_HEADER.index("company_code")
_DATE = EXPECTED_HEADER.index("document_date")
_DATE_FLAG = EXPECTED_HEADER.index("document_date_dq_flag")
_RAW_DATE = EXPECTED_HEADER.index("document_date_raw")
_QUANTITY = EXPECTED_HEADER.index("quantity")
_COPY_COLUMNS = (
    *COLUMN_MAP.values(), "document_date_quarantined", "document_date_repair_reason",
    "row_restoration_reason", "source_system", "dataset_version_id", "import_run_id",
    "source_file_id", "mapping_version", "source_record_number",
)
_COPY = sql.SQL("COPY {} ({}) FROM STDIN WITH (FORMAT CSV)").format(
    sql.Identifier(TARGET_SCHEMA, TARGET_TABLE),
    sql.SQL(", ").join(map(sql.Identifier, _COPY_COLUMNS)),
)


@dataclass(frozen=True)
class PackageFile:
    path: Path
    checksum: str
    rows: int
    quantity: Decimal


def _verified_bytes(path: Path, expected: str) -> bytes:
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"MB51 checksum differs from the cleared source: {path}")
    return data


def _package_files(package: Path, dataset: MaterialDocumentDataset) -> list[PackageFile]:
    manifest = _verified_bytes(package / _MANIFEST, _MANIFEST_HASH).decode("utf-8-sig")
    entries = {}
    for entry in csv.DictReader(io.StringIO(manifest, newline="")):
        if entry["dataset_id"] == dataset.dataset_id:
            name = entry["output_file"]
            if name in entries:
                raise ValueError(f"Repeated MB51 manifest entry: {name}")
            entries[name] = entry
    if set(entries) != {Path(name).name for name in dataset.files}:
        raise ValueError(f"{dataset.dataset_id}: manifest and approved file list disagree")

    files = []
    for name in dataset.files:
        path = package / "data" / name
        entry = entries[path.name]
        with path.open("rb") as fh:
            checksum = hashlib.file_digest(fh, "sha256").hexdigest()
        if checksum != entry["output_sha256"]:
            raise ValueError(f"MB51 checksum differs from the cleared source: {path}")
        with path.open(encoding="utf-8-sig", newline="") as fh:
            if tuple(next(csv.reader(fh))) != EXPECTED_HEADER:
                raise ValueError(f"MB51 layout differs from the approved mapping: {path}")
        files.append(PackageFile(path, checksum, int(entry["output_rows"]), Decimal(entry["sum_menge"])))
    return files


def _restored_rows(
    originals: Path, dataset: MaterialDocumentDataset,
) -> list[tuple[str, list[str]]]:
    files = {}
    restored = []
    for record in dataset.restored:
        checksum = _EXPORT_HASHES[record.job]
        if record.job not in files:
            raw = _verified_bytes(originals / dataset.original_exports_dir / record.job, checksum)
            # The SAP export has CRLF record boundaries and can contain bare LF in a field.
            files[record.job] = raw.decode("utf-8-sig").split("\r\n")
        lines = files[record.job]
        header = lines[0].split("\t")
        cells = lines[record.data_line].split("\t")
        by_label: defaultdict[str, list[str]] = defaultdict(list)
        for label, value in zip(header, cells, strict=True):
            by_label[label].append(value)
        template = [by_label[label].pop(0) for label in TEMPLATE_LABELS_6400]
        if any(by_label.values()):
            raise ValueError(f"{record.job}: SAP export layout has unexpected fields")
        values = {name: template[pos - 1].strip(" ") for name, pos in TEMPLATE_POSITION_6400.items()}
        fields = ("material_document_number", "material_document_year", "material_document_item")
        if tuple(values[field] for field in fields) != record.key:
            raise ValueError(f"{record.job}:{record.data_line}: SAP record key differs from {record.key}")
        for column in DATE_COLUMNS:
            if values.get(column):
                values[column] = datetime.strptime(values[column], "%d.%m.%Y").date().isoformat()
        # SAP displays numeric values with grouping separators and a trailing minus.
        for column, value in values.items():
            if column.startswith(("amount_", "quantity", "sales_value_", "external_amount_")):
                value = value.replace(",", "")
                values[column] = "-" + value[:-1] if value.endswith("-") else value
        values.update(
            source_system="SAP_GEP", t_code=dataset.t_code, dataset_id=dataset.dataset_id,
            extraction_run_id="Jul2009-Mar2024", source_run_number=record.job[3:].split("_")[0],
            source_run_period=record.run_period, source_file=record.job,
            source_row_no=str(record.data_line),
        )
        restored.append((checksum, [values.get(column, "") for column in EXPECTED_HEADER]))
    return restored


def _claim(
    conn: Connection, store: ClaimStore, dataset: MaterialDocumentDataset, source: SourceVersion,
) -> tuple[str, str, int, int]:
    run_id = "MB51" + uuid.uuid4().hex[:10].upper()
    with conn.transaction(), conn.cursor() as cur:
        existing = already_imported(
            cur, dataset_id=dataset.dataset_id, extraction_run=source.extraction_run,
            checksum=source.content_sha256,
        )
        if existing and not is_interrupted_import(cur, existing):
            raise ValueError(f"{dataset.dataset_id}: source already imported as {existing}")
        try:
            with conn.transaction():
                store.claim(cur, source, import_run_id=run_id, worker_id=_ACTOR)
            checkpoint = 0
        except ConcurrentImportRefused:
            run_id, _, checkpoint = store.take_over_stale(cur, source, worker_id=_ACTOR)

        version_id = f"dsv-{dataset.dataset_id.lower()}-{run_id.lower()}"
        token = current_token(cur, run_id)
        store.declare_token(cur, fencing_token=token)
        if (existing and existing != version_id) or (checkpoint and not existing):
            raise ValueError(f"{dataset.dataset_id}: claim and dataset version disagree")
        if existing:
            if resumable_prior_rows(
                cur, table_sql=_TARGET, import_run_id=run_id,
                dataset_version_id=version_id, resumed_from=checkpoint,
            ) != checkpoint:
                raise ValueError(f"{dataset.dataset_id}: stored rows disagree with checkpoint")
        else:
            coverage = {
                "1885": (date(2012, 1, 27), date(2024, 3, 29)),
                "6400": (date(2009, 7, 27), date(2024, 3, 31)),
            }[dataset.company_code]
            register_dataset(cur, DatasetRegistration(
                dataset_id=dataset.dataset_id, t_code=dataset.t_code,
                source_system=dataset.source_system, company_code=dataset.company_code,
                business_table=f"{TARGET_SCHEMA}.{TARGET_TABLE}", title=dataset.title,
                module="Materials Management", coverage_start=coverage[0], coverage_end=coverage[1],
                supports_date_range=True, supports_fiscal_period=False, is_synthetic=False,
            ))
            requirements = frozenset(PublicationRequirement)
            register_version(
                cur, DatasetVersion(
                    dataset_version_id=version_id, dataset_id=dataset.dataset_id,
                    mapping_version=_MAPPING, required_requirements=requirements,
                    satisfied_requirements=requirements, layout_verified=True,
                    source_manifest_verified=True, mapping_approved=False,
                    quarantine_policy_approved=False,
                ),
                dataset_id=dataset.dataset_id, extraction_run=source.extraction_run,
                source_manifest=source.relative_path, source_checksum=source.content_sha256,
                layout_fingerprint=source.layout_fingerprint, import_run_id=run_id, actor=_ACTOR,
            )
            set_version_state(cur, version_id, LoadState.IMPORTING, actor=_ACTOR)
    return run_id, version_id, token, checkpoint


def _write_batch(
    cur: Cursor, store: ClaimStore, ownership: _Ownership, payload: io.StringIO, count: int,
) -> None:
    store.validate_ownership(cur, **ownership)
    store.declare_token(cur, fencing_token=ownership["fencing_token"])
    with cur.copy(_COPY) as copy:
        copy.write(payload.getvalue())
    store.advance(cur, **ownership, records=count)


def import_mb51_package(
    conn: Connection, dataset: MaterialDocumentDataset, *,
    data_root: Path, original_root: Path, batch_size: int = 25_000,
) -> bool:
    if conn.info.dbname in PROTECTED_DATABASES:
        raise ValueError(f"Protected database: {conn.info.dbname}")
    if batch_size <= 0:
        raise ValueError("Batch size must be positive")
    package = data_root / "MB51"
    files = _package_files(package, dataset)
    restored = _restored_rows(original_root, dataset)
    if sum(file.rows for file in files) + len(restored) != dataset.measured_rows:
        raise ValueError(f"{dataset.dataset_id}: cleared source row count differs from the SAP target")
    combined_checksum = hashlib.sha256(
        "\n".join([_MANIFEST_HASH, *(item.checksum for item in files),
                   *(checksum for checksum, _ in restored)]).encode()
    ).hexdigest()
    source = SourceVersion(
        dataset_id=dataset.dataset_id, extraction_run="MB51-package",
        relative_path=f"MB51/{_MANIFEST}", content_sha256=combined_checksum,
        mapping_version=_MAPPING,
        layout_fingerprint=hashlib.sha256("\x1f".join(EXPECTED_HEADER).encode()).hexdigest(),
    )
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(
            "SELECT attname FROM pg_attribute WHERE attrelid = %s::regclass "
            "AND attnum > 0 AND NOT attisdropped", (_TARGET,),
        )
        expected = set(_COPY_COLUMNS) | {"fact_id", "created_at"}
        expected.update(f"{col}_quarantined" for col in DATE_COLUMNS)
        actual = {name for (name,) in cur.fetchall()}
        if actual != expected:
            raise ValueError(f"MB51 table layout mismatch; missing {expected - actual}, extra {actual - expected}")

    store = ClaimStore()
    run_id, version_id, token, checkpoint = _claim(conn, store, dataset, source)
    if checkpoint > dataset.measured_rows:
        raise ValueError(f"{run_id}: checkpoint exceeds the cleared source row count")
    ownership: _Ownership = {"import_run_id": run_id, "fencing_token": token}
    print(f"{dataset.dataset_id}: {run_id}, resuming at {checkpoint:,} of {dataset.measured_rows:,}", flush=True)
    payload = io.StringIO(newline="")
    writer = csv.writer(payload, lineterminator="\r\n")
    pending = 0

    def flush() -> None:
        nonlocal pending
        if pending:
            with conn.transaction(), conn.cursor() as cur:
                _write_batch(cur, store, ownership, payload, pending)
            pending = 0
            payload.seek(0)
            payload.truncate()

    def append(row: list[str], checksum: str, number: int, restoration: str = "") -> None:
        nonlocal pending
        if len(row) != len(EXPECTED_HEADER) or row[_COMPANY] != dataset.company_code:
            raise ValueError(f"{dataset.dataset_id} record {number}: wrong width or company")
        flag = row[_DATE_FLAG]
        repair = flag if flag.startswith("repaired_") else ""
        if flag and (not row[_RAW_DATE] or bool(row[_DATE]) != bool(repair)):
            raise ValueError(f"{dataset.dataset_id} record {number}: inconsistent date evidence")
        if repair:
            row[_DATE_FLAG] = ""
        writer.writerow([
            *row, bool(flag and not repair), repair, restoration,
            dataset.source_system, version_id, run_id, f"sf-{checksum[:16]}", _MAPPING, number,
        ])
        pending += 1
        if pending >= batch_size:
            flush()

    offset = 0
    for file in files:
        if offset + file.rows > checkpoint:
            skipped = max(0, checkpoint - offset)
            with file.path.open(encoding="utf-8-sig", newline="") as fh:
                reader = csv.reader(fh, strict=True)
                next(reader)
                count = skipped
                for count, row in enumerate(islice(reader, skipped, None), skipped + 1):
                    if count > file.rows:
                        raise ValueError(f"{file.path}: contains extra records")
                    append(row, file.checksum, offset + count)
            if count != file.rows:
                raise ValueError(f"{file.path}: expected {file.rows:,} records, read {count:,}")
            flush()
            print(f"{dataset.dataset_id}: {file.path.name} committed, {offset + count:,} rows", flush=True)
        offset += file.rows
    for number, (checksum, row) in enumerate(restored, offset + 1):
        if number > checkpoint:
            append(row, checksum, number, RESTORED_FROM_SAP_EXPORT)
    flush()

    expected_quantity = sum((file.quantity for file in files), Decimal(0))
    expected_quantity += sum(Decimal(row[_QUANTITY] or "0") for _, row in restored)
    with conn.transaction(), conn.cursor() as cur:
        store.validate_ownership(cur, **ownership)
        store.declare_token(cur, fencing_token=token)
        cur.execute("""
            SELECT local_currency_code, count(*), sum(amount_local_currency), sum(quantity),
                   count(*) FILTER (WHERE document_date_quarantined),
                   count(document_date_repair_reason), count(row_restoration_reason),
                   count(sign_normalization_reason),
                   count(*) FILTER (WHERE company_code <> %s OR dataset_id <> %s),
                   min(source_record_number), max(source_record_number)
            FROM materials_management.mb51
            WHERE dataset_version_id = %s AND import_run_id = %s
            GROUP BY local_currency_code
        """, (dataset.company_code, dataset.dataset_id, version_id, run_id))
        results = cur.fetchall()
        cur.execute(
            "SELECT records_committed FROM sap_config.import_run_claim WHERE import_run_id = %s",
            (run_id,),
        )
        checkpoint_ok = cur.fetchone() == (dataset.measured_rows,)
        loaded = sum(row[1] for row in results)
        amounts = {row[0]: row[2] for row in results}
        expected_amounts = dataset.expected_amounts["amount_local_currency"][1]
        is_6400 = bool(restored)
        checks = {
            "source checkpoint": checkpoint_ok,
            "row count": loaded == dataset.measured_rows,
            "currency totals": amounts == expected_amounts,
            "quantity": sum(row[3] or 0 for row in results) == expected_quantity,
            "quarantined dates": sum(row[4] for row in results) == (3 if is_6400 else 0),
            "repaired dates": sum(row[5] for row in results) == (109 if is_6400 else 0),
            "restored rows": sum(row[6] for row in results) == len(restored),
            "sign normalization": sum(row[7] for row in results) == (0 if is_6400 else 10_291),
            "dataset scope": bool(results) and all(row[8] == 0 for row in results),
            "record number bounds": bool(results) and min(row[9] for row in results) == 1
            and max(row[10] for row in results) == dataset.measured_rows,
        }
        reconciled = all(checks.values())
        store.set_state(cur, **ownership, state=LoadState.LOADED.value)
        store.acknowledge(cur, **ownership)
        record_import_result(
            cur, version_id, source_records=dataset.measured_rows, loaded_records=loaded,
            quarantined_records=0, reconciled=reconciled, checkpoint_consistent=checkpoint_ok,
            acknowledged=True, target=LoadState.LOADED, actor=_ACTOR,
            reason=f"MB51 package import; reconciled={reconciled}",
        )
    print(f"{dataset.dataset_id}: {loaded:,} rows, amounts {amounts}, checks {checks}", flush=True)
    return reconciled
