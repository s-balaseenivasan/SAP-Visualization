@echo off
setlocal EnableExtensions

rem ==========================================================================
rem SAP Historical Data Platform - Complete Server Setup Script (Windows)
rem ==========================================================================
rem Automates:
rem   1. Prerequisite checks (Python >= 3.12, Node.js/npm, PostgreSQL 18, tar)
rem   2. Backend virtual environment + pinned dependencies (requirements.lock.txt + pyproject.toml)
rem   3. Frontend React/Vite production build + verification (build_and_verify_stack.py)
rem   4. Extraction of historical_data\Attachments.tar to ARCHIVE_DATA_ROOT (with SHA-256 check)
rem   5. Secret file generation in SECRETS_DIR (DB_PASSWORD, DB_IMPORT_PASSWORD, DB_EXPORT_PASSWORD, DB_MIGRATION_PASSWORD)
rem   6. PostgreSQL cluster role bootstrap (db/bootstrap/00_roles.sql & 10_login_roles.sql)
rem   7. Database creation + restore from historical_data\historical_data.dump (or fresh Alembic upgrade)
rem   8. Least-privilege CONNECT grants, per-login apply_role_guards(), and v_security_posture check
rem   9. Generation & startup validation of config\env\.env.<APP_ENV>
rem  10. Initial ADMINISTRATOR account check / creation
rem
rem Optional flags / environment overrides:
rem   SAP_NONINTERACTIVE=1   Use defaults/env vars without prompting (requires PGPASSWORD if DB setup needed)
rem   SAP_SKIP_CHECKSUMS=1   Skip SHA-256 verification of large backup files
rem   --extract-helper PATH  Extract embedded Python helper to PATH and exit (syntax check only)
rem ==========================================================================

set "ROOT_DIR=%~dp0"
if "%ROOT_DIR:~-1%"=="\" set "ROOT_DIR=%ROOT_DIR:~0,-1%"
set "BAT_SELF=%~f0"

if /I "%~1"=="--extract-helper" (
    if "%~2"=="" (
        echo ERROR: --extract-helper requires an output path.
        exit /b 2
    )
    set "HELPER_PY=%~2"
    python -c "import os, pathlib; marker='# --- PYTHON_' + 'HELPER_START ---'; txt=pathlib.Path(os.environ['BAT_SELF']).read_text(encoding='utf-8'); pathlib.Path(os.environ['HELPER_PY']).write_text(txt.split(marker, 1)[1].lstrip('\r\n'), encoding='utf-8')"
    exit /b %ERRORLEVEL%
)

echo ======================================================================
echo SAP Historical Data Platform - Complete Server Setup
echo Workspace: "%ROOT_DIR%"
echo ======================================================================
echo.

rem Add default PostgreSQL 18 bin to PATH if psql is not already available
where psql >nul 2>nul
if errorlevel 1 (
    if exist "C:\Program Files\PostgreSQL\18\bin\psql.exe" (
        set "PATH=C:\Program Files\PostgreSQL\18\bin;%PATH%"
    )
)

rem ---------------- 1. Check required tools ----------------
call :require_cmd python "Python >= 3.12" || goto :fail
call :require_cmd node "Node.js" || goto :fail
call :require_cmd npm "npm" || goto :fail
call :require_cmd psql "PostgreSQL client (psql)" || goto :fail
call :require_cmd pg_restore "PostgreSQL restore (pg_restore)" || goto :fail
call :require_cmd tar "tar (Windows bsdtar)" || goto :fail

python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)"
if errorlevel 1 (
    echo ERROR: Python 3.12 or newer is required.
    goto :fail
)

rem ---------------- 2. Configuration prompts (with defaults) ----------------
if not defined APP_ENV set "APP_ENV=production"
if not defined DB_HOST set "DB_HOST=127.0.0.1"
if not defined DB_PORT set "DB_PORT=5432"
if not defined DB_NAME set "DB_NAME=historical_data"
if not defined DB_SUPERUSER set "DB_SUPERUSER=postgres"
if not defined SECRETS_DIR set "SECRETS_DIR=%ROOT_DIR%\secrets"
if not defined ARCHIVE_DATA_ROOT set "ARCHIVE_DATA_ROOT=%ROOT_DIR%\Attachments"
if not defined APP_PORT set "APP_PORT=8099"
if not defined PROXY_IPS set "PROXY_IPS=127.0.0.1"

if /I "%SAP_NONINTERACTIVE%"=="1" goto :after_prompts

set /p "IN_ENV=Target environment [production/staging/local] (default: %APP_ENV%): "
if not "%IN_ENV%"=="" set "APP_ENV=%IN_ENV%"

set /p "IN_HOST=PostgreSQL host (default: %DB_HOST%): "
if not "%IN_HOST%"=="" set "DB_HOST=%IN_HOST%"

set /p "IN_PORT=PostgreSQL port (default: %DB_PORT%): "
if not "%IN_PORT%"=="" set "DB_PORT=%IN_PORT%"

set /p "IN_DB=Target database name (default: %DB_NAME%): "
if not "%IN_DB%"=="" set "DB_NAME=%IN_DB%"

set /p "IN_SU=PostgreSQL superuser (default: %DB_SUPERUSER%): "
if not "%IN_SU%"=="" set "DB_SUPERUSER=%IN_SU%"

set /p "IN_SEC=Secrets directory (default: %SECRETS_DIR%): "
if not "%IN_SEC%"=="" set "SECRETS_DIR=%IN_SEC%"

set /p "IN_ATT=Attachments directory (default: %ARCHIVE_DATA_ROOT%): "
if not "%IN_ATT%"=="" set "ARCHIVE_DATA_ROOT=%IN_ATT%"

set /p "IN_PORT_APP=Uvicorn listen port (default: %APP_PORT%): "
if not "%IN_PORT_APP%"=="" set "APP_PORT=%IN_PORT_APP%"

set /p "IN_PROXY=Trusted reverse-proxy IP(s) for --forwarded-allow-ips (default: %PROXY_IPS%): "
if not "%IN_PROXY%"=="" set "PROXY_IPS=%IN_PROXY%"

:after_prompts

rem Validate APP_ENV and derive RUNTIME_ENV / DB_SSLMODE
if /I "%APP_ENV%"=="production" (
    set "APP_ENV=production"
    set "RUNTIME_ENV=prod"
    if not defined DB_SSLMODE set "DB_SSLMODE=verify-full"
    goto :maybe_prompt_ssl
)
if /I "%APP_ENV%"=="staging" (
    set "APP_ENV=staging"
    set "RUNTIME_ENV=staging"
    if not defined DB_SSLMODE set "DB_SSLMODE=require"
    goto :maybe_prompt_ssl
)
if /I "%APP_ENV%"=="local" (
    set "APP_ENV=local"
    set "RUNTIME_ENV=local"
    if not defined DB_SSLMODE set "DB_SSLMODE=prefer"
    goto :after_ssl
)
echo ERROR: APP_ENV must be production, staging, or local. Got "%APP_ENV%".
goto :fail

:maybe_prompt_ssl
if /I "%SAP_NONINTERACTIVE%"=="1" goto :after_ssl
set /p "IN_SSL=PostgreSQL DB_SSLMODE [verify-full/verify-ca/require] (default: %DB_SSLMODE%): "
if not "%IN_SSL%"=="" set "DB_SSLMODE=%IN_SSL%"

:after_ssl

rem Protect retained / system databases
if /I "%DB_NAME%"=="sap_bench" goto :protected_db
if /I "%DB_NAME%"=="postgres" goto :protected_db
if /I "%DB_NAME%"=="template0" goto :protected_db
if /I "%DB_NAME%"=="template1" goto :protected_db

echo.
echo Setup summary:
echo   APP_ENV           : %APP_ENV% (DB login suffix: _%RUNTIME_ENV%)
echo   PostgreSQL        : %DB_HOST%:%DB_PORT% / %DB_NAME% (sslmode=%DB_SSLMODE%)
echo   SECRETS_DIR       : %SECRETS_DIR%
echo   ARCHIVE_DATA_ROOT : %ARCHIVE_DATA_ROOT%
echo   Uvicorn           : 127.0.0.1:%APP_PORT% (proxy IPs: %PROXY_IPS%)
echo.

rem ---------------- 3. Backend virtualenv & pinned install ----------------
echo [1/7] Setting up backend Python virtual environment...
set "VENV_DIR=%ROOT_DIR%\backend\.venv"
set "VENV_PY=%VENV_DIR%\Scripts\python.exe"

if not exist "%VENV_PY%" (
    python -m venv "%VENV_DIR%"
    if errorlevel 1 goto :fail
)

"%VENV_PY%" -m pip install --upgrade pip
if errorlevel 1 goto :fail

"%VENV_PY%" -m pip install -r "%ROOT_DIR%\backend\requirements.lock.txt"
if errorlevel 1 goto :fail

"%VENV_PY%" -m pip install -e "%ROOT_DIR%\backend"
if errorlevel 1 goto :fail

rem ---------------- 4. Frontend build & verification ----------------
echo.
echo [2/7] Building and verifying React frontend...
pushd "%ROOT_DIR%\frontend"
if exist "package-lock.json" (
    call npm ci
) else (
    call npm install
)
if errorlevel 1 (
    popd
    goto :fail
)
call npm run build
if errorlevel 1 (
    popd
    goto :fail
)
popd

"%VENV_PY%" "%ROOT_DIR%\scripts\build_and_verify_stack.py"
if errorlevel 1 goto :fail

rem ---------------- 5. Extract helper & run Attachments + DB + Env + Admin ----------------
set "HELPER_PY=%TEMP%\sap_setup_helper_%RANDOM%_%RANDOM%.py"
"%VENV_PY%" -c "import os, pathlib; marker='# --- PYTHON_' + 'HELPER_START ---'; txt=pathlib.Path(os.environ['BAT_SELF']).read_text(encoding='utf-8'); pathlib.Path(os.environ['HELPER_PY']).write_text(txt.split(marker, 1)[1].lstrip('\r\n'), encoding='utf-8')"
if errorlevel 1 goto :fail

set "SAP_ROOT=%ROOT_DIR%"
set "SAP_APP_ENV=%APP_ENV%"
set "SAP_RUNTIME_ENV=%RUNTIME_ENV%"
set "SAP_DB_HOST=%DB_HOST%"
set "SAP_DB_PORT=%DB_PORT%"
set "SAP_DB_NAME=%DB_NAME%"
set "SAP_DB_SUPERUSER=%DB_SUPERUSER%"
set "SAP_DB_SSLMODE=%DB_SSLMODE%"
set "SAP_SECRETS_DIR=%SECRETS_DIR%"
set "SAP_ARCHIVE_ROOT=%ARCHIVE_DATA_ROOT%"
set "SAP_APP_PORT=%APP_PORT%"
set "SAP_PROXY_IPS=%PROXY_IPS%"

"%VENV_PY%" "%HELPER_PY%"
set "HELPER_RC=%ERRORLEVEL%"
del /q "%HELPER_PY%" >nul 2>nul
if not "%HELPER_RC%"=="0" goto :fail

echo.
echo ======================================================================
echo Setup COMPLETE!
echo ======================================================================
echo.
echo Configuration file: "%ROOT_DIR%\config\env\.env.%APP_ENV%"
echo Secrets directory : "%SECRETS_DIR%"
echo Server launcher   : "%ROOT_DIR%\start_server.bat"
echo.
echo To start the server on Windows Server (behind your TLS reverse proxy):
echo   Run "%ROOT_DIR%\start_server.bat" (or register it as a Windows Service with NSSM).
echo.
echo Health endpoints (HTTP allowed on private side):
echo   http://127.0.0.1:%APP_PORT%/health/live
echo   http://127.0.0.1:%APP_PORT%/health/ready
echo.
if /I not "%APP_ENV%"=="local" (
    echo NOTE: APP_ENV=%APP_ENV% enforces HTTPS via X-Forwarded-Proto. Ensure your reverse
    echo       proxy terminates TLS and sets X-Forwarded-Proto: https, and PostgreSQL has ssl=on.
)
exit /b 0

:protected_db
echo ERROR: Refusing to target protected database "%DB_NAME%".
goto :fail

:require_cmd
where %~1 >nul 2>nul
if errorlevel 1 (
    echo ERROR: Required tool "%~2" ^(%~1^) was not found on PATH.
    exit /b 1
)
exit /b 0

:fail
echo.
echo SETUP FAILED. See error messages above.
exit /b 1

# --- PYTHON_HELPER_START ---
from __future__ import annotations

import getpass
import hashlib
import os
import re
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

import psycopg

ROOT = Path(os.environ["SAP_ROOT"])
APP_ENV = os.environ["SAP_APP_ENV"]
RUNTIME_ENV = os.environ["SAP_RUNTIME_ENV"]
DB_HOST = os.environ["SAP_DB_HOST"]
DB_PORT = os.environ["SAP_DB_PORT"]
DB_NAME = os.environ["SAP_DB_NAME"]
DB_SU = os.environ["SAP_DB_SUPERUSER"]
DB_SSLMODE = os.environ["SAP_DB_SSLMODE"]
SECRETS_DIR = Path(os.environ["SAP_SECRETS_DIR"])
ARCHIVE_ROOT = Path(os.environ["SAP_ARCHIVE_ROOT"])
APP_PORT = os.environ["SAP_APP_PORT"]
PROXY_IPS = os.environ["SAP_PROXY_IPS"]
SKIP_CK = os.environ.get("SAP_SKIP_CHECKSUMS", "") == "1"
NONINTERACTIVE = os.environ.get("SAP_NONINTERACTIVE", "") == "1"

sys.path.insert(0, str(ROOT / "backend"))
from app.auth.passwords import hash_password, validate_password_length
from app.core.settings import load_settings

LOGIN_SPEC = {
    "app_pw": ("sap_app", "DB_PASSWORD"),
    "worker_pw": ("sap_worker", "DB_IMPORT_PASSWORD"),
    "reporting_pw": ("sap_reporting", "DB_EXPORT_PASSWORD"),
    "migration_pw": ("sap_migration", "DB_MIGRATION_PASSWORD"),
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def expected_sha256(filename: str) -> str | None:
    sums = ROOT / "historical_data" / "SHA256SUMS.txt"
    if not sums.is_file():
        return None
    for line in sums.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[-1] == filename:
            return parts[0]
    return None


def extract_attachments() -> None:
    print("\n[3/7] Checking attachment store...")
    if (ARCHIVE_ROOT / "_index.tsv").is_file():
        print(f"  Attachment store already present at {ARCHIVE_ROOT}. Skipping extraction.")
        return

    tar_path = ROOT / "historical_data" / "Attachments.tar"
    if not tar_path.is_file():
        print(f"  WARNING: Neither {ARCHIVE_ROOT / '_index.tsv'} nor {tar_path} found.")
        print("           Attachment file serving will be unavailable until populated.")
        return

    exp = expected_sha256("Attachments.tar")
    if exp and not SKIP_CK:
        print("  Verifying SHA-256 of Attachments.tar...")
        got = sha256_file(tar_path)
        if got != exp:
            raise SystemExit(f"Attachments.tar SHA-256 mismatch: expected {exp}, got {got}")
        print(f"  SHA-256 verified: {got}")

    ARCHIVE_ROOT.mkdir(parents=True, exist_ok=True)
    print(f"  Extracting Attachments.tar to {ARCHIVE_ROOT} (this may take a few minutes)...")
    res = subprocess.run(["tar", "-xf", str(tar_path), "-C", str(ARCHIVE_ROOT)], check=False)
    if res.returncode != 0:
        raise SystemExit("Failed to extract Attachments.tar.")


def get_or_create_secrets() -> dict[str, str]:
    SECRETS_DIR.mkdir(parents=True, exist_ok=True)
    pws: dict[str, str] = {}
    created = 0
    for var, (_grp, fname) in LOGIN_SPEC.items():
        path = SECRETS_DIR / fname
        if path.is_file():
            existing = path.read_text(encoding="utf-8").strip()
            if existing:
                pws[var] = existing
                continue
        val = secrets.token_urlsafe(32)
        path.write_text(val, encoding="utf-8")
        pws[var] = val
        created += 1
    print(f"  Secrets ready in {SECRETS_DIR} ({created} created, {len(LOGIN_SPEC) - created} existing)")
    return pws


def pg_env(su_pw: str | None) -> dict[str, str]:
    env = dict(os.environ)
    if su_pw is not None:
        env["PGPASSWORD"] = su_pw
    env["PGOPTIONS"] = "-c log_statement=none"
    return env


def run_psql(
    db: str,
    *,
    sql_file: Path | None = None,
    sql: str | None = None,
    variables: dict[str, str] | None = None,
    su_pw: str | None = None,
) -> str:
    cmd = ["psql", "-h", DB_HOST, "-p", DB_PORT, "-U", DB_SU, "-d", db, "-v", "ON_ERROR_STOP=1", "-q"]
    for k, v in (variables or {}).items():
        cmd += ["-v", f"{k}={v}"]
    if sql_file is not None:
        cmd += ["-f", str(sql_file)]
    elif sql is not None:
        cmd += ["-At", "-c", sql]
    res = subprocess.run(cmd, check=False, env=pg_env(su_pw), capture_output=True, text=True)
    if res.returncode != 0:
        err = res.stderr
        for v in (variables or {}).values():
            if v and len(v) >= 8:
                err = err.replace(v, "***REDACTED***")
        raise SystemExit(f"psql failed on {db}:\n{err}")
    return res.stdout.strip()


def setup_database() -> dict[str, str]:
    print("\n[4/7] Provisioning secrets, PostgreSQL roles, database, and security guards...")
    if not re.fullmatch(r"[A-Za-z0-9_]+", DB_NAME):
        raise SystemExit(f"Refusing unsafe database name: {DB_NAME!r}")
    if not RUNTIME_ENV.isalnum():
        raise SystemExit(f"Refusing unsafe runtime environment suffix: {RUNTIME_ENV!r}")
    su_pw = os.environ.get("PGPASSWORD")
    if su_pw is None:
        if NONINTERACTIVE:
            raise SystemExit("PGPASSWORD must be set when SAP_NONINTERACTIVE=1")
        su_pw = getpass.getpass(f"  Password for PostgreSQL superuser '{DB_SU}' on {DB_HOST}:{DB_PORT}: ")

    run_psql("postgres", sql="SELECT 1;", su_pw=su_pw)
    pws = get_or_create_secrets()

    print("  Applying cluster roles (00_roles.sql)...")
    run_psql("postgres", sql_file=ROOT / "db" / "bootstrap" / "00_roles.sql", su_pw=su_pw)
    run_psql(
        "postgres",
        sql=(
            "DO $$ BEGIN "
            "CREATE ROLE sap_registry_approver NOLOGIN NOINHERIT NOSUPERUSER "
            "NOCREATEDB NOCREATEROLE NOBYPASSRLS NOREPLICATION; "
            "EXCEPTION WHEN duplicate_object THEN NULL; END $$;"
        ),
        su_pw=su_pw,
    )

    print("  Applying login roles (10_login_roles.sql)...")
    run_psql(
        "postgres",
        sql_file=ROOT / "db" / "bootstrap" / "10_login_roles.sql",
        variables={"env": RUNTIME_ENV, **pws},
        su_pw=su_pw,
    )

    exists = run_psql("postgres", sql=f"SELECT 1 FROM pg_database WHERE datname = '{DB_NAME}';", su_pw=su_pw)
    if exists == "1":
        print(f"  Database '{DB_NAME}' already exists - preserving existing data.")
    else:
        print(f"  Creating database '{DB_NAME}' (UTF8)...")
        run_psql("postgres", sql=f'CREATE DATABASE "{DB_NAME}" WITH ENCODING \'UTF8\';', su_pw=su_pw)
        dump_path = ROOT / "historical_data" / "historical_data.dump"
        if dump_path.is_file():
            exp = expected_sha256("historical_data.dump")
            if exp and not SKIP_CK:
                print("  Verifying SHA-256 of historical_data.dump...")
                got = sha256_file(dump_path)
                if got != exp:
                    raise SystemExit(f"historical_data.dump SHA-256 mismatch: expected {exp}, got {got}")
                print(f"  SHA-256 verified: {got}")
            print("  Restoring historical_data.dump (this may take several minutes)...")
            res = subprocess.run(
                [
                    "pg_restore", "-h", DB_HOST, "-p", DB_PORT, "-U", DB_SU,
                    "-d", DB_NAME, "--no-tablespaces", "-j", "4", str(dump_path),
                ],
                check=False,
                env=pg_env(su_pw),
            )
            if res.returncode != 0:
                raise SystemExit("pg_restore failed.")
        else:
            print("  No historical_data.dump found; running Alembic upgrade head...")
            with tempfile.TemporaryDirectory() as tmpsec:
                (Path(tmpsec) / "DB_PASSWORD").write_text(pws["migration_pw"], encoding="utf-8")
                mig_env = {
                    **os.environ,
                    "APP_ENV": APP_ENV,
                    "DEBUG": "false" if APP_ENV != "local" else "true",
                    "DB_HOST": DB_HOST,
                    "DB_PORT": DB_PORT,
                    "DB_NAME": DB_NAME,
                    "DB_ROLE": "migration",
                    "DB_USER": f"sap_migration_{RUNTIME_ENV}",
                    "DB_SSLMODE": DB_SSLMODE,
                    "SECRETS_DIR": tmpsec,
                    "LOG_LEVEL": "INFO",
                }
                res = subprocess.run(
                    [sys.executable, "-m", "alembic", "upgrade", "head"],
                    cwd=ROOT / "backend",
                    check=False,
                    env=mig_env,
                )
                if res.returncode != 0:
                    raise SystemExit("alembic upgrade head failed.")

    print("  Granting CONNECT and applying per-login role guards...")
    logins = {k: f"{grp}_{RUNTIME_ENV}" for k, (grp, _) in LOGIN_SPEC.items()}
    guard_sql = "\n".join([
        f'GRANT CONNECT ON DATABASE "{DB_NAME}" TO ' + ", ".join(f'"{v}"' for v in logins.values()) + ";",
        f"SELECT sap_config.apply_role_guards('{logins['app_pw']}', 'app');",
        f"SELECT sap_config.apply_role_guards('{logins['worker_pw']}', 'worker');",
        f"SELECT sap_config.apply_role_guards('{logins['reporting_pw']}', 'reporting');",
        f"SELECT sap_config.apply_role_guards('{logins['migration_pw']}', 'migration');",
    ])
    run_psql(DB_NAME, sql=guard_sql, su_pw=su_pw)

    print("  Verifying role inheritance and v_security_posture...")
    for k, (grp, _) in LOGIN_SPEC.items():
        eff = run_psql(DB_NAME, sql=f"SELECT pg_has_role('{logins[k]}', '{grp}', 'USAGE');", su_pw=su_pw)
        if eff != "t":
            raise SystemExit(f"Role membership not effective for {logins[k]} -> {grp}")
    posture = run_psql(
        DB_NAME,
        sql="SELECT finding || '=' || count FROM sap_config.v_security_posture WHERE count <> 0;",
        su_pw=su_pw,
    )
    if posture:
        raise SystemExit(f"Security posture check failed: {posture}")
    print("  PostgreSQL security posture PASS.")

    return {"su_pw": su_pw, "app_user": logins["app_pw"]}


def write_and_validate_env(app_user: str) -> None:
    print("\n[5/7] Writing and validating environment file...")
    env_file = ROOT / "config" / "env" / f".env.{APP_ENV}"
    prod_like = APP_ENV in ("production", "staging")
    if not env_file.exists():
        env_file.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            f"APP_ENV={APP_ENV}",
            f"DEBUG={'false' if prod_like else 'true'}",
            "API_PREFIX=/api/v1",
            f"DB_HOST={DB_HOST}",
            f"DB_PORT={DB_PORT}",
            f"DB_NAME={DB_NAME}",
            "DB_ROLE=app",
            f"DB_USER={app_user}",
            f"DB_SSLMODE={DB_SSLMODE}",
            "DB_POOL_MIN=2",
            "DB_POOL_MAX=20",
            "DB_CONNECT_TIMEOUT_S=10",
            "DB_STATEMENT_TIMEOUT_MS=30000",
            f"DB_APPLICATION_NAME=sap-archive-{APP_ENV}",
            f"SECRETS_DIR={SECRETS_DIR}",
            f"ARCHIVE_DATA_ROOT={ARCHIVE_ROOT}",
            f"REQUIRE_TLS={'true' if prod_like else 'false'}",
            f"SESSION_COOKIE_SECURE={'true' if prod_like else 'false'}",
            "SESSION_IDLE_TIMEOUT_MIN=30",
            "SESSION_ABSOLUTE_TIMEOUT_H=8",
            "LOCAL_AUTH_ENABLED=false",
            "LOCAL_AUTH_REQUIRE_MFA=true",
            f"LOG_LEVEL={'INFO' if prod_like else 'DEBUG'}",
            f"LOG_JSON={'true' if prod_like else 'false'}",
            "LOG_REDACT_SECRETS=true",
            "QUERY_TIMEOUT_MS=30000",
            "MAX_PAGE_SIZE=1000",
            "EXPORT_MAX_SYNC_ROWS=10000",
        ]
        env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"  Created {env_file}")
    else:
        print(f"  {env_file} already exists - keeping existing file.")

    print("\n[6/7] Validating configuration via app.core.settings.load_settings()...")
    parsed: dict[str, str] = {}
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        k, _, v = line.partition("=")
        parsed[k.strip()] = v.strip()
    os.environ["SECRETS_DIR"] = parsed.get("SECRETS_DIR", str(SECRETS_DIR))
    settings = load_settings(parsed)
    print(f"  Settings validated: env={settings.environment.value} db={settings.database.database} user={settings.database.username}")

    launcher = ROOT / "start_server.bat"
    proxy_flags = "" if APP_ENV == "local" else f" --proxy-headers --forwarded-allow-ips={PROXY_IPS}"
    launcher_body = "\r\n".join([
        "@echo off",
        "setlocal EnableExtensions",
        'set "ROOT_DIR=%~dp0"',
        'if "%ROOT_DIR:~-1%"=="\\" set "ROOT_DIR=%ROOT_DIR:~0,-1%"',
        f'set "ENV_FILE=%ROOT_DIR%\\config\\env\\.env.{APP_ENV}"',
        'if not exist "%ENV_FILE%" (',
        '    echo ERROR: Environment file not found: "%ENV_FILE%"',
        "    exit /b 1",
        ")",
        'for /f "usebackq eol=# tokens=1,* delims==" %%A in ("%ENV_FILE%") do (',
        '    if not "%%~A"=="" set "%%~A=%%~B"',
        ")",
        'cd /d "%ROOT_DIR%\\backend"',
        f'"%ROOT_DIR%\\backend\\.venv\\Scripts\\uvicorn.exe" app.api.main:app --host 127.0.0.1 --port {APP_PORT} --workers 1{proxy_flags}',
        "",
    ])
    launcher.write_text(launcher_body, encoding="utf-8")
    print(f"  Generated Windows server launcher: {launcher}")


def ensure_admin_user(su_pw: str) -> None:
    print("\n[7/7] Checking administrator user...")
    admin_cnt = run_psql(
        DB_NAME,
        sql=(
            "SELECT count(*) FROM sap_auth.user_account ua "
            "JOIN sap_auth.user_role_grant rg ON rg.user_id = ua.user_id "
            "WHERE ua.is_active AND rg.role = 'ADMINISTRATOR';"
        ),
        su_pw=su_pw,
    )
    if admin_cnt != "0":
        print(f"  Active ADMINISTRATOR accounts present: {admin_cnt}")
        return
    if NONINTERACTIVE:
        print("  WARNING: No active ADMINISTRATOR user exists. Run scripts/create_admin_user.py manually.")
        return
    uname = input("  No active ADMINISTRATOR found. Enter admin username to create (or leave blank to skip): ").strip()
    if not uname:
        print("  Skipped administrator creation.")
        return
    pw1 = getpass.getpass(f"  Password for {uname} (min 12 chars): ")
    if len(pw1) < 12:
        raise SystemExit("Refused: password must be at least 12 characters.")
    validate_password_length(pw1)
    if getpass.getpass("  Repeat password: ") != pw1:
        raise SystemExit("Refused: passwords do not match.")
    pw_hash = hash_password(pw1)
    del pw1
    dsn = f"host={DB_HOST} port={DB_PORT} user={DB_SU} password={su_pw} dbname={DB_NAME}"
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("SELECT 1 FROM sap_auth.user_account WHERE username = %s", (uname,))
        if cur.fetchone():
            raise SystemExit(f"Refused: user {uname!r} already exists.")
        cur.execute(
            "INSERT INTO sap_auth.user_account (username, password_hash, display_name, is_active) "
            "VALUES (%s, %s, %s, true) RETURNING user_id",
            (uname, pw_hash, uname),
        )
        uid = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO sap_auth.user_role_grant (user_id, role) VALUES (%s, 'ADMINISTRATOR')",
            (uid,),
        )
        conn.commit()
    print(f"  Created administrator '{uname}' ({uid}).")


def main() -> int:
    extract_attachments()
    db_info = setup_database()
    write_and_validate_env(db_info["app_user"])
    ensure_admin_user(db_info["su_pw"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
