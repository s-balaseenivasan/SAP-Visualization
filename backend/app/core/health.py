"""Health and readiness checks.

Liveness  - is the process up? Must never touch the database, or a DB
            blip would cause the orchestrator to kill healthy pods.
Readiness - can it actually serve? Checks DB connectivity, that RLS is
            enforced for the app role, and that config is valid.

Neither endpoint ever returns configuration values, secrets, DSNs or
version/build detail to an unauthenticated caller.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Status(str, Enum):
    PASS = "pass"
    WARN = "warn"
    FAIL = "fail"


@dataclass
class CheckResult:
    name: str
    status: Status
    duration_ms: float
    detail: str | None = None          # safe, non-sensitive summary only


@dataclass
class HealthReport:
    status: Status
    checks: list[CheckResult] = field(default_factory=list)

    def to_public_dict(self) -> dict[str, Any]:
        """Minimal body for unauthenticated probes - status only."""
        return {"status": self.status.value}

    def to_detailed_dict(self) -> dict[str, Any]:
        """For authenticated operators. Still carries no config values."""
        return {
            "status": self.status.value,
            "checks": [
                {"name": c.name, "status": c.status.value,
                 "duration_ms": round(c.duration_ms, 2),
                 **({"detail": c.detail} if c.detail else {})}
                for c in self.checks
            ],
        }


def liveness() -> HealthReport:
    return HealthReport(Status.PASS, [CheckResult("process", Status.PASS, 0.0)])


def _timed(name: str, fn: Callable[[], tuple[Status, str | None]]) -> CheckResult:
    t0 = time.perf_counter()
    try:
        status, detail = fn()
    except Exception as exc:
        # Type only - the message may embed a DSN or host detail.
        status, detail = Status.FAIL, type(exc).__name__
    return CheckResult(name, status, (time.perf_counter() - t0) * 1000.0, detail)


def frontend_build_probe(
    frontend_dir: Any,
) -> Callable[[], tuple[Status, str | None]]:
    """Is the React build present and served?

    Owner decision 2026-12-05 §4. The application serves exactly one
    frontend, `frontend/dist`, built by Vite. The previous code fell back
    to the pre-React vanilla tree when no build existed, which meant a
    failed or forgotten build was INDISTINGUISHABLE from a successful one:
    during the migration the server quietly served the old application
    through a full round of verification and reported nothing.

    This probe makes the absence explicit. It checks `index.html`, not the
    directory: an empty `dist/` left behind by a cleaned or interrupted
    build is a directory that exists and serves nothing.
    """

    def probe() -> tuple[Status, str | None]:
        entry = frontend_dir / "index.html"
        if entry.is_file():
            return Status.PASS, "build present"
        if frontend_dir.is_dir():
            # Worse than missing: something mounted a directory with no
            # entry point, so `/app` answers 404 while looking configured.
            return Status.FAIL, "build directory present but empty"
        return Status.FAIL, "build missing"

    return probe


def readiness(
    settings: Any,
    *,
    db_probe: Callable[[], tuple[Status, str | None]] | None = None,
    rls_probe: Callable[[], tuple[Status, str | None]] | None = None,
    frontend_probe: Callable[[], tuple[Status, str | None]] | None = None,
) -> HealthReport:
    """Compose the configured checks into one verdict.

    A probe that is not supplied is not run and not reported - this is how
    an API-ONLY deployment is expressed. It is a deliberate configuration
    choice made by the caller, never a default that silently drops the
    frontend check: `main.py` passes `frontend_probe` unless
    `API_ONLY_DEPLOYMENT` is set, so forgetting to build does not look the
    same as choosing not to.
    """
    checks = [_timed("configuration", lambda: (Status.PASS, settings.environment.value))]
    if db_probe is not None:
        checks.append(_timed("database", db_probe))
    if rls_probe is not None:
        checks.append(_timed("rls_enforced", rls_probe))
    if frontend_probe is not None:
        checks.append(_timed("frontend_build", frontend_probe))

    if any(c.status is Status.FAIL for c in checks):
        overall = Status.FAIL
    elif any(c.status is Status.WARN for c in checks):
        overall = Status.WARN
    else:
        overall = Status.PASS
    return HealthReport(overall, checks)
