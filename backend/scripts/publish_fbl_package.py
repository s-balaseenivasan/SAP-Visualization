"""Publish cleared FBL package datasets, on the OWNER's explicit instruction.

    python scripts/publish_fbl_package.py --database historical_data \\
        --approval "owner 2026-12-09: 'publish data'" FBL5N_1885 ...

Per dataset, in one transaction, and refusing at the first failed step:

1. Exactly one LOADED version must exist; anything else is refused.
2. VALIDATING. Rows, local totals and document totals are RE-MEASURED in
   the database, scoped to that version, against the verifier's exact
   figures. Any difference refuses.
3. The two owner gates (mapping, quarantine policy) are recorded as
   approved, with the owner's words in the append-only history. They are
   owner decisions, so the script never sets them without `--approval`.
4. READY_FOR_APPROVAL, then `catalogue_store.publish_version`, which runs
   the nine publication checks and has no force option.
"""
from __future__ import annotations

import argparse
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg  # noqa: E402

from app.datasets import registry  # noqa: E402
from app.datasets.catalogue_store import (  # noqa: E402
    insert_history,
    publish_version,
    set_version_state,
)
from app.datasets.fbl_package_sources import FblPackageDataset, by_id  # noqa: E402
from app.datasets.fbl_tables import SCHEMA, TABLE_OF_TCODE  # noqa: E402
from app.db.migration_safety import PROTECTED_DATABASES  # noqa: E402
from app.importer.loading import LoadState  # noqa: E402
from app.reconciliation.engine import measure_database_totals  # noqa: E402


class PublishRefused(RuntimeError):
    pass


def _exact(a: dict[str, Decimal], b: dict[str, Decimal]) -> bool:
    return all(a.get(k, Decimal(0)) == b.get(k, Decimal(0)) for k in set(a) | set(b))


def publish_one(conn: psycopg.Connection, d: FblPackageDataset, approval: str, actor: str) -> str:
    table = TABLE_OF_TCODE[d.t_code]
    with conn.cursor() as cur:
        cur.execute(
            "SELECT dataset_version_id, state FROM sap_config.dataset_version "
            "WHERE dataset_id = %s ORDER BY dataset_version_id",
            (d.dataset_id,),
        )
        rows = cur.fetchall()
        loaded = [r[0] for r in rows if r[1] == LoadState.LOADED.value]
        if len(rows) != 1 or len(loaded) != 1:
            raise PublishRefused(f"{d.dataset_id}: expected one LOADED version, found {rows}")
        vid = loaded[0]
        cur.execute(
            "SELECT import_run_id FROM sap_config.dataset_version WHERE dataset_version_id = %s",
            (vid,),
        )
        run_id = cur.fetchone()[0]

        set_version_state(cur, vid, LoadState.VALIDATING, actor=actor,
                          reason="re-measuring before publication")
        local = measure_database_totals(
            cur, schema=SCHEMA, table=table,
            amount_column=d.local_amount_column, currency_column=d.local_currency_column,
            dataset_version_id=vid, import_run_id=run_id,
        )
        document = measure_database_totals(
            cur, schema=SCHEMA, table=table,
            amount_column=d.document_amount_column, currency_column=d.document_currency_column,
            dataset_version_id=vid, import_run_id=run_id,
        )
        failures = []
        if local.record_count != d.rows:
            failures.append(f"rows {local.record_count:,} != verifier {d.rows:,}")
        if not _exact(dict(local.amounts.by_currency), dict(d.local_totals)):
            failures.append(f"local totals {dict(local.amounts.by_currency)} != {dict(d.local_totals)}")
        if not _exact(dict(document.amounts.by_currency), dict(d.document_totals)):
            failures.append("document totals differ from the verifier")
        if local.amounts.unparseable_count or local.amounts.absent_currency_rows:
            failures.append("NULL amount or currency present")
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
        set_version_state(cur, vid, LoadState.READY_FOR_APPROVAL, actor=actor,
                          reason=f"re-measured: {local.record_count:,} rows, totals equal the verifier")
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
