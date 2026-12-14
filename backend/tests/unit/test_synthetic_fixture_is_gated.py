"""A synthetic fixture must never be offered beside real archived records.

MEASURED DEFECT 2026-12-07: the owner opened the production menu and saw
**FBL1N three times**. Two were the real datasets (6400: 1,392,252 rows
INR; 1885: 11,688 rows LKR); the third was `FBL1N@6400-SYNTHETIC`, a
development fixture whose own catalogue description reads *"SYNTHETIC
development data - not real archived SAP records"*.

Nothing was broken. The entry is deliberate and must stay: the browser
suite drives the retrieval path through it precisely where no real
mapping is approved, and giving the fixture its own key is what ended an
earlier defect where selecting the REAL `FBL1N@6400` silently fell
through to synthetic rows. What was missing was any gate on WHERE it is
offered.

Two rules, both pinned here:

1. It is hidden when the server is connected to a real-archive database.
2. Hiding it from the MENU is not enough - it must be unreachable by
   key, or the fix is cosmetic.
"""
from __future__ import annotations

import pytest

from app.api.v1.catalogue_routes import (
    PRODUCTION_DATABASES,
    _serves_real_archive,
)
from app.contract.catalogue import CATALOGUE
from app.core.settings import get_settings
from app.datasets.execution_class import ExecutionClass, classify


@pytest.fixture(autouse=True)
def _clear_settings_cache() -> object:
    """`get_settings` is `lru_cache`d, so each case must reset it."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


class TestTheGateKeysOnTheConnectedDatabase:
    def test_the_production_database_is_named(self) -> None:
        """Guard: an empty set would make every check below vacuous."""
        assert PRODUCTION_DATABASES, "no database named - the gate is inert"
        assert "historical_data" in PRODUCTION_DATABASES

    def test_a_real_archive_database_hides_the_fixture(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("DB_NAME", "historical_data")
        assert _serves_real_archive() is True

    def test_a_test_database_still_offers_the_fixture(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Both directions.

        If this failed, the browser suite would lose the dataset it uses
        to exercise retrieval without an approved mapping - so the gate
        must NOT be a blanket removal.
        """
        monkeypatch.setenv("DB_NAME", "sap_provision_test")
        assert _serves_real_archive() is False

    def test_an_unreadable_configuration_fails_closed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An unusable config hides the fixture rather than risking it.

        The opposite default would show fabricated records beside
        1,392,252 reconciled ones whenever configuration broke.
        """
        monkeypatch.setenv("APP_ENV", "not-a-valid-environment")
        assert _serves_real_archive() is True

    def test_the_gate_does_not_key_on_app_env(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """APP_ENV defaults to `local`, so keying on it FAILS OPEN.

        A production server started without APP_ENV set would show the
        fixture. The connected database cannot be forgotten into the
        wrong state in the same way.
        """
        monkeypatch.setenv("DB_NAME", "historical_data")
        monkeypatch.setenv("APP_ENV", "local")
        assert _serves_real_archive() is True, (
            "the gate flipped with APP_ENV while the database still "
            "held the real archive - it is keyed on the wrong signal"
        )


class TestTheFixtureIsStillDefined:
    """The gate hides it; it must not have been deleted."""

    def test_the_synthetic_entry_still_exists(self) -> None:
        assert "FBL1N@6400-SYNTHETIC" in CATALOGUE

    def test_exactly_one_catalogue_entry_is_synthetic(self) -> None:
        """If a second appeared, the gate's scope would need review."""
        synthetic = sorted(
            key for key, entry in CATALOGUE.items()
            if classify(entry.dataset_id) is ExecutionClass.SYNTHETIC_FIXTURE
        )
        assert synthetic == ["FBL1N@6400-SYNTHETIC"], (
            f"unexpected synthetic entries: {synthetic}"
        )

    def test_the_real_fbl1n_datasets_are_never_gated(self) -> None:
        """A control: the gate must not catch real data.

        Both real FBL1N datasets are REAL_APPROVED and carry real
        reconciled rows - hiding either would be the defect this fix
        exists to avoid, in the opposite direction.
        """
        for key in ("FBL1N@6400", "FBL1N@1885"):
            entry = CATALOGUE[key]
            assert classify(entry.dataset_id) is not (
                ExecutionClass.SYNTHETIC_FIXTURE
            ), f"{key} would be hidden by the synthetic gate"
