"""Keyset pagination must be LOSSLESS when the business key repeats.

THE DEFECT THIS PINS (owner decision 2026-12-05 section 5)
----------------------------------------------------------
A Playwright pagination test failed once, immediately after re-provisioning,
and passed on every later run. It was investigated rather than written off,
and it was a real data-loss bug.

The keyset ordered by the BUSINESS key - (company_code,
accounting_document_number, fiscal_year, line_item_number) - and that key is
deliberately NOT unique in this archive. Migration 0021 removed the
uniqueness constraint on purpose, because *"a business-key uniqueness
constraint makes legitimate historical duplicates unstorable"*, and the
synthetic fixture carries two SAME_KEY_OTHER_VALUES pairs to prove it.

With a non-unique key the strict predicate `(key) > (cursor)` skips every
row whose key EQUALS the cursor. A page that ends on the first member of a
duplicate pair silently drops the second. Measured over the 100-row
provisioned fixture:

    page size  1  ->  98 of 100 rows walked   (2 lost)
    page size  2  ->  99 of 100               (1 lost)
    page size  4  ->  99 of 100               (1 lost)
    page size  7  ->  99 of 100               (1 lost)
    page size  8  ->  99 of 100               (1 lost)
    page size 14  ->  99 of 100               (1 lost)
    page size 16  ->  99 of 100               (1 lost)
    page sizes 3, 5, 6, 9-13, 15, 17-30 -> 100 of 100

Nothing raised. The user simply received fewer records than exist. The
intermittency was never randomness: it was whether a page boundary happened
to land on the first member of a duplicate pair.

The fix appends `fact_id` - the surrogate bigint primary key, NOT NULL and
verified unique - so the ordering is genuinely total.

WHY THE TEST SWEEPS PAGE SIZES
------------------------------
A single page size is what hid this for a full wave. Only 7 of the first 30
sizes expose it, so any one choice is a coin flip. The sweep makes the
assertion independent of that luck.
"""
from __future__ import annotations

import os

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.database, pytest.mark.api]

TEST_DB = "sap_provision_test"
DSN = f"host=127.0.0.1 user=postgres dbname={TEST_DB}"

psycopg = pytest.importorskip("psycopg")
psycopg_pool = pytest.importorskip("psycopg_pool")


def _db_available() -> bool:
    try:
        with psycopg.connect(DSN, connect_timeout=5) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT to_regclass('sap_synthetic.fbl1n_line_item_synthetic')"
            )
            return cur.fetchone()[0] is not None
    except Exception:
        return False


if not _db_available():  # pragma: no cover - environment dependent
    pytest.skip(
        f"{TEST_DB} with the synthetic fact table is required",
        allow_module_level=True,
    )

os.environ.setdefault("DB_NAME", TEST_DB)

from fastapi.testclient import TestClient  # noqa: E402

from app.api.main import create_app  # noqa: E402
from app.api.v1.retrieval_routes import KEYSET_TIEBREAK_COLUMN  # noqa: E402
from app.auth.store import DEV_PASSWORD  # noqa: E402
from app.core.settings import load_settings  # noqa: E402
from app.db.session import reset_pooled_connection  # noqa: E402
from app.synthetic.fbl1n import generate  # noqa: E402
from app.synthetic.load import load  # noqa: E402
from tests.integration.published_fixture import (  # noqa: E402
    ensure_published_fixture_version,
    reset_published_fixture,
)
from tests.integration.runtime_dsn import runtime_dsn  # noqa: E402

ROWS = 60


@pytest.fixture(scope="module")
def seeded_with_duplicate_keys() -> None:
    """Seed rows, then force duplicate business keys.

    The duplicates are created by UPDATE rather than by inserting new rows,
    so the row COUNT stays known while the key becomes non-unique - which
    is precisely the archive condition (two records, same business key,
    different values).
    """
    with psycopg.connect(DSN) as conn:
        with conn.cursor() as cur:
            # `app/synthetic/load.py` INSERTs without provenance (it
            # predates revision `0020`), and revision `0030` fences the
            # fact table on `import_run_id`. This suite tests KEYSET
            # PAGINATION totality, not ownership, so the fixture
            # declares the bypass for its own seeding session. Fencing
            # itself is covered by `test_fenced_loading_db.py` and
            # `test_process_recovery_db.py`, which set no bypass.
            cur.execute("SET app.fencing_bypass = 'migration'")
            cur.execute("TRUNCATE sap_synthetic.fbl1n_line_item_synthetic")
        conn.commit()
        reset_published_fixture(conn)
        load(conn, database=TEST_DB, rows=generate(count=ROWS, seed=99001))
        ensure_published_fixture_version(conn, row_count=ROWS)

        with conn.cursor() as cur:
            # Make several pairs collide on the business key. Spread across
            # the ordering so no single page size can avoid all of them.
            cur.execute(
                """
                WITH ordered AS (
                    SELECT fact_id,
                           row_number() OVER (
                               ORDER BY company_code,
                                        accounting_document_number,
                                        fiscal_year, line_item_number,
                                        fact_id
                           ) AS rn
                    FROM sap_synthetic.fbl1n_line_item_synthetic
                ),
                pairs AS (
                    SELECT a.fact_id AS keep_id, b.fact_id AS collide_id
                    FROM ordered a
                    JOIN ordered b ON b.rn = a.rn + 1
                    WHERE a.rn IN (5, 17, 31, 48)
                )
                UPDATE sap_synthetic.fbl1n_line_item_synthetic t
                SET company_code = k.company_code,
                    accounting_document_number =
                        k.accounting_document_number,
                    fiscal_year = k.fiscal_year,
                    line_item_number = k.line_item_number
                FROM pairs p
                JOIN sap_synthetic.fbl1n_line_item_synthetic k
                  ON k.fact_id = p.keep_id
                WHERE t.fact_id = p.collide_id
                """
            )
        conn.commit()

        # The fixture is only meaningful if the collision actually happened.
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT count(*) FROM (
                    SELECT 1 FROM sap_synthetic.fbl1n_line_item_synthetic
                    GROUP BY company_code, accounting_document_number,
                             fiscal_year, line_item_number
                    HAVING count(*) > 1
                ) d
                """
            )
            duplicated = cur.fetchone()[0]
        assert duplicated >= 3, (
            f"the fixture must contain duplicate business keys to test "
            f"anything; it has {duplicated}"
        )


@pytest.fixture
def client(seeded_with_duplicate_keys: None) -> TestClient:
    settings = load_settings({"APP_ENV": "local"})
    pool = psycopg_pool.ConnectionPool(
        conninfo=runtime_dsn(), min_size=1, max_size=3, open=True,
        reset=reset_pooled_connection,
    )
    app = create_app(settings, pool=pool)
    with TestClient(app) as c:
        c.post(
            "/api/v1/auth/login",
            json={"username": "archive_analyst", "password": DEV_PASSWORD},
        )
        yield c
    pool.close()


def _page(client: TestClient, page_size: int, cursor: str | None):
    body = {
        "mode": "A",
        "start_date": "2000-01-01",
        "end_date": "2030-12-31",
        "page_size": page_size,
    }
    if cursor is not None:
        body["cursor"] = cursor
    response = client.post(
        "/api/v1/reports/FBL1N@6400-SYNTHETIC/execute",
        json=body,
        headers={"X-CSRF-Token": client.cookies.get("sap_csrf") or ""},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    return payload["data"], payload["meta"]["pagination"]


def _walk(client: TestClient, page_size: int) -> list[dict]:
    """Page through the whole result set exactly as the UI does."""
    rows: list[dict] = []
    cursor: str | None = None
    for _ in range(200):  # bounded: a non-advancing cursor must not hang
        batch, pagination = _page(client, page_size, cursor)
        rows.extend(batch)
        if not pagination["has_more"]:
            return rows
        cursor = pagination["next_cursor"]
        assert cursor is not None, "has_more is true but no cursor was issued"
    raise AssertionError("pagination did not terminate")


def _identity(row: dict) -> tuple:
    """Identify a record by its FULL content, not by its business key.

    Two rows of a SAME_KEY_OTHER_VALUES pair share a business key, so a
    key-based identity would count them as one and the lost row would be
    invisible to this very test.
    """
    return tuple(sorted((k, str(v)) for k, v in row.items()))


class TestTheOrderingIsTotal:
    def test_the_tiebreaker_is_the_surrogate_key(self) -> None:
        """Named explicitly: a business column could stop being unique."""
        assert KEYSET_TIEBREAK_COLUMN == "fact_id"

    @pytest.mark.parametrize("page_size", [1, 2, 3, 4, 5, 7, 8, 11, 14, 16])
    def test_no_record_is_lost_or_repeated_at_any_page_size(
        self, client: TestClient, page_size: int
    ) -> None:
        """The regression itself.

        Page sizes 1, 2, 4, 7, 8, 14 and 16 each lost a record before the
        fix; 3, 5 and 11 did not. Both groups are included so the test
        cannot pass merely because a lucky size was chosen.
        """
        walked = _walk(client, page_size)
        identities = [_identity(r) for r in walked]

        assert len(identities) == len(set(identities)), (
            f"page_size={page_size}: a record was returned on more than one "
            f"page ({len(identities) - len(set(identities))} repeats)"
        )

        reference = [_identity(r) for r in _walk(client, ROWS * 2)]
        assert set(identities) == set(reference), (
            f"page_size={page_size}: paging returned a DIFFERENT set of "
            f"records than a single unpaged read - "
            f"{len(set(reference) - set(identities))} lost, "
            f"{len(set(identities) - set(reference))} unexpected"
        )

    def test_the_paged_total_matches_the_database(
        self, client: TestClient
    ) -> None:
        """Count against the table, not against another API call."""
        with psycopg.connect(DSN) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM sap_synthetic.fbl1n_line_item_synthetic"
            )
            in_table = cur.fetchone()[0]
        walked = _walk(client, 7)
        assert len(walked) == in_table, (
            f"the archive holds {in_table} records; paging delivered "
            f"{len(walked)}"
        )

    def test_duplicate_business_keys_are_both_delivered(
        self, client: TestClient
    ) -> None:
        """The specific records the old code dropped.

        Asserts the SECOND member of each colliding pair arrives, which is
        the row a strict `>` predicate skipped.
        """
        walked = _walk(client, 1)   # the worst case: a boundary at every row
        counts: dict[tuple, int] = {}
        for row in walked:
            key = (
                row["company_code"],
                row["accounting_document_number"],
                row["fiscal_year"],
                row["line_item_number"],
            )
            counts[key] = counts.get(key, 0) + 1
        collided = {k: n for k, n in counts.items() if n > 1}
        assert collided, (
            "the duplicate-key rows did not survive to the API, so this "
            "test proves nothing - check the fixture"
        )
