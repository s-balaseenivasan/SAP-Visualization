"""Automated PostgreSQL backup and archive verification for SAP Historical Data Platform.

Creates a consistent custom-format `pg_dump`, verifies archive readability with
`pg_restore --exit-on-error`, writes a SHA-256 manifest, and prunes old backups
beyond `--keep`. Never logs credentials or mutates the source database.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

DEFAULT_RETENTION = 7


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _run(cmd: list[str], *, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        env=env,
        check=True,
        text=True,
        capture_output=True,
    )


def prune_old_backups(backup_root: Path, *, prefix: str, keep: int) -> list[Path]:
    """Remove oldest timestamped backup directories beyond `keep`."""
    if keep < 1 or not backup_root.is_dir():
        return []
    candidates = sorted(
        (
            p for p in backup_root.iterdir()
            if p.is_dir() and p.name.startswith(f"{prefix}_") and (p / "backup-manifest.json").is_file()
        ),
        key=lambda p: p.name,
        reverse=True,
    )
    removed: list[Path] = []
    for stale in candidates[keep:]:
        shutil.rmtree(stale)
        removed.append(stale)
    return removed


def create_backup(
    *,
    host: str,
    port: int,
    user: str,
    database: str,
    output_dir: Path,
    schema_only: bool = False,
    keep: int = DEFAULT_RETENTION,
) -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    stage = output_dir / f"{database}_{stamp}"
    stage.mkdir(parents=True, exist_ok=False)

    dump_path = stage / f"{database}.dump"
    toc_path = stage / "database-toc.txt"
    manifest_path = stage / "backup-manifest.json"
    sums_path = stage / "SHA256SUMS.txt"

    env = dict(os.environ)
    dump_cmd = [
        "pg_dump",
        "-h", host,
        "-p", str(port),
        "-U", user,
        "--dbname", database,
        "--format=custom",
        "--compress=3",
        "--no-owner" if schema_only else "--blobs",
        "--file", str(dump_path),
    ]
    if schema_only:
        dump_cmd.append("--schema-only")
    _run(dump_cmd, env=env)

    # Verify archive TOC and full pg_restore readback to OS null device.
    toc = _run(["pg_restore", "--list", str(dump_path)], env=env).stdout
    toc_path.write_text(toc, encoding="utf-8")
    _run(["pg_restore", "--exit-on-error", "--file", os.devnull, str(dump_path)], env=env)

    alembic_rev: str | None = None
    try:
        rev_res = _run(
            [
                "psql", "-h", host, "-p", str(port), "-U", user, "-d", database,
                "-At", "-c", "SELECT version_num FROM sap_config.alembic_version LIMIT 1",
            ],
            env=env,
        )
        alembic_rev = rev_res.stdout.strip() or None
    except subprocess.CalledProcessError:
        alembic_rev = None

    dump_hash = _sha256_file(dump_path)
    toc_hash = _sha256_file(toc_path)
    manifest = {
        "database": database,
        "created_at_utc": stamp,
        "schema_only": schema_only,
        "alembic_revision": alembic_rev,
        "verified_readback": True,
        "artifacts": {
            dump_path.name: {"size_bytes": dump_path.stat().st_size, "sha256": dump_hash},
            toc_path.name: {"size_bytes": toc_path.stat().st_size, "sha256": toc_hash},
        },
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    manifest_hash = _sha256_file(manifest_path)
    sums_path.write_text(
        f"{dump_hash}  {dump_path.name}\n"
        f"{toc_hash}  {toc_path.name}\n"
        f"{manifest_hash}  {manifest_path.name}\n",
        encoding="utf-8",
    )

    prune_old_backups(output_dir, prefix=database, keep=keep)
    return stage


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=os.environ.get("DB_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("DB_PORT", "5432")))
    parser.add_argument("--user", default=os.environ.get("PGUSER", "postgres"))
    parser.add_argument("--database", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--schema-only", action="store_true")
    parser.add_argument("--keep", type=int, default=DEFAULT_RETENTION)
    args = parser.parse_args(argv)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    stage = create_backup(
        host=args.host,
        port=args.port,
        user=args.user,
        database=args.database,
        output_dir=args.output_dir,
        schema_only=args.schema_only,
        keep=args.keep,
    )
    print(f"Backup created and verified: {stage}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
