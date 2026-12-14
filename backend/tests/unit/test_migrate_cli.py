"""Migration CLI decision logic.

These tests cover the *safety* decisions in `migrate_cli` - refusing protected
databases, refusing adoption on drift, and never stamping blindly. They
substitute the psql boundary (`_q`) so no database is touched; the queries
themselves are exercised against real databases by the integration suite.

Why this matters: `cmd_adopt` is the control that stops a revision being
recorded for a database that does not match it (ADR-032). A control that is
not tested is a control that is assumed.
"""
from __future__ import annotations

import pytest

from app.db import migrate_cli as cli
from app.db.migration_safety import EXPECTED_ROLES, PROTECTED_DATABASES, Severity

# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def _stub_q(monkeypatch, responses):
    """Replace the psql boundary with canned responses.

    `responses` maps a substring of the SQL to the rows to return. A
    RuntimeError value is raised instead, simulating a psql failure.
    """
    calls = []

    def fake_q(db, sql, params=None):
        calls.append((db, sql, params))
        for needle, rows in responses.items():
            if needle in sql:
                if isinstance(rows, Exception):
                    raise rows
                return rows
        return []

    monkeypatch.setattr(cli, "_q", fake_q)
    return calls


def _all_roles_present():
    return {"pg_roles": [(r,) for r in EXPECTED_ROLES]}


# --------------------------------------------------------------------------
# baseline constant
# --------------------------------------------------------------------------

def test_baseline_revision_matches_alembic_head():
    """The CLI's baseline must track the real head, or adoption records a lie.

    A stale constant here was a defect caught earlier in Wave 1.4; this test
    exists so it cannot silently return.
    """
    versions = (
        cli.BACKEND / "alembic" / "versions"
    )
    revisions = sorted(
        p.name.split("_")[0]
        for p in versions.glob("*.py")
        if p.name[0].isdigit()
    )
    assert revisions, "no alembic revisions found"
    assert revisions[-1] == cli.BASELINE_REVISION, (
        f"BASELINE_REVISION={cli.BASELINE_REVISION} but latest revision is "
        f"{revisions[-1]}"
    )


# --------------------------------------------------------------------------
# preflight
# --------------------------------------------------------------------------

def test_preflight_refuses_protected_database(monkeypatch, capsys):
    _stub_q(monkeypatch, {})
    db = sorted(PROTECTED_DATABASES)[0]

    rc = cli.cmd_preflight(db, allow_protected=False)

    assert rc == 2, "a protected database must be refused, not merely warned about"
    out = capsys.readouterr().out
    assert "REFUSED" in out
    assert db in out


def test_preflight_protected_database_allowed_only_explicitly(monkeypatch):
    _stub_q(monkeypatch, _all_roles_present())
    db = sorted(PROTECTED_DATABASES)[0]

    rc = cli.cmd_preflight(db, allow_protected=True)

    assert rc == 0


def test_preflight_fails_on_missing_cluster_roles(monkeypatch, capsys):
    # only the first expected role exists
    first = sorted(EXPECTED_ROLES)[0]
    _stub_q(monkeypatch, {"pg_roles": [(first,)]})

    rc = cli.cmd_preflight("sap_scratch", allow_protected=False)

    assert rc == 1
    out = capsys.readouterr().out
    assert "missing cluster roles" in out
    assert "00_roles.sql" in out


def test_preflight_passes_when_roles_present(monkeypatch, capsys):
    _stub_q(monkeypatch, _all_roles_present())

    rc = cli.cmd_preflight("sap_scratch", allow_protected=False)

    assert rc == 0
    assert "preflight OK" in capsys.readouterr().out


# --------------------------------------------------------------------------
# status
# --------------------------------------------------------------------------

def test_status_reports_unmanaged_database(monkeypatch, capsys):
    _stub_q(monkeypatch, {
        "alembic_version": [],
        "pg_namespace": [("sap_fact",), ("sap_dim",)],
    })

    rc = cli.cmd_status("sap_scratch")

    assert rc == 0
    out = capsys.readouterr().out
    assert "(none - unmanaged)" in out
    # The label changed from "sap_ schemas" to "managed schemas" when
    # revision 0037 renamed six schemas off the `sap_` prefix: counting
    # by prefix would have under-reported them. The count is now stated
    # against the expected inventory, so a missing schema is visible as
    # "N of 17" rather than hidden in an unqualified number.
    assert "managed schemas : 2 of " in out
    assert f"baseline        : {cli.BASELINE_REVISION}" in out


def test_status_flags_a_protected_database(monkeypatch, capsys):
    _stub_q(monkeypatch, {"alembic_version": [("0008",)], "pg_namespace": []})
    db = sorted(PROTECTED_DATABASES)[0]

    cli.cmd_status(db)

    assert "protected       : YES" in capsys.readouterr().out


def test_status_survives_a_query_failure(monkeypatch, capsys):
    """status is a diagnostic; it must report an error, not raise."""
    _stub_q(monkeypatch, {
        "alembic_version": [("0008",)],
        "pg_namespace": RuntimeError("connection refused"),
    })

    rc = cli.cmd_status("sap_scratch")

    assert rc == 0
    assert "error (connection refused)" in capsys.readouterr().out


# --------------------------------------------------------------------------
# verify
# --------------------------------------------------------------------------

def test_verify_returns_nonzero_on_errors(monkeypatch, capsys):
    class _Result:
        ok = False
        errors = [object()]
        findings = [object(), object()]

        def summary(self):
            return "SUMMARY-TEXT"

    monkeypatch.setattr(cli, "collect", lambda db: {})
    monkeypatch.setattr(cli, "verify_baseline", lambda rows: _Result())

    rc = cli.cmd_verify("sap_scratch")

    assert rc == 1
    out = capsys.readouterr().out
    assert "SUMMARY-TEXT" in out
    assert "verdict: FAIL" in out
    assert "1 error(s)" in out
    assert "1 warning(s)" in out


def test_verify_returns_zero_when_clean(monkeypatch, capsys):
    class _Result:
        ok = True
        errors = []
        findings = []

        def summary(self):
            return "clean"

    monkeypatch.setattr(cli, "collect", lambda db: {})
    monkeypatch.setattr(cli, "verify_baseline", lambda rows: _Result())

    assert cli.cmd_verify("sap_scratch") == 0
    assert "verdict: PASS" in capsys.readouterr().out


# --------------------------------------------------------------------------
# adopt - the blind-stamp guard (ADR-032)
# --------------------------------------------------------------------------

def test_adopt_refuses_protected_database(monkeypatch, capsys):
    _stub_q(monkeypatch, {})
    db = sorted(PROTECTED_DATABASES)[0]

    rc = cli.cmd_adopt(db, allow_protected=False)

    assert rc == 2
    assert "REFUSED" in capsys.readouterr().out


def test_adopt_is_a_noop_when_already_managed(monkeypatch, capsys):
    monkeypatch.setattr(cli, "current_revision", lambda db: "0008")
    called = []
    monkeypatch.setattr(cli, "collect", lambda db: called.append(db) or {})

    rc = cli.cmd_adopt("sap_scratch", allow_protected=False)

    assert rc == 0
    assert not called, "an already-managed database must not be re-verified or re-stamped"
    assert "already managed at revision 0008" in capsys.readouterr().out


def test_adopt_refuses_on_incompatible_drift(monkeypatch, capsys):
    """The defect this guard exists to prevent: recording a revision the
    database does not actually match."""
    class _Result:
        ok = False
        errors = [object(), object(), object()]
        findings = errors

        def summary(self):
            return "THREE ERRORS"

    monkeypatch.setattr(cli, "current_revision", lambda db: None)
    monkeypatch.setattr(cli, "collect", lambda db: {})
    monkeypatch.setattr(cli, "verify_baseline", lambda rows: _Result())

    rc = cli.cmd_adopt("sap_scratch", allow_protected=False)

    assert rc == 1
    out = capsys.readouterr().out
    assert "REFUSED" in out
    assert "3 incompatible difference(s)" in out
    assert "Stamping" not in out, "must not stamp after refusing"


def test_adopt_proceeds_and_reports_warnings_when_verified(monkeypatch, capsys):
    class _Finding:
        severity = Severity.WARNING
        code = "SOME_WARNING"
        detail = "a tolerable difference"

    class _Result:
        ok = True
        errors = []
        findings = [_Finding()]

        def summary(self):
            return "ok"

    monkeypatch.setattr(cli, "current_revision", lambda db: None)
    monkeypatch.setattr(cli, "collect", lambda db: {})
    monkeypatch.setattr(cli, "verify_baseline", lambda rows: _Result())

    rc = cli.cmd_adopt("sap_scratch", allow_protected=False)

    assert rc == 0
    out = capsys.readouterr().out
    assert "SOME_WARNING" in out, "warnings must still be surfaced on a pass"
    assert f"Stamping sap_scratch at {cli.BASELINE_REVISION}" in out


# --------------------------------------------------------------------------
# argument dispatch
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "command,target",
    [
        ("status", "cmd_status"),
        ("verify", "cmd_verify"),
        ("preflight", "cmd_preflight"),
        ("adopt", "cmd_adopt"),
    ],
)
def test_main_dispatches_each_command(monkeypatch, command, target):
    seen = {}

    def record(*args):
        seen["args"] = args
        return 0

    monkeypatch.setattr(cli, target, record)

    rc = cli.main([command, "--db", "sap_scratch"])

    assert rc == 0
    assert seen["args"][0] == "sap_scratch"


def test_main_passes_allow_protected_through(monkeypatch):
    seen = {}
    monkeypatch.setattr(
        cli, "cmd_adopt",
        lambda db, allow: seen.update(db=db, allow=allow) or 0,
    )

    cli.main(["adopt", "--db", "sap_scratch", "--allow-protected"])

    assert seen == {"db": "sap_scratch", "allow": True}


def test_main_defaults_allow_protected_to_false(monkeypatch):
    seen = {}
    monkeypatch.setattr(
        cli, "cmd_adopt",
        lambda db, allow: seen.update(allow=allow) or 0,
    )

    cli.main(["adopt", "--db", "sap_scratch"])

    assert seen == {"allow": False}, "protected access must never default to on"


def test_main_rejects_an_unknown_command():
    with pytest.raises(SystemExit) as exc:
        cli.main(["demolish", "--db", "sap_scratch"])
    assert exc.value.code == 2


def test_main_requires_a_database():
    with pytest.raises(SystemExit) as exc:
        cli.main(["status"])
    assert exc.value.code == 2
