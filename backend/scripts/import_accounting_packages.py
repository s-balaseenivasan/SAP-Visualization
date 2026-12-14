"""Load verified KE5Z and KSB1 line items with resumable COPY checkpoints."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import shutil
import sys
import uuid
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

import psycopg
from psycopg import Connection, Cursor, sql
from psycopg.types.json import Jsonb

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.datasets.catalogue_store import (  # noqa: E402
    DatasetRegistration,
    already_imported,
    is_interrupted_import,
    record_import_result,
    register_dataset,
    register_version,
    resumable_prior_rows,
    set_version_state,
)
from app.datasets.controlling_sources import CONTROLLING_DATASETS  # noqa: E402
from app.datasets.publication import DatasetVersion  # noqa: E402
from app.db.migration_safety import PROTECTED_DATABASES  # noqa: E402
from app.importer.claims import ClaimStore, ConcurrentImportRefused, current_token  # noqa: E402
from app.importer.identity import SourceVersion  # noqa: E402
from app.importer.loading import LoadState, qualified_table  # noqa: E402
from app.importer.registration import PublicationRequirement  # noqa: E402
from app.importer.resources import DEFAULT_RESERVE_BYTES  # noqa: E402

_GIB = 1024**3
_CHUNK_BYTES = 64 * 1024**2
_STAGE = sql.Identifier("pg_temp", "accounting_package_stage")
_METADATA = {
    "KE5Z": (
        "144f881f4475f1d97c82a65f3a2385a427566399ad899beac8875daf48eef0d3",
        "bcd112fc9534dc5aab5e469548789bfb7667a6652b750d6ff777353e2cf4425e",
    ),
    "KSB1": (
        "1be43ba9a5ab04fd033aebd914e33e94745982d0743c341331e6efb3f952b3e4",
        "5b10b381a17371ea78c26d5b771187dd12842d10972e5b2ea11a47d3e517b545",
    ),
}
_COVERAGE = {
    "1885": (date(2010, 12, 31), date(2024, 3, 31)),
    "6400": (date(2009, 7, 1), date(2024, 3, 31)),
}
# 55.67 GiB measured by sampling all 17 KE5Z shards with archive indexes.
# KSB1 used 44.5 GiB in production before the new provenance index.
_PERSISTENT_GIB = {"KE5Z_6400": 56, "KSB1_6400": 48}


@dataclass(frozen=True)
class Package:
    dataset_id: str
    rows: int
    schema: str
    title: str

    @property
    def t_code(self) -> str:
        return self.dataset_id.split("_")[0]

    @property
    def company(self) -> str:
        return self.dataset_id.split("_")[1]

    @property
    def target(self) -> str:
        return f"{self.schema}.{self.t_code.lower()}"

    @property
    def mapping(self) -> str:
        return f"{self.t_code.lower()}-cleared-package-v1"


_PACKAGES = {
    "KE5Z_1885": Package("KE5Z_1885", 64_526, "profit_center_accounting", "Profit Center Actual Line Items"),
    "KE5Z_6400": Package("KE5Z_6400", 88_051_776, "profit_center_accounting", "Profit Center Actual Line Items"),
    **{p.dataset_id: Package(p.dataset_id, p.measured_rows, p.target_schema, p.title)
       for p in CONTROLLING_DATASETS.values()},
}


@dataclass(frozen=True)
class Shard:
    path: str
    sha256: str
    rows: int
    totals: tuple[Decimal, ...]


@dataclass(frozen=True)
class Chunk:
    start: int
    length: int
    rows: int
    sha256: str


@dataclass(frozen=True)
class Run:
    run_id: str
    version: str
    token: int
    committed: int


def _metadata(root: Path, code: str, name: str, checksum: str) -> list[dict[str, str]]:
    data = (root / "metadata" / f"{code.lower()}_{name}.csv").read_bytes()
    if hashlib.sha256(data).hexdigest() != checksum:
        raise ValueError(f"{code} {name} differs from the verified metadata")
    return list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline="")))


def _manifest(root: Path, spec: Package) -> tuple[list[Shard], tuple[str, ...], list[dict[str, str]]]:
    manifest_sha, evidence_sha = _METADATA[spec.t_code]
    summary = _metadata(root, spec.t_code, "validation_summary", manifest_sha)
    evidence = _metadata(root, spec.t_code, "quarantined_records", evidence_sha)
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    if spec.t_code == "KSB1":
        fields = ("sum_wkgbtr", "sum_wogbtr", "sum_wtgbtr")
        for row in summary:
            if row["dataset_id"] == spec.dataset_id:
                if row["source_rows"] != row["output_rows"]:
                    raise ValueError("KSB1 manifest source and output row counts differ")
                grouped[f"data/{spec.company}/{row['output_file']}"].append(row)
        paths = [f"data/{name}" for name in CONTROLLING_DATASETS[spec.dataset_id].files]
        hash_field, rows_field = "output_sha256", "output_rows"
        evidence = [row for row in evidence if row["dataset_id"] == spec.dataset_id]
    else:
        fields = ("sum_hsl", "sum_ksl", "sum_tsl", "sum_msl")
        for row in summary:
            if row["output_file"].startswith(f"data/{spec.company}/"):
                grouped[row["output_file"]].append(row)
        paths = sorted(grouped)
        hash_field, rows_field = "sha256", "rows"
        evidence = [row for row in evidence if row["company_code"] == spec.company]
        if len(paths) != (1 if spec.company == "1885" else 17):
            raise ValueError("KE5Z manifest is missing verified files")
    if set(paths) != set(grouped):
        raise ValueError(f"{spec.dataset_id}: package file list does not match the verified manifest")
    shards = []
    header = ()
    for path in paths:
        rows = grouped[path]
        hashes = {row[hash_field] for row in rows}
        if len(hashes) != 1:
            raise ValueError(f"{path}: inconsistent hashes in verification manifest")
        with (root / path).open(encoding="utf-8-sig", newline="") as stream:
            actual = tuple(next(csv.reader(stream)))
        if not header:
            header = actual
        if actual != header:
            raise ValueError(f"{path}: different header from the verified package layout")
        shards.append(Shard(path, hashes.pop(), sum(int(row[rows_field]) for row in rows),
                            tuple(sum(Decimal(row[field]) for row in rows) for field in fields)))
    if sum(shard.rows for shard in shards) != spec.rows:
        raise ValueError(f"{spec.dataset_id}: package row count differs from verification")
    return shards, header, evidence


def _logical_chunk_plan(path: Path, shard: Shard) -> list[Chunk]:
    """Plan COPY batches at complete CSV records, including quoted line breaks."""
    whole_digest = hashlib.sha256()
    batch_digest = hashlib.sha256()
    plan = []
    with path.open("rb") as stream:
        whole_digest.update(stream.readline())
        start = end = stream.tell()
        rows = 0

        def physical_lines() -> Iterator[str]:
            nonlocal end
            for line in stream:
                whole_digest.update(line)
                batch_digest.update(line)
                end += len(line)
                yield line.decode("utf-8")

        for _ in csv.reader(physical_lines(), strict=True):
            rows += 1
            if end - start >= _CHUNK_BYTES:
                plan.append(Chunk(start, end - start, rows, batch_digest.hexdigest()))
                start, rows = end, 0
                batch_digest = hashlib.sha256()
        if rows:
            plan.append(Chunk(start, end - start, rows, batch_digest.hexdigest()))
    if whole_digest.hexdigest() != shard.sha256 or sum(chunk.rows for chunk in plan) != shard.rows:
        raise ValueError(f"{shard.path}: SHA-256 or CSV record count differs from the verified file")
    return plan


def _chunk_plan(path: Path, shard: Shard) -> list[Chunk]:
    whole_digest = hashlib.sha256()
    plan = []
    ends_with_newline = True
    with path.open("rb") as stream:
        whole_digest.update(stream.readline())
        while data := stream.read(_CHUNK_BYTES):
            start = stream.tell() - len(data)
            if not data.endswith(b"\n"):
                data += stream.readline()
            ends_with_newline = data.endswith(b"\n")
            whole_digest.update(data)
            plan.append(Chunk(start, len(data), data.count(b"\n"), hashlib.sha256(data).hexdigest()))
    if whole_digest.hexdigest() != shard.sha256:
        raise ValueError(f"{shard.path}: SHA-256 differs from the verified file")
    # Keep the original batch offsets for single-line shards so an existing
    # checkpoint inside one of those shards still names the same record.
    if ends_with_newline and sum(chunk.rows for chunk in plan) == shard.rows:
        return plan
    return _logical_chunk_plan(path, shard)


def _claim(conn: Connection, store: ClaimStore, spec: Package, source: SourceVersion) -> Run:
    run_id = spec.t_code + uuid.uuid4().hex[:10].upper()
    with conn.transaction(), conn.cursor() as cur:
        existing = already_imported(
            cur, dataset_id=spec.dataset_id, extraction_run=source.extraction_run, checksum=source.content_sha256,
        )
        if existing and not is_interrupted_import(cur, existing):
            raise ValueError(f"{spec.dataset_id} is already loaded as {existing}")
        try:
            with conn.transaction():
                store.claim(cur, source, import_run_id=run_id, worker_id="accounting-package-import")
            committed = 0
        except ConcurrentImportRefused:
            run_id, _, committed = store.take_over_stale(cur, source, worker_id="accounting-package-import")
        version = f"dsv-{spec.dataset_id.lower()}-{run_id.lower()}"
        token = current_token(cur, run_id)
        store.declare_token(cur, fencing_token=token)
        if committed > spec.rows or (committed and existing != version) or (existing and existing != version):
            raise ValueError("Accounting import registration and checkpoint disagree")
        if existing:
            resumed = resumable_prior_rows(
                cur, table_sql=qualified_table(spec.schema, spec.t_code.lower()), import_run_id=run_id,
                dataset_version_id=version, resumed_from=committed,
            )
            if resumed != committed:
                raise ValueError("Stored accounting rows disagree with the committed checkpoint")
        else:
            coverage = _COVERAGE[spec.company]
            register_dataset(cur, DatasetRegistration(
                dataset_id=spec.dataset_id, t_code=spec.t_code, company_code=spec.company,
                source_system="SAP-ECC", business_table=spec.target, title=spec.title,
                module="Controlling" if spec.t_code == "KSB1" else "Profit Center Accounting",
                coverage_start=coverage[0], coverage_end=coverage[1], supports_date_range=True,
                supports_fiscal_period=False, is_synthetic=False,
            ))
            requirements = frozenset(PublicationRequirement)
            register_version(cur, DatasetVersion(
                dataset_version_id=version, dataset_id=spec.dataset_id, mapping_version=spec.mapping,
                required_requirements=requirements, satisfied_requirements=requirements, layout_verified=True,
                source_manifest_verified=True, mapping_approved=False, quarantine_policy_approved=False,
            ), dataset_id=spec.dataset_id, extraction_run=source.extraction_run, source_manifest=source.relative_path,
                source_checksum=source.content_sha256, layout_fingerprint=source.layout_fingerprint,
                import_run_id=run_id, actor="accounting-package-import")
            set_version_state(cur, version, LoadState.IMPORTING, actor="accounting-package-import")
    return Run(run_id, version, token, committed)


def _prepare_stage(conn: Connection, spec: Package, header: tuple[str, ...]) -> tuple[sql.Identifier, tuple[str, ...]]:
    business = header
    if spec.t_code == "KSB1":
        source = CONTROLLING_DATASETS[spec.dataset_id]
        if header != source.header:
            raise ValueError("KSB1 header differs from the approved layout")
        business = tuple(source.column_map[name] for name in header)
    target = sql.Identifier(spec.schema, spec.t_code.lower())
    column_list = sql.SQL(", ").join(map(sql.Identifier, business))
    with conn.transaction():
        conn.execute(sql.SQL("CREATE TEMP TABLE {} ON COMMIT DELETE ROWS AS SELECT {} FROM {} WITH NO DATA").format(
            _STAGE, column_list, target,
        ))
        conn.execute(sql.SQL("ALTER TABLE {} ADD COLUMN ordinal bigint GENERATED ALWAYS AS IDENTITY").format(_STAGE))
    return target, business


def _load_chunk(
    conn: Connection, store: ClaimStore, spec: Package, run: Run, target: sql.Identifier, names: tuple[str, ...],
    data: bytes, chunk: Chunk, offset: int, shard: Shard,
) -> None:
    if hashlib.sha256(data).hexdigest() != chunk.sha256:
        raise ValueError(f"{shard.path}: verified bytes changed while importing")
    columns = sql.SQL(", ").join(map(sql.Identifier, names))
    staged_values = sql.SQL(", ").join(
        sql.SQL("CASE WHEN document_date IS NULL THEN document_date_quarantine_reason END")
        if spec.t_code == "KSB1" and name == "document_date_quarantine_reason"
        else sql.Identifier(name)
        for name in names
    )
    with conn.transaction(), conn.cursor() as cur:
        store.validate_ownership(cur, import_run_id=run.run_id, fencing_token=run.token)
        store.declare_token(cur, fencing_token=run.token)
        with cur.copy(sql.SQL("COPY {} ({}) FROM STDIN WITH (FORMAT CSV)").format(_STAGE, columns)) as copy:
            copy.write(data)
        if cur.rowcount != chunk.rows:
            raise ValueError(f"{shard.path}: logical and physical row counts disagree")
        source_guard = sql.SQL(" OR source_system IS DISTINCT FROM 'SAP-ECC'") if spec.t_code == "KE5Z" else sql.SQL("")
        cur.execute(sql.SQL("""
            SELECT min(ordinal), max(ordinal), count(*) FILTER (
                WHERE company_code IS DISTINCT FROM %s OR dataset_id IS DISTINCT FROM %s
                OR t_code IS DISTINCT FROM %s {}) FROM {}
        """).format(source_guard, _STAGE), (spec.company, spec.dataset_id, spec.t_code))
        first, last, other = cur.fetchone()
        if other or last - first + 1 != chunk.rows:
            raise ValueError(f"{shard.path}: staging provenance or company scope differs")
        system_column = sql.SQL(", source_system") if spec.t_code == "KSB1" else sql.SQL("")
        system_value = sql.SQL(", 'SAP-ECC'") if spec.t_code == "KSB1" else sql.SQL("")
        cur.execute(sql.SQL("""
            INSERT INTO {} ({}, dataset_version_id, import_run_id, source_file_id, mapping_version,
                            source_record_number, document_date_quarantined {})
            SELECT {}, %s, %s, %s, %s, ordinal + %s,
                   document_date IS NULL AND document_date_source_value IS NOT NULL {}
            FROM {}
        """).format(target, columns, system_column, staged_values, system_value, _STAGE),
            (run.version, run.run_id, f"sf-{shard.sha256[:16]}", spec.mapping, offset + 1 - first))
        if cur.rowcount != chunk.rows:
            raise ValueError(f"{shard.path}: rows written differ from the staged checkpoint")
        store.advance(cur, import_run_id=run.run_id, fencing_token=run.token, records=chunk.rows)


def _measured(cur: Cursor, target: sql.Identifier, spec: Package, version: str) -> tuple:
    if spec.t_code == "KSB1":
        cur.execute(sql.SQL("""
            SELECT controlling_area_currency_code, object_currency_code, transaction_currency_code,
                   count(*), sum(amount_controlling_area_currency), sum(amount_object_currency),
                   sum(amount_transaction_currency), min(posting_date), max(posting_date),
                   count(*) FILTER (WHERE document_date_quarantined),
                   count(*) FILTER (WHERE source_transaction_currency_code='RMB' AND transaction_currency_code='CNY'),
                   count(*) FILTER (WHERE row_repair_reason IS NOT NULL),
                   count(*) FILTER (WHERE document_date IS NOT NULL AND document_date_source_value IS NOT NULL)
            FROM {} WHERE dataset_version_id=%s GROUP BY 1,2,3
        """).format(target), (version,))
        groups = cur.fetchall()
        monetary: list[dict[str, Decimal]] = [defaultdict(Decimal) for _ in range(3)]
        for row in groups:
            for index, totals in enumerate(monetary):
                totals[row[index]] += row[4 + index]
        expected = CONTROLLING_DATASETS[spec.dataset_id].expected_amounts
        if monetary != [amounts for _, amounts in expected.values()]:
            raise ValueError(f"{spec.dataset_id}: persisted amounts differ by currency: {monetary}")
        tags = (0, 0, 3, 0) if spec.company == "1885" else (3, 6994, 0, 317)
        if tuple(sum(row[i] for row in groups) for i in (9, 10, 11, 12)) != tags:
            raise ValueError(f"{spec.dataset_id}: date, currency or row repairs differ from verification")
        overall = tuple(sum(row[i] for row in groups) for i in (4, 5, 6))
        return sum(row[3] for row in groups), min(row[7] for row in groups), max(row[8] for row in groups), overall
    cur.execute(sql.SQL("""
        SELECT count(*), min(posting_date), max(posting_date), sum(amount_company_currency),
               sum(amount_profit_center_currency), coalesce(sum(amount_transaction_currency),0), coalesce(sum(quantity),0),
               count(*) FILTER (WHERE company_currency_code IS DISTINCT FROM %s
                                    OR profit_center_currency_code IS DISTINCT FROM 'EUR'),
               count(*) FILTER (WHERE document_date_quarantined),
               count(*) FILTER (WHERE document_date_source_value IS NOT NULL AND document_date IS NOT NULL),
               count(*) FILTER (WHERE row_repair_reason = 'sgtxt_control_char_normalized')
        FROM {} WHERE dataset_version_id=%s
    """).format(target), ("LKR" if spec.company == "1885" else "INR", version))
    result = cur.fetchone()
    if result[7:] != ((0, 0, 0, 0) if spec.company == "1885" else (0, 21, 381, 185)):
        raise ValueError(f"{spec.dataset_id}: currency or date/text repairs differ from verification: {result[7:]}")
    return (*result[:3], result[3:7])


def _finish(
    conn: Connection, store: ClaimStore, spec: Package, run: Run, target: sql.Identifier,
    shards: list[Shard], evidence: list[dict[str, str]],
) -> None:
    totals = tuple(sum(parts) for parts in zip(*(shard.totals for shard in shards), strict=True))
    with conn.transaction(), conn.cursor() as cur:
        store.validate_ownership(cur, import_run_id=run.run_id, fencing_token=run.token)
        store.declare_token(cur, fencing_token=run.token)
        measured = _measured(cur, target, spec, run.version)
        if measured != (spec.rows, *_COVERAGE[spec.company], totals):
            raise ValueError(f"{spec.dataset_id}: reconciliation differs from the manifest: {measured}")
        cur.execute("SELECT records_committed FROM sap_config.import_run_claim WHERE import_run_id=%s", (run.run_id,))
        if cur.fetchone() != (spec.rows,):
            raise ValueError(f"{spec.dataset_id}: final claim does not equal the reconciled rows")
        if evidence:
            table = sql.Identifier(spec.schema, f"{spec.t_code.lower()}_import_evidence")
            with cur.copy(sql.SQL("""
                COPY {} (dataset_version_id, import_run_id, source_file_id, source_record_number, source_fields)
                FROM STDIN
            """).format(table)) as copy:
                for i, row in enumerate(evidence, 1):
                    copy.write_row((run.version, run.run_id, f"sf-{_METADATA[spec.t_code][1][:16]}", i, Jsonb(row)))
            if cur.rowcount != len(evidence):
                raise ValueError(f"{spec.dataset_id}: repair evidence did not reconcile")
        store.set_state(cur, import_run_id=run.run_id, fencing_token=run.token, state=LoadState.LOADED.value)
        store.acknowledge(cur, import_run_id=run.run_id, fencing_token=run.token)
        record_import_result(
            cur, run.version, source_records=spec.rows, loaded_records=spec.rows, quarantined_records=0,
            reconciled=True, checkpoint_consistent=True, acknowledged=True, target=LoadState.LOADED,
            actor="accounting-package-import", reason="Verified accounting line items, currency amounts and repair evidence",
        )


def _storage(conn: Connection, spec: Package) -> tuple[Path, int]:
    with conn.transaction():
        data_path, wal_limit = conn.execute("""
            SELECT current_setting('data_directory'), pg_size_bytes(current_setting('max_wal_size'))
        """).fetchone()
        storage, = conn.execute("""
            SELECT coalesce(nullif(pg_tablespace_location(coalesce(nullif(c.reltablespace,0),d.dattablespace)),''),%s)
            FROM pg_class c CROSS JOIN pg_database d WHERE c.oid=%s::regclass AND d.datname=current_database()
        """, (data_path, spec.target)).fetchone()
        if spec.dataset_id in _PERSISTENT_GIB:
            status = conn.execute("""
                SELECT current_setting('archive_mode')='off' AND pg_size_bytes(current_setting('wal_keep_size'))=0
                       AND NOT EXISTS (SELECT 1 FROM pg_replication_slots)
            """).fetchone()
            if status != (True,):
                raise ValueError("Bounded WAL sizing requires the measured archive-off, no-slot configuration")
    return Path(storage), max(wal_limit * 2, _GIB) + DEFAULT_RESERVE_BYTES + 4 * _CHUNK_BYTES


def _import(conn: Connection, spec: Package, root: Path, previously_committed: int) -> None:
    shards, header, evidence = _manifest(root, spec)
    storage, working_margin = _storage(conn, spec)
    estimated = _PERSISTENT_GIB.get(spec.dataset_id, 0) * _GIB * (spec.rows - previously_committed) / spec.rows
    free = shutil.disk_usage(storage).free
    if free < estimated * 1.10 + working_margin:
        raise ValueError(f"{spec.dataset_id}: {free / _GIB:.1f} GiB free on {storage.drive}, "
                         f"{(estimated * 1.10 + working_margin) / _GIB:.1f} GiB needed for the remaining import")
    source = SourceVersion(
        dataset_id=spec.dataset_id, extraction_run=f"{spec.t_code}-cleared-package",
        relative_path=f"{spec.t_code}/metadata/{spec.t_code.lower()}_validation_summary.csv",
        content_sha256=hashlib.sha256("".join([*(s.sha256 for s in shards), *_METADATA[spec.t_code]]).encode()).hexdigest(),
        mapping_version=spec.mapping, layout_fingerprint=hashlib.sha256("\x1f".join(header).encode()).hexdigest(),
    )
    store = ClaimStore(lease_seconds=300)
    target, names = _prepare_stage(conn, spec, header)
    run = _claim(conn, store, spec, source)
    print(f"START {spec.dataset_id} {run.run_id}, checkpoint {run.committed:,} of {spec.rows:,}", flush=True)
    offset = 0
    for shard in shards:
        if offset + shard.rows <= run.committed:
            offset += shard.rows
            continue
        plan = _chunk_plan(root / shard.path, shard)
        with (root / shard.path).open("rb") as stream:
            for chunk in plan:
                if offset + chunk.rows <= run.committed:
                    offset += chunk.rows
                    continue
                if offset < run.committed:
                    raise ValueError("Saved checkpoint is inside a verified COPY batch")
                if shutil.disk_usage(storage).free < working_margin:
                    raise ValueError(f"{spec.dataset_id}: disk space fell below the working reserve at {offset:,} committed")
                stream.seek(chunk.start)
                _load_chunk(conn, store, spec, run, target, names, stream.read(chunk.length), chunk, offset, shard)
                offset += chunk.rows
                print(f"{spec.dataset_id}: {shard.path}, {offset:,} of {spec.rows:,} committed", flush=True)
    _finish(conn, store, spec, run, target, shards, evidence)
    with conn.transaction():
        conn.execute(sql.SQL("DROP TABLE {}").format(_STAGE))
    print(f"LOADED {spec.dataset_id} -> {run.version}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset_ids", nargs="+", choices=_PACKAGES)
    parser.add_argument("--database", required=True)
    parser.add_argument("--data-root", type=Path, default=Path(__file__).resolve().parents[2] / "Data")
    args = parser.parse_args()
    if args.database in PROTECTED_DATABASES:
        parser.error(f"Protected database: {args.database}")
    with psycopg.connect(host="127.0.0.1", user="postgres", dbname=args.database,
                        application_name="accounting-package-import") as conn:
        with conn.transaction():
            if conn.execute("SELECT pg_try_advisory_lock(hashtext('accounting-package-import'))").fetchone() != (True,):
                raise ValueError("An accounting package worker is already running")
        for dataset_id in args.dataset_ids:
            with conn.transaction():
                active = conn.execute("""
                    SELECT v.dataset_id,c.records_committed FROM sap_config.dataset_version v
                    JOIN sap_config.import_run_claim c USING (import_run_id)
                    WHERE v.state='IMPORTING' AND v.retired_at IS NULL
                """).fetchall()
                if active and (len(active) != 1 or active[0][0] != dataset_id):
                    raise ValueError(f"Another archive import is active: {active}")
            spec = _PACKAGES[dataset_id]
            _import(conn, spec, args.data_root / spec.t_code, active[0][1] if active else 0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
