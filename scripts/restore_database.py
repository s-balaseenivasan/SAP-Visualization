"""Verified PostgreSQL restore utility for SAP Historical Data Platform.

Refuses protected databases (`historical_data`, `sap_bench`, `postgres`,
`template0`, `template1`) by default, verifies SHA-256 checksums before restore,
restores into the target database, and validates the restored Alembic revision.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

PROTECTED_DATABASES = frozenset({
    "historical_data",
    "sap_bench",
    "postgres",
    "template0",
    "template1",
})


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


def restore_backup(
    *,
    backup_dir: Path,
    host: str,
    port: int,
    user: str,
    target_db: str,
    recreate_target: bool = False,
) -> dict[str, object]:
    if target_db in PROTECTED_DATABASES:
        raise RuntimeError(
            f"Refusing to restore into protected database {target_db!r}."
        )
    manifest_path = backup_dir / "backup-manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Missing manifest: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    source_db = str(manifest["database"])
    dump_name = f"{source_db}.dump"
    dump_path = backup_dir / dump_name
    if not dump_path.is_file():
        raise FileNotFoundError(f"Missing dump archive: {dump_path}")

    expected_sha = manifest["artifacts"][dump_name]["sha256"]
    actual_sha = _sha256_file(dump_path)
    if actual_sha != expected_sha:
        raise RuntimeError(
            f"Checksum mismatch for {dump_path}: expected {expected_sha}, got {actual_sha}"
        )

    env = dict(os.environ)
    if recreate_target:
        _run(
            [
                "psql", "-h", host, "-p", str(port), "-U", user, "-d", "postgres",
                "-c", f'DROP DATABASE IF EXISTS "{target_db}"',
            ],
            env=env,
        )
        _run(
            [
                "psql", "-h", host, "-p", str(port), "-U", user, "-d", "postgres",
                "-c", f'CREATE DATABASE "{target_db}" TEMPLATE template0 ENCODING \'UTF8\'',
            ],
            env=env,
        )

    _run(
        [
            "pg_restore",
            "-h", host,
            "-p", str(port),
            "-U", user,
            "--dbname", target_db,
            "--exit-on-error",
            str(dump_path),
        ],
        env=env,
    )

    rev_res = _run(
        [
            "psql", "-h", host, "-p", str(port), "-U", user, "-d", target_db,
            "-At", "-c", "SELECT version_num FROM sap_config.alembic_version LIMIT 1",
        ],
        env=env,
    )
    restored_rev = rev_res.stdout.strip() or None
    expected_rev = manifest.get("alembic_revision")
    if expected_rev and restored_rev != expected_rev:
        raise RuntimeError(
            f"Restored revision {restored_rev!r} != manifest {expected_rev!r}"
        )

    return {
        "target_db": target_db,
        "source_db": source_db,
        "restored_revision": restored_rev,
        "checksum_verified": True,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backup-dir", type=Path, required=True)
    parser.add_argument("--host", default=os.environ.get("DB_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("DB_PORT", "5432")))
    parser.add_argument("--user", default=os.environ.get("PGUSER", "postgres"))
    parser.add_argument("--target-db", required=True)
    parser.add_argument("--recreate-target", action="store_true")
    args = parser.parse_args(argv)

    result = restore_backup(
        backup_dir=args.backup_dir,
        host=args.host,
        port=args.port,
        user=args.user,
        target_db=args.target_db,
        recreate_target=args.recreate_target,
    )
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
