"""Retry and recovery policy.

Two rules do most of the work:
  * Only TRANSIENT and AFTER_DELAY categories are ever retried. Anything
    user-correctable, unauthorised or data-integrity related is never
    retried automatically - retrying them cannot help and, for
    reconciliation failures, could publish wrong financial data.
  * Backoff is exponential WITH JITTER. Without jitter, every client that
    failed during an outage retries in lockstep and the recovering
    database is hit by a synchronised wave.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

from app.errors.taxonomy import AppError, Category, Retryability

# Never retried automatically, regardless of retryability flags.
NEVER_RETRY: frozenset[Category] = frozenset({
    Category.RECONCILIATION_FAILED,     # could publish unverified financials
    Category.AUTHENTICATION_REQUIRED,
    Category.AUTHENTICATION_FAILED,
    Category.SESSION_EXPIRED,
    Category.MFA_REQUIRED,
    Category.AUTHORIZATION_DENIED,
    Category.COMPANY_CODE_DENIED,
    Category.SOURCE_SYSTEM_DENIED,
    Category.TCODE_DENIED,
    Category.EXPORT_DENIED,
    Category.ATTACHMENT_DENIED,
    Category.QUERY_CANCELLED,           # the user asked us to stop
    Category.INTEGRITY_VIOLATION,
    Category.CONFIGURATION_ERROR,
    Category.READ_ONLY_TRANSACTION,
})


# An unknown failure gives no evidence the operation did not partially
# succeed, so GEN_500 is retried ONLY for operations the caller declares
# idempotent. Retrying an unknown failure on a write risks duplication.
REQUIRES_IDEMPOTENCY: frozenset[Category] = frozenset({
    Category.INTERNAL_ERROR,
    Category.BACKGROUND_JOB_FAILED,
})

# Failures that may have been observed mid-write.
WRITE_UNSAFE: frozenset[Category] = frozenset({
    Category.DATABASE_UNAVAILABLE,
    Category.QUERY_TIMEOUT,
})


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 3
    base_delay_s: float = 0.5
    max_delay_s: float = 30.0
    jitter: float = 0.5           # fraction of the delay randomised

    def should_retry(
        self,
        error: AppError,
        attempt: int,
        *,
        idempotent: bool = False,
    ) -> bool:
        """Whether to retry.

        `idempotent` must be stated by the CALLER. A non-idempotent write
        is never retried automatically, because a transient failure can
        occur AFTER the server applied the change - retrying would then
        duplicate it. GEN_500 additionally requires idempotency because
        an unknown failure gives no evidence the operation did not
        partially succeed.
        """
        if attempt >= self.max_attempts:
            return False
        if error.category in NEVER_RETRY:
            return False
        if error.category in REQUIRES_IDEMPOTENCY and not idempotent:
            return False
        if not idempotent and error.category in WRITE_UNSAFE:
            return False
        return error.spec.retry in (Retryability.TRANSIENT, Retryability.AFTER_DELAY)

    def delay_for(self, error: AppError, attempt: int,
                  *, rand: random.Random | None = None) -> float:
        """Exponential backoff with jitter, honouring Retry-After."""
        r = rand or random
        if error.retry_after is not None:
            base = float(error.retry_after)
        else:
            base = min(self.base_delay_s * (2 ** max(attempt - 1, 0)), self.max_delay_s)
        # Full jitter over [base*(1-j), base*(1+j)], never negative.
        low, high = base * (1 - self.jitter), base * (1 + self.jitter)
        return max(0.0, r.uniform(low, high))


DEFAULT_POLICY = RetryPolicy()


def classify(error: AppError) -> str:
    """Human-facing classification used in docs and logs."""
    if error.category in NEVER_RETRY:
        if error.category is Category.RECONCILIATION_FAILED:
            return "data-integrity failure"
        if error.spec.status in (401, 403):
            return "authorization-related"
        if error.category is Category.CONFIGURATION_ERROR:
            return "operational failure"
        return "non-retryable"
    if error.spec.retry is Retryability.USER_CORRECTABLE:
        return "user-correctable"
    if error.spec.retry in (Retryability.TRANSIENT, Retryability.AFTER_DELAY):
        return "retryable"
    return "non-retryable"
