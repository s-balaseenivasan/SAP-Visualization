"""Import one MB51 dataset into the archive, leaving it unpublished."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.datasets.material_document_sources import MATERIAL_DOCUMENT_DATASETS  # noqa: E402
from app.importer.mb51_package_import import import_mb51_package  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset_id", choices=MATERIAL_DOCUMENT_DATASETS)
    parser.add_argument("--database", required=True)
    parser.add_argument("--data-root", type=Path, default=Path(__file__).resolve().parents[2] / "Data")
    parser.add_argument("--original-root", type=Path, required=False)
    parser.add_argument("--batch-size", type=int, default=25_000)
    args = parser.parse_args()
    dataset = MATERIAL_DOCUMENT_DATASETS[args.dataset_id]
    with psycopg.connect(
        host="127.0.0.1", user="postgres", dbname=args.database,
        application_name=f"mb51-import-{dataset.company_code}",
    ) as conn:
        reconciled = import_mb51_package(
            conn, dataset, data_root=args.data_root,
            original_root=args.original_root or args.data_root, batch_size=args.batch_size,
        )
    return 0 if reconciled else 1


if __name__ == "__main__":
    raise SystemExit(main())
