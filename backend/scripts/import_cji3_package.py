"""Import one verified CJI3 scope, leaving the reconciled version unpublished."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.datasets.cji3_sources import CJI3_DATASETS  # noqa: E402
from app.importer.cji3_package_import import import_cji3_package  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset_id", choices=CJI3_DATASETS)
    parser.add_argument("--database", required=True)
    parser.add_argument("--data-root", type=Path, default=Path(__file__).resolve().parents[2] / "Data")
    args = parser.parse_args()
    dataset = CJI3_DATASETS[args.dataset_id]
    with psycopg.connect(
        host="127.0.0.1", user="postgres", dbname=args.database,
        application_name=f"cji3-import-{dataset.company_code}",
    ) as conn:
        version = import_cji3_package(conn, dataset, data_root=args.data_root)
    print(f"LOADED {dataset.dataset_id} -> {version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
