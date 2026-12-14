"""Re-measure and publish the loaded VCUST customer list on owner approval."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.datasets import registry  # noqa: E402
from app.datasets.catalogue_store import insert_history, publish_version, set_version_state  # noqa: E402
from app.datasets.vcust_package import DATASET_ID, PACKAGE  # noqa: E402
from app.db.migration_safety import PROTECTED_DATABASES  # noqa: E402
from app.importer.loading import LoadState  # noqa: E402
from app.importer.verified_package import reconcile_table_counts  # noqa: E402
from scripts.import_vcust_package import reconcile_vcust  # noqa: E402


def publish(conn: psycopg.Connection, *, approval: str) -> str:
    if conn.info.dbname in PROTECTED_DATABASES or not approval.strip():
        raise ValueError("VCUST publication requires owner approval and an archive database")
    target = PACKAGE.tables[0].rows
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("""
            SELECT v.dataset_version_id, v.state, v.source_record_count, v.loaded_record_count,
                   v.quarantined_record_count, v.reconciled, v.checkpoint_consistent, v.import_acknowledged,
                   c.state, c.records_committed, c.acknowledged_at IS NOT NULL
              FROM sap_config.dataset_version v
              JOIN sap_config.import_run_claim c USING (import_run_id)
             WHERE v.dataset_id = %s AND v.retired_at IS NULL
             FOR UPDATE OF v
        """, (DATASET_ID,))
        rows = cur.fetchall()
        if len(rows) != 1:
            raise ValueError(f"{DATASET_ID}: expected one live dataset version, found {len(rows)}")
        version_id, state, *evidence = rows[0]
        if evidence != [target, target, 0, True, True, True, "LOADED", target, True]:
            raise ValueError(f"{DATASET_ID}: import and checkpoint must reconcile before publication")
        if state == LoadState.PUBLISHED.value:
            return version_id
        if state != LoadState.LOADED.value:
            raise ValueError(f"{DATASET_ID}: expected LOADED, found {state}")
        set_version_state(cur, version_id, LoadState.VALIDATING, actor="owner",
                          reason="Verifying VCUST report and related tables before publication")
        reconcile_table_counts(cur, PACKAGE, version_id)
        reconcile_vcust(cur, version_id)
        cur.execute("""
            UPDATE sap_config.dataset_version
               SET mapping_approved = true, quarantine_policy_approved = true, updated_at = now()
             WHERE dataset_version_id = %s AND state = 'VALIDATING'
        """, (version_id,))
        if cur.rowcount != 1:
            raise ValueError(f"{DATASET_ID}: failed to record the publication approval")
        insert_history(
            cur, version_id, "VALIDATING", "VALIDATING", "owner",
            f"Owner approval for the verified VCUST package: {approval}",
        )
        set_version_state(
            cur, version_id, LoadState.READY_FOR_APPROVAL, actor="owner",
            reason=f"Reconfirmed {target:,} VCUST list rows and all related package counts",
        )
        publish_version(cur, version_id, actor="owner", completeness=registry.get(DATASET_ID))
    return version_id


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True)
    parser.add_argument("--approval", required=True)
    args = parser.parse_args()
    with psycopg.connect(host="127.0.0.1", user="postgres", dbname=args.database) as conn:
        version_id = publish(conn, approval=args.approval)
    print(f"PUBLISHED {DATASET_ID} -> {version_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
