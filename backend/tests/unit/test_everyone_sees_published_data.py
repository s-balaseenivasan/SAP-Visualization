"""Owner 2026-12-09: "no permission management need this app, all user seen all data".

Data access is the same for every ACTIVE user. What still refuses is
pinned here too, so opening data cannot quietly open the rest.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from app.auth.authorization import (
    ARCHIVE_SOURCE_SYSTEMS,
    DATA_ACTIONS,
    archive_company_codes,
    authorize_action,
    authorize_administration,
    authorize_attachment,
    authorize_company,
    authorize_dataset,
    authorize_export,
    authorize_tcode,
    scope_for,
    scope_for_dataset,
)
from app.auth.grants import ADMINISTRATIVE_ACTIONS, Action
from app.auth.models import Role, UserAccount
from app.contract.catalogue import CATALOGUE
from app.errors.taxonomy import AppError, Category


def _user(*, active: bool = True, roles: tuple[Role, ...] = ()) -> UserAccount:
    return UserAccount(
        user_id="u-1", username="someone", password_hash="x", display_name="Someone",
        roles=roles, is_active=active,
    )


class TestEveryActiveUserSeesEverything:
    def test_a_user_with_no_role_and_no_grant_sees_every_dataset(self) -> None:
        user = _user()
        for entry in CATALOGUE.values():
            authorize_tcode(user, entry.t_code)
            authorize_company(user, entry.company_code)
            authorize_dataset(user, entry.company_code, entry.t_code)
        authorize_export(user)
        authorize_attachment(user)

    def test_two_users_get_identical_scopes(self) -> None:
        a, b = _user(), _user(roles=(Role.ADMINISTRATOR,))
        assert scope_for(a).company_codes == scope_for(b).company_codes
        for entry in CATALOGUE.values():
            assert (scope_for_dataset(a, entry.t_code).company_codes
                    == scope_for_dataset(b, entry.t_code).company_codes)

    def test_the_scope_is_the_whole_catalogue(self) -> None:
        scope = scope_for(_user())
        assert set(scope.company_codes) == {e.company_code for e in CATALOGUE.values()}
        assert scope.source_systems == ARCHIVE_SOURCE_SYSTEMS
        assert set(scope_for_dataset(_user(), "FBL1N").company_codes) == {"6400", "1885"}

    def test_every_data_action_is_open(self) -> None:
        for action in DATA_ACTIONS:
            authorize_action(_user(), action, source_system="SAP-ECC",
                             company_code="1885", t_code="FBL3N")

    def test_archive_companies_come_from_the_catalogue(self) -> None:
        assert archive_company_codes() == tuple(sorted({e.company_code for e in CATALOGUE.values()}))


class TestWhatStillRefuses:
    @pytest.mark.parametrize("check", [
        lambda u: authorize_tcode(u, "FBL1N"),
        lambda u: authorize_dataset(u, "6400", "FBL1N"),
        lambda u: authorize_export(u),
        lambda u: authorize_attachment(u),
        lambda u: scope_for(u),
        lambda u: scope_for_dataset(u, "FBL1N"),
    ])
    def test_an_inactive_account_is_refused_everywhere(self, check) -> None:  # type: ignore[no-untyped-def]
        with pytest.raises(AppError) as exc:
            check(_user(active=False))
        assert exc.value.category is Category.AUTHORIZATION_DENIED

    def test_restricted_provenance_is_not_a_data_action(self) -> None:
        assert Action.VIEW_RESTRICTED_PROVENANCE not in DATA_ACTIONS
        with pytest.raises(AppError):
            authorize_action(_user(), Action.VIEW_RESTRICTED_PROVENANCE,
                             source_system="SAP-ECC", company_code="6400", t_code="FBL1N")

    def test_administrative_actions_stay_closed_to_ordinary_users(self) -> None:
        assert DATA_ACTIONS.isdisjoint(ADMINISTRATIVE_ACTIONS)
        for action in ADMINISTRATIVE_ACTIONS:
            with pytest.raises(AppError):
                authorize_action(_user(), action, source_system="*",
                                 company_code="*", t_code="*")
        with pytest.raises(AppError):
            authorize_administration(_user())


class TestTheDatabaseRule:
    """0063: the database refuses unpublished rows to every user alike."""

    @staticmethod
    def _rev():  # type: ignore[no-untyped-def]
        path = (Path(__file__).resolve().parents[2] / "alembic" / "versions"
                / "0063_every_user_sees_every_published_record.py")
        spec = importlib.util.spec_from_file_location("_rev_0063", path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_the_select_policy_is_published_only_and_names_no_user_setting(self) -> None:
        rule = self._rev()._PUBLISHED
        assert "state = 'PUBLISHED'" in rule
        assert "app.company_codes" not in rule and "app.source_systems" not in rule

    def test_every_fact_table_of_the_per_tcode_layout_is_covered(self) -> None:
        tables = {t for _s, t, _p, _c in self._rev().TABLES}
        assert {"fbl1n", "fbl3n", "fbl5n", "ksb1", "mb51", "me2n", "zfi114", "coois"} <= tables
