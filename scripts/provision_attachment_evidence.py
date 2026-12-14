"""Import the attachment evidence for the published FI datasets.

    cd backend
    python ../scripts/provision_attachment_evidence.py --dry-run   # classify only
    python ../scripts/provision_attachment_evidence.py             # FBL3N_1885 and FBL5N_1885
    DB_NAME=historical_data python ../scripts/provision_attachment_evidence.py

Owner approval 2026-12-06 (docs/reports/attachment-evidence-and-import-plan-2026-12-06.md).
`Data/` is read, never written. FBL1N_6400 is not imported: no evidence
was delivered for it, and no row is the truthful record of that.

Run once per published line-item version: the claim is unique per
(evidence bytes, version), so a second run is refused.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "backend"))

import psycopg  # noqa: E402

from app.importer.attachment_evidence import (  # noqa: E402
    SOURCES,
    import_attachment_evidence,
)

DB_NAME = os.environ.get("DB_NAME", "")
DSN = os.environ.get("REAL_FI_DSN", f"host=127.0.0.1 user=postgres dbname={DB_NAME}")
DATA_ROOT = Path(os.environ.get("DATA_ROOT", str(ROOT / "Data")))


def main(argv: list[str]) -> int:
    if not DB_NAME:
        print(
            "REFUSING: set DB_NAME; name the target database explicitly - there is no "
            "default (the old default, sap_provision_test, was dropped 2026-12-09)",
            file=sys.stderr,
        )
        return 2
    dry_run = "--dry-run" in argv
    wanted = [a for a in argv if not a.startswith("--")] or sorted(SOURCES)
    status = 0
    with psycopg.connect(DSN, autocommit=False) as conn:
        for dataset_id in wanted:
            report = import_attachment_evidence(
                conn, dataset_id, data_root=DATA_ROOT, database=DB_NAME,
                dry_run=dry_run,
            )
            if dry_run:
                print(f"{dataset_id} [dry run] version {report.line_item_version_id}: "
                      f"{report.published_documents:,} documents -> "
                      f"{dict(report.expected)}; files re-verified "
                      f"{report.files_verified}; runs reconciled {report.runs_reconciled}")
                continue
            print(report.describe())
            if not report.reconciled:
                status = 1
    return status


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
