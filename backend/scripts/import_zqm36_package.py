"""Import the verified ZQM36 traceability lines with yearly checkpoints."""

from __future__ import annotations

import argparse
import csv
import hashlib
import sys
import uuid
from decimal import Decimal
from itertools import accumulate
from pathlib import Path

import psycopg
from psycopg import Connection, sql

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
from app.datasets.publication import DatasetVersion  # noqa: E402
from app.db.migration_safety import PROTECTED_DATABASES  # noqa: E402
from app.importer.claims import ClaimStore, ConcurrentImportRefused, current_token  # noqa: E402
from app.importer.identity import SourceVersion  # noqa: E402
from app.importer.loading import LoadState, qualified_table  # noqa: E402
from app.importer.registration import PublicationRequirement  # noqa: E402
from app.importer.verified_package import sha256_file  # noqa: E402

_DATASET = "ZQM36_6400"
_ACTOR = "zqm36-package-import"
_MAPPING = "zqm36-cleared-package-v1"
_ROWS = 16_185_935
_TREES = 167_458
_QUANTITY = Decimal("1732630193.126")
_SOURCE_SYSTEM = "SAP-ECC"
_TARGET = sql.Identifier("custom_reports", "zqm36")
_STAGE = sql.Identifier("pg_temp", "zqm36_stage")
_SHARDS = (
    (2009, 14603, "583c55018ac114af86640850f2620b1bf69de1c11cf86d87b1697d88832e3655"),
    (2010, 171246, "a0851e944603dd20c02b835fb3ebe3d5f4b3946fb32d60ee1439ed9defdd6538"),
    (2011, 537929, "7595c3ec851e7cf80f59efc83e4cfd67895d4460b352d8f793d23d0d676c5cf1"),
    (2012, 294630, "09f551acde9735dae83d16cdd5e2f73a0b3b6cee5ee9cd41c277dc26b2fb5957"),
    (2013, 490441, "83077821fc908acb1f77ed515dbb97c0ed8d931f32671f3d760594afe7e0b0c5"),
    (2014, 675555, "e3f2b5389a603d050d50cdb7c142bf8f6fb5832696d0b8af2a5a292a130a1a74"),
    (2015, 1040980, "6ec1d1355e1cbfdc748fa61ab90d618c4c61a19f9582900a4fccbc06d402a3ad"),
    (2016, 2246765, "de3267d15e6d0b8004cf66fae6d835e1dceea656c3b30d861f1a02ae6048a649"),
    (2017, 1632461, "03db5c8ee2053ae01c0c8719317984371114c3fb2ec7d9aa523a092609f10c00"),
    (2018, 1432527, "d569a188568513247c1a07c700c76c8a55044194b153c9bd20a2bd9c1689b78e"),
    (2019, 2072106, "a0aeba57a6fb9f114ecc1fe95ceeb338100a30c18f0902f3b0ae73e829e5964c"),
    (2020, 959655, "192597a89cca0d385185bf8d96c26bde85e17a74720bda9c39b3e6ca93679b0f"),
    (2021, 1063741, "9e9667dec75979db8a0723e56af1a3fe5a1eb61bf5730680b82ff80ab4ebf59f"),
    (2022, 1378728, "881791ca0ae7113df179789c0f3e7512f65f8482cab05d56694f9206379a87e3"),
    (2023, 1943114, "8408e4ef8f84703cf7c9a33ddbdef9ad3dac81600be025ddd46c35ce7f4be0ca"),
    (2024, 231454, "695506040ff340206ec18d8446f9677f24df71a94ccca7d3817b236a59e95e49"),
)
_METADATA = {
    "zqm36_quarantined_records.csv": "4e6b8d03acde30b67817660d5eb77925cbc0508241a1acb3e7608bfbdcd15dab",
    "zqm36_column_lineage.csv": "8eaefd1504f25b9a7525fd2a3f6b2c04a05f91e626f98eac6cb20e8d9801f01c",
    "zqm36_load_manifest.json": "ff2a645a8fc42005727780b985ac6622bf7b6853d97170388b3d9525b852f80d",
}
_HEADER = (
    "id", "tree_sequence_id", "tree_line_number", "hierarchy_level", "top_order_number", "level_display",
    "component_material_number", "final_serial_number", "vendor_name", "component_material_description",
    "structure_element_code", "structure_element_description", "component_serial_number", "batch_number",
    "component_status", "functional_location", "stock_plant_code", "stock_storage_location_code",
    "goods_issue_movement_type_code", "issuing_plant_code", "issuing_plant_name", "sales_order_number",
    "sales_order_item_number", "windfarm_code", "windfarm_name", "issued_quantity", "issued_base_unit_code",
    "goods_issue_date", "receiving_plant_code", "receiving_plant_name", "receiving_order_number",
    "purchasing_document_number", "purchasing_document_item_number", "vendor_number", "receiving_base_unit_code",
    "goods_receipt_date", "shipping_date", "traceability_type", "remarks", "final_material_number",
    "line_plant_company_codes", "top_order_company_code", "source_system", "transaction_code", "company_code",
    "dataset_id", "extraction_run_id", "source_file_name", "source_row_number", "data_quality_notes", "created_at",
)
_ALIASES = {
    "id": "source_record_number", "source_system": "extraction_system", "transaction_code": "t_code",
    "dataset_id": "original_dataset_id", "source_file_name": "original_source_file",
    "source_row_number": "original_source_row_number", "created_at": "package_created_at",
}
_COLUMNS = sql.SQL(", ").join(sql.Identifier(_ALIASES.get(name, name)) for name in _HEADER)


def _path(package: Path, year: int) -> Path:
    return package / "data" / "yearly" / f"zqm36_traceability_line_6400_{year}.csv"


def _claim(
    conn: Connection, store: ClaimStore, source: SourceVersion, boundaries: set[int],
) -> tuple[str, str, int, int]:
    run_id = "ZQM36" + uuid.uuid4().hex[:10].upper()
    with conn.transaction(), conn.cursor() as cur:
        existing = already_imported(
            cur, dataset_id=_DATASET, extraction_run=source.extraction_run, checksum=source.content_sha256,
        )
        if existing and not is_interrupted_import(cur, existing):
            raise ValueError(f"ZQM36 has already loaded as {existing}")
        try:
            with conn.transaction():
                store.claim(cur, source, import_run_id=run_id, worker_id=_ACTOR)
            committed = 0
        except ConcurrentImportRefused:
            run_id, _, committed = store.take_over_stale(cur, source, worker_id=_ACTOR)
        version_id = f"dsv-{_DATASET.lower()}-{run_id.lower()}"
        token = current_token(cur, run_id)
        store.declare_token(cur, fencing_token=token)
        if committed not in boundaries or (existing and existing != version_id) or (committed and not existing):
            raise ValueError("ZQM36 source claim and yearly checkpoint do not agree")
        if existing:
            resumed = resumable_prior_rows(
                cur, table_sql=qualified_table("custom_reports", "zqm36"), import_run_id=run_id,
                dataset_version_id=version_id, resumed_from=committed,
            )
            if resumed != committed:
                raise ValueError("ZQM36 committed rows do not match the checkpoint")
        else:
            register_dataset(cur, DatasetRegistration(
                dataset_id=_DATASET, t_code="ZQM36", source_system=_SOURCE_SYSTEM, company_code="6400",
                business_table="custom_reports.zqm36", title="Production traceability (ZQM36), company 6400",
                module="Quality Management", coverage_start=None, coverage_end=None,
                supports_date_range=False, supports_fiscal_period=False, is_synthetic=False,
            ))
            requirements = frozenset(PublicationRequirement)
            register_version(
                cur, DatasetVersion(
                    dataset_version_id=version_id, dataset_id=_DATASET, mapping_version=_MAPPING,
                    required_requirements=requirements, satisfied_requirements=requirements,
                    layout_verified=True, source_manifest_verified=True, mapping_approved=False,
                    quarantine_policy_approved=False,
                ),
                dataset_id=_DATASET, extraction_run=source.extraction_run, source_manifest=source.relative_path,
                source_checksum=source.content_sha256, layout_fingerprint=source.layout_fingerprint,
                import_run_id=run_id, actor=_ACTOR,
            )
            set_version_state(cur, version_id, LoadState.IMPORTING, actor=_ACTOR)
    return run_id, version_id, token, committed


def _load_year(
    conn: Connection, store: ClaimStore, *, run_id: str, version_id: str, token: int,
    path: Path, checksum: str, year: int, rows: int, offset: int,
) -> None:
    digest = hashlib.sha256()
    with conn.transaction(), conn.cursor() as cur:
        store.validate_ownership(cur, import_run_id=run_id, fencing_token=token)
        store.declare_token(cur, fencing_token=token)
        copy_statement = sql.SQL("COPY {} ({}) FROM STDIN WITH (FORMAT CSV, HEADER TRUE)").format(_STAGE, _COLUMNS)
        with path.open("rb") as stream, cur.copy(copy_statement) as copy:
            for block in iter(lambda: stream.read(1 << 20), b""):
                digest.update(block)
                copy.write(block)
        if digest.hexdigest() != checksum:
            raise ValueError(f"{path.name} differs from the verified SHA-256")
        cur.execute(sql.SQL("""
            SELECT count(*), min(source_record_number), max(source_record_number), count(*) FILTER (
                WHERE t_code IS DISTINCT FROM 'ZQM36' OR company_code IS DISTINCT FROM '6400'
                OR extraction_system IS DISTINCT FROM 'SAP_ECC' OR original_source_file IS DISTINCT FROM %s
            )
            FROM {}
        """).format(_STAGE), (f"ZQM36_6400_{year}.csv",))
        if cur.fetchone() != (rows, offset + 1, offset + rows, 0):
            raise ValueError(f"{path.name}: source rows or provenance differ from the verified package")
        cur.execute(sql.SQL("""
            INSERT INTO {} ({}, source_system, dataset_version_id, import_run_id, source_file_id, mapping_version)
            SELECT {}, %s, %s, %s, %s, %s FROM {}
        """).format(_TARGET, _COLUMNS, _COLUMNS, _STAGE),
            (_SOURCE_SYSTEM, version_id, run_id, f"sf-{checksum[:16]}", _MAPPING))
        if cur.rowcount != rows:
            raise ValueError(f"{path.name}: copied {cur.rowcount:,} of {rows:,} rows")
        store.advance(cur, import_run_id=run_id, fencing_token=token, records=rows)


def _reconcile(conn: Connection, store: ClaimStore, run_id: str, version_id: str, token: int) -> None:
    with conn.transaction(), conn.cursor() as cur:
        store.validate_ownership(cur, import_run_id=run_id, fencing_token=token)
        store.declare_token(cur, fencing_token=token)
        cur.execute("""
            SELECT count(*), count(issued_quantity), sum(issued_quantity),
                   count(*) FILTER (WHERE hierarchy_level = 1), min(tree_sequence_id), max(tree_sequence_id),
                   count(*) FILTER (WHERE (hierarchy_level = 1) IS DISTINCT FROM (tree_line_number = 1)),
                   min(source_record_number), max(source_record_number)
            FROM custom_reports.zqm36 WHERE dataset_version_id = %s AND import_run_id = %s
        """, (version_id, run_id))
        actual = cur.fetchone()
        if actual != (_ROWS, _ROWS, _QUANTITY, _TREES, 1, _TREES, 0, 1, _ROWS):
            raise ValueError(f"ZQM36 stored reconciliation differs from the verified package: {actual}")
        cur.execute("SELECT records_committed FROM sap_config.import_run_claim WHERE import_run_id = %s", (run_id,))
        if cur.fetchone() != (_ROWS,):
            raise ValueError("ZQM36 final checkpoint differs from the verified row count")
        store.set_state(cur, import_run_id=run_id, fencing_token=token, state=LoadState.LOADED.value)
        store.acknowledge(cur, import_run_id=run_id, fencing_token=token)
        record_import_result(
            cur, version_id, source_records=_ROWS, loaded_records=_ROWS, quarantined_records=0,
            reconciled=True, checkpoint_consistent=True, acknowledged=True, target=LoadState.LOADED,
            actor=_ACTOR, reason="Verified ZQM36 traceability lines, tree keys, issued quantity and provenance",
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True)
    parser.add_argument("--package", type=Path, default=Path(__file__).resolve().parents[2] / "Data" / "ZQM36")
    args = parser.parse_args()
    if args.database in PROTECTED_DATABASES:
        parser.error(f"Protected database: {args.database}")
    for name, checksum in _METADATA.items():
        if sha256_file(args.package / "metadata" / name) != checksum:
            raise ValueError(f"ZQM36 verified metadata differs: {name}")
    for year, _, _ in _SHARDS:
        with _path(args.package, year).open(encoding="utf-8-sig", newline="") as stream:
            if tuple(next(csv.reader(stream))) != _HEADER:
                raise ValueError(f"ZQM36 verified header differs for {year}")
    checkpoints = list(accumulate(rows for _, rows, _ in _SHARDS))
    if checkpoints[-1] != _ROWS:
        raise ValueError("ZQM36 yearly row counts do not add up to the verified total")
    source_hash = hashlib.sha256("".join([*(digest for _, _, digest in _SHARDS), *_METADATA.values()]).encode())
    source = SourceVersion(
        dataset_id=_DATASET, extraction_run="ZQM36-cleared-package",
        relative_path="ZQM36/metadata/zqm36_load_manifest.json", content_sha256=source_hash.hexdigest(),
        mapping_version=_MAPPING, layout_fingerprint=hashlib.sha256("\x1f".join(_HEADER).encode()).hexdigest(),
    )
    store = ClaimStore(lease_seconds=900)
    with psycopg.connect(host="127.0.0.1", user="postgres", dbname=args.database, application_name=_ACTOR) as conn:
        with conn.transaction():
            conn.execute(sql.SQL(
                "CREATE TEMP TABLE {} ON COMMIT DELETE ROWS AS SELECT {} FROM {} WITH NO DATA"
            ).format(_STAGE, _COLUMNS, _TARGET))
        run_id, version_id, token, committed = _claim(conn, store, source, {0, *checkpoints})
        print(f"{_DATASET}: {run_id}, checkpoint {committed:,} of {_ROWS:,}", flush=True)
        for (year, rows, checksum), end in zip(_SHARDS, checkpoints, strict=True):
            if end <= committed:
                continue
            _load_year(
                conn, store, run_id=run_id, version_id=version_id, token=token, path=_path(args.package, year),
                checksum=checksum, year=year, rows=rows, offset=end - rows,
            )
            print(f"{_DATASET}: {year} committed, {end:,} of {_ROWS:,} records", flush=True)
        _reconcile(conn, store, run_id, version_id, token)
    print(f"LOADED {_DATASET} -> {version_id}, {_ROWS:,} lines and {_TREES:,} trees reconciled", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
