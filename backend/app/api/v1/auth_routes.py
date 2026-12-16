"""Login, logout and the current-user endpoint.

Cookie choices, stated once:

* `HttpOnly` - JavaScript cannot read the session id, so an XSS bug
  cannot exfiltrate it in one line.
* `SameSite=Lax` - blocks the cross-site form POST, while still allowing
  a normal top-level navigation back into the app.
* `Secure` in production-like environments only, because a local HTTP
  development server would otherwise never receive the cookie back and
  login would appear broken for a reason nobody can see.
* `Path=/` so a logout from any route clears it.

The CSRF cookie is deliberately NOT HttpOnly: the frontend has to read it
to echo it in the header. That is the double-submit pattern, and it is
safe precisely because knowing the token is useless without also being
able to set the cookie, which a cross-origin page cannot do.
"""
from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field

from app.api.deps import (
    CSRF_COOKIE,
    AppContainer,
    Authenticated,
    client_ip,
    container,
    current_session_user,
    new_csrf_token,
    utcnow,
    verify_csrf,
)
from app.contract.envelope import CONTRACT_VERSION, ok

router = APIRouter(tags=["auth"])


class LoginRequest(BaseModel):
    # Bounded at the edge: an unbounded password field would let a
    # megabyte string reach Argon2 and burn CPU before any limit applies.
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=1024)
    totp_code: str | None = Field(default=None, min_length=6, max_length=12)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=12, max_length=1024)


class TotpRequest(BaseModel):
    totp_code: str = Field(min_length=6, max_length=12)


def _user_payload(auth: Authenticated, c: AppContainer) -> dict[str, Any]:
    """What the frontend is told about the signed-in user.

    The role is all the UI needs: every active user sees every published
    record (revision 0063), and `is_admin` decides only whether the user
    administration and log screens are offered. The server checks the role
    again on every admin request. The hash, the failed-attempt counter and
    the lockout time are NOT included.
    """
    u = auth.user
    return {
        "user_id": u.user_id,
        "username": u.username,
        "display_name": u.display_name,
        "role": u.role.value,
        "is_admin": u.is_admin,
        "session_expires_at": auth.session.expires_at.isoformat(),
        # The IDLE window, so the frontend can warn before it closes. The
        # absolute end is `session_expires_at`; the idle end slides with
        # every request, so the client tracks it from its own activity.
        "idle_timeout_seconds": int(c.auth.sessions.idle_timeout.total_seconds()),
        "must_change_password": u.must_change_password,
        "mfa_required": not auth.session.mfa_verified,
        "mfa_verified": auth.session.mfa_verified,
        "mfa_enrolled": u.mfa_enabled,
    }


def _set_session_cookies(
    response: Response, c: AppContainer, session_id: str, csrf: str
) -> None:
    sec = c.settings.security
    response.set_cookie(
        sec.session_cookie_name, session_id,
        httponly=True,
        secure=sec.session_cookie_secure,
        samesite=sec.session_cookie_samesite,  # type: ignore[arg-type]
        path="/",
        max_age=int(c.auth.sessions.absolute_timeout.total_seconds()),
    )
    response.set_cookie(
        CSRF_COOKIE, csrf,
        httponly=False,   # the frontend must read it to echo it
        secure=sec.session_cookie_secure,
        samesite=sec.session_cookie_samesite,  # type: ignore[arg-type]
        path="/",
        max_age=int(c.auth.sessions.absolute_timeout.total_seconds()),
    )


@router.post("/auth/login")
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    c: Annotated[AppContainer, Depends(container)],
) -> dict[str, Any]:
    """Authenticate and open a session.

    No CSRF check here: there is no session to protect yet, and requiring
    a token before one has been issued would make the first login
    impossible.
    """
    sec = c.settings.security
    local_auth_allowed = (
        not c.settings.environment.is_production_like
        or sec.local_auth_enabled
    )
    require_mfa = sec.local_auth_enabled and sec.local_auth_require_mfa
    result = c.auth.login(
        username=body.username,
        password=body.password,
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
        now=utcnow(),
        totp_code=body.totp_code,
        require_mfa=require_mfa,
        local_auth_allowed=local_auth_allowed,
    )
    csrf = new_csrf_token()
    _set_session_cookies(response, c, result.session.session_id, csrf)
    auth = Authenticated(user=result.user, session=result.session)
    return ok(_user_payload(auth, c), contract_version=CONTRACT_VERSION)


@router.post("/auth/logout")
def logout(
    request: Request,
    response: Response,
    c: Annotated[AppContainer, Depends(container)],
    _csrf: Annotated[None, Depends(verify_csrf)],
) -> dict[str, Any]:
    """Revoke the current session.

    Deliberately NOT dependent on `current_user`: an expired session must
    still be clearable. Requiring a valid session to log out leaves a
    user stuck with a dead cookie they cannot shed.
    """
    cookie_name = c.settings.security.session_cookie_name
    session_id = request.cookies.get(cookie_name)
    if session_id:
        c.auth.logout(session_id)
    sec = c.settings.security
    response.delete_cookie(
        cookie_name,
        path="/",
        secure=sec.session_cookie_secure,
        httponly=True,
        samesite=sec.session_cookie_samesite,  # type: ignore[arg-type]
    )
    response.delete_cookie(
        CSRF_COOKIE,
        path="/",
        secure=sec.session_cookie_secure,
        httponly=False,
        samesite=sec.session_cookie_samesite,  # type: ignore[arg-type]
    )
    return ok({"signed_out": True})


@router.get("/auth/me")
def me(
    auth: Annotated[Authenticated, Depends(current_session_user)],
    c: Annotated[AppContainer, Depends(container)],
) -> dict[str, Any]:
    """The signed-in user. Used by the frontend to restore a session."""
    return ok(_user_payload(auth, c), contract_version=CONTRACT_VERSION)


@router.post("/auth/change-password", dependencies=[Depends(verify_csrf)])
def change_password(
    body: ChangePasswordRequest,
    auth: Annotated[Authenticated, Depends(current_session_user)],
    c: Annotated[AppContainer, Depends(container)],
) -> dict[str, Any]:
    """Allow an authenticated user to replace their own password."""
    updated = c.auth.change_password(
        user=auth.user,
        current_password=body.current_password,
        new_password=body.new_password,
        current_session_id=auth.session.session_id,
    )
    refreshed = Authenticated(user=updated, session=auth.session)
    return ok(_user_payload(refreshed, c), contract_version=CONTRACT_VERSION)


@router.post("/auth/mfa/setup", dependencies=[Depends(verify_csrf)])
def mfa_setup(
    auth: Annotated[Authenticated, Depends(current_session_user)],
    c: Annotated[AppContainer, Depends(container)],
) -> dict[str, Any]:
    """Generate a pending TOTP secret for the signed-in user."""
    secret, uri = c.auth.begin_mfa_setup(user=auth.user)
    return ok({"secret": secret, "otpauth_uri": uri}, contract_version=CONTRACT_VERSION)


@router.post("/auth/mfa/confirm", dependencies=[Depends(verify_csrf)])
def mfa_confirm(
    body: TotpRequest,
    request: Request,
    auth: Annotated[Authenticated, Depends(current_session_user)],
    c: Annotated[AppContainer, Depends(container)],
) -> dict[str, Any]:
    """Confirm TOTP enrollment and mark this session MFA-verified."""
    updated, session = c.auth.confirm_mfa_setup(
        user=auth.user,
        session_id=auth.session.session_id,
        totp_code=body.totp_code,
        ip=client_ip(request),
        now=utcnow(),
    )
    refreshed = Authenticated(user=updated, session=session)
    return ok(_user_payload(refreshed, c), contract_version=CONTRACT_VERSION)


@router.post("/auth/mfa/verify", dependencies=[Depends(verify_csrf)])
def mfa_verify(
    body: TotpRequest,
    request: Request,
    auth: Annotated[Authenticated, Depends(current_session_user)],
    c: Annotated[AppContainer, Depends(container)],
) -> dict[str, Any]:
    """Verify a TOTP code for an MFA-pending session."""
    session = c.auth.verify_mfa(
        user=auth.user,
        session_id=auth.session.session_id,
        totp_code=body.totp_code,
        ip=client_ip(request),
        now=utcnow(),
    )
    refreshed = Authenticated(user=auth.user, session=session)
    return ok(_user_payload(refreshed, c), contract_version=CONTRACT_VERSION)
