"""Account lookup, behind a Protocol so the HTTP layer never touches SQL.

Two implementations:

* `InMemoryUserStore` - development and tests. Deterministic, no database.
* `PostgresUserStore` (`pg_store.py`) - the real store, used whenever a pool
  is configured.

`find_by_username` returns `None` for an unknown user rather than raising.
The caller MUST still perform a dummy verification in that branch, or the
response time discloses which usernames exist - `app.auth.passwords`
provides `dummy_verify()` for exactly that.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Protocol

from .models import Role, UserAccount
from .passwords import hash_password


class UserStore(Protocol):
    def find_by_username(self, username: str) -> UserAccount | None: ...

    #: Required, not optional: every request re-reads the account behind a
    #: session so a deactivation or role change takes effect immediately instead of at
    #: the next login. A store without this would force the session layer
    #: to trust a snapshot taken at login time.
    def find_by_id(self, user_id: str) -> UserAccount | None: ...

    def replace(self, user: UserAccount) -> None: ...

    def update_password(
        self, user_id: str, password_hash: str, *, must_change_password: bool = False
    ) -> None: ...

    def update_mfa(
        self, user_id: str, *, totp_secret: str | None, mfa_enabled: bool
    ) -> None: ...


class InMemoryUserStore:
    """Development store. Usernames are matched case-insensitively."""

    def __init__(self, users: list[UserAccount] | None = None) -> None:
        self._by_name: dict[str, UserAccount] = {}
        self._by_id: dict[str, UserAccount] = {}
        for u in users or []:
            self.replace(u)

    def find_by_username(self, username: str) -> UserAccount | None:
        return self._by_name.get(username.strip().casefold())

    def find_by_id(self, user_id: str) -> UserAccount | None:
        return self._by_id.get(user_id)

    def replace(self, user: UserAccount) -> None:
        self._by_name[user.username.strip().casefold()] = user
        self._by_id[user.user_id] = user

    def update_password(
        self, user_id: str, password_hash: str, *, must_change_password: bool = False
    ) -> None:
        user = self._by_id.get(user_id)
        if user is None:
            raise KeyError(f"unknown user: {user_id}")
        self.replace(replace(
            user,
            password_hash=password_hash,
            must_change_password=must_change_password,
            failed_attempts=0,
            locked_until=None,
        ))

    def update_mfa(
        self, user_id: str, *, totp_secret: str | None, mfa_enabled: bool
    ) -> None:
        user = self._by_id.get(user_id)
        if user is None:
            raise KeyError(f"unknown user: {user_id}")
        self.replace(replace(user, totp_secret=totp_secret, mfa_enabled=mfa_enabled))

    def __len__(self) -> int:
        return len(self._by_name)


#: The development password. Local, synthetic, and never a real credential.
#: Lives here rather than in a settings default so it cannot be switched on
#: by an environment variable in a deployed environment: `development_users`
#: has to be called explicitly, and nothing on the production path calls it.
DEV_PASSWORD = "archive-dev-2026!"  # noqa: S105 - synthetic dev fixture


def development_users() -> InMemoryUserStore:
    """Development accounts. Used only when no pool exists.

    `archive_viewer` and `archive_analyst` are normal users (the names are
    historical); `archive_admin` is an administrator.
    Both see the whole published archive - the role decides only who may
    manage users and read the log.
    """
    pw = hash_password(DEV_PASSWORD)
    return InMemoryUserStore([
        UserAccount(
            user_id="11111111-1111-1111-1111-111111111111",
            username="archive_viewer",
            password_hash=pw,
            display_name="Archive Viewer",
            roles=(Role.USER,),
        ),
        UserAccount(
            user_id="22222222-2222-2222-2222-222222222222",
            username="archive_analyst",
            password_hash=pw,
            display_name="Archive Analyst",
            roles=(Role.USER,),
        ),
        UserAccount(
            user_id="33333333-3333-3333-3333-333333333333",
            username="archive_admin",
            password_hash=pw,
            display_name="Archive Administrator",
            roles=(Role.ADMINISTRATOR,),
        ),
    ])
