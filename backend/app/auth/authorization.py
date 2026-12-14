"""Authorisation checks and RLS scope construction.

THE RULE, owner 2026-12-09: *"no permission management need this app, all
user seen all data"*. Every AUTHENTICATED, ACTIVE user may see, total,
export and open the attachments of every PUBLISHED dataset. There is no
per-user data scope any more.

What still refuses:

* an INACTIVE account, on every data path;
* ADMINISTRATIVE actions (`ADMINISTRATIVE_ACTIONS`) for anyone who is not
  an ADMINISTRATOR (revision 0064: one role row, no permission groups);
* `VIEW_RESTRICTED_PROVENANCE` (raw source bytes) for everyone;
* unpublished data, in the DATABASE: revision 0063 replaced every per-user
  RLS policy with "published versions only", so even raw SQL as `sap_app`
  cannot read an IMPORTING, LOADED or SUPERSEDED version.

The session scope (`SessionScope`) is still built, so the pooled-connection
machinery and the restricted-evidence gate keep their contract. It now
names every company in the catalogue and both source systems; the fact
table policies no longer read it.

COMPANY CODE IS NOT PLANT CODE. Nothing in this module accepts a plant.
"""
from __future__ import annotations

from typing import Final

from app.db.session import SessionScope
from app.errors.taxonomy import AppError, Category

from .grants import ADMINISTRATIVE_ACTIONS, Action
from .models import UserAccount

#: Actions every active user holds on every published dataset.
DATA_ACTIONS: Final[frozenset[Action]] = frozenset({
    Action.VIEW,
    Action.EXECUTE_REPORT,
    Action.VIEW_TOTALS,
    Action.EXPORT_EXCEL,
    Action.EXPORT_CSV,
    Action.EXPORT_BACKGROUND,
    Action.VIEW_ATTACHMENT,
    Action.DOWNLOAD_ATTACHMENT,
})

#: The archive's source systems: the real extract and the synthetic fixture.
ARCHIVE_SOURCE_SYSTEMS: Final[tuple[str, ...]] = ("SAP-ECC", "SYNTH-DEV")


def _require_active(user: UserAccount) -> None:
    if not user.is_active:
        raise AppError(
            Category.AUTHORIZATION_DENIED,
            context={"user_id": user.user_id, "reason": "inactive_account"},
        )


def archive_company_codes(t_code: str | None = None) -> tuple[str, ...]:
    """Every company the catalogue holds, optionally for one T-Code."""
    from app.contract.catalogue import CATALOGUE

    codes = {e.company_code for e in CATALOGUE.values() if t_code in (None, e.t_code)}
    return tuple(sorted(codes))


def authorize_tcode(user: UserAccount, t_code: str) -> None:
    """Any active user may open any T-Code."""
    _require_active(user)


def authorize_company(user: UserAccount, company_code: str) -> None:
    """Any active user may see any company. `company_code` is BUKRS, never WERKS."""
    _require_active(user)


def authorize_source(user: UserAccount, source_system: str) -> None:
    _require_active(user)


def authorize_export(user: UserAccount) -> None:
    """Any active user may export what they can see."""
    _require_active(user)


def authorize_attachment(user: UserAccount) -> None:
    """Any active user may open attachments. This is the PERMISSION check only:
    whether a file was delivered is the attachment service's question (Q5)."""
    _require_active(user)


def authorize_administration(user: UserAccount) -> None:
    """Allow an administrative action: an ACTIVE administrator only."""
    _require_active(user)
    if not user.is_admin:
        raise AppError(
            Category.AUTHORIZATION_DENIED,
            context={"user_id": user.user_id, "reason": "not_an_administrator"},
        )


def _archive_scope(user: UserAccount, t_code: str | None) -> SessionScope:
    _require_active(user)
    companies = archive_company_codes(t_code) or archive_company_codes()
    return SessionScope(
        company_codes=companies,
        source_systems=ARCHIVE_SOURCE_SYSTEMS,
        user_id=user.user_id,
    )


def scope_for(user: UserAccount) -> SessionScope:
    """The session scope for a cross-T-Code request: the whole archive."""
    return _archive_scope(user, None)


def scope_for_dataset(user: UserAccount, t_code: str) -> SessionScope:
    """The session scope for one T-Code: every company that T-Code holds."""
    return _archive_scope(user, t_code)


def companies_for_tcode(user: UserAccount, t_code: str) -> tuple[str, ...]:
    """Every company the catalogue holds for `t_code`; the same for every active user."""
    _require_active(user)
    return archive_company_codes(t_code)


def authorize_dataset(user: UserAccount, company_code: str, t_code: str) -> None:
    """Any active user may see any (company, T-Code) the archive holds."""
    _require_active(user)


def authorize_action(
    user: UserAccount,
    action: Action,
    *,
    source_system: str,
    company_code: str,
    t_code: str,
) -> None:
    """Data actions: any active user. Administrative actions: an administrator.

    Everything else - `VIEW_RESTRICTED_PROVENANCE`, raw source bytes - is
    refused for everyone. It was never part of what the owner asked users
    or administrators to have.
    """
    _require_active(user)
    if action in DATA_ACTIONS:
        return
    if action in ADMINISTRATIVE_ACTIONS and user.is_admin:
        return
    raise AppError(
        Category.AUTHORIZATION_DENIED,
        context={"user_id": user.user_id, "action": action.value,
                 "company_code": company_code, "t_code": t_code,
                 "source_system": source_system,
                 "reason": "action_not_permitted"},
    )


__all__ = [
    "ADMINISTRATIVE_ACTIONS",
    "ARCHIVE_SOURCE_SYSTEMS",
    "DATA_ACTIONS",
    "archive_company_codes",
    "authorize_action",
    "authorize_administration",
    "authorize_attachment",
    "authorize_company",
    "authorize_dataset",
    "authorize_export",
    "authorize_source",
    "authorize_tcode",
    "companies_for_tcode",
    "scope_for",
    "scope_for_dataset",
]
