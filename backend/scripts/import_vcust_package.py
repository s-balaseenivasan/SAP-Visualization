"""Import the verified VCUST customer list and related master records."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.datasets.vcust_package import DATASET_ID, PACKAGE  # noqa: E402
from app.importer.verified_package import import_verified_package, verify_attachment_payloads  # noqa: E402


def _verify_attachments(package: Path) -> None:
    verify_attachment_payloads(
        package, "data/vcust_attachment.csv", "note text saved",
        expected_count=17, expected_bytes=2947,
    )


def reconcile_vcust(cur: psycopg.Cursor, version_id: str) -> None:
    checks = (
        (
            "SELECT count(DISTINCT customer_account_number), "
            "count(DISTINCT (customer_account_number, sales_organization_code, distribution_channel_code, division_code)), "
            "count(*) FILTER (WHERE company_code<>'6400' OR sales_organization_code<>'6400') "
            "FROM sales_distribution.vcust WHERE dataset_version_id=%s",
            (900, 1860, 0),
        ),
        (
            "SELECT count(*) FILTER (WHERE source_currency_code='RMB' AND currency_code='CNY'), "
            "count(*) FILTER (WHERE currency_code='RMB'), "
            "count(*) FILTER (WHERE sales_organization_code<>'6400') "
            "FROM sales_distribution.vcust_knvv_sales_area WHERE dataset_version_id=%s",
            (3, 0, 0),
        ),
        (
            "SELECT count(*) FILTER (WHERE download_status='note text saved'), "
            "count(*) FILTER (WHERE download_status='NOT DOWNLOADED'), "
            "sum(file_size_bytes) FILTER (WHERE download_status='note text saved') "
            "FROM sales_distribution.vcust_attachment WHERE dataset_version_id=%s",
            (17, 1, 2947),
        ),
    )
    for query, expected in checks:
        cur.execute(query, (version_id,))
        actual = cur.fetchone()
        if actual != expected:
            raise ValueError(f"VCUST reconciliation differs: {actual} != {expected}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True)
    parser.add_argument("--package", type=Path, default=Path(__file__).resolve().parents[2] / "Data" / "VCUST")
    args = parser.parse_args()
    with psycopg.connect(host="127.0.0.1", user="postgres", dbname=args.database,
                        application_name="vcust-package-import") as conn:
        version = import_verified_package(
            conn, args.package, PACKAGE, attachment_evidence=_verify_attachments, reconcile=reconcile_vcust,
        )
    print(f"LOADED {DATASET_ID} -> {version}: {PACKAGE.tables[0].rows:,} list rows reconciled")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
