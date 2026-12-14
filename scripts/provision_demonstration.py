"""Import and publish the synthetic demonstration dataset.

Run this before capturing browser evidence or demonstrating the
application. It carries real source files through the real import
engine and publishes the result through the real lifecycle - it does
NOT insert rows (owner §3: *"Do not substitute pre-seeded database
records for records produced by the import engine."*).

    cd backend
    python ../scripts/provision_demonstration.py

WHY YOU WILL NEED TO RE-RUN IT

The pytest integration suites truncate
`sap_synthetic.fbl1n_line_item_synthetic` and clear
`sap_config.dataset_version`, because each must control the published
version it asserts against. So a full `pytest tests/` run leaves the
application with no published dataset, and the browser then correctly
reports *"Dataset not yet available"* (SEL_008).

That is the publication control working, not a fault. Re-run this
script after the test suite and before the browser.

REFUSES A PROTECTED DATABASE

`provision_published_demonstration` raises rather than touch one, and
`sap_bench` holds the 1,392,252-row reconciliation reference.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent / "backend"
sys.path.insert(0, str(BACKEND))

import psycopg  # noqa: E402

from app.synthetic.demonstrate import (  # noqa: E402
    DEMO_DATASET_ID,
    provision_published_demonstration,
)

# The import chain lives in `app/`, so the browser shows what the engine
# really produced AND this script depends on no pytest module (owner
# §10). It previously imported `run_import` from
# tests/integration/test_end_to_end_synthetic.py by putting that
# directory on sys.path. The intent - inject the real chain rather than
# reimplement it - was right; the mechanism was not, and it decayed:
# that copy built its `CopyLoader` without `quarantine=`, so this
# script reported `quarantined records: 1` while
# `sap_config.import_quarantine_event` held 0 rows. See
# app/synthetic/pilot_chain.py for the measurement.
from app.synthetic.pilot_chain import run_pilot_import  # noqa: E402
from app.synthetic.pilot_mapping import pilot_target  # noqa: E402

DB_NAME = os.environ.get("DB_NAME", "")
DSN = os.environ.get(
    "DEMO_DSN", f"host=127.0.0.1 user=postgres dbname={DB_NAME}"
)
WORK_DIR = Path(
    os.environ.get(
        "DEMO_WORK_DIR", str(Path(os.environ.get("TEMP", ".")) / "vayona-demo")
    )
)


def main() -> int:
    if not DB_NAME:
        print("REFUSING: set DB_NAME; name the target database explicitly - there is no default (the old default, sap_provision_test, was dropped 2026-12-09)", file=sys.stderr)
        return 2
    with psycopg.connect(DSN, autocommit=False) as conn:
        with conn.cursor() as cur:
            # Start clean so the browser shows exactly this run's
            # records. Versions are deleted rather than superseded here
            # because a previous demonstration's rows are gone too, and
            # a published version pointing at absent rows is worse than
            # no published version: the grid would be empty with no
            # explanation.
            cur.execute(
                "DELETE FROM sap_synthetic.fbl1n_line_item_synthetic"
            )
            cur.execute(
                "DELETE FROM sap_config.dataset_version_history "
                " WHERE dataset_version_id IN ("
                "   SELECT dataset_version_id "
                "     FROM sap_config.dataset_version "
                "    WHERE dataset_id = %s)",
                (DEMO_DATASET_ID,),
            )
            cur.execute(
                "DELETE FROM sap_config.dataset_version "
                " WHERE dataset_id = %s",
                (DEMO_DATASET_ID,),
            )
        conn.commit()

        def import_one_file(
            c: object, path: Path, run_id: str
        ) -> tuple[int, int, int]:
            """Adapter: the chain needs the target database by name.

            `assert_target_is_disposable` refuses a protected database
            at loader CONSTRUCTION, so naming it here is what makes
            that refusal possible - it is not a formality.
            """
            return run_pilot_import(
                c, path, run_id, database=DB_NAME
            ).as_tuple()

        result = provision_published_demonstration(
            conn,
            database=DB_NAME,
            import_one_file=import_one_file,
            make_target=pilot_target,
            work_dir=WORK_DIR,
        )

    print(result.describe())
    print()
    print(
        "Published. Start the API with DB_NAME, DB_USER and SECRETS_DIR\n"
        "set. The application defaults (dbname=sap_archive\n"
        "user=sap_app) cannot connect: that database does not exist and\n"
        "sap_app is a NOLOGIN group role. `postgres` cannot be used\n"
        "either - app/db/connection_safety.py refuses a connection\n"
        "authenticated as a superuser, so every retrieval would answer\n"
        "DB_001. Use the RESTRICTED runtime login, provisioned once by\n"
        "scripts/provision_runtime_logins.py:\n\n"
        f"    SECRETS_DIR=<repo>/secrets DB_NAME={DB_NAME} "
        "DB_USER=sap_app_local \\\n"
        "      python -m uvicorn app.api.main:app --host 127.0.0.1 "
        "--port 8099"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
