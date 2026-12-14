"""Load cleared custom SAP reports in the order requested, one at a time."""

from __future__ import annotations

import argparse
import csv
import hashlib
import sys
from datetime import date
from decimal import Decimal
from functools import partial
from pathlib import Path

import psycopg
from psycopg import Cursor, sql
from psycopg.types.json import Jsonb

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.datasets.archive_package import ArchivePackage, PackageTable  # noqa: E402
from app.datasets.logistics_sources import ZFI114_6400  # noqa: E402
from app.db.migration_safety import PROTECTED_DATABASES  # noqa: E402
from app.importer.verified_package import import_verified_package, sha256_file  # noqa: E402


def _table(target: str, source: str, rows: int, checksum: str) -> PackageTable:
    return PackageTable(target, f"data/{source}.csv", rows, checksum)


_ZFI111 = _table("zfi111", "zfi111_billing_tax_line", 458_867,
                "ab030983e366f588835933463a877762f15952480e54acbd1774d142c5cf6551")
_ZFI114 = _table("zfi114", "zfi114_stock_transfer_line", 860_426,
                "d5d8ee2d082d3d7077b33f5a04e922a740a460471f1c2da466e2966b21566ae9")
_ZLO04 = (
    _table("zlo04", "zlo04_info_record_list", 75_303,
           "e2c540d033707d81a43391f9783a73b0ae7577788dd71e460a8e30e79110274e"),
    _table("zlo04_a017_plant_condition", "zlo04_a017_plant_condition", 7_865,
           "c5c76c7cfc2012cd740c4ffd4dee37323d8f035f564caf888d27c02ea2b4ab91"),
    _table("zlo04_a018_org_condition", "zlo04_a018_org_condition", 67_375,
           "185806bb080fd863322948f2da5e791a40d458308d08e06eb18004a1851e5694"),
    _table("zlo04_eina_info_record", "zlo04_eina_info_record", 407_041,
           "49565b3b193f0b81ded12d9dff7855c60475cdbdf10c743a20fa1df45410e14c"),
    _table("zlo04_eine_purchasing_org", "zlo04_eine_purchasing_org", 422_305,
           "094c762ef5fe7b2f321b2f7fee04bdba554b3b27599c82db12ba4908526d3ddf"),
    _table("zlo04_konh_condition_header", "zlo04_konh_condition_header", 75_015,
           "b57bc2e802f49a7fac1e31327339fa168317a1a33795cd94336d86cc81c40858"),
    _table("zlo04_konp_condition_item", "zlo04_konp_condition_item", 76_136,
           "9f5015de0b56287b4cf5e66334d449b339f20188dfc0c0cfa77b3566f36e5855"),
)
_ZMM67 = _table("zmm67", "zmm67_serial_movement", 2_913_543,
                "1c1d4bc63f0e60084b379b901b50c2767ef2ef9294379cc55bd5a0214b3d7f92")
_ZMM198 = _table("zmm198", "zmm198_storage_location", 31,
                 "0a0333f502c22936e941335a37d9967e5ed07b7f1273aef07d9480f1155ecbb7")
_ZMM173_SHA = "5757352e6a702365c01b0a77bf663964761fec36ea7aa4321ed7147c99387671"
_DATE_EVIDENCE = {
    "ZFI111": (57, "45284ec40dc02566d988926e3ec0356944092a1067492d8e213c850dfc2a46b0"),
    "ZFI114": (6, "08b95662a087a1ec15e1568f7746442b6a9d8b0d3b7e09bd590c634b95e23174"),
    "ZLO04": (7, "31a11a2bae5c610827a55c5624986d2a8be459ea80be4df9d42617c70e7266ec"),
}
_COVERAGE = {
    "ZFI114": (date(2009, 9, 23), date(2024, 3, 31)),
    "ZMM67": (date(2009, 7, 30), date(2024, 3, 31)),
}


def _archive(t_code: str, company: str, title: str, module: str, *tables: PackageTable) -> ArchivePackage:
    scope = "9004_9009" if t_code == "ZLO04" else company
    return ArchivePackage(
        t_code=t_code, dataset_id=f"{t_code}_{scope}", company_code=company, source_system="SAP-ECC",
        schema="custom_reports", mapping_version=f"{t_code.lower()}-cleared-package-v1",
        title=title, module=module, tables=tables,
    )


_PACKAGES = {
    "ZFI111": (_archive("ZFI111", "6400", "Billing and Sales Tax Register", "Financial Accounting", _ZFI111),),
    "ZFI114": (_archive("ZFI114", "6400", "Stock Transfer Report", "Materials Management", _ZFI114),),
    "ZLO04": (_archive("ZLO04", "MULTI", "Purchasing Info Records and Conditions", "Materials Management", *_ZLO04),),
    "ZMM67": (_archive("ZMM67", "6400", "Serial Number Material Movements", "Materials Management", _ZMM67),),
    "ZMM173": tuple(
        _archive("ZMM173", company, "Plant and Purchasing Organization Assignments", "Materials Management",
                 _table("zmm173", "zmm173_plant_org_assignment", rows, _ZMM173_SHA))
        for company, rows in (("1885", 5), ("6400", 91))
    ),
    "ZMM198": (_archive("ZMM198", "6400", "Storage Locations and MRP Areas", "Materials Management", _ZMM198),),
}
_ALIASES = {
    "id": "source_record_number", "created_at": "package_created_at",
    "source_file_name": "original_source_file_name", "source_row_number": "original_source_row_number",
}
_ZFI114_ALIASES = {
    "procurement_state_country": "procurement_region",
    "pgi_posting_date": "goods_issue_posting_date",
    "material_number": "material_code",
    "purchase_order_number": "purchasing_document_number",
    "pgi_material_doc_number": "goods_issue_document_number",
    "pgi_quantity": "goods_issue_quantity",
    "migo_material_doc_number": "goods_receipt_document_number",
    "migo_posting_date": "goods_receipt_date",
    "migo_quantity": "goods_receipt_quantity",
    "lorry_receipt_date_text": "lorry_receipt_date",
    "vehicle_registration_number": "vehicle_number",
    "sap_user_name": "entered_by_user_id",
    "outbound_accounting_doc": "outbound_accounting_document_number",
    "inbound_accounting_doc": "inbound_accounting_document_number",
    "purchase_order_item_number": "purchasing_document_item",
    "delivery_challan_item_number": "delivery_challan_item",
    "consignor_tin_number": "consignor_tax_registration_number",
    "consignee_tin_number": "consignee_tax_registration_number",
    "vendor_account_number": "vendor_code",
    "customer_account_number": "customer_code",
    "inbound_invoice_date": "inbound_invoice_posting_date",
    "consignor_gstin_number": "consignor_gstin",
    "consignee_gstin_number": "consignee_gstin",
}
_ZFI114_EMPTY_COLUMNS = {
    "way_bill_number", "transaction_nature", "final_transaction_nature", "esugam_number",
    "form_49_number", "vendor_name", "remarks", "outbound_invoice_date_quarantined",
}


def _load(
    cur: Cursor, package: Path, spec: PackageTable, header: tuple[str, ...], version: str, run: str,
    *, archive: ArchivePackage,
) -> None:
    t_code = archive.t_code
    aliases = {**_ALIASES, **(_ZFI114_ALIASES if t_code == "ZFI114" else {})}
    columns = tuple(aliases.get(name, name) for name in header)
    stamped = ("t_code", "source_system", "dataset_version_id", "import_run_id", "source_file_id", "mapping_version")
    values = (t_code, archive.source_system, version, run, f"sf-{spec.sha256[:16]}", archive.mapping_version)
    stage_filter = sql.SQL("")
    filter_values = ()
    if t_code == "ZMM173":
        stage_filter = sql.SQL("WHERE source_company_code = %s")
        filter_values = (archive.company_code,)
    else:
        stamped += ("company_code",)
        values += (archive.company_code,)

    target = sql.Identifier(archive.schema, spec.table)
    cur.execute("""
        SELECT attname FROM pg_attribute WHERE attrelid = %s::regclass AND attnum > 0 AND NOT attisdropped
    """, (f"{archive.schema}.{spec.table}",))
    actual = {name for (name,) in cur.fetchall()}
    expected = set(columns) | set(stamped) | {"fact_id", "created_at"}
    if t_code == "ZFI114":
        expected |= _ZFI114_EMPTY_COLUMNS
    if len(set(columns)) != len(columns) or actual != expected:
        raise ValueError(f"{spec.table}: schema differs, missing {expected - actual}, extra {actual - expected}")

    stage = sql.Identifier("pg_temp", f"stage_{spec.table}")
    column_list = sql.SQL(", ").join(map(sql.Identifier, columns))
    cur.execute(sql.SQL("CREATE TEMP TABLE {} ON COMMIT DROP AS SELECT {} FROM {} WITH NO DATA").format(
        stage, column_list, target,
    ))
    digest = hashlib.sha256()
    copy_command = sql.SQL("COPY {} ({}) FROM STDIN WITH (FORMAT CSV, HEADER TRUE)").format(stage, column_list)
    with (package / spec.path).open("rb") as stream, cur.copy(copy_command) as copy:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
            copy.write(block)
    if digest.hexdigest() != spec.sha256:
        raise ValueError(f"{spec.path}: changed during COPY")
    expected_stage_rows = 96 if t_code == "ZMM173" else spec.rows
    if cur.rowcount != expected_stage_rows:
        raise ValueError(f"{spec.path}: staged {cur.rowcount:,}, expected {expected_stage_rows:,}")
    cur.execute(sql.SQL("INSERT INTO {} ({}, {}) SELECT {}, {} FROM {} {}").format(
        target, column_list, sql.SQL(", ").join(map(sql.Identifier, stamped)), column_list,
        sql.SQL(", ").join(sql.Placeholder() for _ in stamped), stage, stage_filter,
    ), (*values, *filter_values))
    if cur.rowcount != spec.rows:
        raise ValueError(f"{spec.table}: stored {cur.rowcount:,}, expected {spec.rows:,}")
    cur.execute(sql.SQL("DROP TABLE {}").format(stage))
    print(f"{archive.dataset_id}: {spec.table} copied {spec.rows:,} rows", flush=True)


def _date_evidence(package: Path, t_code: str) -> tuple[str, list[dict[str, str]]]:
    if t_code not in _DATE_EVIDENCE:
        return "", []
    count, checksum = _DATE_EVIDENCE[t_code]
    path = package / "metadata" / f"{t_code.lower()}_quarantined_records.csv"
    if sha256_file(path) != checksum:
        raise ValueError(f"{t_code}: date repair evidence differs from the verified copy")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != count:
        raise ValueError(f"{t_code}: wrong date repair evidence count")
    return checksum, rows


def _expect(cur: Cursor, statement: str, parameters: tuple, expected: tuple, label: str) -> None:
    cur.execute(statement, parameters)
    actual = cur.fetchone()
    if actual != expected:
        raise ValueError(f"{label}: reconciliation differs, got {actual}, expected {expected}")


def _reconcile(cur: Cursor, version: str, *, archive: ArchivePackage, evidence: list, evidence_sha: str) -> None:
    code = archive.t_code
    if code == "ZFI111":
        _expect(cur, """
            SELECT sum(amount_local_currency), sum(basic_revenue_amount), sum(total_tax_amount),
                   sum(gross_revenue_amount), count(*) FILTER (WHERE source_document_currency_code='RMB'
                                                                 AND document_currency_code='CNY'),
                   count(*) FILTER (WHERE document_currency_code='RMB')
            FROM custom_reports.zfi111 WHERE dataset_version_id=%s
        """, (version,), (
            Decimal("733950143189.78"), Decimal("732901474798.39"), Decimal("54090682561.79"),
            Decimal("786992157360.18"), 6, 0,
        ), code)
    elif code == "ZFI114":
        _expect(cur, """
            SELECT count(*) FILTER (WHERE is_exact_sap_duplicate),
                   min(goods_issue_posting_date), max(goods_issue_posting_date)
            FROM custom_reports.zfi114 WHERE dataset_version_id=%s
        """, (version,), (61_322, *_COVERAGE[code]), code)
        cur.execute("""
            SELECT coalesce(unit_of_measure, 'UNIT_ABSENT'), sum(delivery_challan_quantity),
                   sum(goods_issue_quantity), sum(goods_receipt_quantity)
            FROM custom_reports.zfi114 WHERE dataset_version_id=%s GROUP BY 1
        """, (version,))
        groups = cur.fetchall()
        for index, (field, expected) in enumerate(ZFI114_6400.expected_quantities.items(), 1):
            actual = {row[0]: row[index] for row in groups if row[index] is not None}
            if actual != expected:
                raise ValueError(f"{code}: {field} differs by unit of measure, got {actual}")
    elif code == "ZLO04":
        _expect(cur, """
            SELECT count(*) FILTER (WHERE source_purchasing_orgs='9004'),
                   count(*) FILTER (WHERE source_purchasing_orgs='9009'),
                   count(*) FILTER (WHERE source_purchasing_orgs='9004,9009')
            FROM custom_reports.zlo04_eina_info_record WHERE dataset_version_id=%s
        """, (version,), (37_172, 359_842, 10_027), code)
        for table, currency, normalized in (
            ("zlo04", "condition_currency_code", 167),
            ("zlo04_eine_purchasing_org", "currency_code", 283),
            ("zlo04_konp_condition_item", "condition_currency_code", 170),
        ):
            cur.execute(sql.SQL("""
                SELECT count(*) FILTER (WHERE source_currency_code='RMB' AND {}='CNY'),
                       count(*) FILTER (WHERE {}='RMB') FROM {} WHERE dataset_version_id=%s
            """).format(sql.Identifier(currency), sql.Identifier(currency), sql.Identifier(archive.schema, table)),
                (version,))
            if cur.fetchone() != (normalized, 0):
                raise ValueError(f"{table}: currency normalization differs from the verified package")
    elif code == "ZMM67":
        _expect(cur, """
            SELECT count(DISTINCT plant_code), count(*) FILTER (WHERE plant_code='6400'),
                   min(posting_date), max(posting_date), sum(movement_quantity),
                   count(*) FILTER (WHERE base_unit_of_measure IS DISTINCT FROM 'ST'),
                   count(*) FILTER (WHERE wm_relevant_flag)
            FROM custom_reports.zmm67 WHERE dataset_version_id=%s
        """, (version,), (53, 1_264_414, *_COVERAGE[code], Decimal("3183945.000"), 0, 584_338), code)
    elif code == "ZMM173":
        _expect(cur, """
            SELECT count(DISTINCT plant_code), count(*) FILTER (WHERE company_code IS DISTINCT FROM %s
                                                                  OR source_company_code IS DISTINCT FROM %s)
            FROM custom_reports.zmm173 WHERE dataset_version_id=%s
        """, (archive.company_code, archive.company_code, version),
            (5 if archive.company_code == "1885" else 61, 0), archive.dataset_id)
    elif code == "ZMM198":
        _expect(cur, """
            SELECT count(DISTINCT storage_location_code), count(*) FILTER (WHERE freeze_book_inventory_flag),
                   count(mrp_area_code), count(*) FILTER (WHERE plant_code IS DISTINCT FROM '6400')
            FROM custom_reports.zmm198 WHERE dataset_version_id=%s
        """, (version,), (31, 28, 9, 0), code)

    if evidence:
        target = sql.Identifier(archive.schema, f"{code.lower()}_date_repair")
        cur.execute("SELECT import_run_id FROM sap_config.dataset_version WHERE dataset_version_id=%s", (version,))
        run_id, = cur.fetchone()
        with cur.copy(sql.SQL("""
            COPY {} (t_code, company_code, source_system, dataset_version_id, import_run_id,
                     source_file_id, mapping_version, source_record_number, source_fields) FROM STDIN
        """).format(target)) as copy:
            for number, row in enumerate(evidence, 1):
                copy.write_row((code, archive.company_code, archive.source_system, version, run_id,
                                f"sf-{evidence_sha[:16]}", archive.mapping_version, number, Jsonb(row)))
        if cur.rowcount != len(evidence):
            raise ValueError(f"{code}: date repair evidence count differs from the verified package")
    print(f"{archive.dataset_id}: persisted reconciliation passed", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("t_codes", nargs="+", choices=_PACKAGES)
    parser.add_argument("--database", required=True)
    parser.add_argument("--data-root", type=Path, default=Path(__file__).resolve().parents[2] / "Data")
    args = parser.parse_args()
    if args.database in PROTECTED_DATABASES:
        parser.error(f"Protected database: {args.database}")
    with psycopg.connect(host="127.0.0.1", user="postgres", dbname=args.database,
                        application_name="custom-report-import") as conn:
        with conn.transaction():
            if conn.execute("SELECT pg_try_advisory_lock(hashtext('custom-report-import'))").fetchone() != (True,):
                raise ValueError("A custom report package is already being imported")
        for t_code in args.t_codes:
            for archive in _PACKAGES[t_code]:
                with conn.transaction():
                    active = conn.execute("""
                        SELECT dataset_id FROM sap_config.dataset_version
                        WHERE state='IMPORTING' AND retired_at IS NULL LIMIT 1
                    """).fetchone()
                    if active:
                        raise ValueError(f"Finish the active import {active[0]} before starting {archive.dataset_id}")
                    previous = conn.execute("""
                        SELECT dataset_version_id, state, reconciled FROM sap_config.dataset_version
                        WHERE dataset_id=%s AND retired_at IS NULL
                    """, (archive.dataset_id,)).fetchall()
                if previous:
                    if len(previous) != 1 or not previous[0][2] or previous[0][1] not in (
                        "LOADED", "VALIDATING", "READY_FOR_APPROVAL", "PUBLISHED",
                    ):
                        raise ValueError(f"{archive.dataset_id}: existing version must be reconciled before continuing")
                    print(f"{archive.dataset_id}: already reconciled as {previous[0][0]}", flush=True)
                    continue
                package = args.data_root / t_code
                checksum, evidence = _date_evidence(package, t_code)
                print(f"START {archive.dataset_id}", flush=True)
                version = import_verified_package(
                    conn, package, archive, table_loader=partial(_load, archive=archive),
                    reconcile=partial(_reconcile, archive=archive, evidence=evidence, evidence_sha=checksum),
                    coverage=_COVERAGE.get(t_code), extra_source_checksums=(checksum,) if checksum else (),
                )
                print(f"LOADED {archive.dataset_id} -> {version}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
