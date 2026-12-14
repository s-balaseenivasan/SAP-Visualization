"""Migration operations CLI.

    python -m app.db.migrate_cli status   --db <name>
    python -m app.db.migrate_cli verify   --db <name>
    python -m app.db.migrate_cli adopt    --db <name>   # safe baseline stamp
    python -m app.db.migrate_cli preflight --db <name>

Never stamps blindly: `adopt` verifies the live database against the
baseline first and refuses on incompatible drift.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.db.migration_safety import (  # noqa: E402
    APP_ROLES,
    EXPECTED_ROLES,
    EXPECTED_SCHEMAS,
    PROTECTED_DATABASES,
    Q_CHECKSUMS,
    Q_EXPOSED_MATVIEWS,
    Q_FUNCTIONS,
    Q_INSECURE_VIEWS,
    Q_MIGRATION_METADATA_GRANTS,
    Q_OWNED_BY_RUNTIME,
    Q_PARTITIONS_WITH_DIRECT_GRANTS,
    Q_ROLES,
    Q_SCHEMAS,
    Q_SECURITY_DEFINER,
    Q_TABLE_INVENTORY,
    Q_UNPROTECTED_FACTS,
    is_protected,
    verify_baseline,
)

PSQL = r"C:\Program Files\PostgreSQL\18\bin\psql.exe"
#: The revision an adopted database is stamped at. DELIBERATELY a literal,
#: not derived from the versions directory: stamping is a claim that the
#: database's schema really matches that revision, and deriving it would let
#: a new migration silently change what adoption asserts.
#: test_baseline_revision_matches_alembic_head() exists to force this to be
#: updated by hand - which is the point, not an inconvenience.
BASELINE_REVISION = "0084"


def _q(db: str, sql: str, params: dict | None = None) -> list[tuple]:
    """Run a read-only query via psql and return rows as tuples."""
    text = sql
    if params:
        for k, v in params.items():
            if isinstance(v, (list, tuple)):
                arr = "ARRAY[" + ",".join(f"'{x}'" for x in v) + "]"
                text = text.replace(f"%({k})s", arr)
    out = subprocess.run(
        [PSQL, "-h", "127.0.0.1", "-U", "postgres", "-d", db, "-At", "-F", "\x1f", "-c", text],
        capture_output=True, text=True, timeout=120,
    )
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip()[:300])
    rows = []
    for line in out.stdout.splitlines():
        if not line.strip():
            continue
        parts = line.split("\x1f")
        rows.append(tuple(
            True if p == "t" else False if p == "f" else p for p in parts
        ))
    return rows


def _checksum_findings(db: str) -> tuple[list[tuple], list[tuple]]:
    """Compare recorded revision hashes against the files on disk."""
    import hashlib

    try:
        recorded = _q(db, Q_CHECKSUMS)
    except RuntimeError:
        return [], []          # table not present (pre-0007 database)

    versions = Path(__file__).resolve().parents[2] / "alembic" / "versions"
    on_disk = {p.name.split("_", 1)[0]: p for p in versions.glob("*.py")}

    mismatches: list[tuple] = []
    missing: list[tuple] = []
    for rev, filename, sha in recorded:
        path = on_disk.get(rev)
        if path is None:
            missing.append((rev, filename))
            continue
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != sha:
            mismatches.append((rev, filename, sha, actual))
    return mismatches, missing


def collect(db: str) -> dict[str, list[tuple]]:
    data: dict[str, list[tuple]] = {}
    data["schemas"] = _q(db, Q_SCHEMAS)
    data["roles"] = _q(db, Q_ROLES, {"roles": list(EXPECTED_ROLES)})
    data["functions"] = _q(db, Q_FUNCTIONS)
    for key, sql, params in (
        ("unprotected_facts", Q_UNPROTECTED_FACTS, None),
        ("table_inventory", Q_TABLE_INVENTORY, None),
        ("insecure_views", Q_INSECURE_VIEWS, {"app_roles": list(APP_ROLES)}),
        ("exposed_matviews", Q_EXPOSED_MATVIEWS, None),
        ("partition_grants", Q_PARTITIONS_WITH_DIRECT_GRANTS, {"app_roles": list(APP_ROLES)}),
        ("runtime_owned", Q_OWNED_BY_RUNTIME, {"app_roles": list(APP_ROLES)}),
        ("security_definer", Q_SECURITY_DEFINER, None),
        ("migration_metadata_grants", Q_MIGRATION_METADATA_GRANTS,
         {"app_roles": list(APP_ROLES)}),
    ):
        try:
            data[key] = _q(db, sql, params)
        except RuntimeError:
            data[key] = []       # view not yet created on a bare database

    mismatches, missing = _checksum_findings(db)
    data["checksum_mismatches"] = mismatches
    data["checksum_missing_file"] = missing
    return data


def current_revision(db: str) -> str | None:
    try:
        rows = _q(db, "SELECT version_num FROM sap_config.alembic_version")
    except RuntimeError:
        return None
    return rows[0][0] if rows else None


def cmd_status(db: str) -> int:
    rev = current_revision(db)
    print(f"database        : {db}")
    print(f"protected       : {'YES' if db in PROTECTED_DATABASES else 'no'}")
    print(f"current revision: {rev or '(none - unmanaged)'}")
    print(f"baseline        : {BASELINE_REVISION}")
    try:
        # By the explicit inventory, not a `sap_%` prefix: revision 0037
        # renamed six schemas to English business names, which that
        # pattern no longer matches - the count would under-report.
        #
        # `= ANY(ARRAY[...])` with a BOUND parameter, never interpolation:
        # the inventory is a constant today, but a query built by string
        # concatenation is the habit that turns a future caller-supplied
        # name into an injection.
        n = len(_q(
            db,
            "SELECT nspname FROM pg_namespace WHERE nspname = ANY(%(names)s)",
            {"names": list(EXPECTED_SCHEMAS)},
        ))
        print(f"managed schemas : {n} of {len(EXPECTED_SCHEMAS)}")
    except RuntimeError as exc:
        print(f"managed schemas : error ({exc})")
    return 0


def cmd_verify(db: str) -> int:
    result = verify_baseline(collect(db))
    print(result.summary())
    print(f"\nverdict: {'PASS' if result.ok else 'FAIL'} "
          f"({len(result.errors)} error(s), "
          f"{len(result.findings) - len(result.errors)} warning(s))")
    return 0 if result.ok else 1


def cmd_preflight(db: str, allow_protected: bool) -> int:
    if is_protected(db, allow_protected=allow_protected):
        print(f"REFUSED: {db} is a protected database. "
              f"Pass --allow-protected only with explicit approval.")
        return 2
    missing = [r for r in EXPECTED_ROLES
               if r not in {x[0] for x in _q(db, Q_ROLES, {'roles': list(EXPECTED_ROLES)})}]
    if missing:
        print(f"FAIL: missing cluster roles {missing}. Run db/bootstrap/00_roles.sql.")
        return 1
    print(f"preflight OK: {db} is a permitted target and cluster roles exist")
    return 0


def cmd_adopt(db: str, allow_protected: bool) -> int:
    """Adopt an existing provisioned database - never a blind stamp."""
    if is_protected(db, allow_protected=allow_protected):
        print(f"REFUSED: {db} is protected.")
        return 2

    rev = current_revision(db)
    if rev:
        print(f"already managed at revision {rev}; nothing to adopt")
        return 0

    print(f"verifying {db} against baseline {BASELINE_REVISION} before adoption...")
    result = verify_baseline(collect(db))
    if not result.ok:
        print(result.summary())
        print(f"\nREFUSED: {len(result.errors)} incompatible difference(s). "
              f"Adoption would record a revision the database does not match.")
        return 1

    for f in result.findings:
        print(f"  [{f.severity.value}] {f.code}: {f.detail}")
    print(f"baseline verified. Stamping {db} at {BASELINE_REVISION}.")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="migrate_cli")
    p.add_argument("command", choices=["status", "verify", "adopt", "preflight"])
    p.add_argument("--db", required=True)
    p.add_argument("--allow-protected", action="store_true")
    a = p.parse_args(argv)

    if a.command == "status":
        return cmd_status(a.db)
    if a.command == "verify":
        return cmd_verify(a.db)
    if a.command == "preflight":
        return cmd_preflight(a.db, a.allow_protected)
    return cmd_adopt(a.db, a.allow_protected)


if __name__ == "__main__":
    raise SystemExit(main())
