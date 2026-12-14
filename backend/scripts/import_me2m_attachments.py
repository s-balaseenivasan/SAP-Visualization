"""Import ME2M attachment evidence for one company into materials_management.me2m_attachment.

    python scripts/import_me2m_attachments.py 6400 --database historical_data

Reads the package manifest under --data-root (default ../Data) and re-hashes every file in
the serving store --store-root (default ../Attachments). Never publishes.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.importer.claims import ConcurrentImportRefused  # noqa: E402
from app.importer.me2m_attachment_import import (  # noqa: E402
    Me2mAttachmentRefused,
    import_me2m_attachments,
)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("company", choices=("1885", "6400"))
    ap.add_argument("--database", required=True)
    ap.add_argument("--data-root", default="../Data")
    ap.add_argument("--store-root", default="../Attachments")
    args = ap.parse_args()
    with psycopg.connect(host="127.0.0.1", user="postgres", dbname=args.database) as conn:
        try:
            r = import_me2m_attachments(
                conn, args.company, data_root=Path(args.data_root),
                store_root=Path(args.store_root), database=args.database)
        except (Me2mAttachmentRefused, ConcurrentImportRefused) as exc:
            print(f"REFUSED: {exc}")
            return 1
    print(f"company            : {r.company_code}")
    print(f"line-item version  : {r.line_item_version_id}")
    print(f"import run         : {r.import_run_id}")
    print(f"manifest rows      : {r.manifest_rows:,}")
    print(f"files re-hashed    : {r.files_verified:,}")
    print(f"POs checked in DB  : {r.purchase_orders_checked:,}")
    print(f"withheld           : {r.withheld}")
    print(f"expected by status : {dict(sorted(r.expected.items()))}")
    print(f"measured in DB     : {dict(sorted(r.measured.items()))}")
    ok = r.expected == r.measured
    print("RECONCILED         :", ok)
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
