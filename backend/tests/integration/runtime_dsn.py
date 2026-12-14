"""Separate ADMIN and RUNTIME connection strings for the test suites.

§3: *"Keep administrator provisioning connections separate from runtime
connections."* §4: *"Privileged provisioning and negative-control tests
must use explicitly separate connections."*

WHY THIS MODULE EXISTS

The integration suites used one `DSN` for everything - seeding fixtures
AND the application pool. That made the application pool a superuser
connection in every test, so:

* the RLS policies were never actually exercised by the API tests (the
  measured 777.00 INR leak passed 2,437 tests), and
* once `connection_safety` began rejecting an authenticated superuser
  (§4), 51 API tests failed - correctly, because the pool was doing
  the forbidden thing.

So there are now two, by name, and they are not interchangeable:

    ADMIN_DSN   - `postgres`. Creates schemas, seeds fixtures, measures
                  the cluster, and provides the deliberately privileged
                  connection the negative controls need.
    runtime_dsn - a restricted login that CANNOT bypass RLS. Everything
                  that stands in for the running application.

WHAT HAPPENS WITHOUT THE RESTRICTED LOGIN

`runtime_dsn()` raises rather than silently falling back to `postgres`.
A fallback would make the whole suite pass against a superuser pool
again, which is precisely the condition that hid the original defect -
and a test that quietly tests the wrong thing is worse than one that
fails. Run `scripts/provision_runtime_logins.py` first.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Final

TEST_DB: Final[str] = os.environ.get("TEST_DB_NAME", "sap_provision_test")

#: The privileged connection. Provisioning and measurement ONLY.
ADMIN_DSN: Final[str] = (
    f"host=127.0.0.1 user=postgres dbname={TEST_DB}"
)

#: identity -> (login role, secret file)
#:
#: Names follow the project's own convention, built by
#: `db/bootstrap/10_login_roles.sql` as `sap_<role>_<env>` and already
#: documented in `config/env/.env.example` (`DB_USER=sap_app_local`).
#: The export worker runs as the `sap_reporting` login because export
#: is a read path - it needs no write privilege at all.
_RUNTIME_ENV: Final[str] = os.environ.get("RUNTIME_ENV", "local")

_RUNTIME_LOGINS: Final[dict[str, tuple[str, str]]] = {
    "app": (f"sap_app_{_RUNTIME_ENV}", "DB_PASSWORD"),
    "import": (f"sap_worker_{_RUNTIME_ENV}", "DB_IMPORT_PASSWORD"),
    "export": (f"sap_reporting_{_RUNTIME_ENV}", "DB_EXPORT_PASSWORD"),
    "migration": (f"sap_migration_{_RUNTIME_ENV}", "DB_MIGRATION_PASSWORD"),
}

_SECRETS_DIR: Final[Path] = Path(
    os.environ.get(
        "SECRETS_DIR",
        str(Path(__file__).resolve().parents[3] / "secrets"),
    )
)


class RuntimeLoginUnavailable(RuntimeError):
    """The restricted login or its secret is not provisioned."""


def _read_secret(name: str) -> str:
    path = _SECRETS_DIR / name
    try:
        value = path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise RuntimeLoginUnavailable(
            f"cannot read the secret {name!r} from {_SECRETS_DIR} - run "
            f"`python ../scripts/provision_runtime_logins.py` first. "
            f"Refusing to fall back to a superuser connection: that is "
            f"the condition that hid the original RLS defect."
        ) from exc
    if not value:
        raise RuntimeLoginUnavailable(f"the secret {name!r} is empty")
    return value


def runtime_dsn(which: str = "app") -> str:
    """A DSN for a restricted runtime login. Never `postgres`.

    The password is read from the secret file at call time and
    interpolated into the DSN. It is NOT returned anywhere a test
    prints, and the generated alphabet is URL-safe base64 so it needs
    no DSN quoting.
    """
    try:
        user, secret_name = _RUNTIME_LOGINS[which]
    except KeyError:
        raise RuntimeLoginUnavailable(
            f"unknown runtime identity {which!r}; "
            f"expected one of {sorted(_RUNTIME_LOGINS)}"
        ) from None
    password = _read_secret(secret_name)
    return (
        f"host=127.0.0.1 user={user} password={password} dbname={TEST_DB}"
    )


def runtime_login_name(which: str = "app") -> str:
    """The login role name, for assertions. Carries no secret."""
    return _RUNTIME_LOGINS[which][0]
