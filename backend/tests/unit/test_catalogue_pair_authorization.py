"""The catalogue offers exactly the (company, T-Code) pairs execution accepts.

Frontend audit S1, confirmed in code 2026-12-08: `catalogue_routes._is_authorized`
checked `authorize_tcode` and `authorize_company` independently - the flat
union - while execution (`retrieval_routes._require_entry`) also checks the
PAIR. So `archive_analyst` (1885 for FBL3N/FBL5N only, 6400 for FBL1N) was
offered FBL1N@1885 in the T-Code list and company dropdown, then refused on
Execute. Advertised and accepted need one rule.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from app.api.v1 import catalogue_routes
from app.auth.grants import Action, ScopeGrant
from app.auth.models import Role, UserAccount

SRC = "SAP-ECC"


def _grant(company: str, t_code: str) -> ScopeGrant:
    return ScopeGrant(source_system=SRC, company_code=company, t_code=t_code,
                      action=Action.VIEW, group_name="G")


def _auth() -> Any:
    user = UserAccount(
        user_id="a-1", username="analyst", password_hash="x",
        display_name="Analyst", roles=(Role.USER,),
    )
    return SimpleNamespace(user=user)




def test_granted_pairs_are_still_offered():
    auth = _auth()
    assert catalogue_routes._is_authorized(auth, "FBL1N", "6400") is True
    assert catalogue_routes._is_authorized(auth, "FBL3N", "1885") is True


