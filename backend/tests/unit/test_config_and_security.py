"""Wave 1.2 tests: settings validation, secret redaction, env templates.

Requirement 6: environment validation, secret redaction, database role
isolation, configuration failure handling.
"""
from __future__ import annotations

import io
import logging
import re
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.unit, pytest.mark.security]

BACKEND = Path(__file__).resolve().parents[2]
ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND))

from app.core.health import Status, liveness, readiness  # noqa: E402
from app.core.logging import (  # noqa: E402
    RedactionFilter,
    configure_logging,
    set_correlation_id,
)
from app.core.redaction import (  # noqa: E402
    MASK,
    is_sap_sensitive_key,
    is_secret_key,
    redact_mapping,
    redact_text,
)
from app.core.secrets import (  # noqa: E402
    ChainedSecretProvider,
    EnvSecretProvider,
    FileSecretProvider,
    SecretProvider,
    SecretValue,
)
from app.core.settings import (  # noqa: E402
    ConfigurationError,
    DatabaseRole,
    Environment,
    load_settings,
)

SECRET = "Hunter2-pa55word"
PROD = {"APP_ENV": "production", "DB_PASSWORD": SECRET,
        "DB_SSLMODE": "require", "ENTRA_TENANT_ID": "t-guid"}


# ------------------------------------------------------------ redaction ---
class TestRedaction:
    @pytest.mark.parametrize("key", [
        "password", "DB_PASSWORD", "db_password", "AZURE_CLIENT_SECRET",
        "api_key", "x_api_key", "access_token", "connection_string",
        "private_key", "session_key", "authorization",
    ])
    def test_secret_keys_detected(self, key):
        assert is_secret_key(key)

    @pytest.mark.parametrize("key", ["username", "db_host", "port", "app_env"])
    def test_non_secret_keys_untouched(self, key):
        assert not is_secret_key(key)

    @pytest.mark.parametrize("key", ["PERNR", "personnel_number", "iban", "gstin"])
    def test_sap_sensitive_keys_detected(self, key):
        assert is_sap_sensitive_key(key)

    @pytest.mark.parametrize("text", [
        f"postgresql://user:{SECRET}@host:5432/db",
        f"DB_PASSWORD={SECRET}",
        f"password={SECRET}",
        f"host=db password={SECRET} sslmode=require",
        f'SAP_DB_PASSWORD: "{SECRET}"',
        f"AZURE_CLIENT_SECRET={SECRET}",
        f"entra_client_secret={SECRET}",
    ])
    def test_secret_never_survives_redaction(self, text):
        out = redact_text(text)
        assert SECRET not in out
        assert MASK in out

    def test_prefixed_env_var_is_redacted(self):
        # regression: a \b boundary fails after '_', which would have
        # leaked the most common env-var spelling
        assert SECRET not in redact_text(f"DB_PASSWORD={SECRET}")

    def test_non_secrets_preserved(self):
        assert redact_text("username=sapapp host=db.internal") == \
               "username=sapapp host=db.internal"

    def test_nested_mapping_redacted(self):
        out = redact_mapping(
            {"user": "a", "db_password": SECRET,
             "nested": {"api_key": SECRET, "pernr": "0001"},
             "list": [{"token": SECRET}]})
        assert SECRET not in repr(out)
        assert out["user"] == "a"

    def test_recursion_depth_bounded(self):
        d: dict = {}
        cur = d
        for _ in range(50):
            cur["n"] = {}
            cur = cur["n"]
        redact_mapping(d)  # must not raise


# -------------------------------------------------------------- secrets ---
class TestSecretValue:
    def test_never_reveals_via_any_formatting(self):
        s = SecretValue(SECRET)
        # percent-formatting is exercised on purpose: SecretValue must
        # resist every rendering path, so UP031 is suppressed here.
        for rendered in (repr(s), str(s), f"{s}", f"{s}", "%s" % s):  # noqa: UP031
            assert SECRET not in rendered
            assert MASK in rendered

    def test_reveal_is_explicit(self):
        assert SecretValue(SECRET).reveal() == SECRET

    def test_truthiness_and_length(self):
        assert bool(SecretValue("x")) and not bool(SecretValue(""))
        assert len(SecretValue("abc")) == 3

    def test_env_provider(self, monkeypatch):
        monkeypatch.setenv("MY_SECRET", SECRET)
        assert EnvSecretProvider().get("MY_SECRET").reveal() == SECRET
        assert EnvSecretProvider().get("ABSENT") is None

    def test_file_provider(self, tmp_path):
        (tmp_path / "DB_PASSWORD").write_text(SECRET + "\n", encoding="utf-8")
        p = FileSecretProvider(str(tmp_path))
        assert p.get("DB_PASSWORD").reveal() == SECRET
        assert p.get("MISSING") is None

    def test_chained_prefers_first(self, tmp_path, monkeypatch):
        (tmp_path / "K").write_text("from-file", encoding="utf-8")
        monkeypatch.setenv("K", "from-env")
        chain = ChainedSecretProvider(FileSecretProvider(str(tmp_path)),
                                      EnvSecretProvider())
        assert chain.get("K").reveal() == "from-file"


# ------------------------------------------------------------- settings ---
class _NoSecrets(SecretProvider):
    """A provider holding no secrets at all.

    Used where a test must prove a REFUSAL to start without a credential. It
    cannot be an empty `ChainedSecretProvider`: that constructor rightly
    refuses to exist with no providers.
    """

    @property
    def name(self) -> str:
        return "none"

    def get(self, name: str) -> SecretValue | None:
        return None


class TestSettingsValidation:
    def test_local_defaults_load(self):
        s = load_settings({"APP_ENV": "local"})
        assert s.environment is Environment.LOCAL
        assert s.debug is True
        if (ROOT / "Attachments").is_dir():
            assert s.archive_data_root == ROOT / "Attachments"

    def test_explicit_archive_data_root_wins(self, tmp_path: Path):
        s = load_settings({"APP_ENV": "local", "ARCHIVE_DATA_ROOT": str(tmp_path)})
        assert s.archive_data_root == tmp_path

    @pytest.mark.parametrize("env", ["local", "dev", "test", "staging", "production"])
    def test_all_environments_recognised(self, env):
        extra = PROD if env in ("staging", "production") else {}
        s = load_settings({**extra, "APP_ENV": env})
        assert s.environment.value == env

    def test_unknown_environment_rejected(self):
        with pytest.raises(ConfigurationError, match="APP_ENV must be one of"):
            load_settings({"APP_ENV": "prod"})

    def test_valid_production_accepted(self):
        s = load_settings(PROD)
        assert s.environment.is_production_like
        assert s.debug is False

    @pytest.mark.parametrize("override,needle", [
        ({"DEBUG": "true"}, "debug must be false"),
        ({"DB_SSLMODE": "disable"}, "sslmode"),
        ({"REQUIRE_TLS": "false"}, "require_tls"),
        ({"SESSION_COOKIE_SECURE": "false"}, "session_cookie_secure"),
        ({"LOG_LEVEL": "DEBUG"}, "DEBUG risks leaking"),
        ({"DB_STATEMENT_TIMEOUT_MS": "0"}, "statement_timeout_ms"),
    ])
    def test_production_hardening_rejects(self, override, needle):
        with pytest.raises(ConfigurationError, match=re.escape(needle)):
            load_settings({**PROD, **override})

    def test_production_requires_password(self):
        """Production refuses to start without a database password.

        The provider is supplied EXPLICITLY and holds nothing. Removing
        `DB_PASSWORD` from the dict is not sufficient: a name absent from
        `env_map` falls through to `build_secret_provider`, which reads the
        ambient `SECRETS_DIR` - so on a machine with provisioned secrets (the
        documented way to run this suite) a real password file satisfied the
        requirement and this test passed without ever reaching the refusal.
        Measured: it failed only once `SECRETS_DIR` was set, which is the run
        configuration CLAUDE.md prescribes.
        """
        cfg = {k: v for k, v in PROD.items() if k != "DB_PASSWORD"}
        with pytest.raises(ConfigurationError, match="password is required"):
            load_settings(cfg, secret_provider=_NoSecrets())

    def test_local_allows_relaxed_settings(self):
        load_settings({"APP_ENV": "local", "DEBUG": "true", "DB_SSLMODE": "prefer"})

    def test_local_auth_allows_password_only_without_entra_or_mfa(self):
        s = load_settings({
            "APP_ENV": "production",
            "DB_PASSWORD": SECRET,
            "DB_SSLMODE": "require",
            "LOCAL_AUTH_ENABLED": "true",
            "LOCAL_AUTH_REQUIRE_MFA": "false",
        })
        assert s.security.local_auth_enabled is True
        assert s.security.local_auth_require_mfa is False
        assert s.security.entra_tenant_id is None

    def test_redaction_cannot_be_disabled(self):
        with pytest.raises(ConfigurationError, match="redact_secrets"):
            load_settings({"APP_ENV": "local", "LOG_REDACT_SECRETS": "false"})

    def test_pool_bounds_enforced(self):
        with pytest.raises(ConfigurationError, match="pool_max_size"):
            load_settings({"APP_ENV": "local", "DB_POOL_MIN": "20", "DB_POOL_MAX": "5"})

    def test_bad_integer_reported_clearly(self):
        with pytest.raises(ConfigurationError, match="expected an integer"):
            load_settings({"APP_ENV": "local", "DB_PORT": "abc"})

    def test_port_range_enforced(self):
        with pytest.raises(ConfigurationError):
            load_settings({"APP_ENV": "local", "DB_PORT": "99999"})

    def test_all_db_roles_accepted(self):
        for role in DatabaseRole:
            s = load_settings({"APP_ENV": "local", "DB_ROLE": role.value})
            assert s.database.role is role


class TestSettingsDoNotLeak:
    def test_dsn_masks_password_by_default(self):
        s = load_settings(PROD)
        assert SECRET not in s.database.dsn()
        assert MASK in s.database.dsn()

    def test_dsn_reveals_only_on_request(self):
        s = load_settings(PROD)
        assert SECRET in s.database.dsn(reveal=True)

    def test_repr_does_not_leak(self):
        s = load_settings(PROD)
        assert SECRET not in repr(s.database)
        assert SECRET not in repr(s)

    def test_safe_dump_does_not_leak(self):
        s = load_settings(PROD)
        assert SECRET not in repr(s.safe_dump())

    def test_validation_error_does_not_leak_secret(self):
        with pytest.raises(ConfigurationError) as exc:
            load_settings({**PROD, "DEBUG": "true"})
        assert SECRET not in str(exc.value)


# -------------------------------------------------------------- logging ---
class TestLoggingRedaction:
    def _capture(self, emit) -> str:
        s = load_settings({"APP_ENV": "dev", "LOG_JSON": "true"})
        configure_logging(s)
        buf = io.StringIO()
        logging.getLogger().handlers[0].stream = buf
        emit(logging.getLogger("t"))
        return buf.getvalue()

    def test_message_redacted(self):
        out = self._capture(lambda lg: lg.info(f"dsn postgresql://u:{SECRET}@h/db"))
        assert SECRET not in out and MASK in out

    def test_extra_fields_redacted(self):
        out = self._capture(lambda lg: lg.warning(
            "cfg", extra={"db_password": SECRET, "user": "sapapp"}))
        assert SECRET not in out and "sapapp" in out

    def test_exception_traceback_redacted(self):
        def emit(lg):
            try:
                raise RuntimeError(f"boom password={SECRET}")
            except RuntimeError:
                lg.exception("failed")
        assert SECRET not in self._capture(emit)

    def test_correlation_id_present(self):
        set_correlation_id("cid-xyz")
        assert "cid-xyz" in self._capture(lambda lg: lg.info("hello"))

    def test_filter_applies_without_formatter(self):
        rec = logging.LogRecord("n", logging.INFO, __file__, 1,
                                f"password={SECRET}", (), None)
        RedactionFilter().filter(rec)
        assert SECRET not in rec.getMessage()


# --------------------------------------------------------------- health ---
class TestHealth:
    def test_liveness_never_touches_db(self):
        assert liveness().status is Status.PASS

    def test_readiness_passes_when_probes_pass(self):
        s = load_settings({"APP_ENV": "local"})
        r = readiness(s, db_probe=lambda: (Status.PASS, "ok"),
                      rls_probe=lambda: (Status.PASS, "enforced"))
        assert r.status is Status.PASS and len(r.checks) == 3

    def test_readiness_fails_when_db_fails(self):
        s = load_settings({"APP_ENV": "local"})
        r = readiness(s, db_probe=lambda: (Status.FAIL, "unreachable"))
        assert r.status is Status.FAIL

    def test_probe_exception_does_not_leak_detail(self):
        s = load_settings({"APP_ENV": "local"})

        def boom():
            raise RuntimeError(f"connect failed password={SECRET}")

        r = readiness(s, db_probe=boom)
        assert r.status is Status.FAIL
        assert SECRET not in repr(r.to_detailed_dict())
        assert r.checks[1].detail == "RuntimeError"

    def test_public_body_is_status_only(self):
        s = load_settings({"APP_ENV": "local"})
        body = readiness(s, db_probe=lambda: (Status.PASS, "ok")).to_public_dict()
        assert set(body) == {"status"}


# ------------------------------------------------------- env templates ---
SECRET_KEYS = ("PASSWORD", "SECRET", "TOKEN", "APIKEY", "API_KEY", "CREDENTIAL")
PLACEHOLDER = re.compile(r"^<[^>]+>$")


def _env_files() -> list[Path]:
    return sorted((ROOT / "config" / "env").glob(".env*"))


class TestEnvTemplates:
    def test_templates_exist(self):
        names = {p.name for p in _env_files()}
        assert {".env.example", ".env.production.example"} <= names

    def test_only_example_files_are_committed(self):
        for p in _env_files():
            assert p.name.endswith(".example"), f"{p.name} is not a template"

    def test_secret_values_are_placeholders_only(self):
        offenders = []
        for p in _env_files():
            for i, raw in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, val = line.partition("=")
                val = val.split("#")[0].strip()
                if any(s in key.upper() for s in SECRET_KEYS) and val:
                    # booleans/paths are settings, not secret material
                    if val.lower() in {"true", "false"} or val.startswith("/"):
                        continue
                    if not PLACEHOLDER.match(val):
                        offenders.append(f"{p.name}:{i} {key}={val}")
        assert not offenders, f"non-placeholder secret values: {offenders}"

    def test_production_template_is_hardened(self):
        text = (ROOT / "config" / "env" / ".env.production.example").read_text(encoding="utf-8")
        for expected in ("APP_ENV=production", "DEBUG=false", "REQUIRE_TLS=true",
                         "SESSION_COOKIE_SECURE=true", "LOG_JSON=true"):
            assert expected in text
        assert "DB_SSLMODE=verify-full" in text
        assert "LOG_LEVEL=DEBUG" not in text

    def test_production_template_actually_validates(self):
        """The shipped production template must survive real validation."""
        text = (ROOT / "config" / "env" / ".env.production.example").read_text(encoding="utf-8")
        env: dict[str, str] = {}
        for raw in text.splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            env[k.strip()] = v.split("#")[0].strip()
        env["DB_PASSWORD"] = SECRET          # injected from the secret store
        env["ENTRA_CLIENT_SECRET"] = SECRET
        s = load_settings(env)
        assert s.environment is Environment.PRODUCTION

    def test_gitignore_excludes_real_env_files(self):
        gi = (ROOT / ".gitignore").read_text(encoding="utf-8")
        assert ".env" in gi and "!*.example" in gi


# ----------------------------------------------------------- db session ---
from app.core.settings import DatabaseSettings  # noqa: E402
from app.db.connection_safety import (  # noqa: E402
    EffectiveIdentity,
    UnsafeConnectionError,
    assert_connection_is_safe,
)
from app.db.session import (  # noqa: E402
    ScopeError,
    SessionScope,
    apply_session_scope,
    pool_kwargs,
    role_is_read_only,
)
from app.errors.taxonomy import AppError, Category  # noqa: E402


class _FakeCursor:
    """Records statements, and answers the identity probe.

    `apply_session_scope` READS the session's effective role back from
    PostgreSQL rather than assuming the SET ROLE produced it, so a fake
    must answer that query. The identity it reports is explicit and
    parameterised: a fake that silently claimed to be safe would let a
    regression in the verification itself pass unnoticed, which is the
    same class of defect as the inert RLS control it exists to catch.

    The reported identity does NOT change in response to the recorded
    `SET ROLE`. These are unit tests of the statement sequence; whether
    SET ROLE actually yields a non-bypass role is a property of
    PostgreSQL and is measured in the integration suite.
    """

    def __init__(
        self,
        *,
        current_user: str = "sap_app",
        session_user: str = "sap_app_login",
        superuser: bool = False,
        bypassrls: bool = False,
        inherits_bypassrls: bool = False,
        authenticated_superuser: bool = False,
        authenticated_bypassrls: bool = False,
    ) -> None:
        self.calls: list[tuple[str, tuple]] = []
        # Column order must match `_IDENTITY_SQL`. Separate
        # `authenticated_*` flags because a SET ROLE changes the
        # effective identity and NOT the authenticated one - the
        # distinction §4 requires.
        self._identity = (
            current_user,
            session_user,
            superuser,
            bypassrls,
            inherits_bypassrls,
            authenticated_superuser,
            authenticated_bypassrls,
        )
        self._last_was_identity_probe = False

    def execute(self, query, params=()):
        self.calls.append((query, params))
        self._last_was_identity_probe = "current_user" in query

    def fetchone(self):
        if self._last_was_identity_probe:
            return self._identity
        return None

    @property
    def scope_calls(self) -> list[tuple[str, tuple]]:
        """The recorded statements with the identity probe removed.

        Assertions about the scope sequence should not have to be
        rewritten every time the safety check changes its own SQL.
        """
        return [c for c in self.calls if "current_user" not in c[0]]


def _settings_written(cur) -> set[str]:
    """Which `app.*` session settings a scope application wrote.

    Used instead of counting `set_config` calls. A count is a proxy: it
    breaks whenever a setting is added (it did, when §10 introduced
    `app.restricted_evidence`) and it never asserted that the RIGHT
    variables were written - so a scope that set `app.company_codes`
    twice and `app.source_systems` never would have passed.
    """
    names: set[str] = set()
    for query, _params in cur.scope_calls:
        if "set_config" not in query:
            continue
        match = re.search(r"'(app\.[a-z_]+)'", query)
        if match:
            names.add(match.group(1))
    return names


class TestSessionScope:
    def test_valid_scope_accepted(self):
        s = SessionScope(("6400", "1885"), ("ECC-PRD",))
        assert s.company_codes == ("6400", "1885")

    def test_empty_company_codes_rejected(self):
        with pytest.raises(ScopeError, match="company code"):
            SessionScope((), ("ECC-PRD",))

    def test_empty_source_systems_rejected(self):
        with pytest.raises(ScopeError, match="source system"):
            SessionScope(("6400",), ())

    @pytest.mark.parametrize("bad", ["6400'; DROP TABLE x--", "64 00", "a" * 11, ""])
    def test_malformed_company_code_rejected(self, bad):
        with pytest.raises(ScopeError, match="invalid company code"):
            SessionScope((bad,), ("ECC-PRD",))

    def test_malformed_source_system_rejected(self):
        with pytest.raises(ScopeError, match="invalid source system"):
            SessionScope(("6400",), ("ECC'; --",))

    def test_scope_applied_as_bound_parameters(self):
        cur = _FakeCursor()
        apply_session_scope(cur, SessionScope(("6400",), ("ECC-PRD",), "u1"))
        # The role change is FIRST: the scope variables survive it,
        # whereas reading rows before it would read them with RLS inert.
        assert cur.scope_calls[0][0] == "SET ROLE sap_app"
        assert _settings_written(cur) == {
            "app.company_codes",
            "app.source_systems",
            "app.user_id",
            "app.restricted_evidence",
        }
        for query, params in cur.scope_calls[1:]:
            assert "set_config" in query
            assert "%s" in query          # bound, never interpolated
            assert "6400" not in query    # value is not in the SQL text
            assert params

    def test_the_role_change_comes_before_any_read(self):
        """Setting the scope without becoming a non-bypass role applies
        NO authorization: RLS does not apply to a superuser, so every
        row is returned with the policies in place and the variables
        set. Measured on the real request path - a 6400-only user was
        served a company 1885 record."""
        cur = _FakeCursor()
        apply_session_scope(cur, SessionScope(("6400",), ("ECC-PRD",)))
        assert cur.calls[0][0].startswith("SET ROLE")
        # And nothing is read before the identity is verified: the probe
        # sits between the role change and the first set_config.
        assert "current_user" in cur.calls[1][0]

    def test_the_role_cannot_be_an_arbitrary_identifier(self):
        """SET ROLE cannot take a bound parameter, so the identifier is
        validated rather than trusted."""
        from app.db.session import assume_scoped_role

        with pytest.raises(ScopeError, match="refusing to SET ROLE"):
            assume_scoped_role(_FakeCursor(), "sap_app; DROP SCHEMA x")

    def test_an_importer_can_keep_its_own_role(self):
        """`assume_role=False` exists for a caller that has already
        assumed one - an importer running as sap_worker must not be
        switched to sap_app mid-transaction. It is not a way to skip
        the control."""
        cur = _FakeCursor()
        apply_session_scope(
            cur, SessionScope(("6400",), ("ECC-PRD",)), assume_role=False
        )
        assert all("set_config" in q for q, _ in cur.scope_calls)
        # WHICH settings, not how many. A count is a proxy that breaks
        # whenever a new session setting is added - as it did when
        # `app.restricted_evidence` arrived in §10 - and it never said
        # that the right variables were written. These names are the
        # actual contract with the RLS policies.
        assert _settings_written(cur) == {
            "app.company_codes",
            "app.source_systems",
            "app.restricted_evidence",
        }
        # It keeps its role, but it is NOT exempt from verification.
        assert any("current_user" in q for q, _ in cur.calls)

    def test_user_id_optional(self):
        cur = _FakeCursor()
        apply_session_scope(cur, SessionScope(("6400",), ("ECC-PRD",)))
        # No `user_id` on the scope, so `app.user_id` is not written -
        # but the two RLS variables and the evidence gate always are.
        assert _settings_written(cur) == {
            "app.company_codes",
            "app.source_systems",
            "app.restricted_evidence",
        }

    def test_the_restricted_evidence_gate_defaults_closed(self):
        """§10: raw source evidence is restricted to authorized users.

        `sap_config.import_quarantine_event` has FORCE RLS with a policy
        admitting RESTRICTED rows only when `app.restricted_evidence` is
        `'on'`. Measured 2026-12-06: the policy existed and **nothing in
        `app/` ever set the flag**, so RESTRICTED evidence was
        unreachable by every application path.

        Written explicitly as `'off'` on every scope application rather
        than left unset. Unset already fails closed (the policy
        `COALESCE`s to `'off'`), but a pooled connection that carried an
        OPEN gate to its next borrower would show raw source values to a
        request that never asked for them.
        """
        cur = _FakeCursor()
        apply_session_scope(cur, SessionScope(("6400",), ("ECC-PRD",)))
        gate = [
            params
            for query, params in cur.scope_calls
            if "app.restricted_evidence" in query
        ]
        assert gate == [("off",)]


class TestUnsafeConnectionsFailClosed:
    """§3: *"An unsafe connection must fail closed rather than silently
    return unauthorized records."*

    Every test here asserts the REFUSAL. The measured defect was that a
    request on a superuser connection returned another company's
    records and reported success, so the only acceptable outcome for an
    unsafe identity is that no query runs at all.
    """

    def test_a_superuser_connection_is_refused(self):
        cur = _FakeCursor(current_user="postgres", superuser=True)
        with pytest.raises(AppError) as exc:
            apply_session_scope(cur, SessionScope(("6400",), ("ECC-PRD",)))
        assert exc.value.category is Category.DATABASE_UNAVAILABLE

    def test_a_superuser_that_has_already_set_role_is_still_refused(self):
        """§4: *"A runtime connection authenticated as a superuser must
        be rejected even if it subsequently executes SET ROLE
        sap_app."*

        Measured 2026-12-05 on a real connection: after `SET ROLE
        sap_app` on a `postgres` session, `current_user` was `sap_app`,
        RLS DID apply and **0** out-of-scope rows were returned - so an
        effective-identity check alone accepts it. One `RESET ROLE`
        later the same session returned the company-1885 row.

        The standing escalation path is the defect, not the momentary
        state. This is the case the first version of the check missed.
        """
        cur = _FakeCursor(
            current_user="sap_app",            # the SET ROLE worked
            session_user="postgres",           # ...but this is who logged in
            superuser=False,
            bypassrls=False,
            authenticated_superuser=True,
            authenticated_bypassrls=True,
        )
        with pytest.raises(AppError) as exc:
            apply_session_scope(cur, SessionScope(("6400",), ("ECC-PRD",)))
        assert exc.value.category is Category.DATABASE_UNAVAILABLE
        assert "RESET ROLE" in exc.value.context["causes"]

    def test_the_authenticated_identity_is_read_not_assumed(self):
        """Both identities come from PostgreSQL in one query.

        `session_user` cannot be derived from `current_user`, and
        assuming they are equal is exactly what hid the case above.
        """
        identity = EffectiveIdentity(
            current_user="sap_app",
            session_user="postgres",
            is_superuser=False,
            can_bypass_rls=False,
            inherits_bypass_rls=False,
            authenticated_is_superuser=True,
            authenticated_can_bypass_rls=True,
        )
        assert not identity.is_safe
        assert identity.is_recognised  # name says sap_app, and it lies
        causes = " ".join(identity.why_unsafe())
        assert "AUTHENTICATED" in causes

    def test_a_restricted_login_is_accepted(self):
        """The paired positive: a login that is a member of sap_app and
        holds no escalation attribute must be SERVED. Rejecting it would
        make the whole least-privilege deployment unusable."""
        cur = _FakeCursor(
            current_user="sap_app_login",
            session_user="sap_app_login",
        )
        apply_session_scope(cur, SessionScope(("6400",), ("ECC-PRD",)))
        assert any("set_config" in q for q, _ in cur.calls)

    def test_a_bypassrls_connection_is_refused(self):
        """A role can be granted BYPASSRLS without being a superuser,
        and its name would not change - which is why the attribute is
        read rather than the configuration trusted."""
        cur = _FakeCursor(current_user="sap_app", bypassrls=True)
        with pytest.raises(AppError):
            apply_session_scope(cur, SessionScope(("6400",), ("ECC-PRD",)))

    def test_an_unexpected_but_powerless_role_is_SERVED_not_refused(self):
        """The safety test is the PRIVILEGE, never the name.

        Measured 2026-12-05: a login user holding neither `rolsuper` nor
        `rolbypassrls`, merely INHERITING `sap_app`, saw 99 rows and
        **0** out-of-scope company-1885 rows with no SET ROLE at all -
        fully protected - while `postgres` saw 100 including the 1885
        row. An earlier version of this check refused such a connection
        by name, which would have blocked a correct least-privilege
        deployment while still accepting a role called `sap_app` that
        had since been granted BYPASSRLS.

        This test exists to stop the name check coming back.
        """
        cur = _FakeCursor(current_user="it_app_login")
        apply_session_scope(cur, SessionScope(("6400",), ("ECC-PRD",)))
        assert any("set_config" in q for q, _ in cur.calls), (
            "a powerless identity must be served: RLS is enforced on "
            "its attributes, not its name"
        )

    def test_an_unrecognised_identity_is_logged(self, caplog):
        """Served, but not silently: an identity the application does
        not recognise is a configuration smell."""
        import logging

        cur = _FakeCursor(current_user="it_app_login")
        with caplog.at_level(logging.WARNING):
            apply_session_scope(cur, SessionScope(("6400",), ("ECC-PRD",)))
        assert any(
            "not a recognised runtime role" in r.message
            for r in caplog.records
        )

    def test_a_recognised_identity_logs_nothing(self, caplog):
        import logging

        cur = _FakeCursor(current_user="sap_app")
        with caplog.at_level(logging.WARNING):
            apply_session_scope(cur, SessionScope(("6400",), ("ECC-PRD",)))
        assert not [
            r for r in caplog.records
            if "recognised runtime role" in r.message
        ]

    def test_the_known_role_set_does_not_gate_safety(self):
        """`KNOWN_RUNTIME_ROLES` must stay advisory. If a future edit
        folds it back into `is_safe`, this fails."""
        powerless_but_unknown = EffectiveIdentity(
            current_user="nobody_in_particular",
            session_user="nobody_in_particular",
            is_superuser=False,
            can_bypass_rls=False,
            inherits_bypass_rls=False,
        )
        assert powerless_but_unknown.is_safe
        assert not powerless_but_unknown.is_recognised

    def test_a_recognised_name_does_not_make_a_bypass_role_safe(self):
        """The other direction of the same error: a role KEEPS its name
        when it is granted BYPASSRLS."""
        renamed_hazard = EffectiveIdentity(
            current_user="sap_app",
            session_user="login",
            is_superuser=False,
            can_bypass_rls=True,
            inherits_bypass_rls=False,
        )
        assert renamed_hazard.is_recognised
        assert not renamed_hazard.is_safe

    def test_no_scope_is_applied_when_the_identity_is_unsafe(self):
        """The refusal must precede the scope, not follow it.

        If set_config ran first the session would be left scoped and
        unverified, and a later caller on the same pooled connection
        could read rows believing the scope was checked.
        """
        cur = _FakeCursor(current_user="postgres", superuser=True)
        with pytest.raises(AppError):
            apply_session_scope(cur, SessionScope(("6400",), ("ECC-PRD",)))
        assert not any("set_config" in q for q, _ in cur.calls)

    def test_the_refusal_does_not_leak_role_detail_to_the_client(self):
        """§3: *"Do not expose database administrator credentials
        through application configuration, logs or frontend
        responses."* The operator needs to know WHICH role and WHY;
        the client gets a generic message."""
        cur = _FakeCursor(current_user="postgres", superuser=True)
        with pytest.raises(AppError) as exc:
            apply_session_scope(cur, SessionScope(("6400",), ("ECC-PRD",)))
        assert "postgres" not in exc.value.detail
        assert "SUPERUSER" not in exc.value.detail.upper()
        # ...but it is diagnosable.
        assert "postgres" in exc.value.context["effective_identity"]
        assert "SUPERUSER" in exc.value.context["causes"]

    def test_every_reason_is_reported_not_just_the_first(self):
        """An operator fixing one cause should not have to rerun to
        discover the next."""
        identity = EffectiveIdentity(
            current_user="postgres",
            session_user="postgres",
            is_superuser=True,
            can_bypass_rls=True,
            inherits_bypass_rls=False,
        )
        assert len(identity.why_unsafe()) == 2

    def test_a_missing_pg_roles_row_is_unsafe(self):
        """Treating an undeterminable identity as safe would be the one
        interpretation that could serve data."""
        cur = _FakeCursor()
        cur.fetchone = lambda: None          # type: ignore[method-assign]
        with pytest.raises(UnsafeConnectionError):
            apply_session_scope(cur, SessionScope(("6400",), ("ECC-PRD",)))

    def test_there_is_no_way_to_skip_the_check(self):
        """A `force=` or `allow_superuser=` parameter would reintroduce
        the defect as a one-line change, so the signature must not
        offer one."""
        import inspect

        names = set(inspect.signature(apply_session_scope).parameters)
        for escape in ("force", "allow_superuser", "skip_check", "unsafe"):
            assert escape not in names
        safety = set(inspect.signature(assert_connection_is_safe).parameters)
        assert safety == {"cur"}


class TestPoolConfiguration:
    def test_pool_kwargs_carry_statement_timeout(self):
        db = DatabaseSettings(statement_timeout_ms=15_000)
        kw = pool_kwargs(db)
        assert "statement_timeout=15000" in kw["kwargs"]["options"]
        assert kw["min_size"] == 2 and kw["max_size"] == 10

    def test_pool_conninfo_contains_password_for_connection_only(self):
        db = DatabaseSettings(password=SecretValue(SECRET))
        assert SECRET in pool_kwargs(db)["conninfo"]   # needed to connect
        assert SECRET not in db.dsn()                   # but never when logged

    def test_reporting_role_flagged_read_only(self):
        assert role_is_read_only(DatabaseRole.REPORTING)
        assert not role_is_read_only(DatabaseRole.APP)


class TestRedactValue:
    """`redact_value` is the per-field entry point used when logging
    structured records. It was previously uncovered - which meant the
    SAP-sensitive-key branch, the control that keeps bank and tax identifiers
    out of logs, was never exercised.
    """

    def test_secret_key_name_masks_regardless_of_value(self):
        from app.core.redaction import redact_value
        assert redact_value("DB_PASSWORD", "hunter2") == MASK
        assert redact_value("api_key", 12345) == MASK
        assert redact_value("x-auth-token", None) == MASK

    def test_prefixed_and_suffixed_secret_keys_are_caught(self):
        """R-50: a `\b`-anchored pattern missed `SAP_DB_PASSWORD_PRIMARY`."""
        from app.core.redaction import redact_value
        for key in ("SAP_DB_PASSWORD", "DB_PASSWORD_PRIMARY",
                    "sap_client_secret_v2", "MY_APIKEY"):
            assert redact_value(key, "s3cr3t") == MASK, key

    def test_sap_sensitive_keys_mask_even_though_not_credentials(self):
        """Bank, tax and personnel identifiers are confidential SAP data, not
        secrets - they must still never reach a log."""
        from app.core.redaction import redact_value
        for key in ("IBAN", "bankn", "SWIFT", "GSTIN", "pan_number",
                    "permanent_account_no", "PERNR", "personnel_number",
                    "tin_no"):
            assert redact_value(key, "DE89370400440532013000") == MASK, key

    def test_ordinary_sap_business_keys_are_preserved(self):
        """Over-redaction destroys the archive's usefulness: a document number
        is not confidential and must survive."""
        from app.core.redaction import redact_value
        assert redact_value("belnr", "4900012345") == "4900012345"
        assert redact_value("lifnr", "1234567") == "1234567"
        assert redact_value("gjahr", 2017) == 2017
        assert redact_value("waers", "EUR") == "EUR"

    def test_non_string_values_pass_through_untouched(self):
        from decimal import Decimal

        from app.core.redaction import redact_value
        assert redact_value("dmbtr", Decimal("-1091062891.25")) == \
            Decimal("-1091062891.25")
        assert redact_value("rows", [1, 2, 3]) == [1, 2, 3]
        assert redact_value("ok", True) is True
        assert redact_value("missing", None) is None

    def test_a_safe_key_with_a_secret_inside_its_value_is_still_redacted(self):
        """The second line of defence: the key looked harmless but the value
        carried a credential."""
        from app.core.redaction import redact_value
        out = redact_value("message", "connecting with password=hunter2 now")
        assert "hunter2" not in out
        assert MASK in out

    def test_connection_string_in_a_safe_key_is_redacted(self):
        from app.core.redaction import redact_value
        out = redact_value("detail", "postgresql://sap_app:pw123@db.internal:5432/sap")
        assert "pw123" not in out
