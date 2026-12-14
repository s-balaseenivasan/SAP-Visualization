"""Atomic imports for hash-verified, typed archive packages."""
from __future__ import annotations

import csv
import hashlib
import io
import uuid
from collections.abc import Callable, Mapping
from datetime import date
from pathlib import Path

from psycopg import Connection, Cursor, sql

from app.datasets.archive_package import ArchivePackage, PackageTable
from app.datasets.catalogue_store import (
    DatasetRegistration,
    already_imported,
    record_import_result,
    register_dataset,
    register_version,
    set_version_state,
)
from app.datasets.publication import DatasetVersion
from app.db.migration_safety import PROTECTED_DATABASES
from app.importer.claims import ClaimStore, current_token
from app.importer.identity import SourceVersion
from app.importer.loading import LoadState
from app.importer.registration import PublicationRequirement

_SPINE = (
    "t_code", "source_system", "dataset_version_id", "import_run_id", "source_file_id",
    "mapping_version", "source_record_number",
)


def sha256_file(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _verify_files(package: Path, tables: tuple[PackageTable, ...]) -> dict[str, tuple[str, ...]]:
    layouts = {}
    for spec in tables:
        path = package / spec.path
        if sha256_file(path) != spec.sha256:
            raise ValueError(f"{path}: differs from the verified package")
        with path.open(encoding="utf-8-sig", newline="") as file:
            layouts[spec.table] = tuple(next(csv.reader(file)))

    return layouts


def verify_attachment_payloads(
    package: Path, manifest: str, saved_status: str, *, expected_count: int, expected_bytes: int,
) -> None:
    root = (package / "attachments").resolve(strict=True)
    count = size = 0
    seen: set[Path] = set()
    with (package / manifest).open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            if row["download_status"] != saved_status:
                continue
            payload = (root / row["relative_file_path"]).resolve(strict=True)
            if not payload.is_relative_to(root) or payload in seen:
                raise ValueError(f"Invalid or repeated attachment path: {payload}")
            seen.add(payload)
            length = payload.stat().st_size
            if length != int(row["file_size_bytes"]) or sha256_file(payload) != row["file_sha256"].lower():
                raise ValueError(f"Attachment does not match its manifest: {payload}")
            count += 1
            size += length
    if (count, size) != (expected_count, expected_bytes):
        raise ValueError(f"Attachment evidence differs from the verified package: {count}, {size}")


def _load(
    cur: Cursor, package: Path, spec: PackageTable, header: tuple[str, ...],
    version_id: str, run_id: str, archive: ArchivePackage, aliases: Mapping[str, str],
) -> None:
    columns = tuple(aliases.get(col, col) for col in header)
    stamped_columns = _SPINE + (("company_code",) if spec.table == archive.tables[0].table else ())
    cur.execute(
        "SELECT attname FROM pg_attribute WHERE attrelid = %s::regclass "
        "AND attnum > 0 AND NOT attisdropped",
        (f"{archive.schema}.{spec.table}",),
    )
    expected = set(columns) | set(stamped_columns) | {"fact_id", "created_at"}
    actual = {name for (name,) in cur.fetchall()}
    if len(columns) != len(set(columns)) or actual != expected:
        raise ValueError(f"{spec.table}: layout mismatch, missing {expected - actual}, extra {actual - expected}")
    statement = sql.SQL("COPY {} ({}) FROM STDIN WITH (FORMAT CSV)").format(
        sql.Identifier(archive.schema, spec.table),
        sql.SQL(", ").join(map(sql.Identifier, (*columns, *stamped_columns))),
    )
    prefix = (archive.t_code, archive.source_system, version_id, run_id, f"sf-{spec.sha256[:16]}", archive.mapping_version)
    scope = (archive.company_code,) if spec.table == archive.tables[0].table else ()
    with (package / spec.path).open(encoding="utf-8-sig", newline="") as file:
        reader = csv.reader(file, strict=True)
        if tuple(next(reader)) != header:
            raise ValueError(f"{spec.path}: header changed after verification")
        buffer = io.StringIO(newline="")
        writer = csv.writer(buffer, lineterminator="\r\n")
        read_count = 0
        with cur.copy(statement) as copy:
            for read_count, row in enumerate(reader, 1):
                if len(row) != len(header):
                    raise ValueError(f"{spec.path}: unexpected width at record {read_count}")
                if header[0] == "id" and row[0] != str(read_count):
                    raise ValueError(f"{spec.path}: package row ID differs at record {read_count}")
                writer.writerow((*row, *prefix, read_count, *scope))
                if read_count % 4000 == 0:
                    copy.write(buffer.getvalue())
                    buffer.seek(0)
                    buffer.truncate()
            copy.write(buffer.getvalue())
    if read_count != spec.rows or cur.rowcount != spec.rows:
        raise ValueError(f"{spec.table}: read {read_count}, copied {cur.rowcount}, expected {spec.rows}")
    print(f"{spec.table}: {spec.rows:,} rows copied", flush=True)


def reconcile_table_counts(cur: Cursor, archive: ArchivePackage, version_id: str) -> None:
    for spec in archive.tables:
        cur.execute(sql.SQL("SELECT count(*) FROM {} WHERE dataset_version_id = %s").format(
            sql.Identifier(archive.schema, spec.table),
        ), (version_id,))
        if cur.fetchone() != (spec.rows,):
            raise ValueError(f"{spec.table}: persisted record count differs from the verified package")


def import_verified_package(
    conn: Connection, package: Path, archive: ArchivePackage, *,
    reconcile: Callable[[Cursor, str], None],
    attachment_evidence: Callable[[Path], None] | None = None,
    column_aliases: Mapping[str, str] | None = None,
    table_loader: Callable[[Cursor, Path, PackageTable, tuple[str, ...], str, str], None] | None = None,
    coverage: tuple[date, date] | None = None,
    extra_source_checksums: tuple[str, ...] = (),
) -> str:
    if conn.info.dbname in PROTECTED_DATABASES:
        raise ValueError(f"Protected database: {conn.info.dbname}")
    layouts = _verify_files(package, archive.tables)
    if attachment_evidence is not None:
        attachment_evidence(package)
    aliases = {"id": "package_row_id", "created_at": "package_created_at", **(column_aliases or {})}
    actor = f"{archive.t_code.lower()}-package-import"
    source = SourceVersion(
        dataset_id=archive.dataset_id, extraction_run=f"{archive.t_code}-package",
        relative_path=f"{archive.t_code}/README_HANDOVER.md",
        content_sha256=hashlib.sha256(
            "".join([*(spec.sha256 for spec in archive.tables), *extra_source_checksums]).encode()
        ).hexdigest(),
        mapping_version=archive.mapping_version,
        layout_fingerprint=hashlib.sha256(repr(layouts).encode()).hexdigest(),
    )
    run_id = archive.t_code + uuid.uuid4().hex[:10].upper()
    version_id = f"dsv-{archive.dataset_id.lower()}-{run_id.lower()}"
    records = archive.tables[0].rows
    requirements = frozenset(PublicationRequirement)
    store = ClaimStore()
    with conn.transaction(), conn.cursor() as cur:
        if existing := already_imported(
            cur, dataset_id=archive.dataset_id, extraction_run=source.extraction_run,
            checksum=source.content_sha256,
        ):
            raise ValueError(f"{archive.t_code} package already loaded as {existing}")
        store.claim(cur, source, import_run_id=run_id, worker_id=actor)
        token = current_token(cur, run_id)
        store.declare_token(cur, fencing_token=token)
        register_dataset(cur, DatasetRegistration(
            dataset_id=archive.dataset_id, t_code=archive.t_code, source_system=archive.source_system,
            company_code=archive.company_code, business_table=f"{archive.schema}.{archive.tables[0].table}",
            title=archive.title, module=archive.module,
            coverage_start=coverage[0] if coverage is not None else None,
            coverage_end=coverage[1] if coverage is not None else None,
            supports_date_range=coverage is not None, supports_fiscal_period=False, is_synthetic=False,
        ))
        register_version(
            cur, DatasetVersion(
                dataset_version_id=version_id, dataset_id=archive.dataset_id,
                mapping_version=archive.mapping_version, required_requirements=requirements,
                satisfied_requirements=requirements, layout_verified=True,
                source_manifest_verified=True, mapping_approved=False,
                quarantine_policy_approved=False,
            ),
            dataset_id=archive.dataset_id, extraction_run=source.extraction_run,
            source_manifest=source.relative_path, source_checksum=source.content_sha256,
            layout_fingerprint=source.layout_fingerprint, import_run_id=run_id, actor=actor,
        )
        set_version_state(cur, version_id, LoadState.IMPORTING, actor=actor)
        for spec in archive.tables:
            if table_loader is None:
                _load(cur, package, spec, layouts[spec.table], version_id, run_id, archive, aliases)
            else:
                table_loader(cur, package, spec, layouts[spec.table], version_id, run_id)
        reconcile_table_counts(cur, archive, version_id)
        reconcile(cur, version_id)
        store.advance(cur, import_run_id=run_id, fencing_token=token, records=records)
        store.set_state(cur, import_run_id=run_id, fencing_token=token, state=LoadState.LOADED.value)
        store.acknowledge(cur, import_run_id=run_id, fencing_token=token)
        record_import_result(
            cur, version_id, source_records=records, loaded_records=records,
            quarantined_records=0, reconciled=True, checkpoint_consistent=True,
            acknowledged=True, target=LoadState.LOADED, actor=actor,
            reason=f"Verified {archive.t_code} package and related tables",
        )
    return version_id


