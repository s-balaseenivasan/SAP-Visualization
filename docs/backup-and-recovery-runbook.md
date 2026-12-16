# Backup and Recovery Runbook

## Automated Backup Procedure
Run `scripts/backup_database.py` on a scheduled basis (for example via Windows Task Scheduler or cron) writing to dedicated backup storage outside the OS drive when backing up the 161 GB `historical_data` database:

```bash
python scripts/backup_database.py \
  --database historical_data \
  --output-dir D:\pg-backups\sap-archive \
  --keep 14
```

What `backup_database.py` guarantees:
1. Custom-format compressed `pg_dump` (`--format=custom --compress=3`).
2. `pg_restore --list` TOC capture (`database-toc.txt`).
3. Full `pg_restore --exit-on-error` archive readback validation.
4. SHA-256 manifest (`backup-manifest.json`, `SHA256SUMS.txt`).
5. Automatic retention pruning (`--keep`, default 7 snapshots).

## Recovery Verification Procedure
Never restore directly over `historical_data` or `sap_bench`. Restore first into an isolated verification database:

```bash
python scripts/restore_database.py \
  --backup-dir D:\pg-backups\sap-archive\historical_data_<timestamp> \
  --target-db sap_restore_verify \
  --recreate-target
```

`restore_database.py` refuses protected database targets (`historical_data`, `sap_bench`, `postgres`, `template0`, `template1`), verifies the SHA-256 digest of the `.dump` archive prior to restore, runs `pg_restore --exit-on-error`, and confirms `sap_config.alembic_version` matches the manifest.

## Point-in-Time Recovery (PITR) Guidance
For production hosting, enable PostgreSQL WAL archiving (`wal_level = replica`, `archive_mode = on`, `archive_command` or `pgBackRest`) alongside nightly `pg_dump` snapshots so RPO can be bounded to minutes rather than 24 hours.
