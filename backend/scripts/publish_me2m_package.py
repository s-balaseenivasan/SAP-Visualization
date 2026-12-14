"""Publish ME2M datasets, on the OWNER's explicit instruction.

    python scripts/publish_me2m_package.py --database historical_data \\
        --approval "owner 2026-12-09: '...'" ME2M_1885 ME2M_6400

Mirrors `publish_me2j_package.py`. Per dataset, in one transaction, refusing at the
first failed step: exactly one LOADED version; VALIDATING with rows per record source,
wrong-company rows, the net order value, EKPO net value and still-to-deliver /
still-to-invoice values per currency (ME2M items), order quantity, RMB and
currency-less rows, the vendor / supplying-plant split and the held cells
RE-MEASURED against the targets; the owner's approval recorded; READY_FOR_APPROVAL;
`publish_version` (no force option).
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
from app.datasets.me2m_package import (  # noqa: E402
    DATASET_BY_ID,
    SCHEMA,
    TABLE,
    Me2mDataset,
)
from app.db.migration_safety import PROTECTED_DATABASES  # noqa: E402
from app.importer.loading import LoadState  # noqa: E402


class PublishRefused(RuntimeError):
    pass


def _exact(a: dict[str, Decimal], b: dict[str, Decimal]) -> bool:
    return all(a.get(k, Decimal(0)) == b.get(k, Decimal(0)) for k in set(a) | set(b))


def publish_one(conn: psycopg.Connection, d: Me2mDataset, approval: str, actor: str) -> str:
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
        items = sql.SQL("record_source = 'me2m_item'")

        def per_currency(column: str) -> dict[str, Decimal]:
            cur.execute(
                sql.SQL(
                    "SELECT document_currency_code, sum({}) FROM {} "
                    "WHERE dataset_version_id = %s AND import_run_id = %s AND {} GROUP BY 1"
                ).format(sql.Identifier(column), sql.Identifier(SCHEMA, TABLE), items),
                (vid, run_id),
            )
            return {str(c or ""): Decimal(v) for c, v in cur.fetchall() if v is not None}

        cur.execute(
            sql.SQL(
                "SELECT record_source, count(*) FROM {} "
                "WHERE dataset_version_id = %s AND import_run_id = %s GROUP BY 1"
            ).format(sql.Identifier(SCHEMA, TABLE)),
            (vid, run_id),
        )
        by_source = {str(k): int(n) for k, n in cur.fetchall()}
        cur.execute(
            sql.SQL(
                "SELECT count(*), count(*) FILTER (WHERE company_code <> %s), "
                "coalesce(sum(order_quantity) FILTER (WHERE {items}), 0), "
                "count(vendor_code_and_name), count(supplying_plant_code_and_name), "
                "count(*) FILTER (WHERE source_document_currency_code = 'RMB'), "
                "count(*) FILTER (WHERE document_currency_code IS NULL AND {items}), "
                "coalesce(sum((SELECT count(*) FROM json_object_keys("
                "unnamed_source_fields_json::json))), 0) FROM {t} "
                "WHERE dataset_version_id = %s AND import_run_id = %s"
            ).format(items=items, t=sql.Identifier(SCHEMA, TABLE)),
            (d.company_code, vid, run_id),
        )
        row = cur.fetchone()
        if row is None:
            raise PublishRefused(f"{d.dataset_id}: count query returned no row")
        count, wrong, qty, vendors, plants, rmb, nocur, held = row
        failures = []
        if count != d.rows or by_source != dict(d.rows_by_source):
            failures.append(f"rows {count:,} {by_source} != target {dict(d.rows_by_source)}")
        if wrong:
            failures.append(f"{wrong} rows of another company")
        for column, expected in (
            (d.reconciled_amount_column, d.net_order_value),
            ("item_net_order_value_amount", d.item_net_order_value),
            ("value_still_to_deliver", d.value_still_to_deliver),
            ("value_still_to_invoice", d.value_still_to_invoice),
        ):
            got = per_currency(column)
            if not _exact(got, dict(expected)):
                failures.append(f"{column} {got} != {dict(expected)}")
        if Decimal(qty) != d.order_quantity:
            failures.append(f"order quantity {qty} != {d.order_quantity}")
        if (vendors, plants) != (d.vendor_rows, d.supplying_plant_rows):
            failures.append(f"vendor/plant split {(vendors, plants)}")
        if (rmb, nocur) != (d.rmb_rows, d.no_currency_rows):
            failures.append(f"RMB / currency-less rows {(rmb, nocur)}")
        if held != d.held_cells:
            failures.append(f"held cells {held} != {d.held_cells}")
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
            reason=f"re-measured: {count:,} rows; values and quantities equal the targets",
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
