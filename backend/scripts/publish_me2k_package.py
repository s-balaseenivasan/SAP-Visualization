"""Publish ME2K datasets, on the OWNER's explicit instruction.

    python scripts/publish_me2k_package.py --database historical_data \
        --approval "owner 2026-12-09: '...'" ME2K_1885 ME2K_6400

Mirrors `publish_me2n_package.py`. ME2K_1885's ONE version covers both of its
tables (`me2k` and `me2k_unassigned_item`), so both are re-measured. Per dataset, in one transaction, refusing at
the first failed step:

1. Exactly one LOADED version must exist; anything else is refused.
2. VALIDATING. Rows, wrong-company rows, net order value and the still-to-deliver
   and still-to-invoice values per currency, order quantity, and for 1885 the
   unassigned items' rows, item net value and quantity, and the item net value
   counted once per item (revision 0068) with its bases, are RE-MEASURED in the
   database, scoped to that version and its run, against the figures measured
   from the ORIGINAL SAP extracts. Any difference - one cent, one row - refuses.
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
from app.datasets.me2k_package import (  # noqa: E402
    COUNTED_AMOUNT_COLUMN,
    COUNTED_BASIS_COLUMN,
    SCHEMA,
    TABLE,
    UNASSIGNED_TABLE,
    Me2kDataset,
    by_id,
)
from app.db.migration_safety import PROTECTED_DATABASES  # noqa: E402
from app.importer.loading import LoadState  # noqa: E402
from app.reconciliation.engine import measure_database_totals  # noqa: E402


class PublishRefused(RuntimeError):
    pass


def _exact(a: dict[str, Decimal], b: dict[str, Decimal]) -> bool:
    return all(a.get(k, Decimal(0)) == b.get(k, Decimal(0)) for k in set(a) | set(b))


def publish_one(conn: psycopg.Connection, d: Me2kDataset, approval: str, actor: str) -> str:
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
            amount_column=d.reconciled_amount_column, currency_column=d.currency_column,
            dataset_version_id=vid, import_run_id=run_id,
        )

        def per_currency(table: str, column: str) -> dict[str, Decimal]:
            cur.execute(
                sql.SQL(
                    "SELECT document_currency_code, sum({}) FROM {} "
                    "WHERE dataset_version_id = %s AND import_run_id = %s GROUP BY 1"
                ).format(sql.Identifier(column), sql.Identifier(SCHEMA, table)),
                (vid, run_id),
            )
            return {str(c): Decimal(v) for c, v in cur.fetchall() if v is not None}

        def counts(table: str) -> tuple[int, int, Decimal]:
            cur.execute(
                sql.SQL(
                    "SELECT count(*), count(*) FILTER (WHERE company_code <> %s), "
                    "coalesce(sum(order_quantity), 0) FROM {} "
                    "WHERE dataset_version_id = %s AND import_run_id = %s"
                ).format(sql.Identifier(SCHEMA, table)),
                (d.company_code, vid, run_id),
            )
            row = cur.fetchone()
            if row is None:
                raise PublishRefused(f"{table}: count query returned no row")
            n, wrong, qty = row
            return int(n), int(wrong), Decimal(qty)

        count, wrong_company, quantity = counts(TABLE)
        failures = []
        if count != d.assigned_rows or nov.record_count != d.assigned_rows:
            failures.append(f"rows {count:,} != original extract {d.assigned_rows:,}")
        if wrong_company:
            failures.append(f"{wrong_company} rows of another company")
        if not _exact(dict(nov.amounts.by_currency), dict(d.net_order_value)):
            failures.append(f"net order value {dict(nov.amounts.by_currency)} != {dict(d.net_order_value)}")
        if nov.amounts.unparseable_count or nov.amounts.absent_currency_rows:
            failures.append("NULL amount or currency present")
        for column, expected in (("value_still_to_deliver", d.value_still_to_deliver),
                                 ("value_still_to_invoice", d.value_still_to_invoice)):
            got = per_currency(TABLE, column)
            if not _exact(got, dict(expected)):
                failures.append(f"{column} {got} != {dict(expected)}")
        if quantity != d.order_quantity:
            failures.append(f"order quantity {quantity} != {d.order_quantity}")
        counted = per_currency(TABLE, COUNTED_AMOUNT_COLUMN)
        if not _exact(counted, dict(d.counted_item_net_value)):
            failures.append(f"counted item net value {counted} != {dict(d.counted_item_net_value)}")
        cur.execute(
            sql.SQL("SELECT {}, count(*) FROM {} WHERE dataset_version_id = %s "
                    "AND import_run_id = %s GROUP BY 1").format(
                sql.Identifier(COUNTED_BASIS_COLUMN), sql.Identifier(SCHEMA, TABLE)),
            (vid, run_id),
        )
        bases = {str(b): int(n) for b, n in cur.fetchall()}
        if bases != dict(d.counted_basis_rows):
            failures.append(f"counted item net value bases {bases} != {dict(d.counted_basis_rows)}")
        cur.execute(
            sql.SQL("SELECT count(vendor_code_and_name), count(supplying_plant_code_and_name) "
                    "FROM {} WHERE dataset_version_id = %s AND import_run_id = %s").format(
                sql.Identifier(SCHEMA, TABLE)),
            (vid, run_id),
        )
        split = cur.fetchone()
        if split is None or tuple(split) != (d.vendor_rows, d.supplying_plant_rows):
            failures.append(f"vendor/supplying plant split {split} != "
                            f"{(d.vendor_rows, d.supplying_plant_rows)}")
        u_count, u_wrong, u_qty = counts(UNASSIGNED_TABLE)
        if (u_count, u_wrong, u_qty) != (d.unassigned_rows, 0, d.unassigned_order_quantity):
            failures.append(
                f"unassigned rows/wrong company/quantity {(u_count, u_wrong, u_qty)} != "
                f"{(d.unassigned_rows, 0, d.unassigned_order_quantity)}"
            )
        u_value = per_currency(UNASSIGNED_TABLE, "item_net_order_value_amount")
        if not _exact(u_value, dict(d.unassigned_item_net_value)):
            failures.append(f"unassigned item net value {u_value} != {dict(d.unassigned_item_net_value)}")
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
            reason=(f"re-measured: {count:,} + {u_count:,} rows; values and quantities equal "
                    "the original extracts"),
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
