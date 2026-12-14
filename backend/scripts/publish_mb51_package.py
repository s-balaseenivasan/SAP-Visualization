"""Re-measure and publish a loaded MB51 dataset on the owner's approval."""
from __future__ import annotations

import argparse
import sys
from decimal import Decimal
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.datasets import registry  # noqa: E402
from app.datasets.catalogue_store import insert_history, publish_version, set_version_state  # noqa: E402
from app.datasets.material_document_sources import (  # noqa: E402
    MATERIAL_DOCUMENT_DATASETS,
    RESTORED_FROM_SAP_EXPORT,
    MaterialDocumentDataset,
)
from app.db.migration_safety import PROTECTED_DATABASES  # noqa: E402
from app.importer.loading import LoadState  # noqa: E402

_EXPECTED_QUANTITY = {"1885": Decimal("33669.607"), "6400": Decimal("60179750.873")}


def publish_one(
    conn: psycopg.Connection, dataset: MaterialDocumentDataset, *, approval: str, actor: str,
) -> str:
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("""
            SELECT v.dataset_version_id, v.state, v.import_run_id,
                   v.source_record_count, v.loaded_record_count, v.quarantined_record_count,
                   v.reconciled, v.checkpoint_consistent, v.import_acknowledged,
                   c.state, c.records_committed, c.acknowledged_at IS NOT NULL
              FROM sap_config.dataset_version v
              JOIN sap_config.import_run_claim c USING (import_run_id)
             WHERE v.dataset_id = %s AND v.retired_at IS NULL
             FOR UPDATE OF v
        """, (dataset.dataset_id,))
        versions = cur.fetchall()
        if len(versions) != 1:
            raise ValueError(f"{dataset.dataset_id}: expected one live version, found {len(versions)}")
        version_id, state, run_id, *evidence = versions[0]
        target = dataset.measured_rows
        if evidence != [target, target, 0, True, True, True, "LOADED", target, True]:
            raise ValueError(f"{dataset.dataset_id}: import and checkpoint must be reconciled ({state})")
        if state == LoadState.PUBLISHED.value:
            return version_id
        if state != LoadState.LOADED.value:
            raise ValueError(f"{dataset.dataset_id}: expected LOADED, found {state}")

        set_version_state(
            cur, version_id, LoadState.VALIDATING, actor=actor,
            reason="re-measuring MB51 before publication",
        )
        cur.execute("""
            SELECT local_currency_code, count(*), sum(amount_local_currency), sum(quantity),
                   count(*) FILTER (WHERE document_date_quarantined),
                   count(document_date_repair_reason),
                   count(*) FILTER (WHERE row_restoration_reason = %s),
                   count(sign_normalization_reason),
                   count(*) FILTER (WHERE company_code <> %s OR dataset_id <> %s
                                    OR t_code <> 'MB51' OR source_system <> %s)
              FROM materials_management.mb51
             WHERE dataset_version_id = %s AND import_run_id = %s
             GROUP BY local_currency_code
        """, (
            RESTORED_FROM_SAP_EXPORT, dataset.company_code, dataset.dataset_id,
            dataset.source_system, version_id, run_id,
        ))
        rows = cur.fetchall()
        amounts = {row[0]: row[2] for row in rows}
        is_6400 = dataset.company_code == "6400"
        checks = {
            "row count": sum(row[1] for row in rows) == target,
            "local currency totals": amounts == dataset.expected_amounts["amount_local_currency"][1],
            "quantity": sum(row[3] or 0 for row in rows) == _EXPECTED_QUANTITY[dataset.company_code],
            "quarantined dates": sum(row[4] for row in rows) == (3 if is_6400 else 0),
            "repaired dates": sum(row[5] for row in rows) == (109 if is_6400 else 0),
            "restored rows": sum(row[6] for row in rows) == len(dataset.restored),
            "sign normalization": sum(row[7] for row in rows) == (0 if is_6400 else 10_291),
            "dataset scope": sum(row[8] for row in rows) == 0,
        }
        failed = [name for name, passed in checks.items() if not passed]
        if failed:
            raise ValueError(f"{dataset.dataset_id}: publication checks failed: {', '.join(failed)}")

        cur.execute("""
            UPDATE sap_config.dataset_version
               SET mapping_approved = true, quarantine_policy_approved = true, updated_at = now()
             WHERE dataset_version_id = %s AND state = 'VALIDATING'
        """, (version_id,))
        if cur.rowcount != 1:
            raise ValueError(f"{dataset.dataset_id}: could not record approval for {version_id}")
        insert_history(
            cur, version_id, LoadState.VALIDATING.value, LoadState.VALIDATING.value, actor,
            f"Owner approval to publish MB51 with the approved mapping and date policy: {approval}",
        )
        set_version_state(
            cur, version_id, LoadState.READY_FOR_APPROVAL, actor=actor,
            reason=f"Re-measured {target:,} rows, currency totals, quantity and source evidence",
        )
        publish_version(cur, version_id, actor=actor, completeness=registry.get(dataset.dataset_id))
    return version_id


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset_ids", nargs="+", choices=MATERIAL_DOCUMENT_DATASETS)
    parser.add_argument("--database", required=True)
    parser.add_argument("--approval", required=True, help="quote the owner's request to publish")
    parser.add_argument("--actor", default="owner")
    args = parser.parse_args()
    if args.database in PROTECTED_DATABASES:
        parser.error(f"protected database {args.database}")
    if not args.approval.strip():
        parser.error("owner approval must be provided")
    with psycopg.connect(host="127.0.0.1", user="postgres", dbname=args.database) as conn:
        for dataset_id in args.dataset_ids:
            dataset = MATERIAL_DOCUMENT_DATASETS[dataset_id]
            try:
                version_id = publish_one(conn, dataset, approval=args.approval, actor=args.actor)
            except ValueError as exc:
                print(f"REFUSED {dataset_id}: {exc}")
                return 1
            print(f"PUBLISHED {dataset_id} -> {version_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
