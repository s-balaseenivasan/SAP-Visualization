"""Administration: users and the log. Nothing else (owner 2026-12-09).

Owner: *"only i want admin user -> create user, reset password, log /
normal user -> use application and see all data"*, keeping deactivation.

Routes (every one requires an ACTIVE ADMINISTRATOR, re-read from the
database on each request by the user store - never trusted from the page):

    GET  /admin/users                      list, search, page
    POST /admin/users                      create, as administrator or user
    POST /admin/users/{id}/password        reset password (also unlocks)
    POST /admin/users/{id}/activation      deactivate / reactivate
    GET  /admin/log                        user administration + sign-ins

What this surface deliberately does NOT do:
* **No password hash ever leaves the server**; no plaintext is echoed or logged.
* **No hard delete.** A deactivated user keeps their row, so the log can
  always name them.
* **No self-deactivation**, and the database refuses to deactivate the last
  active administrator (revision 0064 trigger).
* **No permission groups, grants or per-user data scope** - retired by
  revisions 0063 and 0064. Every active user sees every published record.
"""
from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Any, Literal

import psycopg
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.api.deps import AppContainer, Authenticated, container, current_user, verify_csrf
from app.auth.authorization import authorize_administration
from app.auth.passwords import (
    MIN_PASSWORD_LENGTH,
    PasswordPolicyError,
    hash_password,
)
from app.auth.user_admin_store import (
    UsernameAlreadyExists,
    UserRow,
    activity_log_page,
    create_user,
    is_last_admin_violation,
    record_change,
    set_password,
    user_page,
    user_summary,
)
from app.contract.envelope import ok
from app.errors.taxonomy import AppError, Category

router = APIRouter(tags=["administration"], prefix="/admin")

MAX_PAGE_SIZE = 200


def _pool(c: AppContainer) -> Any:
    pool = getattr(c, "pool", None)
    if pool is None:
        raise AppError(
            Category.DATABASE_UNAVAILABLE,
            context={"reason": "no_connection_pool_configured"},
        )
    return pool


def _admin(auth: Authenticated) -> Any:
    """The calling administrator, or AUTHORIZATION_DENIED."""
    authorize_administration(auth.user)
    return auth.user


def _serialise_user(r: UserRow) -> dict[str, Any]:
    """The ONE user shape every route returns. No credential field exists."""
    return {
        "user_id": r.user_id,
        "username": r.username,
        "display_name": r.display_name,
        "email": r.email,
        "department": r.department,
        "role": "administrator" if r.is_admin else "user",
        "is_admin": r.is_admin,
        "is_active": r.is_active,
        "locked_until": r.locked_until.isoformat() if r.locked_until else None,
        "last_login_at": r.last_login_at.isoformat() if r.last_login_at else None,
        "must_change_password": r.must_change_password,
    }


def _reject_blank(value: str, field: str) -> str:
    """A whitespace-only name passes `min_length` and is not a name."""
    cleaned = value.strip()
    if not cleaned:
        raise AppError(Category.SELECTION_INVALID,
                       context={"reason": f"{field}_is_blank"})
    return cleaned


def _validate_email(email: str | None) -> str | None:
    """Match `user_account_email_shape` (`email IS NULL OR email LIKE '%@%'`)."""
    if email is None or not email.strip():
        return None
    cleaned = email.strip()
    if "@" not in cleaned:
        raise AppError(Category.SELECTION_INVALID,
                       context={"reason": "email_missing_at_sign"})
    return cleaned


def _validate_user_id(user_id: str) -> str:
    try:
        return str(uuid.UUID(user_id))
    except ValueError as exc:
        raise AppError(
            Category.SELECTION_INVALID,
            detail="Invalid user identifier.",
            context={"reason": "invalid_user_id"},
        ) from exc


def _hash_or_refuse(password: str) -> str:
    """Hash a candidate; a policy breach is a 400 that never echoes it."""
    try:
        return hash_password(password)
    except PasswordPolicyError as exc:
        raise AppError(
            Category.SELECTION_INVALID,
            context={"reason": "password_policy", "detail": str(exc)},
        ) from exc


# --------------------------------------------------------------- users ---

@router.get("/users")
def users(
    auth: Annotated[Authenticated, Depends(current_user)],
    c: Annotated[AppContainer, Depends(container)],
    search: Annotated[str | None, Query(max_length=128)] = None,
    active_only: bool = False,
    page_size: int = 50,
    offset: int = 0,
    status: Literal["active", "deactivated"] | None = None,
    role: Literal["administrator", "user"] | None = None,
    sort: Literal["username", "display_name", "role", "status", "last_signed_in"] = "username",
    direction: Literal["asc", "desc"] = "asc",
) -> dict:
    """One page of users. Filtering and paging happen in SQL."""
    _admin(auth)
    size = max(1, min(page_size, MAX_PAGE_SIZE))
    start = max(0, offset)
    with _pool(c).connection() as conn, conn.cursor() as cur:
        rows, total = user_page(
            cur, search=search, active=True if active_only else None if status is None else status == "active",
            administrator=None if role is None else role == "administrator",
            sort=sort, descending=direction == "desc", limit=size, offset=start,
        )
    return ok(
        [_serialise_user(r) for r in rows],
        pagination={
            "total": total,
            "page_size": size,
            "offset": start,
            "has_more": start + len(rows) < total,
        },
    )


class CreateUserRequest(BaseModel):
    """A new account. `username` is immutable once created: the log stores
    names as text, so a rename would re-point history at someone else."""

    username: str = Field(min_length=1, max_length=64)
    display_name: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=1024)
    is_admin: bool = False
    email: str | None = Field(default=None, max_length=256)
    department: str | None = Field(default=None, max_length=128)


@router.post("/users", dependencies=[Depends(verify_csrf)])
def create(
    body: CreateUserRequest,
    auth: Annotated[Authenticated, Depends(current_user)],
    c: Annotated[AppContainer, Depends(container)],
) -> dict:
    """Create a user or an administrator; account, role and log row commit together."""
    actor = _admin(auth)
    username = _reject_blank(body.username, "username")
    display_name = _reject_blank(body.display_name, "display_name")
    email = _validate_email(body.email)
    password_hash = _hash_or_refuse(body.password)
    role = "administrator" if body.is_admin else "user"

    with _pool(c).connection() as conn, conn.cursor() as cur:
        try:
            user_id = create_user(
                cur, username=username, display_name=display_name,
                password_hash=password_hash, is_admin=body.is_admin,
                email=email, department=body.department,
            )
        except UsernameAlreadyExists as exc:
            record_change(
                cur, actor_username=actor.username, actor_user_id=actor.user_id,
                subject_user_id=actor.user_id, change_type="USER_CREATE",
                outcome="REFUSED", new_value=username,
                detail="username already in use",
            )
            conn.commit()
            raise AppError(Category.INTEGRITY_VIOLATION,
                           context={"reason": "username_exists"}) from exc

        record_change(
            cur, actor_username=actor.username, actor_user_id=actor.user_id,
            subject_user_id=user_id, change_type="USER_CREATE",
            outcome="SUCCESS", new_value=role,
            detail=f"username={username}",
        )
        summary = user_summary(cur, user_id)
        conn.commit()
    return ok(_serialise_user(summary) if summary else {"user_id": user_id})


class PasswordResetRequest(BaseModel):
    """An administrator-set password. `must_change_password` defaults TRUE:
    the administrator knows it, so the account is not solely the user's
    until they replace it."""

    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=1024)
    must_change_password: bool = True


@router.post("/users/{user_id}/password", dependencies=[Depends(verify_csrf)])
def reset_password(
    user_id: str,
    body: PasswordResetRequest,
    auth: Annotated[Authenticated, Depends(current_user)],
    c: Annotated[AppContainer, Depends(container)],
) -> dict:
    """Set a new password, clear any lockout, end the user's live sessions.

    Revocation is part of the reset: a reset exists to end someone else's
    access, and a session cookie is resolved without the password.
    """
    actor = _admin(auth)
    password_hash = _hash_or_refuse(body.password)
    pool = _pool(c)
    user_id = _validate_user_id(user_id)
    with pool.connection() as conn, conn.cursor() as cur:
        summary = user_summary(cur, user_id)
        if summary is None:
            raise AppError(Category.NOT_FOUND, context={"user_id": user_id})
        set_password(cur, user_id=user_id, password_hash=password_hash,
                     must_change_password=body.must_change_password)
        # No value, previous or new: the log records THAT it changed.
        record_change(
            cur, actor_username=actor.username, actor_user_id=actor.user_id,
            subject_user_id=user_id, change_type="USER_PASSWORD_RESET",
            outcome="SUCCESS", detail="password reset; lockout cleared",
        )
        conn.commit()

    revoked = c.auth.sessions.revoke_all_for_user(user_id)
    c.auth.clear_user_lockout(summary.username)
    return ok({
        "user_id": user_id,
        "must_change_password": body.must_change_password,
        "unlocked": True,
        "sessions_revoked": revoked,
    })


class ActivationRequest(BaseModel):
    is_active: bool
    reason: str | None = Field(default=None, max_length=500)


@router.post("/users/{user_id}/activation", dependencies=[Depends(verify_csrf)])
def set_activation(
    user_id: str,
    body: ActivationRequest,
    auth: Annotated[Authenticated, Depends(current_user)],
    c: Annotated[AppContainer, Depends(container)],
) -> dict:
    """Activate or deactivate. Never deletes."""
    actor = _admin(auth)
    change = "USER_ACTIVATE" if body.is_active else "USER_DEACTIVATE"
    pool = _pool(c)
    user_id = _validate_user_id(user_id)
    with pool.connection() as conn, conn.cursor() as cur:
        if not body.is_active and actor.user_id == user_id:
            record_change(
                cur, actor_username=actor.username, actor_user_id=actor.user_id,
                subject_user_id=user_id, change_type=change, outcome="REFUSED",
                detail="an administrator may not deactivate their own account",
            )
            conn.commit()
            raise AppError(Category.AUTHORIZATION_DENIED,
                           context={"reason": "self_deactivation_refused"})

        current = user_summary(cur, user_id)
        if current is None:
            raise AppError(Category.NOT_FOUND, context={"user_id": user_id})

        try:
            cur.execute(
                """
                UPDATE sap_auth.user_account
                   SET is_active = %s,
                       deactivated_at = CASE WHEN %s THEN NULL ELSE now() END,
                       deactivated_by = CASE WHEN %s THEN NULL ELSE %s END,
                       updated_at = now()
                 WHERE user_id = %s::uuid
                """,
                (body.is_active, body.is_active, body.is_active,
                 actor.username, user_id),
            )
        except psycopg.errors.RestrictViolation as exc:
            if not is_last_admin_violation(exc):
                raise
            conn.rollback()
            record_change(
                cur, actor_username=actor.username, actor_user_id=actor.user_id,
                subject_user_id=user_id, change_type=change, outcome="REFUSED",
                detail="the last active administrator cannot be deactivated",
            )
            conn.commit()
            raise AppError(Category.INTEGRITY_VIOLATION,
                           context={"reason": "last_administrator_protected"}) from exc

        record_change(
            cur, actor_username=actor.username, actor_user_id=actor.user_id,
            subject_user_id=user_id, change_type=change, outcome="SUCCESS",
            previous_value=str(current.is_active), new_value=str(body.is_active),
            detail=body.reason,
        )
        conn.commit()

    if not body.is_active:
        # A deactivated account is refused on its next request anyway (the
        # store re-reads it); ending its sessions makes that immediate.
        c.auth.sessions.revoke_all_for_user(user_id)
    return ok({"user_id": user_id, "is_active": body.is_active})


# ----------------------------------------------------------------- log ---

@router.get("/log")
def log(
    auth: Annotated[Authenticated, Depends(current_user)],
    c: Annotated[AppContainer, Depends(container)],
    limit: int = 200,
    offset: int = 0,
    date_from: date | None = None,
    date_to: date | None = None,
    actor: Annotated[str | None, Query(max_length=128)] = None,
    event: Annotated[str | None, Query(max_length=64)] = None,
    subject: Annotated[str | None, Query(max_length=128)] = None,
) -> dict:
    """User administration and sign-in activity, newest first."""
    _admin(auth)
    if date_from is not None and date_to is not None and date_from > date_to:
        raise AppError(Category.SELECTION_INVALID, context={"reason": "inverted_audit_date_range"})
    size = max(1, min(limit, 1000))
    start = max(0, offset)
    with _pool(c).connection() as conn, conn.cursor() as cur:
        rows, total = activity_log_page(
            cur, limit=size, offset=start, date_from=date_from, date_to=date_to,
            actor=actor, event=event, subject=subject,
        )
    return ok([
        {**r, "occurred_at": r["occurred_at"].isoformat()
         if r.get("occurred_at") else None}
        for r in rows
    ], pagination={
        "total": total, "page_size": size, "offset": start,
        "has_more": start + len(rows) < total,
    })
