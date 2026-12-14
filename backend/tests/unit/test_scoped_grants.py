"""Scoped permission resolution (owner decision 2026-12-05 §7).

These are pure-function tests over `app.auth.grants`. The database-backed
behaviour lives in `tests/integration/test_admin_api_db.py`; this file pins
the RULES, which is where a subtle change would otherwise go unnoticed.
"""
from __future__ import annotations

import pytest

from app.auth.authorization import (
    authorize_dataset,
    companies_for_tcode,
    scope_for_dataset,
)
from app.auth.grants import (
    ADMINISTRATIVE_ACTIONS,
    EMPTY,
    WILDCARD,
    Action,
    EffectivePermissions,
    ScopeGrant,
)
from app.auth.models import Role, UserAccount

pytestmark = pytest.mark.unit

SRC = "SAP-ECC"


def grant(company: str, t_code: str, action: Action, group: str = "G") -> ScopeGrant:
    return ScopeGrant(
        source_system=SRC, company_code=company, t_code=t_code,
        action=action, group_name=group,
    )


class TestTheOwnersExample:
    """The exact scenario from the owner decision, as a test.

        Company 6400, FBL1N: View and Export
        Company 1885, FBL1N: View only
        Company 1885, ME2N:  No access

    None of these three was representable before: `UserAccount` held
    company_codes and t_codes as INDEPENDENT tuples, so granting
    {6400, 1885} x {FBL1N, ME2N} conferred all four combinations.
    """

    @pytest.fixture
    def permissions(self) -> EffectivePermissions:
        return EffectivePermissions(grants=(
            grant("6400", "FBL1N", Action.VIEW),
            grant("6400", "FBL1N", Action.EXPORT_EXCEL),
            grant("1885", "FBL1N", Action.VIEW),
        ))

    def test_6400_fbl1n_has_view_and_export(
        self, permissions: EffectivePermissions
    ) -> None:
        assert permissions.actions_for(SRC, "6400", "FBL1N") == {
            Action.VIEW, Action.EXPORT_EXCEL,
        }

    def test_1885_fbl1n_has_view_but_NOT_export(
        self, permissions: EffectivePermissions
    ) -> None:
        """The combination the old model could not express."""
        assert permissions.actions_for(SRC, "1885", "FBL1N") == {Action.VIEW}
        assert not permissions.allows(
            Action.EXPORT_EXCEL, source_system=SRC,
            company_code="1885", t_code="FBL1N",
        )

    def test_1885_me2n_has_no_access_at_all(
        self, permissions: EffectivePermissions
    ) -> None:
        assert permissions.actions_for(SRC, "1885", "ME2N") == frozenset()

    def test_the_unrequested_cross_product_is_absent(
        self, permissions: EffectivePermissions
    ) -> None:
        """6400 x ME2N was never granted and must not appear."""
        assert permissions.actions_for(SRC, "6400", "ME2N") == frozenset()


class TestDefaultDeny:
    def test_no_grants_means_no_access(self) -> None:
        assert EMPTY.actions_for(SRC, "6400", "FBL1N") == frozenset()
        assert not EMPTY.allows(
            Action.VIEW, source_system=SRC,
            company_code="6400", t_code="FBL1N",
        )

    def test_an_unknown_company_is_denied_not_defaulted(self) -> None:
        permissions = EffectivePermissions(
            grants=(grant("6400", "FBL1N", Action.VIEW),)
        )
        assert permissions.actions_for(SRC, "9999", "FBL1N") == frozenset()

    def test_a_different_source_system_is_denied(self) -> None:
        """Source system is part of the scope, not decoration. The
        measured defect where every user was granted `SYNTH-DEV` while
        the loader wrote `SYNTH` made rows invisible to everyone."""
        permissions = EffectivePermissions(
            grants=(grant("6400", "FBL1N", Action.VIEW),)
        )
        assert permissions.actions_for("OTHER", "6400", "FBL1N") == frozenset()


class TestTheWildcard:
    def test_a_wildcard_company_matches_any_company(self) -> None:
        permissions = EffectivePermissions(grants=(
            ScopeGrant(SRC, WILDCARD, "FBL1N", Action.VIEW, "G"),
        ))
        assert permissions.allows(Action.VIEW, source_system=SRC,
                                  company_code="6400", t_code="FBL1N")
        assert permissions.allows(Action.VIEW, source_system=SRC,
                                  company_code="1885", t_code="FBL1N")

    def test_a_wildcard_does_not_cross_into_another_dimension(self) -> None:
        """A wildcard company must not also widen the T-Code."""
        permissions = EffectivePermissions(grants=(
            ScopeGrant(SRC, WILDCARD, "FBL1N", Action.VIEW, "G"),
        ))
        assert not permissions.allows(Action.VIEW, source_system=SRC,
                                      company_code="6400", t_code="ME2N")

    def test_the_wildcard_is_a_literal_not_a_null(self) -> None:
        """A nullable wildcard reads as "unset" and is created by
        omission; a literal '*' has to be written deliberately."""
        assert WILDCARD == "*"


class TestOverlappingGroups:
    def test_two_groups_union_their_actions(self) -> None:
        permissions = EffectivePermissions(grants=(
            grant("6400", "FBL1N", Action.VIEW, "Viewers"),
            grant("6400", "FBL1N", Action.EXPORT_EXCEL, "Exporters"),
        ))
        assert permissions.actions_for(SRC, "6400", "FBL1N") == {
            Action.VIEW, Action.EXPORT_EXCEL,
        }

    def test_the_union_is_order_independent(self) -> None:
        """Determinism, stated as a test.

        Any "most specific wins" rule would need a precedence between
        groups, and there is no principled one - the outcome would depend
        on which group happened to be written first.
        """
        a = grant("6400", "FBL1N", Action.VIEW, "A")
        b = grant("6400", "FBL1N", Action.EXPORT_EXCEL, "B")
        assert (
            EffectivePermissions(grants=(a, b)).actions_for(SRC, "6400", "FBL1N")
            == EffectivePermissions(grants=(b, a)).actions_for(SRC, "6400", "FBL1N")
        )

    def test_a_narrow_grant_never_removes_a_broad_one(self) -> None:
        """There is no deny grant, so adding a row can only ADD access.

        This keeps the model monotonic: an administrator cannot lock
        somebody out by granting something.
        """
        broad = ScopeGrant(SRC, WILDCARD, WILDCARD, Action.VIEW, "Broad")
        narrow = grant("6400", "FBL1N", Action.VIEW, "Narrow")
        with_both = EffectivePermissions(grants=(broad, narrow))
        assert with_both.allows(Action.VIEW, source_system=SRC,
                                company_code="1885", t_code="ME2N")

    def test_origins_names_every_group_conferring_an_action(self) -> None:
        """Revoking one of two origins does not remove the access.

        An administrator who cannot see both will revoke one group and
        believe the job is done.
        """
        permissions = EffectivePermissions(grants=(
            grant("6400", "FBL1N", Action.VIEW, "Finance"),
            grant("6400", "FBL1N", Action.VIEW, "Audit"),
        ))
        assert permissions.origins(
            Action.VIEW, source_system=SRC,
            company_code="6400", t_code="FBL1N",
        ) == ("Audit", "Finance")


class TestAdministrativeActions:
    def test_administrative_actions_are_separated_from_data_actions(self) -> None:
        assert Action.MANAGE_USERS in ADMINISTRATIVE_ACTIONS
        assert Action.MANAGE_PERMISSIONS in ADMINISTRATIVE_ACTIONS
        assert Action.VIEW_AUDIT_LOG in ADMINISTRATIVE_ACTIONS
        assert Action.VIEW not in ADMINISTRATIVE_ACTIONS
        assert Action.EXPORT_EXCEL not in ADMINISTRATIVE_ACTIONS

    def test_has_any_ignores_scope(self) -> None:
        permissions = EffectivePermissions(grants=(
            ScopeGrant(WILDCARD, WILDCARD, WILDCARD, Action.MANAGE_USERS, "SA"),
        ))
        assert permissions.has_any(Action.MANAGE_USERS)
        assert not permissions.has_any(Action.APPROVE_PUBLICATION)


class TestExportIsScopedNotGlobal:
    def test_export_can_be_granted_for_one_company_only(self) -> None:
        """`authorize_export(user)` took NO scope argument, so export was
        all-or-nothing across every company a user could reach. That is
        the specific hole this model closes."""
        permissions = EffectivePermissions(grants=(
            grant("6400", "FBL1N", Action.EXPORT_EXCEL),
            grant("1885", "FBL1N", Action.VIEW),
        ))
        assert permissions.allows(Action.EXPORT_EXCEL, source_system=SRC,
                                  company_code="6400", t_code="FBL1N")
        assert not permissions.allows(Action.EXPORT_EXCEL, source_system=SRC,
                                      company_code="1885", t_code="FBL1N")

    def test_excel_and_csv_are_separate_permissions(self) -> None:
        permissions = EffectivePermissions(grants=(
            grant("6400", "FBL1N", Action.EXPORT_EXCEL),
        ))
        assert not permissions.allows(Action.EXPORT_CSV, source_system=SRC,
                                      company_code="6400", t_code="FBL1N")


class TestCompanyScopeIsNarrowedPerTCode:
    """The measured 2026-12-06 leak, pinned at the unit boundary.

    `archive_analyst` held company 1885 for FBL3N and FBL5N only, never
    for FBL1N. `authorize_tcode` passed (FBL1N is granted somewhere),
    `authorize_company` passed (1885 is granted somewhere), and
    `scope_for` then opened RLS to the FLAT UNION {1885, 6400} - so the
    FBL1N report served the company-1885 record and counted its 777.00
    INR: INR 18,169.10 over 95 rows, against the correct 17,392.10 / 94.

    Neither single-dimension check was wrong on its own. The defect was
    treating "passed both" as "passed the pair".
    """

    @pytest.fixture
    def analyst(self) -> UserAccount:
        return UserAccount(
            user_id="a-1",
            username="analyst",
            password_hash="x",
            display_name="Analyst",
            # Revision 0064: a plain user. The scope comes from the
            # catalogue, not from grants, and is still narrowed per T-Code.
            roles=(Role.USER,),
        )


    def test_the_rls_scope_for_fbl3n_excludes_the_other_company(
        self, analyst
    ) -> None:
        # The converse: narrowing must not simply pick one company.
        scope = scope_for_dataset(analyst, "FBL3N")
        assert scope.company_codes == ("1885",), scope.company_codes

    def test_every_granted_pair_is_allowed(self, analyst) -> None:
        # Both directions: the guard must not refuse real access.
        authorize_dataset(analyst, "6400", "FBL1N")
        authorize_dataset(analyst, "1885", "FBL3N")
        authorize_dataset(analyst, "1885", "FBL5N")




class TestAdministrativeGrantsConferNoData:
    """Owner 2026-12-07: "yes fix it".

    `companies_for_tcode` counted every grant on a T-Code, whatever its
    action, so Super Administrator's `(*, *, *)` MANAGE_IMPORT & co.
    matched every report. Measured in `historical_data`: `admin`, granted
    company 6400 only for ZFI114/ME2N/MB51/KE5Z/CJI3, was scoped to
    {1885, 6400} on each - only the dataset-version predicate kept a 1885
    row out. Administering imports is not seeing their data.
    """

    @staticmethod
    def _admin(*data: ScopeGrant) -> UserAccount:
        return UserAccount(
            user_id="s-1", username="super", password_hash="x",
            display_name="Super", roles=(Role.ADMINISTRATOR,),
        )

    def test_a_data_grant_is_scoped_to_its_own_company(self) -> None:
        user = self._admin(grant("6400", "ZFI114", Action.VIEW))
        assert companies_for_tcode(user, "ZFI114") == ("6400",)
        assert scope_for_dataset(user, "ZFI114").company_codes == ("6400",)


