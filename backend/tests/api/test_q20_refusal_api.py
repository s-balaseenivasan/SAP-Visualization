"""The Q20 refusal, observed through the REQUEST PATH.

CLAUDE.md: *"Request-context behaviour needs an `api`-level test"*. The
unit tests in `tests/unit/test_execution_class.py` prove the
classification; only this file proves what a user actually receives -
including that the response is a REFUSAL rather than `200` with an
empty grid, which is the distinction the whole change exists to make.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.auth.store import DEV_PASSWORD
from app.core.settings import load_settings

ANALYST = "archive_analyst"


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(load_settings({"APP_ENV": "local"}), pool=None))


def _as(client: TestClient, username: str) -> TestClient:
    r = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": DEV_PASSWORD},
    )
    assert r.status_code == 200, r.text
    return client


def _execute(client: TestClient, key: str) -> object:
    return client.post(
        f"/api/v1/reports/{key}/execute",
        json={
            "mode": "A",
            "start_date": "2019-01-01",
            "end_date": "2019-12-31",
            "page_size": 10,
        },
        headers={"X-CSRF-Token": client.cookies.get("sap_csrf") or ""},
    )


class TestFbl1n6400IsRefusedNotSubstituted:
    """What changed here, and what did NOT.

    Three tests in this class asserted the Q20 REFUSAL TEXT ("Q20",
    "LABELS ONLY", "1,392,252", "Archive browser", `SEL_001`). They were
    correct for the behaviour that existed. `FBL1N_6400` became
    `REAL_APPROVED` on 2026-12-07 because the block was wider than its
    evidence: Q20 leaves **6 columns** unresolvable and **0 of the 13
    report columns bind to any of them** (measured against 6400's own
    header). Those three are rewritten below.

    The class name still holds, and is the point: *refused, not
    SUBSTITUTED*. The original defect was serving a SYNTHETIC fixture
    for a request naming a real dataset. That must never happen whether
    the dataset executes or is refused, so
    `test_it_is_never_labelled_synthetic` is UNCHANGED and now guards
    the success path instead of the refusal path - strictly more
    valuable, because a wrong banner on a 200 is harder to notice than
    one on an error.
    """

    def test_it_does_not_answer_200_with_an_empty_grid(
        self, client: TestClient
    ) -> None:
        """The measured symptom was `200` plus "No records match the
        selection criteria", which says something FALSE about the
        archive - 1,392,252 records match it.

        Now that the dataset executes, the same falsehood would appear
        as a 200 with ZERO rows. So this asserts the stronger thing: if
        it answers 200, the grid must not be empty. (`pool=None` here,
        so a 409/`DB_002` is the expected answer without a database -
        the route is reached, which is what this file tests.)
        """
        _as(client, ANALYST)
        r = _execute(client, "FBL1N@6400")
        if r.status_code == 200:
            rows = r.json()["data"]
            assert rows, (
                "FBL1N@6400 answered 200 with an empty grid. That reads "
                "as 'the archive holds nothing for this selection'; the "
                "truth is that 1,392,252 records match it."
            )

    def test_it_is_no_longer_refused_over_the_request_path(
        self, client: TestClient
    ) -> None:
        """The regression this change makes, observed as a user sees it.

        `SEL_001` was the Q20 refusal code. It must not come back for
        this key. A database-availability answer (`DB_002`/`SEL_008`) is
        a different fact and is permitted here - this fixture has
        `pool=None`.
        """
        _as(client, ANALYST)
        r = _execute(client, "FBL1N@6400")
        if r.status_code != 200:
            code = r.json().get("code")
            assert code != "SEL_001", (
                f"FBL1N@6400 is refused again with {code}: "
                f"{r.json().get('detail', '')[:200]}"
            )

    def test_no_q20_ambiguous_column_is_ever_exposed(
        self, client: TestClient
    ) -> None:
        """The control that makes executing it legitimate.

        Q20 is still OPEN. The 6 columns it leaves unresolvable -
        `Vendor` (28/84), `User Name` (24/37), `Cleared/open items
        symbol` (29/100) - must appear in no response, on any path.
        Asserted on the COLUMN CONTRACT, not on prose.
        """
        _as(client, ANALYST)
        r = client.get("/api/v1/catalogue/FBL1N@6400/columns")
        if r.status_code != 200:
            pytest.fail(f"column contract unavailable: {r.status_code} {r.text[:200]}")
        fields = [f["field"].lower() for f in r.json()["data"]["fields"]]
        forbidden = [
            f
            for f in fields
            if "vendor" in f or "user_name" in f or "symbol" in f
        ]
        assert forbidden == [], (
            f"Q20-ambiguous columns advertised for FBL1N@6400: {forbidden}"
        )

    def test_the_six_unresolved_columns_are_still_declared(self) -> None:
        """Q20 is narrowed, NOT closed. The limitation stays explicit so
        it cannot be forgotten once the report works."""
        from app.datasets.real_fi_report import FBL1N_6400_UNRESOLVED_POSITIONS

        assert len(FBL1N_6400_UNRESOLVED_POSITIONS) == 6

    def test_it_is_never_labelled_synthetic(
        self, client: TestClient
    ) -> None:
        """UNCHANGED. The defect served a SYNTHETIC_FIXTURE banner for a
        request naming a real, published dataset."""
        _as(client, ANALYST)
        body = _execute(client, "FBL1N@6400").text
        assert "SYNTHETIC" not in body.upper()


class TestTheSyntheticPilotIsStillReachableByName:
    def test_it_has_its_own_catalogue_key(self, client: TestClient) -> None:
        """Choosing the fixture must be a DECISION, not a fallback."""
        _as(client, ANALYST)
        keys = [e["key"] for e in client.get("/api/v1/catalogue").json()["data"]]
        assert "FBL1N@6400-SYNTHETIC" in keys
        assert "FBL1N@6400" in keys

    def test_its_entry_announces_itself_as_synthetic(
        self, client: TestClient
    ) -> None:
        _as(client, ANALYST)
        entry = next(
            e
            for e in client.get("/api/v1/catalogue").json()["data"]
            if e["key"] == "FBL1N@6400-SYNTHETIC"
        )
        assert "synthetic" in entry["title"].lower()
        assert "SYNTHETIC" in entry["description"].upper()
