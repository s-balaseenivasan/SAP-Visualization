"""Login rate limiting and account lockout (B2).

Two limits are tracked INDEPENDENTLY, because one limit cannot do both
jobs:

  * Per USERNAME - stops an attacker guessing one account's password.
    Breaching it locks that account for `lockout_duration`.
  * Per IP - stops one source spraying many accounts. Breaching it blocks
    that source, and nothing else.

Keeping them separate matters in both directions. If lockout keyed on
(username, ip) alone, an attacker could rotate IPs and never trip it. If
it keyed on IP alone, one attacker behind a shared NAT could lock out
every legitimate user sharing that address - a denial-of-service dressed
as a security control. So a username lockout never blocks another
username, and an IP block never locks an account.

Design rules:
  * Fixed window per key. Simple, and the reset boundary is explicit and
    testable; a token bucket's partial refill is harder to reason about
    when the consequence is locking a real user out.
  * NO clock is read here. `now` is a parameter on every method, so tests
    are deterministic rather than sleep-based.
  * Breaches raise AppError(Category.RATE_LIMITED) with `retry_after` in
    whole seconds, rounded UP so a client never retries one tick early.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.errors.taxonomy import AppError, Category


@dataclass(frozen=True)
class RateLimitPolicy:
    """Thresholds for the login path.

    Defaults: 5 failures per username in 15 minutes locks that account for
    15 minutes; 50 failures from one IP in 15 minutes blocks that IP for
    15 minutes. The IP allowance is deliberately far higher than the
    username allowance so ordinary shared-address traffic never trips it.
    """

    max_user_failures: int = 5
    user_window: timedelta = timedelta(minutes=15)
    lockout_duration: timedelta = timedelta(minutes=15)

    max_ip_failures: int = 50
    ip_window: timedelta = timedelta(minutes=15)
    ip_block_duration: timedelta = timedelta(minutes=15)

    def __post_init__(self) -> None:
        if self.max_user_failures < 1:
            raise ValueError("max_user_failures must be >= 1")
        if self.max_ip_failures < 1:
            raise ValueError("max_ip_failures must be >= 1")
        if self.max_ip_failures < self.max_user_failures:
            raise ValueError(
                "max_ip_failures must be >= max_user_failures, otherwise the "
                "IP limit locks out every user before any account lockout "
                "can apply"
            )
        for name in ("user_window", "ip_window", "lockout_duration", "ip_block_duration"):
            if getattr(self, name) <= timedelta(0):
                raise ValueError(f"{name} must be positive")


DEFAULT_POLICY = RateLimitPolicy()


@dataclass
class _Counter:
    """Mutable fixed-window counter for one key."""

    failures: int = 0
    window_started_at: datetime | None = None
    blocked_until: datetime | None = None


def _retry_after_seconds(now: datetime, until: datetime) -> int:
    """Whole seconds until `until`, rounded up, never below 1."""
    remaining = (until - now).total_seconds()
    return max(1, math.ceil(remaining))


def _normalize_username(username: str) -> str:
    """Normalize usernames consistently with user-store lookups."""
    return username.strip().casefold()


class LoginRateLimiter:
    """Fixed-window failure counting per username and per IP.

    In-memory, so it protects a single process. A shared backend is
    required before this runs behind more than one worker - otherwise N
    workers multiply every threshold by N.
    """

    def __init__(
        self,
        policy: RateLimitPolicy = DEFAULT_POLICY,
        *,
        max_tracked_keys: int = 10_000,
    ) -> None:
        if max_tracked_keys < 1:
            raise ValueError("max_tracked_keys must be >= 1")
        self._policy = policy
        self._max_tracked_keys = max_tracked_keys
        self._users: dict[str, _Counter] = {}
        self._ips: dict[str, _Counter] = {}

    @property
    def policy(self) -> RateLimitPolicy:
        return self._policy

    # ------------------------------------------------------------ queries ---
    def _counter(self, bucket: dict[str, _Counter], key: str) -> _Counter:
        counter = bucket.get(key)
        if counter is None:
            if len(bucket) >= self._max_tracked_keys:
                # Prefer evicting an unlocked counter before a locked one so an
                # attacker cannot push locked targets out of memory.
                victim = next(
                    (k for k, c in bucket.items() if c.blocked_until is None),
                    next(iter(bucket)),
                )
                del bucket[victim]
            counter = _Counter()
            bucket[key] = counter
        return counter

    @staticmethod
    def _expire_window(counter: _Counter, now: datetime, window: timedelta) -> None:
        """Reset the counter when its fixed window has elapsed."""
        started = counter.window_started_at
        if started is not None and (now - started) >= window:
            counter.failures = 0
            counter.window_started_at = None

    @staticmethod
    def _clear_expired_block(counter: _Counter, now: datetime) -> None:
        if counter.blocked_until is not None and now >= counter.blocked_until:
            counter.blocked_until = None
            counter.failures = 0
            counter.window_started_at = None

    def locked_until(self, username: str, now: datetime) -> datetime | None:
        """The account lockout deadline, or None when not locked."""
        counter = self._users.get(_normalize_username(username))
        if counter is None:
            return None
        self._clear_expired_block(counter, now)
        return counter.blocked_until

    def is_locked(self, username: str, now: datetime) -> bool:
        return self.locked_until(username, now) is not None

    def failure_count(self, username: str, now: datetime) -> int:
        counter = self._users.get(_normalize_username(username))
        if counter is None:
            return 0
        self._clear_expired_block(counter, now)
        self._expire_window(counter, now, self._policy.user_window)
        return counter.failures

    def ip_failure_count(self, ip: str, now: datetime) -> int:
        counter = self._ips.get(ip)
        if counter is None:
            return 0
        self._clear_expired_block(counter, now)
        self._expire_window(counter, now, self._policy.ip_window)
        return counter.failures

    # ------------------------------------------------------------- checks ---
    def check(self, username: str, ip: str, now: datetime) -> None:
        """Raise before a password is ever verified, if either limit applies.

        Called at the START of the sign-in path. Checking the IP first
        means a blocked source cannot use the sign-in endpoint to probe
        which accounts are locked.
        """
        ip_counter = self._ips.get(ip)
        if ip_counter is not None:
            self._clear_expired_block(ip_counter, now)
            if ip_counter.blocked_until is not None:
                raise AppError(
                    Category.RATE_LIMITED,
                    retry_after=_retry_after_seconds(now, ip_counter.blocked_until),
                    context={"scope": "ip", "reason": "ip_blocked"},
                )

        user_counter = self._users.get(_normalize_username(username))
        if user_counter is not None:
            self._clear_expired_block(user_counter, now)
            if user_counter.blocked_until is not None:
                raise AppError(
                    Category.RATE_LIMITED,
                    retry_after=_retry_after_seconds(now, user_counter.blocked_until),
                    context={"scope": "username", "reason": "account_locked"},
                )

    # ------------------------------------------------------------ updates ---
    def record_failure(self, username: str, ip: str, now: datetime) -> None:
        """Count one failed attempt against both keys.

        Both counters are always incremented, then each threshold is
        tested on its own. Raises RATE_LIMITED if this attempt is the one
        that trips a limit, so the caller cannot report "wrong password"
        and silently swallow a fresh lockout.
        """
        user_tripped: datetime | None = None
        ip_tripped: datetime | None = None

        user_counter = self._counter(self._users, _normalize_username(username))
        self._clear_expired_block(user_counter, now)
        self._expire_window(user_counter, now, self._policy.user_window)
        if user_counter.window_started_at is None:
            user_counter.window_started_at = now
        user_counter.failures += 1
        if user_counter.failures >= self._policy.max_user_failures:
            user_counter.blocked_until = now + self._policy.lockout_duration
            user_tripped = user_counter.blocked_until

        ip_counter = self._counter(self._ips, ip)
        self._clear_expired_block(ip_counter, now)
        self._expire_window(ip_counter, now, self._policy.ip_window)
        if ip_counter.window_started_at is None:
            ip_counter.window_started_at = now
        ip_counter.failures += 1
        if ip_counter.failures >= self._policy.max_ip_failures:
            ip_counter.blocked_until = now + self._policy.ip_block_duration
            ip_tripped = ip_counter.blocked_until

        # Report the longer wait, so a client told to retry at T is not
        # refused again by the other limit.
        if user_tripped is not None or ip_tripped is not None:
            deadlines = [d for d in (user_tripped, ip_tripped) if d is not None]
            scope = "ip" if ip_tripped is not None and user_tripped is None else "username"
            if user_tripped is not None and ip_tripped is not None:
                scope = "username+ip"
            raise AppError(
                Category.RATE_LIMITED,
                retry_after=_retry_after_seconds(now, max(deadlines)),
                context={"scope": scope, "reason": "threshold_reached"},
            )

    def record_success(self, username: str, ip: str) -> None:
        """Clear the username's counter on a successful sign-in.

        The IP counter is deliberately NOT cleared: one valid credential
        must not reset an attacker's spraying budget for every other
        account from the same source.
        """
        self._users.pop(_normalize_username(username), None)

    def reset(self, username: str) -> None:
        """Administrative unlock of one account."""
        self._users.pop(_normalize_username(username), None)

    def reset_ip(self, ip: str) -> None:
        """Administrative unblock of one source address."""
        self._ips.pop(ip, None)
