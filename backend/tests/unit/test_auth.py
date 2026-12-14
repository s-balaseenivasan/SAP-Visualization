"""B2: local authentication, sessions, rate limiting and authorisation.

Every clock value in this file is explicit. Nothing sleeps, and nothing
reads the wall clock inside the logic under test - a timing-dependent
security test that passes on a fast machine and fails on a slow one is
worse than no test.
"""
from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

pytestmark = [pytest.mark.unit, pytest.mark.security]

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))

from app.auth.authorization import (  # noqa: E402
    authorize_administration,
    authorize_attachment,
    authorize_company,
    authorize_export,
    authorize_source,
    authorize_tcode,
    scope_for,
)
from app.auth.models import (  # noqa: E402
    Role,
    UserAccount,
)
from app.auth.passwords import (  # noqa: E402
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    PasswordPolicyError,
    dummy_verify,
    hash_password,
    needs_rehash,
    validate_password_length,
    verify_password,
)
from app.auth.rate_limit import (  # noqa: E402
    DEFAULT_POLICY,
    LoginRateLimiter,
    RateLimitPolicy,
)
from app.auth.sessions import (  # noqa: E402
    InMemorySessionStore,
    Session,
    SessionManager,
    hash_client_value,
)
from app.errors.taxonomy import AppError, Category  # noqa: E402

# A fixed instant. Every relative time in the suite is derived from it.
T0 = datetime(2026, 12, 5, 9, 0, 0, tzinfo=UTC)

GOOD_PASSWORD = "Correct-Horse-Battery-Staple-9"  # noqa: S105 - test fixture
WRONG_PASSWORD = "Correct-Horse-Battery-Staple-8"  # noqa: S105 - test fixture


def make_user(**overrides: object) -> UserAccount:
    """An active normal user. Tests override what they care about."""
    defaults: dict[str, object] = {
        "user_id": "u-001",
        "username": "a.analyst",
        "password_hash": "$argon2id$v=19$m=65536,t=3,p=4$fake$fake",
        "display_name": "A Analyst",
        "roles": (Role.USER,),
        "is_active": True,
    }
    defaults.update(overrides)
    return UserAccount(**defaults)  # type: ignore[arg-type]  # kwargs are built above


# ===================================================================
# Passwords
# ===================================================================
class TestPasswordHashing:
    def test_hash_then_verify_round_trip(self) -> None:
        h = hash_password(GOOD_PASSWORD)
        assert h.startswith("$argon2id$")
        assert verify_password(h, GOOD_PASSWORD) is True

    def test_wrong_password_rejected(self) -> None:
        h = hash_password(GOOD_PASSWORD)
        assert verify_password(h, WRONG_PASSWORD) is False

    def test_salt_makes_two_hashes_of_one_password_differ(self) -> None:
        a = hash_password(GOOD_PASSWORD)
        b = hash_password(GOOD_PASSWORD)
        assert a != b, "identical hashes would mean no per-password salt"
        assert verify_password(a, GOOD_PASSWORD) is True
        assert verify_password(b, GOOD_PASSWORD) is True

    def test_malformed_stored_hash_returns_false_not_raise(self) -> None:
        # A corrupt row must not become a 500 on the sign-in path.
        for bad in ("", "not-a-hash", "$argon2id$garbage", "$2b$12$bcryptish"):
            assert verify_password(bad, GOOD_PASSWORD) is False

    def test_empty_candidate_password_rejected(self) -> None:
        h = hash_password(GOOD_PASSWORD)
        assert verify_password(h, "") is False


class TestPasswordLengthPolicy:
    def test_minimum_length_enforced(self) -> None:
        too_short = "a" * (MIN_PASSWORD_LENGTH - 1)
        with pytest.raises(PasswordPolicyError):
            hash_password(too_short)

    def test_minimum_length_boundary_accepted(self) -> None:
        exactly_min = "Ab3$" * 3  # 12 chars
        assert len(exactly_min) == MIN_PASSWORD_LENGTH
        validate_password_length(exactly_min)
        assert verify_password(hash_password(exactly_min), exactly_min) is True

    def test_maximum_length_enforced_on_hash(self) -> None:
        # Bounds Argon2 work: an unbounded input is a DoS vector.
        with pytest.raises(PasswordPolicyError):
            hash_password("x" * (MAX_PASSWORD_LENGTH + 1))

    def test_maximum_length_boundary_accepted(self) -> None:
        exactly_max = "y" * MAX_PASSWORD_LENGTH
        validate_password_length(exactly_max)

    def test_oversized_candidate_rejected_by_verify_without_hashing(self) -> None:
        h = hash_password(GOOD_PASSWORD)
        assert verify_password(h, "z" * (MAX_PASSWORD_LENGTH + 1)) is False

    def test_short_candidate_still_verifies_against_legacy_hash(self) -> None:
        # Policy applies when SETTING a password. An account hashed before
        # the policy tightened must not be locked out by it.
        from app.auth.passwords import _HASHER  # noqa: PLC0415

        legacy = _HASHER.hash("short")
        assert verify_password(legacy, "short") is True


class TestDummyVerify:
    def test_dummy_verify_always_false(self) -> None:
        assert dummy_verify() is False

    def test_unknown_user_takes_the_dummy_verify_path(self) -> None:
        # Models the HTTP layer's branch: an unknown username must still
        # spend one Argon2 verification, or timing enumerates accounts.
        known: dict[str, str] = {"known": hash_password(GOOD_PASSWORD)}
        calls: list[str] = []

        def authenticate(username: str, password: str) -> bool:
            stored = known.get(username)
            if stored is None:
                calls.append("dummy")
                return dummy_verify()
            calls.append("real")
            return verify_password(stored, password)

        assert authenticate("nobody", GOOD_PASSWORD) is False
        assert calls == ["dummy"]
        assert authenticate("known", GOOD_PASSWORD) is True
        assert calls == ["dummy", "real"]

    def test_dummy_verify_does_the_same_work_as_a_real_verify(self) -> None:
        # Not a timing assertion (flaky by nature). Instead: prove the
        # dummy hash uses the SAME Argon2 parameters as a live one, which
        # is what makes the work equal.
        from app.auth.passwords import _DUMMY_HASH  # noqa: PLC0415

        live = hash_password(GOOD_PASSWORD)
        # $argon2id$v=19$m=...,t=...,p=...$salt$hash
        assert _DUMMY_HASH.split("$")[1:4] == live.split("$")[1:4]


class TestNeedsRehash:
    def test_current_parameters_do_not_need_rehash(self) -> None:
        assert needs_rehash(hash_password(GOOD_PASSWORD)) is False

    def test_weaker_parameters_need_rehash(self) -> None:
        from argon2 import PasswordHasher  # noqa: PLC0415

        weak = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
        assert needs_rehash(weak.hash(GOOD_PASSWORD)) is True

    def test_malformed_hash_reported_as_needing_rehash(self) -> None:
        assert needs_rehash("not-a-hash") is True


class TestHashNeverLeaks:
    def test_password_hash_absent_from_user_account_repr_and_str(self) -> None:
        secret_hash = hash_password(GOOD_PASSWORD)
        user = make_user(password_hash=secret_hash)
        for rendered in (repr(user), str(user), f"{user}", f"{user!r}", format(user)):
            assert secret_hash not in rendered
            assert "password_hash" not in rendered
            # No fragment of the hash either.
            assert "argon2id" not in rendered
        # The useful identifiers are still there, so logs stay diagnosable.
        assert "u-001" in repr(user)
        assert "a.analyst" in repr(user)

    def test_session_id_absent_from_session_repr_and_str(self) -> None:
        store = InMemorySessionStore()
        mgr = SessionManager(
            store, idle_timeout=timedelta(minutes=30), absolute_timeout=timedelta(hours=8)
        )
        session = mgr.create(make_user(), T0)
        for rendered in (repr(session), str(session), f"{session}", f"{session!r}"):
            assert session.session_id not in rendered
            assert "session_id" not in rendered
        assert "u-001" in repr(session)

    def test_dataclass_field_repr_false_is_also_set(self) -> None:
        # Belt and braces: if someone deletes the explicit __repr__, the
        # dataclass-generated one must still omit the secret fields.
        from dataclasses import fields  # noqa: PLC0415

        hash_field = next(f for f in fields(UserAccount) if f.name == "password_hash")
        assert hash_field.repr is False
        sid_field = next(f for f in fields(Session) if f.name == "session_id")
        assert sid_field.repr is False


# ===================================================================
# Models / roles / permissions
# ===================================================================
class TestRoles:
    """Two roles only (revision 0064): ADMINISTRATOR, or a normal USER."""

    def test_there_are_exactly_two_roles(self) -> None:
        assert {r.value for r in Role} == {"user", "administrator"}

    def test_a_normal_user_is_not_an_administrator(self) -> None:
        user = make_user()
        assert user.is_admin is False
        assert user.role is Role.USER

    def test_the_administrator_role_makes_an_administrator(self) -> None:
        user = make_user(roles=(Role.ADMINISTRATOR,))
        assert user.is_admin is True
        assert user.role is Role.ADMINISTRATOR

    def test_no_permission_flags_remain(self) -> None:
        import app.auth.models as models  # noqa: PLC0415

        assert not hasattr(models, "Permission")
        assert not hasattr(models, "ROLE_PERMISSIONS")
        assert not hasattr(make_user(), "permissions")

    def test_account_is_frozen(self) -> None:
        from dataclasses import FrozenInstanceError  # noqa: PLC0415

        user = make_user()
        with pytest.raises(FrozenInstanceError):
            user.is_active = False  # type: ignore[misc]  # proving immutability


class TestAccountUsability:
    def test_inactive_account_is_not_usable(self) -> None:
        assert make_user(is_active=False).is_usable(T0) is False

    def test_locked_account_is_not_usable_until_the_deadline(self) -> None:
        user = make_user(locked_until=T0 + timedelta(minutes=10))
        assert user.is_locked(T0) is True
        assert user.is_usable(T0) is False
        # Exactly at the deadline the lock is over.
        assert user.is_locked(T0 + timedelta(minutes=10)) is False
        assert user.is_usable(T0 + timedelta(minutes=10)) is True

    def test_unlocked_active_account_is_usable(self) -> None:
        assert make_user().is_usable(T0) is True


# ===================================================================
# Sessions
# ===================================================================
IDLE = timedelta(minutes=30)
ABSOLUTE = timedelta(hours=8)


@pytest.fixture
def manager() -> SessionManager:
    return SessionManager(
        InMemorySessionStore(), idle_timeout=IDLE, absolute_timeout=ABSOLUTE
    )


class TestSessionCreation:
    def test_create_sets_both_windows(self, manager: SessionManager) -> None:
        s = manager.create(make_user(), T0)
        assert s.created_at == T0
        assert s.last_seen_at == T0
        assert s.expires_at == T0 + ABSOLUTE
        assert s.user_id == "u-001"

    def test_session_ids_are_long_and_unique(self, manager: SessionManager) -> None:
        ids = {manager.create(make_user(), T0).session_id for _ in range(50)}
        assert len(ids) == 50
        for sid in ids:
            # token_urlsafe(32) -> 43 base64url characters.
            assert len(sid) >= 43

    def test_create_refuses_inactive_account(self, manager: SessionManager) -> None:
        with pytest.raises(AppError) as exc:
            manager.create(make_user(is_active=False), T0)
        assert exc.value.category is Category.AUTHENTICATION_FAILED

    def test_create_refuses_locked_account(self, manager: SessionManager) -> None:
        user = make_user(locked_until=T0 + timedelta(minutes=5))
        with pytest.raises(AppError) as exc:
            manager.create(user, T0)
        assert exc.value.category is Category.AUTHENTICATION_FAILED

    def test_create_stores_only_hashed_client_values(
        self, manager: SessionManager
    ) -> None:
        ip_hash = hash_client_value("10.1.2.3")
        ua_hash = hash_client_value("Mozilla/5.0")
        s = manager.create(make_user(), T0, ip_hash=ip_hash, user_agent_hash=ua_hash)
        assert s.ip_hash == ip_hash
        assert s.ip_hash is not None
        assert "10.1.2.3" not in s.ip_hash

    def test_hash_client_value_preserves_absence(self) -> None:
        # "absent" must stay distinguishable from "present but unknown".
        assert hash_client_value(None) is None
        assert hash_client_value("") is not None

    def test_non_positive_timeouts_rejected(self) -> None:
        store = InMemorySessionStore()
        with pytest.raises(ValueError, match="idle_timeout"):
            SessionManager(store, idle_timeout=timedelta(0), absolute_timeout=ABSOLUTE)
        with pytest.raises(ValueError, match="absolute_timeout"):
            SessionManager(store, idle_timeout=IDLE, absolute_timeout=timedelta(0))


class TestSessionValidation:
    def test_valid_session_within_both_windows(self, manager: SessionManager) -> None:
        s = manager.create(make_user(), T0)
        got = manager.validate(s.session_id, T0 + timedelta(minutes=5))
        assert got.session_id == s.session_id

    def test_unknown_session_id_requires_authentication(
        self, manager: SessionManager
    ) -> None:
        with pytest.raises(AppError) as exc:
            manager.validate("no-such-session-id", T0)
        # Deliberately not SESSION_EXPIRED: that would confirm the id
        # had once existed.
        assert exc.value.category is Category.AUTHENTICATION_REQUIRED

    def test_idle_timeout_expires_the_session(self, manager: SessionManager) -> None:
        s = manager.create(make_user(), T0)
        with pytest.raises(AppError) as exc:
            manager.validate(s.session_id, T0 + IDLE + timedelta(seconds=1))
        assert exc.value.category is Category.SESSION_EXPIRED
        assert exc.value.context["reason"] == "idle_timeout"

    def test_idle_boundary_exactly_at_the_limit_is_still_valid(
        self, manager: SessionManager
    ) -> None:
        s = manager.create(make_user(), T0)
        assert manager.validate(s.session_id, T0 + IDLE).session_id == s.session_id

    def test_absolute_timeout_expires_the_session(self, manager: SessionManager) -> None:
        s = manager.create(make_user(), T0)
        # Keep it active throughout, so only the absolute limit can bite.
        now = T0
        while now < T0 + ABSOLUTE - IDLE:
            now += IDLE
            manager.touch(s.session_id, now)
        with pytest.raises(AppError) as exc:
            manager.validate(s.session_id, T0 + ABSOLUTE)
        assert exc.value.category is Category.SESSION_EXPIRED
        assert exc.value.context["reason"] == "absolute_timeout"

    def test_absolute_timeout_is_not_slidable_by_activity(
        self, manager: SessionManager
    ) -> None:
        # THE point of an absolute timeout. Touch it repeatedly inside the
        # idle window; expires_at must never move.
        s = manager.create(make_user(), T0)
        original_deadline = s.expires_at
        now = T0
        for _ in range(20):
            now += timedelta(minutes=20)
            if now >= original_deadline:
                break
            refreshed = manager.touch(s.session_id, now)
            assert refreshed.expires_at == original_deadline, "absolute deadline moved"
            assert refreshed.last_seen_at == now
        with pytest.raises(AppError) as exc:
            manager.validate(s.session_id, original_deadline)
        assert exc.value.category is Category.SESSION_EXPIRED
        assert exc.value.context["reason"] == "absolute_timeout"

    def test_absolute_expiry_wins_over_a_fresh_touch(
        self, manager: SessionManager
    ) -> None:
        # Both limits breached at once: report the absolute one, because a
        # session past its hard deadline is dead regardless of idleness.
        s = manager.create(make_user(), T0)
        with pytest.raises(AppError) as exc:
            manager.validate(s.session_id, T0 + ABSOLUTE + timedelta(days=1))
        assert exc.value.context["reason"] == "absolute_timeout"

    def test_an_expired_session_is_purged_from_the_store(
        self, manager: SessionManager
    ) -> None:
        store = InMemorySessionStore()
        mgr = SessionManager(store, idle_timeout=IDLE, absolute_timeout=ABSOLUTE)
        s = mgr.create(make_user(), T0)
        assert len(store) == 1
        with pytest.raises(AppError):
            mgr.validate(s.session_id, T0 + ABSOLUTE)
        assert len(store) == 0, "expired session left behind"


class TestSessionTouch:
    def test_touch_slides_the_idle_window(self, manager: SessionManager) -> None:
        s = manager.create(make_user(), T0)
        t1 = T0 + timedelta(minutes=25)
        manager.touch(s.session_id, t1)
        # Would have expired at T0+30m without the touch.
        got = manager.validate(s.session_id, t1 + timedelta(minutes=25))
        assert got.last_seen_at == t1

    def test_touch_on_an_expired_session_raises(self, manager: SessionManager) -> None:
        s = manager.create(make_user(), T0)
        with pytest.raises(AppError) as exc:
            manager.touch(s.session_id, T0 + IDLE + timedelta(minutes=1))
        assert exc.value.category is Category.SESSION_EXPIRED

    def test_touch_on_unknown_session_raises(self, manager: SessionManager) -> None:
        with pytest.raises(AppError) as exc:
            manager.touch("nope", T0)
        assert exc.value.category is Category.AUTHENTICATION_REQUIRED


class TestSessionRevocation:
    def test_revoke_invalidates_immediately(self, manager: SessionManager) -> None:
        s = manager.create(make_user(), T0)
        assert manager.revoke(s.session_id) is True
        with pytest.raises(AppError) as exc:
            manager.validate(s.session_id, T0 + timedelta(seconds=1))
        assert exc.value.category is Category.AUTHENTICATION_REQUIRED

    def test_revoking_twice_reports_nothing_removed(
        self, manager: SessionManager
    ) -> None:
        s = manager.create(make_user(), T0)
        assert manager.revoke(s.session_id) is True
        assert manager.revoke(s.session_id) is False

    def test_revoke_unknown_session_is_false_not_an_error(
        self, manager: SessionManager
    ) -> None:
        assert manager.revoke("never-existed") is False

    def test_revoke_all_for_user_is_logout_everywhere(
        self, manager: SessionManager
    ) -> None:
        user = make_user()
        mine = [manager.create(user, T0) for _ in range(3)]
        other = manager.create(make_user(user_id="u-002", username="b.other"), T0)

        assert manager.revoke_all_for_user("u-001") == 3
        for s in mine:
            with pytest.raises(AppError):
                manager.validate(s.session_id, T0)
        # Another user's session survives.
        assert manager.validate(other.session_id, T0).user_id == "u-002"

    def test_revoke_all_for_a_user_with_no_sessions_is_zero(
        self, manager: SessionManager
    ) -> None:
        assert manager.revoke_all_for_user("u-999") == 0


class TestInMemoryStore:
    def test_get_returns_none_for_missing_id(self) -> None:
        assert InMemorySessionStore().get("missing") is None

    def test_put_overwrites_the_same_id(self) -> None:
        store = InMemorySessionStore()
        s = Session(
            session_id="fixed-id", user_id="u-001",
            created_at=T0, last_seen_at=T0, expires_at=T0 + ABSOLUTE,
        )
        store.put(s)
        from dataclasses import replace  # noqa: PLC0415

        store.put(replace(s, last_seen_at=T0 + timedelta(minutes=1)))
        assert len(store) == 1
        got = store.get("fixed-id")
        assert got is not None
        assert got.last_seen_at == T0 + timedelta(minutes=1)

    def test_satisfies_the_store_protocol(self) -> None:
        from app.auth.sessions import SessionStore  # noqa: PLC0415

        store: SessionStore = InMemorySessionStore()
        assert store.get("x") is None

    def test_lookup_rejects_a_record_whose_id_does_not_match_the_key(self) -> None:
        # Defence in depth: if a store implementation ever returns a record
        # filed under the wrong key, the constant-time confirmation must
        # reject it rather than hand out somebody else's session.
        store = InMemorySessionStore()
        mismatched = Session(
            session_id="the-real-id", user_id="u-001",
            created_at=T0, last_seen_at=T0, expires_at=T0 + ABSOLUTE,
        )
        store._sessions["a-different-key"] = mismatched  # noqa: SLF001
        assert store.get("a-different-key") is None

    def test_manager_exposes_its_configured_timeouts(self) -> None:
        mgr = SessionManager(
            InMemorySessionStore(), idle_timeout=IDLE, absolute_timeout=ABSOLUTE
        )
        assert mgr.idle_timeout == IDLE
        assert mgr.absolute_timeout == ABSOLUTE


# ===================================================================
# Rate limiting and lockout
# ===================================================================
class TestLoginRateLimiter:
    def test_clean_state_allows_the_attempt(self) -> None:
        limiter = LoginRateLimiter()
        limiter.check("a.analyst", "10.0.0.1", T0)  # must not raise

    def test_failures_below_the_threshold_do_not_lock(self) -> None:
        limiter = LoginRateLimiter()
        for i in range(DEFAULT_POLICY.max_user_failures - 1):
            limiter.record_failure("a.analyst", "10.0.0.1", T0 + timedelta(seconds=i))
        assert limiter.is_locked("a.analyst", T0) is False
        limiter.check("a.analyst", "10.0.0.1", T0)

    def test_threshold_failure_raises_rate_limited_with_retry_after(self) -> None:
        limiter = LoginRateLimiter()
        with pytest.raises(AppError) as exc:
            for i in range(DEFAULT_POLICY.max_user_failures):
                limiter.record_failure("a.analyst", "10.0.0.1", T0 + timedelta(seconds=i))
        assert exc.value.category is Category.RATE_LIMITED
        assert exc.value.status == 429
        assert exc.value.retry_after is not None
        assert exc.value.retry_after > 0

    def test_locked_account_is_refused_before_any_password_check(self) -> None:
        limiter = LoginRateLimiter()
        with pytest.raises(AppError):
            for i in range(DEFAULT_POLICY.max_user_failures):
                limiter.record_failure("a.analyst", "10.0.0.1", T0 + timedelta(seconds=i))
        assert limiter.is_locked("a.analyst", T0) is True
        with pytest.raises(AppError) as exc:
            limiter.check("a.analyst", "10.0.0.1", T0 + timedelta(minutes=1))
        assert exc.value.category is Category.RATE_LIMITED
        assert exc.value.context["reason"] == "account_locked"

    def test_lockout_ends_after_its_duration(self) -> None:
        limiter = LoginRateLimiter()
        last = T0
        with pytest.raises(AppError):
            for i in range(DEFAULT_POLICY.max_user_failures):
                last = T0 + timedelta(seconds=i)
                limiter.record_failure("a.analyst", "10.0.0.1", last)
        # The lockout runs from the attempt that TRIPPED it, not from the
        # first failure in the window.
        after = last + DEFAULT_POLICY.lockout_duration + timedelta(seconds=1)
        assert limiter.is_locked("a.analyst", after) is False
        limiter.check("a.analyst", "10.0.0.1", after)
        assert limiter.failure_count("a.analyst", after) == 0

    def test_retry_after_shrinks_as_the_lockout_elapses(self) -> None:
        limiter = LoginRateLimiter()
        with pytest.raises(AppError) as first:
            for i in range(DEFAULT_POLICY.max_user_failures):
                limiter.record_failure("a.analyst", "10.0.0.1", T0 + timedelta(seconds=i))
        with pytest.raises(AppError) as later:
            limiter.check("a.analyst", "10.0.0.1", T0 + timedelta(minutes=10))
        assert first.value.retry_after is not None
        assert later.value.retry_after is not None
        assert later.value.retry_after < first.value.retry_after

    def test_fixed_window_resets_before_the_threshold_is_reached(self) -> None:
        limiter = LoginRateLimiter()
        for i in range(DEFAULT_POLICY.max_user_failures - 1):
            limiter.record_failure("a.analyst", "10.0.0.1", T0 + timedelta(seconds=i))
        later = T0 + DEFAULT_POLICY.user_window + timedelta(seconds=1)
        assert limiter.failure_count("a.analyst", later) == 0
        # A fresh window: one more failure does not trip the old tally.
        limiter.record_failure("a.analyst", "10.0.0.1", later)
        assert limiter.is_locked("a.analyst", later) is False

    def test_successful_sign_in_resets_the_username_counter(self) -> None:
        limiter = LoginRateLimiter()
        for i in range(DEFAULT_POLICY.max_user_failures - 1):
            limiter.record_failure("a.analyst", "10.0.0.1", T0 + timedelta(seconds=i))
        assert limiter.failure_count("a.analyst", T0) > 0
        limiter.record_success("a.analyst", "10.0.0.1")
        assert limiter.failure_count("a.analyst", T0) == 0
        limiter.check("a.analyst", "10.0.0.1", T0)

    def test_success_does_not_reset_the_ip_budget(self) -> None:
        # One valid credential must not refill an attacker's spray budget.
        limiter = LoginRateLimiter()
        for i in range(10):
            limiter.record_failure(f"victim{i}", "10.0.0.9", T0 + timedelta(seconds=i))
        before = limiter.ip_failure_count("10.0.0.9", T0)
        limiter.record_success("a.analyst", "10.0.0.9")
        assert limiter.ip_failure_count("10.0.0.9", T0) == before

    def test_administrative_reset_unlocks_the_account(self) -> None:
        limiter = LoginRateLimiter()
        with pytest.raises(AppError):
            for i in range(DEFAULT_POLICY.max_user_failures):
                limiter.record_failure("a.analyst", "10.0.0.1", T0 + timedelta(seconds=i))
        limiter.reset("a.analyst")
        assert limiter.is_locked("a.analyst", T0) is False
        limiter.check("a.analyst", "10.0.0.1", T0)

    def test_counts_for_unseen_keys_are_zero(self) -> None:
        limiter = LoginRateLimiter()
        assert limiter.failure_count("nobody", T0) == 0
        assert limiter.ip_failure_count("0.0.0.0", T0) == 0
        assert limiter.locked_until("nobody", T0) is None


class TestLimitIndependence:
    def test_locking_one_account_does_not_lock_another(self) -> None:
        limiter = LoginRateLimiter()
        with pytest.raises(AppError):
            for i in range(DEFAULT_POLICY.max_user_failures):
                limiter.record_failure("victim", "10.0.0.1", T0 + timedelta(seconds=i))
        assert limiter.is_locked("victim", T0) is True
        # Same IP, different account: still allowed.
        assert limiter.is_locked("bystander", T0) is False
        limiter.check("bystander", "10.0.0.1", T0)

    def test_ip_limit_applies_independently_of_any_account_lockout(self) -> None:
        policy = RateLimitPolicy(max_user_failures=3, max_ip_failures=6)
        limiter = LoginRateLimiter(policy)
        # Six distinct accounts, one failure each: no account reaches 3,
        # yet the IP reaches 6 and is blocked.
        for i in range(5):
            limiter.record_failure(f"user{i}", "10.0.0.5", T0 + timedelta(seconds=i))
        with pytest.raises(AppError) as exc:
            limiter.record_failure("user5", "10.0.0.5", T0 + timedelta(seconds=5))
        assert exc.value.context["scope"] == "ip"
        for i in range(6):
            assert limiter.is_locked(f"user{i}", T0) is False
        with pytest.raises(AppError) as blocked:
            limiter.check("fresh.user", "10.0.0.5", T0 + timedelta(seconds=6))
        assert blocked.value.context["reason"] == "ip_blocked"

    def test_a_blocked_ip_does_not_block_another_ip(self) -> None:
        policy = RateLimitPolicy(max_user_failures=3, max_ip_failures=3)
        limiter = LoginRateLimiter(policy)
        with pytest.raises(AppError):
            for i in range(3):
                limiter.record_failure(f"u{i}", "10.0.0.5", T0 + timedelta(seconds=i))
        limiter.check("someone", "10.0.0.6", T0)

    def test_account_lockout_does_not_depend_on_the_ip(self) -> None:
        # Rotating IPs must not evade the per-account lockout.
        limiter = LoginRateLimiter()
        with pytest.raises(AppError):
            for i in range(DEFAULT_POLICY.max_user_failures):
                limiter.record_failure("victim", f"10.0.0.{i}", T0 + timedelta(seconds=i))
        assert limiter.is_locked("victim", T0) is True

    def test_ip_block_is_reported_before_the_account_lockout(self) -> None:
        policy = RateLimitPolicy(max_user_failures=2, max_ip_failures=2)
        limiter = LoginRateLimiter(policy)
        with pytest.raises(AppError) as exc:
            for i in range(2):
                limiter.record_failure("victim", "10.0.0.5", T0 + timedelta(seconds=i))
        # Both tripped on the same attempt.
        assert exc.value.context["scope"] == "username+ip"
        with pytest.raises(AppError) as checked:
            limiter.check("victim", "10.0.0.5", T0 + timedelta(seconds=3))
        assert checked.value.context["scope"] == "ip"

    def test_ip_block_expires_and_clears(self) -> None:
        policy = RateLimitPolicy(max_user_failures=3, max_ip_failures=3)
        limiter = LoginRateLimiter(policy)
        last = T0
        with pytest.raises(AppError):
            for i in range(3):
                last = T0 + timedelta(seconds=i)
                limiter.record_failure(f"u{i}", "10.0.0.5", last)
        after = last + policy.ip_block_duration + timedelta(seconds=1)
        limiter.check("anyone", "10.0.0.5", after)
        assert limiter.ip_failure_count("10.0.0.5", after) == 0

    def test_administrative_ip_reset(self) -> None:
        policy = RateLimitPolicy(max_user_failures=3, max_ip_failures=3)
        limiter = LoginRateLimiter(policy)
        with pytest.raises(AppError):
            for i in range(3):
                limiter.record_failure(f"u{i}", "10.0.0.5", T0 + timedelta(seconds=i))
        limiter.reset_ip("10.0.0.5")
        limiter.check("anyone", "10.0.0.5", T0)


class TestRateLimitPolicyValidation:
    def test_non_positive_thresholds_rejected(self) -> None:
        with pytest.raises(ValueError, match="max_user_failures"):
            RateLimitPolicy(max_user_failures=0)
        with pytest.raises(ValueError, match="max_ip_failures"):
            RateLimitPolicy(max_ip_failures=0)

    def test_ip_threshold_below_user_threshold_rejected(self) -> None:
        # Otherwise the IP limit would lock out every user first - a
        # denial-of-service dressed as a security control.
        with pytest.raises(ValueError, match="max_ip_failures must be >="):
            RateLimitPolicy(max_user_failures=10, max_ip_failures=2)

    def test_non_positive_windows_rejected(self) -> None:
        with pytest.raises(ValueError, match="user_window"):
            RateLimitPolicy(user_window=timedelta(0))
        with pytest.raises(ValueError, match="lockout_duration"):
            RateLimitPolicy(lockout_duration=timedelta(seconds=-1))

    def test_defaults_are_sane(self) -> None:
        assert DEFAULT_POLICY.max_user_failures < DEFAULT_POLICY.max_ip_failures

    def test_limiter_exposes_its_policy(self) -> None:
        policy = RateLimitPolicy(max_user_failures=4, max_ip_failures=40)
        assert LoginRateLimiter(policy).policy is policy


# ===================================================================
# Authorisation - FAIL CLOSED
# ===================================================================
class TestAuthorizeTcode:
    def test_granted_tcode_allowed(self) -> None:
        authorize_tcode(make_user(), "FBL1N")

    def test_granted_tcode_is_case_insensitive(self) -> None:
        authorize_tcode(make_user(), "fbl1n")







class TestAuthorizeCompany:
    def test_granted_company_allowed(self) -> None:
        authorize_company(make_user(), "1885")






class TestAuthorizeSource:
    def test_granted_source_allowed(self) -> None:
        authorize_source(make_user(), "SAPPRD")




class TestAuthorizeExportAndAttachment:
    def test_analyst_may_export(self) -> None:
        authorize_export(make_user())



    def test_analyst_may_view_attachments(self) -> None:
        authorize_attachment(make_user())



    def test_only_administrator_may_administer(self) -> None:
        authorize_administration(make_user(roles=(Role.ADMINISTRATOR,)))
        for user in (make_user(), make_user(roles=()),
                     make_user(roles=(Role.ADMINISTRATOR,), is_active=False)):
            with pytest.raises(AppError) as exc:
                authorize_administration(user)
            assert exc.value.category is Category.AUTHORIZATION_DENIED


class TestScopeFor:



    def test_inactive_account_gets_no_scope(self) -> None:
        with pytest.raises(AppError) as exc:
            scope_for(make_user(is_active=False))
        assert exc.value.category is Category.AUTHORIZATION_DENIED

    def test_never_returns_a_wildcard_scope(self) -> None:
        scope = scope_for(make_user())
        assert "*" not in scope.company_codes
        assert "*" not in scope.source_systems
        assert len(scope.company_codes) >= 1
        assert len(scope.source_systems) >= 1



# ===================================================================
# End-to-end sign-in flow across the modules
# ===================================================================
class TestSignInFlow:
    """Models the sequence the HTTP layer will perform, with no FastAPI."""

    def _accounts(self) -> dict[str, UserAccount]:
        return {
            "a.analyst": make_user(password_hash=hash_password(GOOD_PASSWORD)),
            "i.inactive": make_user(
                user_id="u-003", username="i.inactive",
                password_hash=hash_password(GOOD_PASSWORD), is_active=False,
            ),
        }

    def _sign_in(
        self,
        accounts: dict[str, UserAccount],
        limiter: LoginRateLimiter,
        manager: SessionManager,
        username: str,
        password: str,
        ip: str,
        now: datetime,
    ) -> Session:
        limiter.check(username, ip, now)
        account = accounts.get(username)
        if account is None:
            dummy_verify()
            limiter.record_failure(username, ip, now)
            raise AppError(Category.AUTHENTICATION_FAILED)
        if not verify_password(account.password_hash, password):
            limiter.record_failure(username, ip, now)
            raise AppError(Category.AUTHENTICATION_FAILED)
        if not account.is_usable(now):
            # Counted as a failure so a disabled account cannot be used as
            # a free password oracle.
            limiter.record_failure(username, ip, now)
            raise AppError(Category.AUTHENTICATION_FAILED)
        limiter.record_success(username, ip)
        return manager.create(account, now)

    def test_correct_credentials_open_a_session(self, manager: SessionManager) -> None:
        accounts = self._accounts()
        limiter = LoginRateLimiter()
        session = self._sign_in(
            accounts, limiter, manager, "a.analyst", GOOD_PASSWORD, "10.0.0.1", T0
        )
        assert manager.validate(session.session_id, T0).user_id == "u-001"
        assert limiter.failure_count("a.analyst", T0) == 0

    def test_wrong_password_rejected_and_counted(self, manager: SessionManager) -> None:
        accounts = self._accounts()
        limiter = LoginRateLimiter()
        with pytest.raises(AppError) as exc:
            self._sign_in(
                accounts, limiter, manager, "a.analyst", WRONG_PASSWORD, "10.0.0.1", T0
            )
        assert exc.value.category is Category.AUTHENTICATION_FAILED
        assert limiter.failure_count("a.analyst", T0) == 1

    def test_unknown_user_rejected_with_the_same_category(
        self, manager: SessionManager
    ) -> None:
        accounts = self._accounts()
        limiter = LoginRateLimiter()
        with pytest.raises(AppError) as exc:
            self._sign_in(
                accounts, limiter, manager, "ghost", GOOD_PASSWORD, "10.0.0.1", T0
            )
        # Identical to the wrong-password case: no user enumeration.
        assert exc.value.category is Category.AUTHENTICATION_FAILED
        assert exc.value.status == 401

    def test_inactive_user_refused_despite_the_right_password(
        self, manager: SessionManager
    ) -> None:
        accounts = self._accounts()
        limiter = LoginRateLimiter()
        with pytest.raises(AppError) as exc:
            self._sign_in(
                accounts, limiter, manager, "i.inactive", GOOD_PASSWORD, "10.0.0.1", T0
            )
        assert exc.value.category is Category.AUTHENTICATION_FAILED

    def test_repeated_wrong_passwords_lock_the_account(
        self, manager: SessionManager
    ) -> None:
        accounts = self._accounts()
        limiter = LoginRateLimiter()
        for i in range(DEFAULT_POLICY.max_user_failures - 1):
            with pytest.raises(AppError) as exc:
                self._sign_in(
                    accounts, limiter, manager, "a.analyst", WRONG_PASSWORD,
                    "10.0.0.1", T0 + timedelta(seconds=i),
                )
            assert exc.value.category is Category.AUTHENTICATION_FAILED
        with pytest.raises(AppError) as locked:
            self._sign_in(
                accounts, limiter, manager, "a.analyst", WRONG_PASSWORD,
                "10.0.0.1", T0 + timedelta(seconds=30),
            )
        assert locked.value.category is Category.RATE_LIMITED
        # And the CORRECT password is now refused too, until the lockout ends.
        with pytest.raises(AppError) as still:
            self._sign_in(
                accounts, limiter, manager, "a.analyst", GOOD_PASSWORD,
                "10.0.0.1", T0 + timedelta(seconds=31),
            )
        assert still.value.category is Category.RATE_LIMITED
        # After the lockout, the correct password works again.
        after = T0 + DEFAULT_POLICY.lockout_duration + timedelta(minutes=1)
        session = self._sign_in(
            accounts, limiter, manager, "a.analyst", GOOD_PASSWORD, "10.0.0.1", after
        )
        assert session.user_id == "u-001"

    def test_authorised_query_scope_after_sign_in(
        self, manager: SessionManager
    ) -> None:
        accounts = self._accounts()
        limiter = LoginRateLimiter()
        session = self._sign_in(
            accounts, limiter, manager, "a.analyst", GOOD_PASSWORD, "10.0.0.1", T0
        )
        live = manager.validate(session.session_id, T0 + timedelta(minutes=1))
        user = accounts["a.analyst"]
        assert live.user_id == user.user_id
        authorize_tcode(user, "FBL1N")
        authorize_company(user, "6400")
        authorize_source(user, "SAPPRD")
        scope = scope_for(user)
        assert scope.user_id == "u-001"
