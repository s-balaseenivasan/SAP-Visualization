"""Publish the VA05 report list, on the OWNER's explicit instruction.

    python scripts/publish_va05_package.py --database historical_data \
        --approval "owner 2026-12-09: '...'" VA05_6400

Mirrors `publish_mkvz_package.py`. In one transaction, refusing at the first failed
step: exactly one LOADED version; VALIDATING with rows, rows per currency, the
counted item net value per currency, items, counted rows == items, sales orders,
customers, RMB rows, the (order, item, schedule line) key, wrong-company rows and
populated rows per column RE-MEASURED against the targets; the owner's approval
recorded; READY_FOR_APPROVAL; `publish_version` (no force option).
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
from app.datasets.va05_package import (  # noqa: E402
    BUSINESS_COLUMNS,
    DATASET_BY_ID,
    POPULATED,
    SCHEMA,
    TABLE,
    Va05Dataset,
)
from app.db.migration_safety import PROTECTED_DATABASES  # noqa: E402
from app.importer.loading import LoadState  # noqa: E402


class PublishRefused(RuntimeError):
    pass


def publish_one(conn: psycopg.Connection, d: Va05Dataset, approval: str, actor: str) -> str:
    t = sql.Identifier(SCHEMA, TABLE)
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
        args = (vid, run_id)

        set_version_state(cur, vid, LoadState.VALIDATING, actor=actor,
                          reason="re-measuring before publication")
        scope = sql.SQL("WHERE dataset_version_id = %s AND import_run_id = %s")
        cur.execute(sql.SQL("SELECT document_currency_code, count(*), "
                            "sum(counted_item_net_value_amount) FROM {} {} GROUP BY 1"
                            ).format(t, scope), args)
        found = cur.fetchall()
        by_cur = {str(k or ""): int(n) for k, n, _v in found}
        counted_value = {str(k or ""): Decimal(v) for k, _n, v in found if v is not None}
        cur.execute(
            sql.SQL(
                "SELECT count(*), count(DISTINCT (sales_document_number, sales_document_item)), "
                "count(counted_item_net_value_amount), count(DISTINCT sales_document_number), "
                "count(DISTINCT customer_code), "
                "count(DISTINCT (sales_document_number, sales_document_item, "
                "schedule_line_number)), "
                "count(*) FILTER (WHERE source_document_currency_code = 'RMB'), "
                "count(*) FILTER (WHERE company_code <> %s), {} FROM {} {}"
            ).format(
                sql.SQL(", ").join(sql.SQL("count({})").format(sql.Identifier(c))
                                   for c in BUSINESS_COLUMNS),
                t, scope,
            ),
            (d.company_code, *args),
        )
        row = cur.fetchone()
        if row is None:
            raise PublishRefused(f"{d.dataset_id}: count query returned no row")
        count, items, counted, orders, customers, keys, rmb, wrong = row[:8]
        populated = dict(zip(BUSINESS_COLUMNS, row[8:], strict=True))
        failures = []
        if count != d.rows:
            failures.append(f"rows {count:,} != {d.rows:,}")
        if by_cur != dict(d.rows_by_currency):
            failures.append(f"rows per currency {by_cur}")
        target = dict(d.counted_item_net_value)
        if any(counted_value.get(k, Decimal(0)) != target.get(k, Decimal(0))
               for k in set(counted_value) | set(target)):
            failures.append(f"counted item net value {counted_value} != {target}")
        if (items, counted) != (d.items, d.items):
            failures.append(f"items {items} / counted rows {counted} != {d.items}")
        if (orders, customers) != (d.sales_orders, d.customers):
            failures.append(f"orders/customers {(orders, customers)}")
        if keys != count:
            failures.append(f"order x item x schedule line not unique ({keys} keys)")
        if rmb != d.rmb_rows:
            failures.append(f"RMB rows {rmb} != {d.rmb_rows}")
        if wrong:
            failures.append(f"{wrong} rows of another company")
        differs = {c: (populated[c], POPULATED[c]) for c in BUSINESS_COLUMNS
                   if populated[c] != POPULATED[c]}
        if differs:
            failures.append(f"populated counts differ {differs}")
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
            reason=f"re-measured: {count:,} rows; counts and counted values equal the targets",
        )
        publish_version(cur, vid, actor=actor, completeness=registry.get(d.dataset_id))
    return vid


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset_ids", nargs="+", choices=sorted(DATASET_BY_ID))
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
            d = DATASET_BY_ID[ds]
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
