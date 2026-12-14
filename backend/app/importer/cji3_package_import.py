"""Load the cleared CJI3 package by month with a fenced, durable checkpoint."""
from __future__ import annotations

import csv
import hashlib
import io
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from psycopg import Connection, Cursor, sql
from psycopg.types.json import Jsonb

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
from app.datasets.cji3_sources import CJI3_COLUMN_MAP, CJI3_HEADER, TARGET_SCHEMA, TARGET_TABLE
from app.datasets.controlling_sources import ControllingDataset
from app.datasets.publication import DatasetVersion
from app.db.migration_safety import PROTECTED_DATABASES
from app.importer.claims import ClaimStore, ConcurrentImportRefused, current_token
from app.importer.identity import SourceVersion
from app.importer.loading import LoadState, qualified_table
from app.importer.registration import PublicationRequirement

_ACTOR = "cji3-package-import"
_MAPPING = "cji3-repaired-package-v1"
_MANIFEST = "metadata/cji3_validation_summary.csv"
_MANIFEST_SHA = "f2529f670f202f2aafda4981502504349f2849b102e3d1f6627e08eade3ef21d"
_EVIDENCE_FILES = (
    ("tab_shift_cell", "metadata/cji3_tab_shift_repairs.csv",
     "07554a78bb8dceb8103f8f0ee8b72cf42471ab0d49a1f2a4eb057442838c6c2a", 6229),
    ("document_date_review", "metadata/cji3_quarantined_records.csv",
     "2cc021f65853fe9a3c9de9759cb00ffd90c64b79c2047104f61050fb2626a18b", 46),
)
_TARGET = sql.Identifier(TARGET_SCHEMA, TARGET_TABLE)
_STAGE = sql.Identifier("pg_temp", "cji3_import_stage")
_COLUMNS = tuple(CJI3_COLUMN_MAP[name] or name for name in CJI3_HEADER)
_COLUMN_LIST = sql.SQL(", ").join(map(sql.Identifier, _COLUMNS))
_STAMP = (
    "source_system", "dataset_version_id", "import_run_id", "source_file_id",
    "mapping_version", "source_record_number",
)
_COVERAGE = {
    "1885": (date(2012, 3, 20), date(2024, 3, 31)),
    "6400": (date(2009, 7, 13), date(2024, 3, 31)),
}
# Re-measured from the cleared package after the 2026-12-09 repair. The
# earlier overlay excluded rows whose currency was wrongly disputed.
_REPORT_TOTALS_6400 = {
    "EUR": Decimal("35404.27"),
    "INR": Decimal("-58928915852.28"),
    "LKR": Decimal("7023808.68"),
}


@dataclass(frozen=True)
class MonthlyFile:
    path: str
    checksum: str
    rows: int
    totals: tuple[Decimal, Decimal, Decimal, Decimal]
    normalized: int
    date_quarantines: int


@dataclass(frozen=True)
class ImportClaim:
    run_id: str
    version_id: str
    token: int
    records: int


def _verified_metadata(package: Path, path: str, digest: str) -> csv.DictReader:
    data = (package / path).read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"CJI3 metadata differs from the cleared version: {path}")
    return csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))


def _manifest(package: Path, dataset: ControllingDataset) -> list[MonthlyFile]:
    files = {}
    for row in _verified_metadata(package, _MANIFEST, _MANIFEST_SHA):
        if row["dataset_id"] != dataset.dataset_id:
            continue
        path = row["output_file"]
        if path in files or row["output_rows"] != row["source_rows"]:
            raise ValueError(f"CJI3 manifest has a repeated file or unreconciled row count: {path}")
        files[path] = MonthlyFile(
            path, row["output_sha256"], int(row["output_rows"]),
            (Decimal(row["sum_mbgbtr"]), Decimal(row["sum_wkgbtr"]),
             Decimal(row["sum_wtgbtr"]), Decimal(row["sum_wogbtr"])),
            int(row["rmb_to_cny_rows"]), int(row["quarantined_rows"]),
        )
    paths = [f"data/{name}" for name in dataset.files]
    if set(paths) != set(files) or sum(file.rows for file in files.values()) != dataset.measured_rows:
        raise ValueError(f"{dataset.dataset_id}: file list or record total differs from the cleared manifest")
    for path in paths:
        with (package / path).open(encoding="utf-8-sig", newline="") as source:
            if tuple(next(csv.reader(source))) != CJI3_HEADER:
                raise ValueError(f"CJI3 package layout differs from the verified header: {path}")
    return [files[path] for path in paths]


def _claim(
    conn: Connection, store: ClaimStore, dataset: ControllingDataset,
    source: SourceVersion, boundaries: set[int],
) -> ImportClaim:
    run_id = "CJI3" + uuid.uuid4().hex[:10].upper()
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
            records = 0
        except ConcurrentImportRefused:
            run_id, _, records = store.take_over_stale(cur, source, worker_id=_ACTOR)

        version_id = f"dsv-{dataset.dataset_id.lower()}-{run_id.lower()}"
        token = current_token(cur, run_id)
        store.declare_token(cur, fencing_token=token)
        if records not in boundaries or (existing and existing != version_id) or (records and not existing):
            raise ValueError(f"{dataset.dataset_id}: claim, checkpoint, and version do not agree")
        if existing:
            if resumable_prior_rows(
                cur, table_sql=qualified_table(TARGET_SCHEMA, TARGET_TABLE),
                import_run_id=run_id, dataset_version_id=version_id, resumed_from=records,
            ) != records:
                raise ValueError(f"{dataset.dataset_id}: stored records disagree with the checkpoint")
        else:
            coverage_start, coverage_end = _COVERAGE[dataset.company_code]
            register_dataset(cur, DatasetRegistration(
                dataset_id=dataset.dataset_id, t_code=dataset.t_code,
                source_system=dataset.source_system, company_code=dataset.company_code,
                business_table=f"{TARGET_SCHEMA}.{TARGET_TABLE}",
                title=dataset.title, module="Project System",
                coverage_start=coverage_start, coverage_end=coverage_end,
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
    return ImportClaim(run_id, version_id, token, records)


def _prepare_stage(conn: Connection) -> None:
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(
            "SELECT attname FROM pg_attribute WHERE attrelid = %s::regclass "
            "AND attnum > 0 AND NOT attisdropped", (f"{TARGET_SCHEMA}.{TARGET_TABLE}",),
        )
        actual = {name for (name,) in cur.fetchall()}
        expected = set(_COLUMNS) | set(_STAMP) | {"fact_id", "created_at"}
        if actual != expected:
            raise ValueError(f"CJI3 table layout mismatch; missing {expected - actual}, extra {actual - expected}")
        cur.execute(sql.SQL(
            "CREATE TEMP TABLE {} ON COMMIT DELETE ROWS AS SELECT {} FROM {} WITH NO DATA"
        ).format(_STAGE, _COLUMN_LIST, _TARGET))
        cur.execute(sql.SQL(
            "ALTER TABLE {} ADD COLUMN package_ordinal bigint GENERATED ALWAYS AS IDENTITY"
        ).format(_STAGE))


def _load_month(
    conn: Connection, store: ClaimStore, claim: ImportClaim, dataset: ControllingDataset,
    package: Path, file: MonthlyFile, offset: int,
) -> None:
    file_checksum = hashlib.sha256()
    with conn.transaction(), conn.cursor() as cur:
        store.validate_ownership(cur, import_run_id=claim.run_id, fencing_token=claim.token)
        store.declare_token(cur, fencing_token=claim.token)
        copy_sql = sql.SQL("COPY {} ({}) FROM STDIN WITH (FORMAT CSV, HEADER TRUE)").format(
            _STAGE, _COLUMN_LIST,
        )
        with (package / file.path).open("rb") as source, cur.copy(copy_sql) as copy:
            for block in iter(lambda: source.read(1 << 20), b""):
                file_checksum.update(block)
                copy.write(block)
        if file_checksum.hexdigest() != file.checksum:
            raise ValueError(f"{file.path}: bytes differ from the cleared SHA-256")
        cur.execute(sql.SQL("""
            SELECT count(*), min(package_ordinal), max(package_ordinal),
                   coalesce(sum(posted_total_quantity), 0),
                   coalesce(sum(amount_controlling_area_currency), 0),
                   coalesce(sum(amount_transaction_currency), 0),
                   coalesce(sum(amount_object_currency), 0),
                   count(*) FILTER (WHERE source_transaction_currency_code='RMB'
                                    AND transaction_currency_code='CNY'),
                   count(*) FILTER (WHERE document_date_quarantined),
                   count(*) FILTER (WHERE selection_company_code IS DISTINCT FROM %s
                                    OR dataset_id IS DISTINCT FROM %s OR t_code IS DISTINCT FROM 'CJI3')
            FROM {}
        """).format(_STAGE), (dataset.company_code, dataset.dataset_id))
        staged = cur.fetchone()
        if staged is None:
            raise ValueError(f"{file.path}: the staging aggregate returned no row")
        count, first, last, *measured = staged
        if (count != file.rows or (count and last - first + 1 != count)
                or tuple(measured) != (*file.totals, file.normalized, file.date_quarantines, 0)):
            raise ValueError(f"{file.path}: staged rows, scope or totals differ from the verified manifest")
        if count:
            cur.execute(sql.SQL("""
                INSERT INTO {} ({}, {})
                SELECT {}, %s, %s, %s, %s, %s, package_ordinal + %s
                FROM {} ORDER BY package_ordinal
            """).format(
                _TARGET, _COLUMN_LIST, sql.SQL(", ").join(map(sql.Identifier, _STAMP)),
                _COLUMN_LIST, _STAGE,
            ), (dataset.source_system, claim.version_id, claim.run_id, f"sf-{file.checksum[:16]}",
                _MAPPING, offset + 1 - first))
            if cur.rowcount != file.rows:
                raise ValueError(f"{file.path}: database inserted {cur.rowcount} of {file.rows} records")
            store.advance(cur, import_run_id=claim.run_id, fencing_token=claim.token, records=file.rows)


def _load_evidence(cur: Cursor, package: Path, claim: ImportClaim) -> None:
    for evidence_type, path, checksum, expected in _EVIDENCE_FILES:
        rows = list(_verified_metadata(package, path, checksum))
        if len(rows) != expected:
            raise ValueError(f"{path}: expected {expected:,} evidence rows, read {len(rows):,}")
        with cur.copy("""
            COPY project_system.cji3_import_evidence
                (dataset_version_id, import_run_id, evidence_type, original_source_row_number,
                 source_file_id, source_record_number, source_fields)
            FROM STDIN
        """) as copy:
            for index, row in enumerate(rows, 1):
                copy.write_row((
                    claim.version_id, claim.run_id, evidence_type, int(row["source_row_no"]),
                    f"sf-{checksum[:16]}", index, Jsonb(row),
                ))
        if cur.rowcount != expected:
            raise ValueError(f"{path}: persisted evidence count differs from the verified file")


def _reconcile(
    cur: Cursor, dataset: ControllingDataset, claim: ImportClaim, files: list[MonthlyFile],
) -> None:
    cur.execute("""
        SELECT company_code, controlling_area_currency_code, transaction_currency_code,
               object_currency_code, report_currency_code, count(*),
               coalesce(sum(posted_total_quantity), 0), sum(amount_controlling_area_currency),
               sum(amount_transaction_currency), sum(amount_object_currency), sum(amount_report_currency),
               count(*) FILTER (WHERE source_transaction_currency_code='RMB' AND transaction_currency_code='CNY'),
               count(*) FILTER (WHERE document_date_quarantined),
               count(*) FILTER (WHERE document_date IS NOT NULL AND document_date_source_value IS NOT NULL),
               min(posting_date), max(posting_date),
               count(*) FILTER (WHERE selection_company_code <> %s OR dataset_id <> %s)
        FROM project_system.cji3
        WHERE dataset_version_id = %s AND import_run_id = %s
        GROUP BY 1, 2, 3, 4, 5
    """, (dataset.company_code, dataset.dataset_id, claim.version_id, claim.run_id))
    groups = cur.fetchall()
    companies: defaultdict[str, int] = defaultdict(int)
    currencies: list[defaultdict[str, Decimal]] = [defaultdict(Decimal) for _ in range(4)]
    sums = tuple(sum(group[index] for group in groups) for index in range(6, 10))
    manifest_totals = tuple(sum(file.totals[index] for file in files) for index in range(4))
    for company, *group in groups:
        companies[company] += group[4]
        for total, currency, amount in zip(currencies, group[:4], group[6:10], strict=True):
            total[currency] += amount
    full = sum(companies.values())
    is_6400 = dataset.company_code == "6400"
    expected_report = (
        _REPORT_TOTALS_6400 if is_6400 else dataset.expected_amounts["amount_report_currency"][1]
    )
    expected_companies = {"6400": 8_817_826, "T834": 5195, "1885": 15} if is_6400 else {"1885": 13_037}
    cur.execute(
        "SELECT records_committed FROM sap_config.import_run_claim WHERE import_run_id=%s",
        (claim.run_id,),
    )
    checks = {
        "dataset rows and checkpoint": full == dataset.measured_rows and cur.fetchone() == (full,),
        "posting-company population": companies == expected_companies,
        "project selection scope": sum(g[16] for g in groups) == 0,
        "posting-date coverage": bool(groups) and (
            min(g[14] for g in groups), max(g[15] for g in groups)) == _COVERAGE[dataset.company_code],
        "manifest amounts and quantity": sums == manifest_totals,
        "controlling currency amounts": currencies[0] == dataset.expected_amounts["amount_controlling_area_currency"][1],
        "transaction currency amounts": currencies[1] == dataset.expected_amounts["amount_transaction_currency"][1],
        "reported and object currency amounts": currencies[2] == currencies[3] == expected_report,
        "RMB evidence": sum(g[11] for g in groups) == sum(file.normalized for file in files),
        "quarantined dates": sum(g[12] for g in groups) == sum(file.date_quarantines for file in files),
        "repaired document dates": sum(g[13] for g in groups) == (43 if is_6400 else 0),
    }
    failures = [name for name, passed in checks.items() if not passed]
    if failures:
        raise ValueError(f"{dataset.dataset_id}: reconciliation failed for {', '.join(failures)}")
    print(f"{dataset.dataset_id}: {full:,} records, posting companies {dict(companies)}, "
          f"{len(checks)} reconciliation checks passed", flush=True)


def import_cji3_package(conn: Connection, dataset: ControllingDataset, *, data_root: Path) -> str:
    if conn.info.dbname in PROTECTED_DATABASES:
        raise ValueError(f"Protected database: {conn.info.dbname}")
    package = data_root / "CJI3"
    files = _manifest(package, dataset)
    evidence_hashes = []
    if dataset.company_code == "6400":
        for _, path, checksum, _ in _EVIDENCE_FILES:
            _verified_metadata(package, path, checksum)
            evidence_hashes.append(checksum)
    source = SourceVersion(
        dataset_id=dataset.dataset_id, extraction_run="CJI3-repaired-package",
        relative_path=f"CJI3/{_MANIFEST}",
        content_sha256=hashlib.sha256(
            "".join([*(file.checksum for file in files), *evidence_hashes]).encode()
        ).hexdigest(),
        mapping_version=_MAPPING,
        layout_fingerprint=hashlib.sha256("\x1f".join(CJI3_HEADER).encode()).hexdigest(),
    )
    boundaries = {0}
    offset = 0
    for file in files:
        offset += file.rows
        boundaries.add(offset)
    _prepare_stage(conn)
    store = ClaimStore()
    claim = _claim(conn, store, dataset, source, boundaries)
    print(f"{dataset.dataset_id}: {claim.run_id}, checkpoint {claim.records:,} of {dataset.measured_rows:,}", flush=True)
    offset = 0
    for file in files:
        if offset + file.rows > claim.records:
            _load_month(conn, store, claim, dataset, package, file, offset)
            print(f"{dataset.dataset_id}: {file.path} committed, {offset + file.rows:,} records", flush=True)
        offset += file.rows

    with conn.transaction(), conn.cursor() as cur:
        store.validate_ownership(cur, import_run_id=claim.run_id, fencing_token=claim.token)
        store.declare_token(cur, fencing_token=claim.token)
        _reconcile(cur, dataset, claim, files)
        if evidence_hashes:
            _load_evidence(cur, package, claim)
        store.set_state(cur, import_run_id=claim.run_id, fencing_token=claim.token, state=LoadState.LOADED.value)
        store.acknowledge(cur, import_run_id=claim.run_id, fencing_token=claim.token)
        record_import_result(
            cur, claim.version_id, source_records=offset, loaded_records=offset,
            quarantined_records=0, reconciled=True, checkpoint_consistent=True,
            acknowledged=True, target=LoadState.LOADED, actor=_ACTOR,
            reason="Verified repaired CJI3 package, project scope, amounts, quantities and date evidence",
        )
    return claim.version_id
