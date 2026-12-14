"""Import the verified QM03 package in one transaction, leaving it unpublished."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.datasets.qm03_package import DATASET_ID, PACKAGE, TABLES  # noqa: E402
from app.importer.verified_package import import_verified_package, verify_attachment_payloads  # noqa: E402


def _verify_attachments(package: Path) -> None:
    verify_attachment_payloads(
        package, "data/qm03_attachment.csv", "downloaded",
        expected_count=370, expected_bytes=509_308_965,
    )


def _reconcile(cur: psycopg.Cursor, version_id: str) -> None:
    checks = (
        (
            "SELECT count(*) FILTER (WHERE source_dataset='DR509'), "
            "count(*) FILTER (WHERE source_dataset='NCR_DETAILS') "
            "FROM quality_management.qm03 WHERE dataset_version_id=%s",
            (509, 642),
        ),
        (
            "SELECT count(*) FILTER (WHERE download_status='downloaded'), "
            "count(*) FILTER (WHERE download_status='NOT DOWNLOADED'), sum(file_size_bytes) "
            "FILTER (WHERE download_status='downloaded') "
            "FROM quality_management.qm03_attachment WHERE dataset_version_id=%s",
            (370, 650, 509_308_965),
        ),
        (
            "SELECT count(DISTINCT root_production_order) FILTER (WHERE bom_level_number=1), "
            "count(*) FILTER (WHERE is_summary_row_flag) "
            "FROM quality_management.qm03_sg145_po_trace WHERE dataset_version_id=%s",
            (270, 40),
        ),
    )
    for query, expected in checks:
        cur.execute(query, (version_id,))
        actual = cur.fetchone()
        if actual != expected:
            raise ValueError(f"QM03 reconciliation differs: {actual} != {expected}")


def import_package(conn: psycopg.Connection, package: Path) -> str:
    return import_verified_package(
        conn, package, PACKAGE, attachment_evidence=_verify_attachments, reconcile=_reconcile,
        column_aliases={
            "NCR number": "notification_number", "Files": "reported_file_count",
            "Result": "source_result_text",
        },
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True)
    parser.add_argument("--package", type=Path, default=Path(__file__).resolve().parents[2] / "Data" / "QM03")
    args = parser.parse_args()
    with psycopg.connect(host="127.0.0.1", user="postgres", dbname=args.database,
                        application_name="qm03-package-import") as conn:
        version = import_package(conn, args.package)
    print(f"LOADED {DATASET_ID} -> {version}: {TABLES[0].rows:,} notifications reconciled")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
