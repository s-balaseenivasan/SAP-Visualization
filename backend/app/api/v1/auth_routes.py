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
    current_user,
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
    result = c.auth.login(
        username=body.username,
        password=body.password,
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
        now=utcnow(),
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
    response.delete_cookie(cookie_name, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    return ok({"signed_out": True})


@router.get("/auth/me")
def me(
    auth: Annotated[Authenticated, Depends(current_user)],
    c: Annotated[AppContainer, Depends(container)],
) -> dict[str, Any]:
    """The signed-in user. Used by the frontend to restore a session."""
    return ok(_user_payload(auth, c), contract_version=CONTRACT_VERSION)
