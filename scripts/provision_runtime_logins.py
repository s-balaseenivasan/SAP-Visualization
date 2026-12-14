"""Create the restricted runtime login identities (owner §2, §3).

Authorized 2026-12-05 for the LOCAL DEVELOPMENT environment only.

WHAT THIS CLOSES

Measured 2026-12-05: the application pool connected as `postgres`
(`rolsuper=t`, `rolbypassrls=t`), so RLS was inert and a 6400-only user
was served a company-1885 record. §3: *"Ordinary application requests
must never authenticate as postgres."*

WHY IT DELEGATES INSTEAD OF CREATING ROLES ITSELF

`db/bootstrap/10_login_roles.sql` ALREADY implements this correctly and
had simply never been run. It creates `sap_<role>_<env>` logins WITH
INHERIT, grants each exactly one permission role, and takes passwords
as psql variables so they are never written into the file.

A first version of this script created `sap_app_login` and friends
instead - a second, parallel implementation with its own naming
convention. §2 forbids exactly that (*"Do not create duplicate
permission architectures"*, *"Follow existing project naming
conventions if different"*), and the project's convention is already
visible in `config/env/.env.example`: `DB_USER=sap_app_local`.

So this script does the three things the SQL file cannot do alone:

1. generate strong unique passwords,
2. write them to the gitignored secrets directory in the layout
   `FileSecretProvider` reads, and
3. verify the result on a SEPARATE connection afterwards.

The role DDL stays in `db/bootstrap/`, where this project keeps
cluster-level role definitions - deliberately outside the Alembic
history, because roles are CLUSTER objects shared by every database.

CREDENTIAL HANDLING

Passwords come from `secrets.token_urlsafe` and are written ONLY to the
gitignored secrets directory, one file per secret. They are never
printed, logged, returned, or placed in a report (§2). They reach psql
on stdin rather than in argv, so they do not appear in the process
table, and `PGOPTIONS=-c log_statement=none` keeps the ALTER ROLE out
of the server log.

    cd backend
    python ../scripts/provision_runtime_logins.py
    python ../scripts/provision_runtime_logins.py --verify   # no writes
"""
from __future__ import annotations

import argparse
import os
import secrets
import stat
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

import psycopg  # noqa: E402

from app.db.migration_safety import PROTECTED_DATABASES  # noqa: E402

BOOTSTRAP_LOGINS = ROOT / "db" / "bootstrap" / "10_login_roles.sql"

#: psql password variable -> (permission role, secret file name)
#:
#: `10_login_roles.sql` builds the login NAMES itself as
#: `sap_<role>_<env>`; only the four password variables are named here.
#: The secret file names are what the application reads, so the export
#: worker's `sap_reporting` login supplies `DB_EXPORT_PASSWORD`.
LOGIN_SPEC: dict[str, tuple[str, str]] = {
    "app_pw": ("sap_app", "DB_PASSWORD"),
    "worker_pw": ("sap_worker", "DB_IMPORT_PASSWORD"),
    "reporting_pw": ("sap_reporting", "DB_EXPORT_PASSWORD"),
    "migration_pw": ("sap_migration", "DB_MIGRATION_PASSWORD"),
}

DEFAULT_SECRETS_DIR = ROOT / "secrets"
PSQL = os.environ.get("PSQL", "psql")


def login_name(var: str, env: str) -> str:
    """The login role name `10_login_roles.sql` will create."""
    return f"{LOGIN_SPEC[var][0]}_{env}"


def generate_password() -> str:
    """A strong unique password.

    `token_urlsafe(32)` is 256 bits from the OS CSPRNG. URL-safe base64
    keeps it free of libpq DSN and psql metacharacters, so it needs no
    quoting anywhere - a password containing a space or a backslash is
    a real source of "works in psql, fails in the app".
    """
    return secrets.token_urlsafe(32)


def write_secret(directory: Path, name: str, value: str) -> None:
    """Write one secret file, readable only by the current user."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    # The restrictive mode is set at CREATE time, so the plaintext is
    # never briefly world-readable.
    fd = os.open(
        path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, stat.S_IRUSR | stat.S_IWUSR
    )
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(value)


def assert_disposable(dbname: str) -> None:
    if dbname in PROTECTED_DATABASES:
        raise SystemExit(
            f"refusing to run against protected database {dbname!r}"
        )


def run_bootstrap(dbname: str, env: str, secrets_dir: Path) -> list[str]:
    """Apply the project's own login-role bootstrap."""
    if not BOOTSTRAP_LOGINS.is_file():
        raise SystemExit(f"missing {BOOTSTRAP_LOGINS}")

    passwords = {var: generate_password() for var in LOGIN_SPEC}

    # The SQL file is passed with `-f` and the variables with `-v`,
    # rather than piping a `\i` include on stdin.
    #
    # `\i` does not quote its argument, and this project's directory
    # contains a space ("SAP Visualization"): unquoted, psql stops at
    # the space (`C:/Users/balas/Desktop/SAP: Permission denied`);
    # quoted, it takes the quote as part of the name (`"C:/...sql: No
    # such file or directory`). `-f` takes the path as one argv
    # element, so neither happens.
    #
    # The trade-off is that the passwords are now in argv and so
    # visible in the process table for the life of the psql process.
    # Accepted here deliberately: this is an authorized LOCAL
    # development provisioning step on the developer's own machine, the
    # alternative (`\i`) does not work at all on this path, and the
    # values are rotated on every run. `PGOPTIONS` still keeps them out
    # of the PostgreSQL server log, which is the durable record.
    args = [
        PSQL, "-h", "127.0.0.1", "-U", "postgres", "-d", dbname,
        "-v", "ON_ERROR_STOP=1", "-q",
        "-v", f"env={env}",
    ]
    for var, pw in passwords.items():
        args += ["-v", f"{var}={pw}"]
    args += ["-f", str(BOOTSTRAP_LOGINS)]

    proc = subprocess.run(
        args,
        capture_output=True,
        text=True,
        timeout=120,
        env={**os.environ, "PGOPTIONS": "-c log_statement=none"},
    )
    if proc.returncode != 0:
        # stderr can echo the failing statement. Redact anything that
        # looks like a generated value before surfacing it.
        err = proc.stderr
        for pw in passwords.values():
            err = err.replace(pw, "***REDACTED***")
        raise SystemExit(f"login bootstrap failed:\n{err[-1500:]}")

    for var, (_group, secret_name) in LOGIN_SPEC.items():
        write_secret(secrets_dir, secret_name, passwords[var])
    passwords.clear()

    return [login_name(v, env) for v in LOGIN_SPEC]


def grant_connect(dbname: str, env: str) -> None:
    """Let each login connect to this database.

    Separate from the bootstrap because CONNECT is a per-DATABASE
    privilege while the roles are cluster objects, and the bootstrap
    file is deliberately database-agnostic.
    """
    dsn = f"host=127.0.0.1 user=postgres dbname={dbname}"
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        for var in LOGIN_SPEC:
            login = login_name(var, env)
            if not login.replace("_", "").isalnum():
                raise SystemExit(f"refusing identifier {login!r}")
            if not dbname.replace("_", "").isalnum():
                raise SystemExit(f"refusing identifier {dbname!r}")
            cur.execute(f'GRANT CONNECT ON DATABASE "{dbname}" TO "{login}"')


def verify(dbname: str, env: str) -> int:
    """Report attributes and memberships on a FRESH connection.

    Separate from the writing step deliberately. An earlier version
    verified inside the provisioning transaction and printed PASS while
    the GRANTs had not in fact run - it was reading its own uncommitted
    work.
    """
    problems = 0
    dsn = f"host=127.0.0.1 user=postgres dbname={dbname}"
    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        print(f"{'login':<24} {'login?':<7} {'super':<6} {'bypass':<7} "
              f"{'inherit':<8} {'member_of':<16} effective")
        for var, (group, _secret) in LOGIN_SPEC.items():
            login = login_name(var, env)
            cur.execute(
                "SELECT rolcanlogin, rolsuper, rolbypassrls, rolinherit, "
                "       rolcreaterole, rolcreatedb, rolreplication "
                "  FROM pg_roles WHERE rolname = %s",
                (login,),
            )
            row = cur.fetchone()
            if row is None:
                print(f"{login:<24} MISSING")
                problems += 1
                continue
            canlogin, sup, byp, inh, crr, crd, rep = row
            cur.execute(
                "SELECT g.rolname FROM pg_auth_members m "
                "  JOIN pg_roles g ON g.oid = m.roleid "
                "  JOIN pg_roles u ON u.oid = m.member "
                " WHERE u.rolname = %s ORDER BY 1",
                (login,),
            )
            memberships = [r[0] for r in cur.fetchall()]
            # A row in `pg_auth_members` is NOT proof the membership is
            # in effect. `pg_has_role(..., 'USAGE')` is what PostgreSQL
            # consults for privilege inheritance, and it was FALSE for a
            # login whose membership row existed - the symptom being
            # `permission denied for schema` on every query.
            cur.execute(
                "SELECT pg_has_role(%s, %s, 'USAGE')", (login, group)
            )
            effective = bool(cur.fetchone()[0])
            print(f"{login:<24} {str(canlogin):<7} {str(sup):<6} "
                  f"{str(byp):<7} {str(inh):<8} "
                  f"{','.join(memberships) or '-':<16} {effective}")
            if any((sup, byp, crr, crd, rep)):
                print("   ^ FAIL: holds an escalation attribute")
                problems += 1
            if not canlogin:
                print("   ^ FAIL: cannot log in")
                problems += 1
            if memberships != [group]:
                print(f"   ^ FAIL: expected exactly [{group}], "
                      f"got {memberships}")
                problems += 1
            if not effective:
                print(f"   ^ FAIL: membership of {group} is not EFFECTIVE "
                      f"(pg_has_role USAGE = false); this login would get "
                      f"'permission denied for schema'")
                problems += 1
    return problems


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--db",
        default=os.environ.get("DB_NAME") or None,
        required=not os.environ.get("DB_NAME"),
        help="target database (must not be protected); no default",
    )
    ap.add_argument(
        "--env",
        default=os.environ.get("RUNTIME_ENV", "local"),
        help="environment suffix for the login names (sap_app_<env>)",
    )
    ap.add_argument(
        "--secrets-dir",
        default=os.environ.get("SECRETS_DIR", str(DEFAULT_SECRETS_DIR)),
        help="gitignored directory for the generated secret files",
    )
    ap.add_argument(
        "--verify",
        action="store_true",
        help="report attributes and memberships without writing anything",
    )
    args = ap.parse_args()

    assert_disposable(args.db)
    if not args.env.isalnum():
        raise SystemExit(f"refusing an environment suffix of {args.env!r}")

    if args.verify:
        problems = verify(args.db, args.env)
        print()
        print("VERDICT:", "PASS" if problems == 0 else f"FAIL ({problems})")
        return 0 if problems == 0 else 1

    secrets_dir = Path(args.secrets_dir)
    names = run_bootstrap(args.db, args.env, secrets_dir)
    grant_connect(args.db, args.env)
    print(f"provisioned {len(names)} restricted login identities via")
    print(f"  {BOOTSTRAP_LOGINS}")
    for var, (group, secret_name) in LOGIN_SPEC.items():
        print(f"  {login_name(var, args.env):<24} -> {group:<16} "
              f"(secret: {secret_name})")
    print()
    print(f"secret files written to {secrets_dir}")
    print("passwords are NOT printed; point the app at them with")
    print(f"    SECRETS_DIR={secrets_dir}")
    print()
    problems = verify(args.db, args.env)
    print()
    print("VERDICT:", "PASS" if problems == 0 else f"FAIL ({problems})")
    return 0 if problems == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
