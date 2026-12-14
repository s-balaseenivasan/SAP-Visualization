"""Import the cleared COOIS production order list and retain SAP source text."""
from __future__ import annotations

import argparse
import csv
import io
import sys
from datetime import date
from decimal import Decimal
from functools import partial
from itertools import zip_longest
from pathlib import Path

import psycopg
from psycopg import sql

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.datasets.archive_package import ArchivePackage, PackageTable  # noqa: E402
from app.datasets.production_order_sources import (  # noqa: E402
    COOIS_6400,
    LINEAGE_RENAMES,
    ORIGINAL_HEADING_OVERRIDES,
    PACKAGE_LINEAGE_HEADING,
)
from app.importer.verified_package import import_verified_package, sha256_file  # noqa: E402

_ORDER = COOIS_6400
_PACKAGE_SHA = "31425c10846353bf8093d5df61ffcd50e3525c6bd90a382ff8bd81df271987fe"
_ORIGINAL_SHA = "753fa1156ea2650470f0dc79495dc198a6bc6cba7d267846bf28511b6ba802de"
_MAPPING_SHA = "6bd70594b22dc840329537c383c93bc9953cce84b58029747be72e0b4a7d51e3"
_COVERAGE = (date(2009, 7, 21), date(2024, 3, 29))
# Order, delivered, confirmed and scrap quantities, measured in each delivered unit.
_QUANTITIES_BY_UNIT = {
    "EA": (7, 0, 6, 0),
    "H": (24_941, 0, 22_990, 0),
    "HR": (52, 0, 7, 0),
    "L": (1_627, 0, 1_627, 0),
    "M": (1, 0, 1, 0),
    "ST": (1_451_287, 1_425_212, 1_386_473, 0),
}
_SPACE = str.maketrans({"\r": " ", "\n": " ", "\t": " "})
_ARCHIVE = ArchivePackage(
    t_code=_ORDER.t_code, dataset_id=_ORDER.dataset_id, company_code=_ORDER.company_code,
    source_system=_ORDER.source_system, schema=_ORDER.target_schema,
    mapping_version="coois-cleared-package-v1", title=_ORDER.title, module="Production",
    tables=(PackageTable(_ORDER.target_table, _ORDER.package_file.removeprefix("COOIS/"),
                         _ORDER.measured_rows, _PACKAGE_SHA),),
)
_STAMPED = (
    "committed_date_source_value", "committed_date_quarantined", "source_system",
    "dataset_version_id", "import_run_id", "source_file_id", "mapping_version", "source_record_number",
)


def _load(
    cur: psycopg.Cursor, package: Path, table: PackageTable, header: tuple[str, ...],
    version_id: str, run_id: str, *, original: Path, mapping: list[dict[str, str]],
) -> None:
    if header != tuple(column["english_column_name"] for column in mapping):
        raise ValueError("COOIS package header differs from the cleared column mapping")
    columns = tuple(LINEAGE_RENAMES.get(name, name) for name in header)
    target = sql.Identifier(_ARCHIVE.schema, table.table)
    cur.execute("""
        SELECT attname FROM pg_attribute
        WHERE attrelid=%s::regclass AND attnum>0 AND NOT attisdropped
    """, (f"{_ARCHIVE.schema}.{table.table}",))
    actual = {name for (name,) in cur.fetchall()}
    expected = set(columns) | set(_STAMPED) | {"fact_id", "created_at"}
    unexpected = {name for name in actual - expected if not name.endswith("_quarantined")}
    if expected - actual or unexpected:
        raise ValueError(f"COOIS table layout mismatch; missing {expected - actual}, extra {unexpected}")
    copy_sql = sql.SQL("COPY {} ({}) FROM STDIN WITH (FORMAT CSV)").format(
        target, sql.SQL(", ").join(map(sql.Identifier, (*columns, *_STAMPED))),
    )
    restored = quarantined = count = 0
    order_at = header.index("order_number")
    source_row_at = header.index("source_row_no")
    date_at = header.index("committed_date")
    source_file_id = f"sf-{table.sha256[:16]}"
    with (
        original.open(encoding="utf-8-sig", newline="") as raw_fp,
        (package / table.path).open(encoding="utf-8-sig", newline="") as pkg_fp,
    ):
        raw_rows = csv.reader(raw_fp, strict=True)
        pkg_rows = csv.reader(pkg_fp, strict=True)
        raw_header = next(raw_rows)
        if len(raw_header) != 240 or len(set(raw_header)) != len(raw_header):
            raise ValueError("Unexpected COOIS original export header")
        if tuple(next(pkg_rows)) != header:
            raise ValueError("COOIS package header changed after verification")
        raw_pos = {name: i for i, name in enumerate(raw_header)}
        text_fields = []
        for i, column in enumerate(mapping):
            name = column["english_column_name"]
            if not column["postgres_type"].startswith(("text", "varchar", "char")):
                continue
            heading = ORIGINAL_HEADING_OVERRIDES.get(name, column["source_header"])
            if heading != PACKAGE_LINEAGE_HEADING:
                text_fields.append((i, raw_pos[heading]))

        buffer = io.StringIO(newline="")
        writer = csv.writer(buffer, lineterminator="\r\n")
        with cur.copy(copy_sql) as copy:
            for count, (raw, row) in enumerate(zip_longest(raw_rows, pkg_rows), 1):
                if raw is None or row is None or len(raw) != len(raw_header) or len(row) != len(header):
                    raise ValueError(f"COOIS row {count:,}: source and cleared package widths or counts differ")
                if row[source_row_at] != str(count) or row[order_at] != raw[raw_pos["Order [AUFNR]"]].strip(" "):
                    raise ValueError(f"COOIS row {count:,}: source row and order key do not align")
                for dest, src in text_fields:
                    value = raw[src].strip(" ")
                    if value == row[dest]:
                        continue
                    if (value.translate(_SPACE).strip() != row[dest]
                            and " ".join(value.split()) != " ".join(row[dest].split())):
                        raise ValueError(f"COOIS row {count:,}: unexpected text difference in {header[dest]}")
                    row[dest] = value
                    restored += 1
                high_date = row[date_at] == "9999-12-31"
                source_date = row[date_at] if high_date else ""
                if high_date:
                    row[date_at] = ""
                    quarantined += 1
                writer.writerow((
                    *row, source_date, high_date, _ARCHIVE.source_system, version_id, run_id,
                    source_file_id, _ARCHIVE.mapping_version, count,
                ))
                if count % 2000 == 0:
                    copy.write(buffer.getvalue())
                    buffer.seek(0)
                    buffer.truncate()
            copy.write(buffer.getvalue())
    if (count, cur.rowcount, restored, quarantined) != (table.rows, table.rows, 49, 76_420):
        raise ValueError(
            f"COOIS verification differs: {count:,} parsed, {cur.rowcount:,} copied, "
            f"{restored:,} text cells restored, {quarantined:,} high dates retained as evidence"
        )
    print(f"COOIS: {count:,} rows copied, {restored} original text cells preserved", flush=True)


def _reconcile(cur: psycopg.Cursor, version_id: str) -> None:
    cur.execute("""
        SELECT count(*), count(DISTINCT order_number), count(DISTINCT plant_code),
               min(basic_start_date), max(basic_start_date),
               count(*) FILTER (WHERE currency_code <> 'INR' OR company_code <> '6400'),
               sum(estimated_costs_amount), count(estimated_costs_amount),
               count(outline_start_time), count(forecast_start_time),
               count(*) FILTER (WHERE committed_date_quarantined AND committed_date IS NULL
                                AND committed_date_source_value = '9999-12-31')
        FROM production.coois WHERE dataset_version_id = %s
    """, (version_id,))
    expected = (
        _ORDER.measured_rows, _ORDER.measured_rows, 20, *_COVERAGE,
        0, Decimal("0.00"), _ORDER.measured_rows, _ORDER.measured_rows, 0, 76_420,
    )
    actual = cur.fetchone()
    if actual != expected:
        raise ValueError(f"COOIS persisted reconciliation differs: {actual} != {expected}")
    cur.execute("""
        SELECT unit_of_measure, sum(order_quantity), sum(delivered_quantity),
               sum(confirmed_quantity), sum(total_scrap_quantity)
        FROM production.coois WHERE dataset_version_id = %s
        GROUP BY unit_of_measure
    """, (version_id,))
    quantities = {unit: tuple(amounts) for unit, *amounts in cur.fetchall()}
    if quantities != _QUANTITIES_BY_UNIT:
        raise ValueError("COOIS persisted quantities differ from the verified package by unit of measure")
    print("COOIS: order counts, quantities, coverage, corrected start time and date evidence reconciled", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True)
    parser.add_argument("--data-root", type=Path, default=Path(__file__).resolve().parents[2] / "Data")
    parser.add_argument("--original-root", type=Path, required=True)
    args = parser.parse_args()
    original = args.original_root / _ORDER.original_file
    mapping_path = args.data_root / _ORDER.mapping_file
    print("Verifying the COOIS source export and column mapping", flush=True)
    if sha256_file(original) != _ORIGINAL_SHA or sha256_file(mapping_path) != _MAPPING_SHA:
        raise ValueError("COOIS original source or column mapping differs from the verified copy")
    with mapping_path.open(encoding="utf-8-sig", newline="") as file:
        mapping = sorted(csv.DictReader(file), key=lambda column: int(column["output_position"]))
    with psycopg.connect(
        host="127.0.0.1", user="postgres", dbname=args.database,
        application_name="coois-package-import",
    ) as conn:
        version = import_verified_package(
            conn, args.data_root / "COOIS", _ARCHIVE, reconcile=_reconcile,
            table_loader=partial(_load, original=original, mapping=mapping), coverage=_COVERAGE,
            extra_source_checksums=(_ORIGINAL_SHA, _MAPPING_SHA),
        )
    print(f"LOADED {_ARCHIVE.dataset_id} -> {version}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
