"""Catalogue, selection metadata and authorisation filtering over HTTP.

Owner 2026-12-09: every authenticated user sees every published dataset,
so the catalogue is the same for every user. A non-existent key is still
refused.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.auth.store import DEV_PASSWORD
from app.columns.validation import SAP_TECHNICAL_FIELD_NAMES
from app.core.settings import load_settings

pytestmark = pytest.mark.api

VIEWER = "archive_viewer"      # FBL1N only, company 6400
ANALYST = "archive_analyst"    # FBL1N/FBL3N/FBL5N/KE5Z, companies 6400+1885
ADMIN = "archive_admin"        # FBL1N/ME2N, company 6400, ADMINISTER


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


class TestAuthorizationFiltersTheCatalogue:
    def test_the_catalogue_requires_a_session(self, client: TestClient) -> None:
        assert client.get("/api/v1/catalogue").status_code == 401


    def test_an_analyst_sees_more(self, client: TestClient) -> None:
        _as(client, ANALYST)
        keys = {e["key"] for e in client.get("/api/v1/catalogue").json()["data"]}
        assert "FBL1N@6400" in keys
        assert "KE5Z@6400" in keys




class TestCompletenessVisibility:
    def test_a_viewer_gets_notices_but_not_evidence(
        self, client: TestClient
    ) -> None:
        _as(client, VIEWER)
        entry = client.get("/api/v1/catalogue").json()["data"][0]
        assert "notices" in entry["completeness"]
        assert "evidence" not in entry["completeness"]

    def test_an_administrator_gets_the_evidence(
        self, client: TestClient
    ) -> None:
        _as(client, ADMIN)
        entry = next(
            e for e in client.get("/api/v1/catalogue").json()["data"]
            if e["key"] == "FBL1N@6400"
        )
        assert "evidence" in entry["completeness"]

    def test_all_seven_dimensions_are_reported(
        self, client: TestClient
    ) -> None:
        _as(client, VIEWER)
        states = client.get("/api/v1/catalogue").json()["data"][0][
            "completeness"]["states"]
        assert set(states) == {
            "transaction_records", "source_layout_verification",
            "column_mapping_approval", "reconciliation",
            "attachment_availability", "import_processing",
            "publication_readiness",
        }

    def test_there_is_no_single_is_complete_flag(
        self, client: TestClient
    ) -> None:
        """Callers must say WHICH dimension they mean."""
        _as(client, VIEWER)
        completeness = client.get("/api/v1/catalogue").json()["data"][0][
            "completeness"]
        assert "is_complete" not in completeness
        assert "complete" not in completeness


class TestEveryUserSeesTheWholeCatalogue:
    """Owner 2026-12-09: no per-user data permissions; every user sees all data."""

    def test_every_role_gets_the_same_full_catalogue(self, client: TestClient) -> None:
        from app.contract.catalogue import CATALOGUE

        seen = []
        for username in (VIEWER, ANALYST, ADMIN):
            c = TestClient(create_app(load_settings({"APP_ENV": "local"}), pool=None))
            _as(c, username)
            seen.append({e["key"] for e in c.get("/api/v1/catalogue").json()["data"]})
        assert seen[0] == seen[1] == seen[2]
        assert seen[0] == {e.key() for e in CATALOGUE.values()}

    def test_a_viewer_opens_a_company_it_was_never_granted(self, client: TestClient) -> None:
        _as(client, VIEWER)  # was FBL1N@6400 only
        assert client.get("/api/v1/catalogue/FBL3N@1885/selection").status_code == 200

    def test_an_unknown_key_is_still_refused(self, client: TestClient) -> None:
        _as(client, VIEWER)
        assert client.get("/api/v1/catalogue/NOPE@0000/selection").status_code in (403, 404)


class TestSelectionMetadata:
    def test_fbl1n_reports_three_modes(self, client: TestClient) -> None:
        _as(client, VIEWER)
        d = client.get("/api/v1/catalogue/FBL1N@6400/selection").json()["data"]
        assert set(d["modes"]) == {"A", "B", "C"}
        assert d["default_mode"] == "C"

    def test_me2n_hides_the_fiscal_fields(self, client: TestClient) -> None:
        """A purchasing document has no posting period to filter on."""
        _as(client, ADMIN)
        d = client.get("/api/v1/catalogue/ME2N@6400/selection").json()["data"]
        assert d["fiscal"]["state"] == "hidden"
        assert d["date"]["state"] == "mandatory"

    def test_coverage_is_iso_formatted(self, client: TestClient) -> None:
        """API dates are YYYY-MM-DD; DD-MM-YYYY is a display rule."""
        _as(client, VIEWER)
        d = client.get("/api/v1/catalogue/FBL1N@6400/selection").json()["data"]
        assert d["date"]["coverage_from"] == "2009-07-01"


class TestOutputColumns:
    """Driven through `FBL1N@6400-SYNTHETIC`, the key that actually has
    a synthetic field set.

    These asserted against `FBL1N@6400` - the REAL dataset - and
    passed only because `output_columns` dispatched on
    `entry.t_code == "FBL1N"` and built every FBL1N entry's columns
    from the SYNTHETIC fixture. They were pinning the defect: the real
    1,392,252-record dataset advertised the fixture's 18 fields and
    reported `data_source: SYNTHETIC_FIXTURE`.

    `FBL1N@6400` now returns an EMPTY field set, pinned below.
    """

    KEY = "FBL1N@6400-SYNTHETIC"

    def test_columns_are_english_business_names(
        self, client: TestClient
    ) -> None:
        _as(client, VIEWER)
        fields = client.get(
            f"/api/v1/catalogue/{self.KEY}/columns"
        ).json()["data"]["fields"]
        assert fields
        for f in fields:
            assert f["field"].lower() not in SAP_TECHNICAL_FIELD_NAMES

    def test_no_vendor_column_is_exposed(self, client: TestClient) -> None:
        """Q20: LIFNR/U_LIFNR unresolved, so no FBL1N key has a vendor."""
        _as(client, VIEWER)
        for key in ("FBL1N@6400", self.KEY):
            body = client.get(f"/api/v1/catalogue/{key}/columns").text
            assert "vendor" not in body.lower(), key

    def test_amount_fields_name_their_currency_basis(
        self, client: TestClient
    ) -> None:
        _as(client, VIEWER)
        fields = client.get(
            f"/api/v1/catalogue/{self.KEY}/columns"
        ).json()["data"]["fields"]
        names = {f["field"] for f in fields}
        amounts = [f for f in fields if f["type"] == "amount"]
        assert amounts
        for a in amounts:
            assert a["basis_field"] in names

    def test_the_payload_is_marked_synthetic(
        self, client: TestClient
    ) -> None:
        """Owner section 9: synthetic data must be distinguishable."""
        _as(client, VIEWER)
        meta = client.get(
            f"/api/v1/catalogue/{self.KEY}/columns"
        ).json()["meta"]
        assert meta["data_source"] == "SYNTHETIC_FIXTURE"

    def test_a_blocked_dataset_advertises_nothing_and_says_so(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The classification gate applies even when the catalogue entry has a selection screen."""
        from app.contract.catalogue import CATALOGUE, CatalogueEntry
        from app.datasets.execution_class import BLOCKED_REASONS

        key = "ZTEST@6400"
        dataset_id = "ZTEST_6400"
        monkeypatch.setitem(CATALOGUE, key, CatalogueEntry(
            t_code="ZTEST", dataset_id=dataset_id, company_code="6400",
            title="Blocked report", module="Controlling", description="Blocked test fixture.",
        ))
        monkeypatch.setitem(BLOCKED_REASONS, dataset_id, "Test report has no approved mapping.")
        _as(client, ANALYST)
        body = client.get(f"/api/v1/catalogue/{key}/columns").json()
        assert body["data"]["fields"] == []
        assert body["meta"]["data_source"] == "BLOCKED"

    def test_the_unblocked_fbl1n_6400_now_advertises_its_columns(
        self, client: TestClient
    ) -> None:
        """The counterpart: an executable dataset must offer real
        columns, and none of them may be Q20-ambiguous."""
        _as(client, VIEWER)
        body = client.get("/api/v1/catalogue/FBL1N@6400/columns").json()
        fields = [f["field"].lower() for f in body["data"]["fields"]]
        assert fields, "FBL1N@6400 is REAL_APPROVED but advertises nothing"
        assert body["meta"]["data_source"] == "REAL_APPROVED"
        assert [
            f for f in fields
            if "vendor" in f or "user_name" in f or "symbol" in f
        ] == []
