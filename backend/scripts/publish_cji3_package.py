"""Publish reconciled CJI3 scopes on owner approval."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from time import sleep

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.datasets import registry  # noqa: E402
from app.datasets.catalogue_store import insert_history, publish_version, set_version_state  # noqa: E402
from app.datasets.cji3_sources import CJI3_DATASETS  # noqa: E402
from app.datasets.controlling_sources import ControllingDataset  # noqa: E402
from app.db.migration_safety import PROTECTED_DATABASES  # noqa: E402
from app.importer.cji3_package_import import ImportClaim, _manifest, _reconcile  # noqa: E402
from app.importer.loading import LoadState  # noqa: E402


def _wait_for_load(conn: psycopg.Connection, dataset_id: str) -> None:
    while True:
        with conn.transaction():
            row = conn.execute("""
                SELECT v.state, c.records_committed, c.lease_expires_at > now()
                FROM sap_config.dataset_version v
                JOIN sap_config.import_run_claim c USING (import_run_id)
                WHERE v.dataset_id=%s AND v.retired_at IS NULL
            """, (dataset_id,)).fetchone()
        if row is None:
            raise ValueError(f"{dataset_id}: no live import exists")
        state, records, live = row
        if state in ("LOADED", "PUBLISHED"):
            return
        if state != "IMPORTING" or not live:
            raise ValueError(f"{dataset_id}: import claim is no longer active ({state}, {records:,} committed)")
        print(f"{dataset_id}: waiting for reconciliation ({records:,} committed)", flush=True)
        sleep(30)


def publish(
    conn: psycopg.Connection, dataset: ControllingDataset, package: Path, *, approval: str,
) -> str:
    if conn.info.dbname in PROTECTED_DATABASES or not approval.strip():
        raise ValueError("CJI3 publication requires owner approval and an archive database")
    target = dataset.measured_rows
    files = _manifest(package, dataset)
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("""
            SELECT v.dataset_version_id, v.state, v.import_run_id, c.fencing_token,
                   v.source_record_count, v.loaded_record_count, v.quarantined_record_count,
                   v.reconciled, v.checkpoint_consistent, v.import_acknowledged,
                   c.state, c.records_committed, c.acknowledged_at IS NOT NULL
              FROM sap_config.dataset_version v
              JOIN sap_config.import_run_claim c USING (import_run_id)
             WHERE v.dataset_id = %s AND v.retired_at IS NULL
             FOR UPDATE OF v
        """, (dataset.dataset_id,))
        rows = cur.fetchall()
        if len(rows) != 1:
            raise ValueError(f"{dataset.dataset_id}: expected one live version, found {len(rows)}")
        version_id, state, run_id, token, *evidence = rows[0]
        if evidence != [target, target, 0, True, True, True, "LOADED", target, True]:
            raise ValueError(f"{dataset.dataset_id}: load and checkpoint must reconcile before publication")
        if state == LoadState.PUBLISHED.value:
            return version_id
        if state != LoadState.LOADED.value:
            raise ValueError(f"{dataset.dataset_id}: expected LOADED, found {state}")
        set_version_state(cur, version_id, LoadState.VALIDATING, actor="owner",
                          reason="Re-measuring CJI3 line items before publication")
        _reconcile(cur, dataset, ImportClaim(run_id, version_id, token, target), files)
        cur.execute("""
            SELECT count(*)
            FROM project_system.cji3
            WHERE dataset_version_id = %s
              AND fiscal_year <> extract(year FROM posting_date) +
                  CASE WHEN posting_date >= DATE '2017-10-01'
                         AND extract(month FROM posting_date) >= 10 THEN 1 ELSE 0 END
        """, (version_id,))
        if cur.fetchone() != (0,):
            raise ValueError(f"{dataset.dataset_id}: stored fiscal years fail the documented fiscal profile")
        if dataset.company_code == "6400":
            cur.execute("""
                SELECT evidence_type, count(*) FROM project_system.cji3_import_evidence
                WHERE dataset_version_id = %s GROUP BY 1
            """, (version_id,))
            if dict(cur.fetchall()) != {"tab_shift_cell": 6229, "document_date_review": 46}:
                raise ValueError("CJI3 repair evidence is incomplete")
        cur.execute("""
            UPDATE sap_config.dataset_version
               SET mapping_approved = true, quarantine_policy_approved = true, updated_at = now()
             WHERE dataset_version_id = %s AND state = 'VALIDATING'
        """, (version_id,))
        if cur.rowcount != 1:
            raise ValueError(f"{dataset.dataset_id}: failed to record the publication approval")
        insert_history(cur, version_id, "VALIDATING", "VALIDATING", "owner",
                       f"Owner approval to publish the reconciled CJI3 package: {approval}")
        set_version_state(
            cur, version_id, LoadState.READY_FOR_APPROVAL, actor="owner",
            reason="Verified CJI3 line items, project selection scope, currency totals and stored fiscal years",
        )
        publish_version(cur, version_id, actor="owner", completeness=registry.get(dataset.dataset_id))
    return version_id


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset_ids", nargs="+", choices=CJI3_DATASETS)
    parser.add_argument("--database", required=True)
    parser.add_argument("--approval", required=True)
    parser.add_argument("--wait", action="store_true", help="Wait for a live import to finish")
    parser.add_argument("--package", type=Path, default=Path(__file__).resolve().parents[2] / "Data" / "CJI3")
    args = parser.parse_args()
    if args.database in PROTECTED_DATABASES or not args.approval.strip():
        parser.error("CJI3 publication requires owner approval and an archive database")
    with psycopg.connect(host="127.0.0.1", user="postgres", dbname=args.database,
                        application_name="cji3-publish") as conn:
        for dataset_id in args.dataset_ids:
            if args.wait:
                _wait_for_load(conn, dataset_id)
            version_id = publish(conn, CJI3_DATASETS[dataset_id], args.package, approval=args.approval)
            print(f"PUBLISHED {dataset_id} -> {version_id}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
