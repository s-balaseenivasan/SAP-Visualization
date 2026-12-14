"""Import one ME2K dataset from the ME2K package (+ the 1885 source extracts). Never publishes.

    cd backend
    python scripts/import_me2k_package.py ME2K_1885 --database historical_data

Connects as `postgres` on 127.0.0.1 (no least-privilege worker login exists yet;
CLAUDE.md records this). The importer refuses a protected database, a file whose
sha256 is not the cleared one, and a package/table mismatch. Exit code 0 only when
every reconciliation check passes.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main(argv: list[str] | None = None) -> int:
    import psycopg

    from app.datasets.me2k_package import ME2K_DATASETS, by_id
    from app.importer.me2k_package_import import import_me2k_package

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset_id", choices=[d.dataset_id for d in ME2K_DATASETS])
    parser.add_argument("--database", required=True)
    parser.add_argument(
        "--data-root", type=Path, default=Path(__file__).resolve().parents[2] / "Data",
    )
    parser.add_argument("--actor", default="me2k-package-import")
    parser.add_argument("--batch-size", type=int, default=10_000)
    args = parser.parse_args(argv)

    with psycopg.connect(host="127.0.0.1", user="postgres", dbname=args.database) as conn:
        report = import_me2k_package(
            conn,
            by_id(args.dataset_id),
            data_root=args.data_root,
            database=args.database,
            actor=args.actor,
            batch_size=args.batch_size,
        )
    print(report.describe())
    return 0 if report.reconciled else 1


if __name__ == "__main__":
    raise SystemExit(main())
