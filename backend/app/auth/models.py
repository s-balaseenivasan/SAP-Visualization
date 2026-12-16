"""The local user account and its role (owner 2026-12-09).

TWO ROLES, NOTHING ELSE. Owner: *"only i want admin user -> create user,
reset password, log / normal user -> use application and see all data"*.

* **ADMINISTRATOR** - one row in `sap_auth.user_role_grant` (revision 0064).
  Uses the application like everyone else and, in addition, manages users
  and reads the log.
* **USER** - every other active account. Sees every PUBLISHED record of
  every T-Code (revision 0063); there is no per-user data scope.

Permission groups, scoped grants and the per-role permission flags
(`view_tcode`, `export_data`, `view_attachment`, `administer`) are retired.
`password_hash` never appears in a repr, a str or a log line.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class Role(str, Enum):
    """The two roles. Stable values: never renumber or reuse."""

    USER = "user"
    ADMINISTRATOR = "administrator"


@dataclass(frozen=True)
class UserAccount:
    user_id: str
    username: str
    password_hash: str = field(repr=False)
    display_name: str
    roles: tuple[Role, ...] = (Role.USER,)
    is_active: bool = True
    failed_attempts: int = 0
    locked_until: datetime | None = None
    must_change_password: bool = False
    mfa_enabled: bool = False
    totp_secret: str | None = field(default=None, repr=False)

    @property
    def is_admin(self) -> bool:
        return Role.ADMINISTRATOR in self.roles

    @property
    def role(self) -> Role:
        """The one role this account holds."""
        return Role.ADMINISTRATOR if self.is_admin else Role.USER

    def is_locked(self, now: datetime) -> bool:
        """True while a lockout is in force. Clock is injected, never read."""
        if self.locked_until is None:
            return False
        return now < self.locked_until

    def is_usable(self, now: datetime) -> bool:
        """An account may authenticate only when active and not locked."""
        return self.is_active and not self.is_locked(now)

    def __repr__(self) -> str:
        # Explicit, so adding a field can never silently start logging a
        # secret. The hash is not represented in any form, not even its
        # length - a length discloses the Argon2 parameters.
        return (
            f"UserAccount(user_id={self.user_id!r}, username={self.username!r}, "
            f"role={self.role.value!r}, is_active={self.is_active!r})"
        )

    __str__ = __repr__
