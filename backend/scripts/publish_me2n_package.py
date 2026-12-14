"""Publish cleared ME2N package datasets, on the OWNER's explicit instruction.

    python scripts/publish_me2n_package.py --database historical_data \\
        --approval "owner 2026-12-09: 'publish'" ME2N_1885 ME2N_6400

Mirrors `publish_fbl_package.py`. Per dataset, in one transaction, refusing at
the first failed step:

1. Exactly one LOADED version must exist; anything else is refused.
2. VALIDATING. Rows, net order value per currency, the no-currency rows and
   their total, and order quantity are RE-MEASURED in the database, scoped to
   that version and its run, against the verifier's exact figures. Any
   difference - one cent, one row - refuses.
3. The two owner gates (mapping, quarantine policy) are recorded as approved,
   with the owner's words in the append-only history. Never set without
   `--approval`.
4. READY_FOR_APPROVAL, then `catalogue_store.publish_version`, which runs the
   publication checks and has no force option.
"""
from __future__ import annotations

import argparse
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg  # noqa: E402
from psycopg import sql  # noqa: E402

from app.datasets import registry  # noqa: E402
from app.datasets.catalogue_store import (  # noqa: E402
    insert_history,
    publish_version,
    set_version_state,
)
from app.datasets.me2n_package import SCHEMA, TABLE, Me2nPackageDataset, by_id  # noqa: E402
from app.db.migration_safety import PROTECTED_DATABASES  # noqa: E402
from app.importer.loading import LoadState  # noqa: E402
from app.reconciliation.engine import measure_database_totals  # noqa: E402


class PublishRefused(RuntimeError):
    pass


def _exact(a: dict[str, Decimal], b: dict[str, Decimal]) -> bool:
    return all(a.get(k, Decimal(0)) == b.get(k, Decimal(0)) for k in set(a) | set(b))


def publish_one(conn: psycopg.Connection, d: Me2nPackageDataset, approval: str, actor: str) -> str:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT dataset_version_id, state, import_run_id FROM sap_config.dataset_version "
            "WHERE dataset_id = %s ORDER BY dataset_version_id",
            (d.dataset_id,),
        )
        rows = cur.fetchall()
        loaded = [r for r in rows if r[1] == LoadState.LOADED.value]
        if len(rows) != 1 or len(loaded) != 1:
            raise PublishRefused(f"{d.dataset_id}: expected one LOADED version, found {rows}")
        vid, _, run_id = loaded[0]

        set_version_state(cur, vid, LoadState.VALIDATING, actor=actor,
                          reason="re-measuring before publication")
        nov = measure_database_totals(
            cur, schema=SCHEMA, table=TABLE,
            amount_column="net_order_value_amount", currency_column="document_currency_code",
            dataset_version_id=vid, import_run_id=run_id,
        )
        cur.execute(
            sql.SQL(
                "SELECT count(*), count(*) FILTER (WHERE company_code <> %s), "
                "sum(order_quantity) FROM {} WHERE dataset_version_id = %s AND import_run_id = %s"
            ).format(sql.Identifier(SCHEMA, TABLE)),
            (d.company_code, vid, run_id),
        )
        count, wrong_company, quantity = cur.fetchone()
        failures = []
        if count != d.rows or nov.record_count != d.rows:
            failures.append(f"rows {count:,} != verifier {d.rows:,}")
        if wrong_company:
            failures.append(f"{wrong_company} rows of another company")
        if not _exact(dict(nov.amounts.by_currency), dict(d.net_order_value_totals)):
            failures.append(
                f"net order value {dict(nov.amounts.by_currency)} != {dict(d.net_order_value_totals)}"
            )
        if nov.amounts.unparseable_count:
            failures.append("NULL amount present")
        if nov.amounts.absent_currency_rows != d.blank_currency_rows:
            failures.append(
                f"no-currency rows {nov.amounts.absent_currency_rows} != {d.blank_currency_rows}"
            )
        if nov.amounts.absent_currency_total != Decimal(0):
            failures.append(f"no-currency total {nov.amounts.absent_currency_total} != 0.00")
        if Decimal(quantity) != Decimal(str(d.order_quantity_total)):
            failures.append(f"order quantity {quantity} != {d.order_quantity_total}")
        if failures:
            raise PublishRefused(f"{d.dataset_id} {vid}: " + "; ".join(failures))

        cur.execute(
            "UPDATE sap_config.dataset_version SET mapping_approved = true, "
            "quarantine_policy_approved = true, updated_at = now() "
            "WHERE dataset_version_id = %s AND state = 'VALIDATING'",
            (vid,),
        )
        if cur.rowcount != 1:
            raise PublishRefused(f"{d.dataset_id}: approval not recorded on {vid}")
        insert_history(cur, vid, LoadState.VALIDATING.value, LoadState.VALIDATING.value, actor,
                       f"OWNER APPROVAL of mapping and quarantine policy: {approval}")
        set_version_state(
            cur, vid, LoadState.READY_FOR_APPROVAL, actor=actor,
            reason=f"re-measured: {count:,} rows, net order value and quantity equal the verifier",
        )
        publish_version(cur, vid, actor=actor, completeness=registry.get(d.dataset_id))
    return vid


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset_ids", nargs="+")
    ap.add_argument("--database", required=True)
    ap.add_argument("--approval", required=True, help="the owner's instruction, quoted")
    ap.add_argument("--actor", default="owner")
    args = ap.parse_args()
    if args.database in PROTECTED_DATABASES:
        print(f"refusing protected database {args.database}")
        return 2
    if len(args.approval.strip()) < 10:
        print("--approval must quote the owner's instruction")
        return 2
    with psycopg.connect(f"host=127.0.0.1 user=postgres dbname={args.database}") as conn:
        for ds in args.dataset_ids:
            d = by_id(ds)
            try:
                vid = publish_one(conn, d, args.approval, args.actor)
            except Exception as exc:
                conn.rollback()
                print(f"REFUSED {ds}: {exc}")
                return 1
            conn.commit()
            print(f"PUBLISHED {ds} -> {vid}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
