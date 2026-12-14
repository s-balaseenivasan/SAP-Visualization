"""Import verified ME80FN purchasing data with durable file checkpoints."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import shutil
import sys
import uuid
from collections import Counter
from datetime import date
from decimal import Decimal
from itertools import accumulate
from pathlib import Path
from time import sleep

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
from app.datasets.me80fn_package import EVIDENCE, SHARDS  # noqa: E402
from app.datasets.publication import DatasetVersion  # noqa: E402
from app.db.migration_safety import PROTECTED_DATABASES  # noqa: E402
from app.importer.claims import ClaimStore, ConcurrentImportRefused, current_token  # noqa: E402
from app.importer.identity import SourceVersion  # noqa: E402
from app.importer.loading import LoadState, qualified_table  # noqa: E402
from app.importer.registration import PublicationRequirement  # noqa: E402
from app.importer.resources import DEFAULT_RESERVE_BYTES  # noqa: E402

_SCHEMA = "materials_management"
_DATASET = "ME80FN_6400"
_ACTOR = "me80fn-package-import"
_MAPPING = "me80fn-cleared-package-v1"
_STAGE = sql.Identifier("pg_temp", "me80fn_stage")
_CROSS_COMPANY = "me80fn_other_company_code_po_history"
_ROWS = {
    "me80fn_purchase_order": 271_590, "me80fn": 1_965_021,
    "me80fn_po_history": 5_996_964, _CROSS_COMPANY: 12,
}
_TOTAL = sum(_ROWS.values())
_GIB = 1024**3
# The archive layout projected 7.51 GiB across a 109,516-row package sample.
_PERSISTENT_GIB = 8
_ALIASES = {
    "id": "package_row_id", "source_system": "extraction_system", "transaction_code": "t_code",
    "dataset_id": "original_dataset_id", "source_file_name": "original_source_file",
    "source_row_number": "original_source_row_number", "created_at": "package_created_at",
}
_ITEM_VALUE = {
    "BRL": "1565719.66", "CHF": "337122.30", "CNY": "357605035.83", "DKK": "261281.69",
    "EUR": "1119710734.46", "GBP": "890285.27", "INR": "558787382037.97", "JPY": "17202779.24",
    "LKR": "1865015.00", "SGD": "143037.20", "USD": "1619614204.87", None: "0.00",
}
_HISTORY_VALUE = {
    "BRL": "3324624.70", "CNY": "1796081487.62", "EUR": "275132884.92", "INR": "1711869809132.25",
    "MXN": "5533637.78", "USD": "659967.99", "UYU": "2655955.70",
}


def _inputs(package: Path) -> tuple[dict[str, tuple[str, ...]], list[tuple[str, str, dict[str, str]]]]:
    headers = {}
    counts: Counter[str] = Counter()
    for table, name, rows, _ in SHARDS:
        with (package / name).open(encoding="utf-8-sig", newline="") as stream:
            header = tuple(next(csv.reader(stream)))
        if header != headers.setdefault(table, header) or len(header) != len(set(header)):
            raise ValueError(f"{name}: layout differs from the rest of the verified table")
        counts[table] += rows
    if counts != _ROWS:
        raise ValueError("ME80FN shard and table row totals disagree")

    evidence = []
    for name, (expected, checksum) in EVIDENCE.items():
        contents = (package / "metadata" / name).read_bytes()
        if hashlib.sha256(contents).hexdigest() != checksum:
            raise ValueError(f"{name}: repair evidence differs from the verified copy")
        rows = list(csv.DictReader(io.StringIO(contents.decode("utf-8-sig"), newline="")))
        if len(rows) != expected:
            raise ValueError(f"{name}: wrong repair count")
        if name == "me80fn_date_remediation.csv" and Counter(row["action"] for row in rows) != {
            "FIXED": 111, "QUARANTINED_NULL": 6,
        }:
            raise ValueError("ME80FN date repair actions differ from the audited counts")
        evidence.extend((name, checksum, row) for row in rows)
    return headers, evidence


def _claim(conn: Connection, store: ClaimStore, source: SourceVersion) -> tuple[str, str, int, int]:
    run = "ME80FN" + uuid.uuid4().hex[:10].upper()
    with conn.transaction(), conn.cursor() as cur:
        existing = already_imported(
            cur, dataset_id=_DATASET, extraction_run=source.extraction_run, checksum=source.content_sha256,
        )
        if existing and not is_interrupted_import(cur, existing):
            raise ValueError(f"ME80FN is already loaded as {existing}")
        try:
            with conn.transaction():
                store.claim(cur, source, import_run_id=run, worker_id=_ACTOR)
            checkpoint = 0
        except ConcurrentImportRefused:
            run, _, checkpoint = store.take_over_stale(cur, source, worker_id=_ACTOR)
        version = f"dsv-me80fn_6400-{run.lower()}"
        token = current_token(cur, run)
        store.declare_token(cur, fencing_token=token)
        if (checkpoint and existing != version) or (existing and existing != version):
            raise ValueError("ME80FN source claim and version disagree")
        expected: Counter[str] = Counter()
        end = 0
        for table, _, rows, _ in SHARDS:
            end += rows
            if end <= checkpoint:
                expected[table] += rows
        if sum(expected.values()) != checkpoint:
            raise ValueError("ME80FN checkpoint falls outside the verified file boundaries")
        if existing:
            for table in _ROWS:
                have = resumable_prior_rows(
                    cur, table_sql=qualified_table(_SCHEMA, table), import_run_id=run,
                    dataset_version_id=version, resumed_from=checkpoint,
                )
                if have != expected[table]:
                    raise ValueError(f"{table}: stored records differ from the checkpoint")
        else:
            register_dataset(cur, DatasetRegistration(
                dataset_id=_DATASET, t_code="ME80FN", source_system="SAP-ECC", company_code="6400",
                business_table=f"{_SCHEMA}.me80fn", title="Purchasing Document Analysis (ME80FN)",
                module="Materials Management", coverage_start=date(2009, 7, 1), coverage_end=date(2024, 3, 31),
                supports_date_range=False, supports_fiscal_period=False, is_synthetic=False,
            ))
            requirements = frozenset(PublicationRequirement)
            register_version(cur, DatasetVersion(
                dataset_version_id=version, dataset_id=_DATASET, mapping_version=_MAPPING,
                required_requirements=requirements, satisfied_requirements=requirements,
                layout_verified=True, source_manifest_verified=True, mapping_approved=False,
                quarantine_policy_approved=False,
            ), dataset_id=_DATASET, extraction_run=source.extraction_run, source_manifest=source.relative_path,
                source_checksum=source.content_sha256, layout_fingerprint=source.layout_fingerprint,
                import_run_id=run, actor=_ACTOR)
            set_version_state(cur, version, LoadState.IMPORTING, actor=_ACTOR)
    return run, version, token, checkpoint


def _load_file(
    conn: Connection, store: ClaimStore, identity: tuple[str, str, int], header: tuple[str, ...],
    package: Path, shard: tuple[str, str, int, str], offset: int,
) -> None:
    run, version, token = identity
    table, path, rows, checksum = shard
    target = sql.Identifier(_SCHEMA, table)
    mapped = tuple(_ALIASES.get(name, name) for name in header)
    columns = sql.SQL(", ").join(map(sql.Identifier, mapped))
    digest = hashlib.sha256()
    with conn.transaction(), conn.cursor() as cur:
        store.validate_ownership(cur, import_run_id=run, fencing_token=token)
        store.declare_token(cur, fencing_token=token)
        cur.execute(sql.SQL("CREATE TEMP TABLE {} ON COMMIT DROP AS SELECT {} FROM {} WITH NO DATA").format(
            _STAGE, columns, target,
        ))
        command = sql.SQL("COPY {} ({}) FROM STDIN WITH (FORMAT CSV, HEADER TRUE)").format(_STAGE, columns)
        with (package / path).open("rb") as stream, cur.copy(command) as copy:
            for block in iter(lambda: stream.read(1 << 20), b""):
                digest.update(block)
                copy.write(block)
        if digest.hexdigest() != checksum or cur.rowcount != rows:
            raise ValueError(f"{path}: bytes or record count differ from the verified source")
        cross = table == _CROSS_COMPANY
        original_dataset = "me80fn_6400_jul2009_mar2024_other_cc" if cross else "me80fn_6400_jul2009_mar2024"
        cur.execute(sql.SQL("""
            SELECT min(package_row_id), max(package_row_id), count(*) FILTER (
                WHERE company_code IS DISTINCT FROM %s OR t_code IS DISTINCT FROM 'ME80FN'
                OR original_dataset_id IS DISTINCT FROM %s OR extraction_system IS DISTINCT FROM 'SAP_ECC'
                OR original_source_row_number IS NULL OR original_source_row_number <= 0
            ) FROM {}
        """).format(_STAGE), (None if cross else "6400", original_dataset))
        first, last, mismatches = cur.fetchone()
        if mismatches or first < 1 or last - first + 1 != rows:
            raise ValueError(f"{path}: package IDs, scope or provenance differ from the verified layout")
        cur.execute(sql.SQL("""
            INSERT INTO {} ({}, source_system, dataset_version_id, import_run_id, source_file_id,
                            mapping_version, source_record_number)
            SELECT {}, 'SAP-ECC', %s, %s, %s, %s, package_row_id + %s FROM {}
        """).format(target, columns, columns, _STAGE),
            (version, run, f"sf-{checksum[:16]}", _MAPPING, offset + 1 - first))
        if cur.rowcount != rows:
            raise ValueError(f"{path}: expected {rows:,} stored rows, got {cur.rowcount:,}")
        store.advance(cur, import_run_id=run, fencing_token=token, records=rows)


def _reconcile(cur: Cursor, version: str) -> None:
    for table, rows in _ROWS.items():
        cur.execute(sql.SQL("SELECT count(*) FROM {} WHERE dataset_version_id=%s").format(
            sql.Identifier(_SCHEMA, table),
        ), (version,))
        if cur.fetchone() != (rows,):
            raise ValueError(f"{table}: stored records differ from verification")
    cur.execute("""
        SELECT h.currency_code, count(*), coalesce(sum(i.net_order_value),0),
               count(*) FILTER (WHERE h.purchasing_document_number IS NULL)
        FROM materials_management.me80fn i LEFT JOIN materials_management.me80fn_purchase_order h
            USING (dataset_version_id, purchasing_document_number)
        WHERE i.dataset_version_id=%s GROUP BY 1
    """, (version,))
    by_currency = cur.fetchall()
    item_values = {currency: amount for currency, _, amount, _ in by_currency}
    if (item_values != {code: Decimal(amount) for code, amount in _ITEM_VALUE.items()}
            or sum(g[3] for g in by_currency) or sum(g[1] for g in by_currency if g[0] is None) != 21):
        raise ValueError("ME80FN item values by header currency or header links differ from verification")
    cur.execute("""
        SELECT local_currency_code, sum(local_currency_amount),
               count(*) FILTER (WHERE h.purchasing_document_number IS NULL),
               count(*) FILTER (WHERE k.source_currency_code='RMB' AND k.currency_code='CNY'),
               count(*) FILTER (WHERE k.source_local_currency_code='RMB' AND k.local_currency_code='CNY'),
               count(*) FILTER (WHERE k.currency_code='RMB' OR k.local_currency_code='RMB')
        FROM materials_management.me80fn_po_history k LEFT JOIN materials_management.me80fn_purchase_order h
            USING (dataset_version_id, purchasing_document_number)
        WHERE k.dataset_version_id=%s GROUP BY 1
    """, (version,))
    by_currency = cur.fetchall()
    history_values = {currency: amount for currency, amount, *_ in by_currency}
    if (history_values != {code: Decimal(amount) for code, amount in _HISTORY_VALUE.items()}
            or tuple(sum(row[i] for row in by_currency) for i in (2, 3, 4, 5)) != (0, 2860, 25_129, 0)):
        raise ValueError("ME80FN history currency amounts, normalization or header links differ from verification")
    cur.execute("""
        SELECT count(*) FILTER (WHERE source_currency_code='RMB' AND currency_code='CNY'),
               count(*) FILTER (WHERE currency_code='RMB'),
               count(*) FILTER (WHERE starts_with(source_exchange_rate_raw,'/'))
        FROM materials_management.me80fn_purchase_order WHERE dataset_version_id=%s
    """, (version,))
    if cur.fetchone() != (196, 0, 5):
        raise ValueError("ME80FN header currency normalization or exchange rate evidence differs from verification")


def _finish(conn: Connection, store: ClaimStore, identity: tuple[str, str, int], evidence: list) -> None:
    run, version, token = identity
    with conn.transaction(), conn.cursor() as cur:
        store.validate_ownership(cur, import_run_id=run, fencing_token=token)
        store.declare_token(cur, fencing_token=token)
        _reconcile(cur, version)
        cur.execute("SELECT records_committed FROM sap_config.import_run_claim WHERE import_run_id=%s", (run,))
        if cur.fetchone() != (_TOTAL,):
            raise ValueError("ME80FN final checkpoint differs from verified purchasing and history records")
        with cur.copy("""
            COPY materials_management.me80fn_import_evidence
                (source_system, dataset_version_id, import_run_id, source_file_id, mapping_version,
                 source_record_number, evidence_file, source_fields) FROM STDIN
        """) as copy:
            for number, (name, checksum, row) in enumerate(evidence, 1):
                copy.write_row(("SAP-ECC", version, run, f"sf-{checksum[:16]}", _MAPPING, number, name, Jsonb(row)))
        if cur.rowcount != len(evidence):
            raise ValueError("ME80FN stored repair evidence differs from verification")
        store.set_state(cur, import_run_id=run, fencing_token=token, state=LoadState.LOADED.value)
        store.acknowledge(cur, import_run_id=run, fencing_token=token)
        record_import_result(
            cur, version, source_records=_TOTAL, loaded_records=_TOTAL, quarantined_records=0,
            reconciled=True, checkpoint_consistent=True, acknowledged=True, target=LoadState.LOADED,
            actor=_ACTOR, reason="Verified ME80FN purchasing data, history, currency amounts and repair evidence",
        )


def _ready(conn: Connection, after: list[str]) -> tuple[Path, int]:
    last_message = ""
    while True:
        with conn.transaction():
            pending, active, checkpoint = conn.execute("""
                SELECT ARRAY(SELECT item FROM unnest(%s::text[]) AS wanted(item) WHERE NOT EXISTS (
                    SELECT 1 FROM sap_config.dataset_version v WHERE v.dataset_id=item AND v.retired_at IS NULL
                    AND v.state IN ('LOADED','VALIDATING','READY_FOR_APPROVAL','PUBLISHED') AND v.reconciled)),
                ARRAY(SELECT dataset_id FROM sap_config.dataset_version WHERE state='IMPORTING'
                    AND retired_at IS NULL AND dataset_id<>%s),
                coalesce((SELECT c.records_committed FROM sap_config.dataset_version v
                    JOIN sap_config.import_run_claim c USING (import_run_id)
                    WHERE v.dataset_id=%s AND v.retired_at IS NULL AND v.state='IMPORTING'), 0)
            """, (after, _DATASET, _DATASET)).fetchone()
            data, wal_size = conn.execute("""
                SELECT current_setting('data_directory'), pg_size_bytes(current_setting('max_wal_size'))
            """).fetchone()
        disk = Path(data)
        overhead = DEFAULT_RESERVE_BYTES + 2 * wal_size + _GIB
        needed = _PERSISTENT_GIB * _GIB * (1 - checkpoint / _TOTAL) * 1.10 + overhead
        free = shutil.disk_usage(disk).free
        if not pending and not active and free >= needed:
            return disk, overhead
        if pending or active:
            message = "Waiting for " + ", ".join(dict.fromkeys((*pending, *active)))
        else:
            message = f"ME80FN needs {needed/_GIB:.1f} GiB free on {disk.drive}; {free/_GIB:.1f} GiB available"
        if not after:
            raise ValueError(message)
        if message != last_message:
            print(message, flush=True)
            last_message = message
        sleep(45)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True)
    parser.add_argument("--after", nargs="*", default=[])
    parser.add_argument("--package", type=Path, default=Path(__file__).resolve().parents[2] / "Data" / "ME80FN")
    args = parser.parse_args()
    if args.database in PROTECTED_DATABASES:
        parser.error(f"Protected database: {args.database}")
    headers, evidence = _inputs(args.package)
    content = [*(shard[3] for shard in SHARDS), *(checksum for _, checksum in EVIDENCE.values())]
    source = SourceVersion(
        dataset_id=_DATASET, extraction_run="ME80FN-cleared-package",
        relative_path="ME80FN/README_HANDOVER.md", content_sha256=hashlib.sha256("".join(content).encode()).hexdigest(),
        mapping_version=_MAPPING, layout_fingerprint=hashlib.sha256(repr(headers).encode()).hexdigest(),
    )
    store = ClaimStore(lease_seconds=900)
    with psycopg.connect(host="127.0.0.1", user="postgres", dbname=args.database, application_name=_ACTOR) as conn:
        with conn.transaction():
            if conn.execute("SELECT pg_try_advisory_lock(hashtext('me80fn-package-import'))").fetchone() != (True,):
                raise ValueError("A ME80FN import or queue is already running")
        storage, reserve = _ready(conn, args.after)
        run, version, token, checkpoint = _claim(conn, store, source)
        identity = (run, version, token)
        print(f"START {_DATASET} {run}, checkpoint {checkpoint:,} of {_TOTAL:,}", flush=True)
        for shard, end in zip(SHARDS, accumulate(shard[2] for shard in SHARDS), strict=True):
            table, path, rows, _ = shard
            if end <= checkpoint:
                continue
            if shutil.disk_usage(storage).free < reserve:
                raise ValueError(f"ME80FN disk space fell below the working reserve at {end-rows:,} committed")
            _load_file(conn, store, identity, headers[table], args.package, shard, end - rows)
            print(f"{_DATASET}: {path}, {end:,} of {_TOTAL:,} committed", flush=True)
        _finish(conn, store, identity, evidence)
    print(f"LOADED {_DATASET} -> {version}, {_TOTAL:,} records reconciled", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
