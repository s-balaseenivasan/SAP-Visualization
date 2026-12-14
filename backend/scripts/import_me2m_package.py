"""Import one ME2M dataset from the ME2M processed package. Never publishes.

    cd backend
    python scripts/import_me2m_package.py ME2M_1885 --database historical_data

Connects as `postgres` on 127.0.0.1 (no least-privilege worker login exists yet;
CLAUDE.md records this). The importer refuses a protected database, a file whose
sha256 is not the package-recorded one, and a package/table mismatch. Exit code 0 only when
every reconciliation check passes.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main(argv: list[str] | None = None) -> int:
    import psycopg

    from app.datasets.me2m_package import ME2M_DATASETS, by_id
    from app.importer.me2m_package_import import import_me2m_package

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset_id", choices=[d.dataset_id for d in ME2M_DATASETS])
    parser.add_argument("--database", required=True)
    parser.add_argument(
        "--data-root", type=Path, default=Path(__file__).resolve().parents[2] / "Data",
    )
    parser.add_argument("--actor", default="me2m-package-import")
    parser.add_argument("--batch-size", type=int, default=10_000)
    args = parser.parse_args(argv)

    with psycopg.connect(host="127.0.0.1", user="postgres", dbname=args.database) as conn:
        report = import_me2m_package(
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
