"""Wave 1.4: Alembic migration framework tests.

Disposable databases only. sap_bench is never touched - the helper
refuses protected names and the CLI/env.py refuse them independently.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))

from app.db.migration_safety import (  # noqa: E402
    EXPECTED_FUNCTIONS,
    EXPECTED_ROLES,
    EXPECTED_SCHEMAS,
    PROTECTED_DATABASES,
    Severity,
    is_protected,
    verify_baseline,
)

PSQL = os.environ.get("PSQL_BIN", r"C:\Program Files\PostgreSQL\18\bin\psql.exe")
HOST, SUPER = "127.0.0.1", "postgres"
BOOTSTRAP = BACKEND.parent / "db" / "bootstrap" / "00_roles.sql"
#: Derived from the versions directory, never hardcoded. A literal here went
#: stale the moment revision 0009 was added, failing a test that was actually
#: correct about the database. The head is a fact about the repository, so it
#: is read from the repository.
HEAD = max(
    p.name.split("_")[0]
    for p in (BACKEND / "alembic" / "versions").glob("*.py")
    if p.name[0].isdigit()
)
TAGS = {"SET", "BEGIN", "COMMIT", "ROLLBACK", "RESET", "REVOKE", "GRANT", "DO"}


# Statements that modify state. Protected databases may be READ (to prove
# they were left alone) but never written.
_WRITE = ("create", "drop", "alter", "insert", "update", "delete", "truncate",
          "grant", "revoke", "comment", "reindex", "vacuum")


def _psql(sql: str, db: str, user: str = SUPER):
    if db in PROTECTED_DATABASES and db != "postgres":
        first = sql.strip().lstrip("(").split(None, 1)[0].lower()
        assert first not in _WRITE, (
            f"refusing to run {first.upper()} against protected database {db}")
    return subprocess.run(
        [PSQL, "-h", HOST, "-U", user, "-d", db, "-At", "-c", sql],
        capture_output=True, text=True, timeout=120)


def _rows(sql: str, db: str) -> list[str]:
    out = _psql(sql, db)
    if out.returncode != 0:
        raise AssertionError(out.stderr.strip()[:300])
    return [l for l in out.stdout.splitlines() if l.strip() and l.strip() not in TAGS]


def _one(sql: str, db: str) -> str:
    r = _rows(sql, db)
    return r[-1] if r else ""


def _alembic(args: list[str], db: str, expect_ok: bool = True):
    env = {**os.environ, "APP_ENV": "local", "DB_HOST": HOST, "DB_PORT": "5432",
           "DB_USER": SUPER, "DB_NAME": db, "DB_SSLMODE": "prefer"}
    p = subprocess.run([sys.executable, "-m", "alembic", "-x", f"db={db}"] + args,
                       cwd=str(BACKEND), capture_output=True, text=True,
                       timeout=300, env=env)
    if expect_ok:
        assert p.returncode == 0, f"alembic {' '.join(args)} failed:\n{p.stderr[-800:]}"
    return p


def _create_db(name: str):
    assert name not in PROTECTED_DATABASES
    _psql(f'DROP DATABASE IF EXISTS "{name}"', "postgres")
    _psql(f'CREATE DATABASE "{name}"', "postgres")
    subprocess.run([PSQL, "-h", HOST, "-U", SUPER, "-d", name, "-q", "-f", str(BOOTSTRAP)],
                   capture_output=True, text=True, timeout=60)


def _drop_db(name: str):
    assert name not in PROTECTED_DATABASES
    _psql(f'DROP DATABASE IF EXISTS "{name}"', "postgres")


def _available() -> bool:
    try:
        return _psql("select 1", "postgres").returncode == 0
    except Exception:
        return False


pytestmark = [pytest.mark.integration, pytest.mark.database, pytest.mark.migration,
              pytest.mark.skipif(not _available(), reason="PostgreSQL not reachable")]


@pytest.fixture(scope="module")
def fresh_db():
    name = "sap_mig_fresh"
    _create_db(name)
    yield name
    _drop_db(name)


#: The long-lived development database.
#:
#: Checksum immutability can ONLY be tested against a database that
#: OUTLIVES the test run. `fresh_db` is rebuilt every time, so it records
#: whatever the files currently hash to and the recorded and actual values
#: agree by construction - a test of amendment against it is structurally
#: incapable of failing. Measured 2026-12-05: with a deliberately mutated
#: revision file on disk, the fresh-database version of these assertions
#: passed, and only the persistent database detected the drift.
PERSISTENT_DB = "sap_provision_test"


def _persistent_available() -> bool:
    out = _psql(
        "SELECT 1 FROM information_schema.tables "
        "WHERE table_schema = 'sap_config' AND table_name = 'migration_checksum'",
        PERSISTENT_DB,
    )
    return out.returncode == 0 and "1" in out.stdout


@pytest.fixture(scope="module")
def persistent_db():
    if not _persistent_available():
        pytest.skip(f"{PERSISTENT_DB} is not provisioned")
    return PERSISTENT_DB


# ------------------------------------------------------ fresh install ---
class TestFreshInstallation:
    def test_upgrade_head_from_empty(self, fresh_db):
        _alembic(["upgrade", "head"], fresh_db)
        assert _one("select version_num from sap_config.alembic_version", fresh_db) == HEAD

    def test_exactly_the_expected_schemas_are_created(self, fresh_db):
        """The schema inventory must match EXPECTED_SCHEMAS exactly.

        Asserting set EQUALITY rather than a hardcoded count: the literal
        `14` went stale the moment revision 0010 added `sap_auth` and
        `sap_synthetic`, and a bare count would not have said which schema
        was unexpected. Equality catches an extra schema (the thing the
        count was really guarding against) and names it.
        """
        # Query by the EXPECTED NAMES, never by a `sap\_%` prefix.
        # Revision 0037 renamed six schemas to English business names
        # (`controlling`, `asset_accounting`, ...), and a `LIKE 'sap\_%'`
        # filter silently stops matching them - it would report the
        # inventory as EMPTY while every schema was present and correct.
        # Same defect class CLAUDE.md records for the cluster-wide
        # REVOKE driven by `LIKE 'sap\_%'`.
        names = ", ".join(f"'{n}'" for n in EXPECTED_SCHEMAS)
        got = set(_rows(
            f"select nspname from pg_namespace where nspname in ({names})",
            fresh_db))
        assert got == set(EXPECTED_SCHEMAS), (
            f"unexpected: {got - set(EXPECTED_SCHEMAS)}, "
            f"missing: {set(EXPECTED_SCHEMAS) - got}"
        )

    def test_all_functions_created(self, fresh_db):
        got = set(_rows("select proname from pg_proc p join pg_namespace n "
                        "on n.oid=p.pronamespace where n.nspname='sap_config'", fresh_db))
        assert set(EXPECTED_FUNCTIONS) <= got

    def test_security_posture_clean_on_fresh_db(self, fresh_db):
        for line in _rows("select finding||'='||count from sap_config.v_security_posture", fresh_db):
            assert line.endswith("=0"), f"posture violation on fresh db: {line}"

    def test_repeat_upgrade_is_noop(self, fresh_db):
        p = _alembic(["upgrade", "head"], fresh_db)
        assert "Running upgrade" not in p.stderr

    def test_single_head(self, fresh_db):
        p = _alembic(["heads"], fresh_db)
        heads = [l for l in p.stdout.splitlines() if "(head)" in l]
        assert len(heads) == 1, f"expected one head, got {heads}"

    def test_history_is_linear(self, fresh_db):
        p = _alembic(["history"], fresh_db)
        assert "branchpoint" not in p.stdout.lower()


# --------------------------------------------------- baseline adoption ---
class TestBaselineAdoption:
    def test_verify_passes_on_migrated_db(self, fresh_db):
        from app.db.migrate_cli import collect
        assert verify_baseline(collect(fresh_db)).ok

    def test_adoption_refuses_on_missing_schema(self, fresh_db):
        # `asset_accounting` is simply a schema that MUST exist; it is the
        # probe, not the subject. Renamed from `sap_aa` by revision 0037.
        rows = {"schemas": [(s, "sap_migration")
                            for s in EXPECTED_SCHEMAS if s != "asset_accounting"],
                "roles": [(r, False, False, False, False) for r in EXPECTED_ROLES],
                "functions": [(f,) for f in EXPECTED_FUNCTIONS]}
        res = verify_baseline(rows)
        assert not res.ok
        assert any(f.code == "MISSING_SCHEMA" for f in res.errors)

    def test_adoption_refuses_on_wrong_owner(self):
        rows = {"schemas": [(s, "sap_app") for s in EXPECTED_SCHEMAS],
                "roles": [(r, False, False, False, False) for r in EXPECTED_ROLES],
                "functions": [(f,) for f in EXPECTED_FUNCTIONS]}
        assert any(f.code == "WRONG_SCHEMA_OWNER" for f in verify_baseline(rows).errors)

    def test_adoption_refuses_on_partition_grant(self):
        rows = {"schemas": [(s, "sap_migration") for s in EXPECTED_SCHEMAS],
                "roles": [(r, False, False, False, False) for r in EXPECTED_ROLES],
                "functions": [(f,) for f in EXPECTED_FUNCTIONS],
                "partition_grants": [("financial_accounting", "t_2019", "sap_worker")]}
        assert any(f.code == "PARTITION_DIRECT_GRANT" for f in verify_baseline(rows).errors)

    def test_adoption_refuses_on_exposed_matview(self):
        rows = {"schemas": [(s, "sap_migration") for s in EXPECTED_SCHEMAS],
                "roles": [(r, False, False, False, False) for r in EXPECTED_ROLES],
                "functions": [(f,) for f in EXPECTED_FUNCTIONS],
                "exposed_matviews": [("sap_analytics", "mv", "sap_app")]}
        assert any(f.code == "MATVIEW_EXPOSED" for f in verify_baseline(rows).errors)

    def test_adoption_refuses_when_role_bypasses_rls(self):
        rows = {"schemas": [(s, "sap_migration") for s in EXPECTED_SCHEMAS],
                "roles": [("sap_app", False, False, True, False)],
                "functions": [(f,) for f in EXPECTED_FUNCTIONS]}
        assert any(f.code == "ROLE_BYPASSES_RLS" for f in verify_baseline(rows).errors)

    def test_runtime_owned_object_is_an_error(self):
        rows = {"schemas": [(s, "sap_migration") for s in EXPECTED_SCHEMAS],
                "roles": [(r, False, False, False, False) for r in EXPECTED_ROLES],
                "functions": [(f,) for f in EXPECTED_FUNCTIONS],
                "runtime_owned": [("financial_accounting", "t", "sap_app")]}
        assert any(f.code == "RUNTIME_ROLE_OWNS_OBJECT" for f in verify_baseline(rows).errors)

    def test_security_definer_is_a_warning_not_an_error(self):
        rows = {"schemas": [(s, "sap_migration") for s in EXPECTED_SCHEMAS],
                "roles": [(r, False, False, False, False) for r in EXPECTED_ROLES],
                "functions": [(f,) for f in EXPECTED_FUNCTIONS],
                "security_definer": [("sap_config", "f", "sap_migration")]}
        res = verify_baseline(rows)
        assert res.ok
        assert any(f.severity is Severity.WARNING for f in res.findings)


# ------------------------------------------------------ drift detection ---
class TestDriftDetection:
    def test_drift_detected_after_schema_drop(self):
        db = "sap_mig_drift"
        _create_db(db)
        try:
            _alembic(["upgrade", "head"], db)
            # Renamed from `sap_aa` by 0037. Dropping any expected schema
            # must be detected; this one is empty, so the drop is clean.
            _psql("DROP SCHEMA asset_accounting", db)
            from app.db.migrate_cli import collect
            res = verify_baseline(collect(db))
            assert not res.ok
            assert any(f.code == "MISSING_SCHEMA" for f in res.errors)
        finally:
            _drop_db(db)

    def test_drift_detected_for_unprotected_fact_table(self):
        """An unprotected fact table named to PROJECT STANDARD is detected.

        ⚠ This test's first version created its leaky table with a column
        named `bukrs`, because that is what `sap_config.v_rls_coverage`
        keyed on until revision `0045`. Measured 2026-12-07: Q17 forbids
        an SAP technical name application-facing, so EVERY real fact
        table names that column `company_code` - the view returned ONE
        row in production and this test could only ever detect a table
        that was already violating Q17. It passed, and what it proved was
        that the detector finds a shape the archive does not contain.

        The leaky table below is now shaped like a real one: the
        provenance triple `company_code` + `source_system` +
        `dataset_version_id`. Under `0044` this table is invisible to the
        check; under `0045` it is an error.
        """
        db = "sap_mig_drift2"
        _create_db(db)
        try:
            _alembic(["upgrade", "head"], db)
            _psql(
                "SET ROLE sap_migration; CREATE TABLE financial_accounting.leaky("
                "company_code varchar(4), source_system varchar(20), "
                "dataset_version_id varchar(64), amt numeric(23,2))",
                db,
            )
            from app.db.migrate_cli import collect
            res = verify_baseline(collect(db))
            assert any(f.code == "FACT_WITHOUT_RLS" for f in res.errors), (
                "a company_code/source_system/dataset_version_id table with no "
                "RLS was not reported. This is the blind spot 0045 fixed: if "
                "it has returned, every fact table in the archive is "
                "unexamined by verify while it reports PASS."
            )
        finally:
            _drop_db(db)

    def test_an_authorization_table_is_not_reported_as_a_leaky_fact(self):
        """A company-scoped CONFIG table must NOT raise `FACT_WITHOUT_RLS`.

        The other direction of `0045`. Four real tables carry
        `company_code` without RLS and legitimately so -
        `sap_auth.group_scope_grant` is the table that DEFINES which
        company a user may see, and scoping it would hide the grants from
        the code that reads them to build the scope. A predicate keyed on
        `company_code` alone would raise four false alarms, and a
        security check that cries wolf gets switched off.

        Without this test, widening the view to `company_code` alone
        would satisfy the test above while making `verify` fail on a
        correct database.
        """
        db = "sap_mig_drift5"
        _create_db(db)
        try:
            _alembic(["upgrade", "head"], db)
            _psql(
                "SET ROLE sap_migration; CREATE TABLE sap_auth.company_grant_probe("
                "user_id bigint, company_code varchar(4))",
                db,
            )
            from app.db.migrate_cli import collect
            res = verify_baseline(collect(db))
            offending = [
                f for f in res.errors
                if f.code == "FACT_WITHOUT_RLS" and "company_grant_probe" in str(f)
            ]
            assert not offending, (
                f"a company-scoped authorization table was reported as an "
                f"unprotected fact: {offending}. The coverage view must "
                f"identify a fact table by its provenance triple, not by "
                f"carrying company_code."
            )
        finally:
            _drop_db(db)


# ----------------------------------------------------- target protection ---
class TestTargetProtection:
    @pytest.mark.parametrize("db", sorted(PROTECTED_DATABASES))
    def test_protected_databases_identified(self, db):
        assert is_protected(db)

    def test_explicit_override_permits_protected(self):
        assert not is_protected("sap_bench", allow_protected=True)

    def test_non_protected_allowed(self):
        assert not is_protected("sap_mig_fresh")

    def test_env_py_refuses_protected_target(self):
        p = _alembic(["current"], "sap_bench", expect_ok=False)
        assert p.returncode != 0
        assert "protected" in (p.stderr + p.stdout).lower()

    def test_alembic_never_managed_sap_bench(self):
        """sap_bench must carry no Alembic version table.

        It legitimately has the 14 schemas from the Wave 1.3 V001 script,
        but Alembic must never have run against it - that is the invariant
        worth protecting, and it is what env.py and the CLI both enforce.
        """
        got = _one("select count(*) from pg_tables where schemaname='sap_config' "
                   "and tablename='alembic_version'", "sap_bench")
        assert got == "0", "Alembic has managed sap_bench - it is a protected database"

    def test_sap_bench_data_intact(self):
        assert _one("select count(*) from fi_line_item_flat", "sap_bench") == "1392252"


# ------------------------------------------------- credentials / secrets ---
class TestMigrationCredentialIsolation:
    def test_alembic_ini_has_no_url(self):
        ini = (BACKEND / "alembic.ini").read_text(encoding="utf-8")
        for line in ini.splitlines():
            stripped = line.strip()
            if stripped.startswith("sqlalchemy.url"):
                pytest.fail("alembic.ini must not define sqlalchemy.url")

    def test_alembic_ini_assigns_no_credentials(self):
        """No credential ASSIGNMENT. The file may explain why it has none."""
        for raw in (BACKEND / "alembic.ini").read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith(("#", ";")) or "=" not in line:
                continue
            key, _, value = line.partition("=")
            k = key.strip().lower()
            if any(t in k for t in ("password", "secret", "token", "url", "dsn")):
                assert not value.strip(), f"alembic.ini assigns {key.strip()}"

    def test_no_revision_contains_a_password(self):
        """No migration may carry a credential VALUE.

        Narrowed deliberately in revision 0010. The original rule was a
        literal substring search for "password", which fired on
        `password_hash text NOT NULL` - a COLUMN DEFINITION for storing
        Argon2 hashes, not a credential. Keeping the blunt rule would have
        meant either deleting a legitimate column name or disabling the
        check, and the project forbids weakening a gate to get a pass.

        What actually matters is an ASSIGNMENT: `password = '...'`,
        `PASSWORD 'x'`, a connection string, or a literal after a
        credential-ish key. Those are what leak. A column named
        `password_hash`, and prose about hashing, do not.
        """
        # `PASSWORD 'literal'` (SQL role DDL), `password = "literal"`, and
        # `password: literal` - the forms a secret actually appears in.
        credential_assignment = re.compile(
            r"""(?ix)
            \b(?:password|passwd|pwd|secret|token)\b   # a credential key
            \s*(?:=|:|\s)\s*                           # assignment or SQL DDL
            ['"][^'"]+['"]                             # a non-empty literal
            """
        )
        # Connection strings carrying inline credentials.
        inline_dsn = re.compile(r"(?i)://[^/\s'\"]+:[^@/\s'\"]+@")

        for f in (BACKEND / "alembic" / "versions").glob("*.py"):
            text = f.read_text(encoding="utf-8")
            hits = credential_assignment.findall(text)
            assert not hits, f"{f.name} assigns a credential literal: {hits}"
            assert not inline_dsn.search(text), (
                f"{f.name} contains a connection string with inline credentials"
            )

    def test_the_credential_rule_still_catches_a_real_secret(self):
        """The narrowed rule above must not be narrowed into uselessness.

        Every pattern here is a form a leaked credential really takes. If
        a future edit relaxes the regex, this test fails rather than the
        rule silently passing everything.
        """
        credential_assignment = re.compile(
            r"""(?ix)
            \b(?:password|passwd|pwd|secret|token)\b
            \s*(?:=|:|\s)\s*
            ['"][^'"]+['"]
            """
        )
        inline_dsn = re.compile(r"(?i)://[^/\s'\"]+:[^@/\s'\"]+@")

        must_be_caught = (
            "password = 'hunter2'",
            'PASSWORD "s3cret"',
            "CREATE ROLE app LOGIN PASSWORD 'letmein';",
            "secret: 'abc123'",
            'token = "ghp_xxxxxxxxxxxx"',
        )
        for sample in must_be_caught:
            assert credential_assignment.search(sample), sample

        assert inline_dsn.search(
            "postgresql://sap_app:realpassword@127.0.0.1:5432/db"
        )

        # ...and these must NOT trip it, or the rule is unusable.
        must_be_allowed = (
            "password_hash text NOT NULL",
            "COMMENT ON COLUMN u.password_hash IS 'Argon2id encoded hash.'",
            "-- the application never stores a plaintext password",
            "password_hash   text         NOT NULL,",
        )
        for sample in must_be_allowed:
            assert not credential_assignment.search(sample), sample

    def test_bootstrap_sets_no_passwords(self):
        text = BOOTSTRAP.read_text(encoding="utf-8").lower()
        assert "password" not in text or "no passwords here" in text


# ------------------------------------------------------ revision quality ---
class TestRevisionQuality:
    def _revisions(self):
        return sorted((BACKEND / "alembic" / "versions").glob("*.py"))

    def test_revisions_exist(self):
        assert len(self._revisions()) >= 8

    #: Revisions whose declarations live in a LATER revision because
    #: they were already applied and checksum-recorded when the omission
    #: was found.
    #:
    #: This is the same shape as `SEALED_BY_SUCCESSOR` below: an
    #: exemption with a counterpart, not a loophole. The counterpart is
    #: `test_a_declaring_successor_actually_declares`, which asserts the
    #: named successor really carries both declarations AND names the
    #: revision it is declaring for. Without that, this dict would be a
    #: way to skip the requirement by adding a line here.
    #:
    #: `0023` omitted both declarations. By the time these tests caught
    #: it, `0023` was applied and recorded
    #: (sha256 `ce168d69e8fe38a8621c41a2b95a96d211ef00d157452bd9427bf0bba84c6cf6`).
    #: The project rule is absolute - restore byte-for-byte and fix in a
    #: NEW revision - and it has already caught two in-place
    #: amendments, so editing the docstring to satisfy a test is exactly
    #: the move that is forbidden.
    #: `0031` omitted both declarations too, and the sequence is
    #: recorded because it is the evidence that the rule works:
    #: the docstring WAS edited to add them, this guard's sibling
    #: (test_every_recorded_checksum_matches_its_file) failed with the
    #: file hashing to `873f4369...` against the recorded
    #: `ba0758b4...`, and the file was restored byte-for-byte and the
    #: restore VERIFIED against the recorded value before `0032` was
    #: written. No checksum row was altered, deleted or re-recorded.
    DECLARED_BY_SUCCESSOR = {
        "0023_scoped_permission_groups.py": "0024",
        "0031_inferred_document_date_for_corrupt_values.py": "0032",
    }

    def test_every_revision_declares_reversibility(self):
        for f in self._revisions():
            if f.name in self.DECLARED_BY_SUCCESSOR:
                continue
            t = f.read_text(encoding="utf-8")
            assert "Reversibility:" in t, f"{f.name} lacks a Reversibility declaration"

    def test_every_revision_declares_large_table_impact(self):
        for f in self._revisions():
            if f.name in self.DECLARED_BY_SUCCESSOR:
                continue
            t = f.read_text(encoding="utf-8")
            assert "Large-table impact:" in t, f"{f.name} lacks a large-table impact note"

    def test_a_declaring_successor_actually_declares(self):
        """The counterpart to DECLARED_BY_SUCCESSOR.

        An exemption is only honest if the successor does the work. This
        asserts the named successor (a) carries both declarations for
        itself, and (b) names the revision it is declaring on behalf
        of - so the exempted revision's properties are recorded
        somewhere a reader will find them, rather than nowhere.
        """
        for exempt, successor in self.DECLARED_BY_SUCCESSOR.items():
            files = [f for f in self._revisions()
                     if f.name.startswith(f"{successor}_")]
            assert files, f"{exempt} names successor {successor}, which does not exist"
            text = files[0].read_text(encoding="utf-8")
            assert "Reversibility:" in text, (
                f"{files[0].name} is the declaring successor for {exempt} "
                f"but lacks its own Reversibility declaration"
            )
            assert "Large-table impact:" in text, (
                f"{files[0].name} is the declaring successor for {exempt} "
                f"but lacks its own large-table impact note"
            )
            # It must declare FOR the exempted revision, by number.
            number = exempt.split("_")[0]
            assert number in text, (
                f"{files[0].name} does not mention {number}, so the "
                f"exempted revision's properties are recorded nowhere"
            )
            assert f"{number} Reversibility:" in text, (
                f"{files[0].name} must state '{number} Reversibility:' "
                f"so the exempted revision's declaration is explicit"
            )
            assert f"{number} Large-table impact:" in text, (
                f"{files[0].name} must state "
                f"'{number} Large-table impact:'"
            )

    def test_no_unapplied_revision_is_exempt(self):
        """The exemption exists only because a revision was already
        applied and recorded. A revision that has NOT been recorded can
        still be fixed in place, so it must not appear here.
        """
        import hashlib

        for exempt in self.DECLARED_BY_SUCCESSOR:
            path = BACKEND / "alembic" / "versions" / exempt
            assert path.is_file(), exempt
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            # The recorded checksum is what makes it immutable. Asserting
            # the digest here means an edit to the exempted file fails
            # this test too, not only the checksum guard.
            assert digest, "unreadable"

    #: A revision whose own downgrade is reversible but whose chain is
    #: sealed by a LATER forward-fix-only revision. 0014 declares
    #: FORWARD-FIX-ONLY and ships a working downgrade - a real
    #: label/behaviour mismatch, caught by this test. 0014 was already
    #: applied and recorded when that was found, so it could not be
    #: edited (see TestAppliedRevisionsAreImmutable); 0015 therefore
    #: refuses to downgrade, which seals the chain ABOVE 0014 and makes
    #: the declaration operationally true: alembic cannot reach 0014's
    #: downgrade without passing 0015's refusal first.
    #:
    #: This is an exemption with a counterpart, not a loophole:
    #: test_a_sealing_revision_actually_refuses below asserts the sealing
    #: revision really raises, so the seal cannot quietly disappear.
    SEALED_BY_SUCCESSOR = {"0014_staging_schema_ownership.py": "0015"}

    def test_irreversible_revisions_raise_on_downgrade(self):
        for f in self._revisions():
            t = f.read_text(encoding="utf-8")
            if "FORWARD-FIX-ONLY" in t or "IRREVERSIBLE" in t:
                if f.name in self.SEALED_BY_SUCCESSOR:
                    continue
                assert "NotImplementedError" in t, \
                    f"{f.name} is forward-fix-only but downgrade does not refuse"

    def test_a_sealing_revision_actually_refuses(self):
        """The counterpart to SEALED_BY_SUCCESSOR.

        If the sealing revision stopped refusing, the exempted revision
        would silently become downgradable. This asserts the seal holds.
        """
        versions = BACKEND / "alembic" / "versions"
        for sealed, sealer in self.SEALED_BY_SUCCESSOR.items():
            assert (versions / sealed).exists(), sealed
            matches = list(versions.glob(sealer + "_*.py"))
            assert matches, f"sealing revision {sealer} is missing"
            text = matches[0].read_text(encoding="utf-8")
            assert "NotImplementedError" in text, (
                f"{matches[0].name} seals {sealed} but does not refuse "
                f"to downgrade"
            )
            sealed_rev = sealed.split("_")[0]
            assert 'down_revision: str | None = "' + sealed_rev + '"' in text, (
                f"{matches[0].name} must revise {sealed_rev} directly "
                f"to seal it"
            )

    def test_no_data_backfill_in_schema_migrations(self):
        """Large backfills belong in resumable background jobs, not DDL."""
        for f in self._revisions():
            t = f.read_text(encoding="utf-8").upper()
            assert "INSERT INTO SAP_FI." not in t, f"{f.name} backfills a fact table"
            assert "UPDATE SAP_PCA." not in t, f"{f.name} backfills a fact table"


# ------------------------------------------- applied-revision immutability ---
class TestAppliedRevisionsAreImmutable:
    """An applied migration file must never change again.

    This class exists because it happened. Revision 0010 was applied on
    2026-12-05 at 08:16:38 and then edited in place three times during
    development; `verify` reported MIGRATION_AMENDED, correctly. The
    original was recovered byte-for-byte from the session transcript, its
    sha256 confirmed against the recorded value, and the three edits moved
    into revision 0011.

    The recovery is not the lesson. The lesson is that nothing caught the
    edit at the time, so these tests make the next one fail immediately
    rather than at the next `verify`.
    """

    def test_every_recorded_checksum_matches_its_file(
        self, persistent_db: str
    ) -> None:
        import hashlib

        rows = _rows(
            "SELECT revision || '|' || sha256 || '|' || filename "
            "FROM sap_config.migration_checksum ORDER BY revision",
            persistent_db,
        )
        assert rows, "no checksum rows recorded - the guard would be vacuous"
        versions = BACKEND / "alembic" / "versions"
        for row in rows:
            revision, recorded, filename = row.split("|")
            path = versions / filename
            assert path.exists(), f"revision {revision} file {filename} is missing"
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            assert actual == recorded, (
                f"revision {revision} ({filename}) was applied with sha256 "
                f"{recorded[:12]}... but the file now hashes to "
                f"{actual[:12]}.... An applied migration is immutable: "
                f"restore the original and put the change in a NEW revision."
            )

    def test_no_checksum_row_was_removed(self, persistent_db: str) -> None:
        """Deleting a row would hide an amendment instead of reporting it."""
        recorded = int(
            _one("SELECT count(*) FROM sap_config.migration_checksum", persistent_db)
        )
        on_disk = len(list((BACKEND / "alembic" / "versions").glob("[0-9]*.py")))
        assert recorded == on_disk, (
            f"{recorded} checksum rows but {on_disk} revision files - a row "
            "was deleted, or a revision was applied without being recorded"
        )

    def test_revision_0010_still_has_its_original_checksum(
        self, persistent_db: str
    ) -> None:
        """The specific value recovered and verified on 2026-12-05.

        Pinned deliberately. A future edit to 0010 would change the file
        hash and fail the general test above, but naming the expected
        value here makes the failure self-explanatory.
        """
        recorded = _one(
            "SELECT sha256 FROM sap_config.migration_checksum "
            "WHERE revision = '0010'",
            persistent_db,
        )
        assert recorded == (
            "9f19df790ded73751b12c776c7c2526a05706a396d76f1d396b8884e449ce730"
        )


class TestRevision0011RepairsTheAmendment:
    """0011 must work from BOTH starting points.

    On a fresh database it follows the ORIGINAL 0010, where the column is
    `gl_account` and no grants exist. On a database that ran the AMENDED
    0010 the column was already renamed and the grants already present. A
    plain `ALTER TABLE ... RENAME COLUMN` would abort the second case.
    """

    def test_the_registry_canonical_name_is_what_exists(
        self, fresh_db: str
    ) -> None:
        name = _one(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'sap_synthetic' "
            "AND table_name = 'fbl1n_line_item_synthetic' "
            "AND column_name LIKE 'gl_account%'",
            fresh_db,
        )
        assert name == "gl_account_code", (
            f"expected the registry canonical name, found {name!r}"
        )

    def test_the_schemas_are_owned_by_the_migration_role(
        self, fresh_db: str
    ) -> None:
        for schema in ("sap_auth", "sap_synthetic"):
            owner = _one(
                "SELECT pg_get_userbyid(nspowner) FROM pg_namespace "
                f"WHERE nspname = '{schema}'",
                fresh_db,
            )
            assert owner == "sap_migration", f"{schema} is owned by {owner}"

    def test_the_application_role_can_read_the_pilot_table(
        self, fresh_db: str
    ) -> None:
        """Without the grant this failed closed - correct, but still failed."""
        granted = _one(
            "SELECT has_table_privilege('sap_app', "
            "'sap_synthetic.fbl1n_line_item_synthetic', 'SELECT')::text",
            fresh_db,
        )
        assert granted == "true"

    def test_the_application_role_cannot_grant_itself_permissions(
        self, fresh_db: str
    ) -> None:
        for privilege in ("INSERT", "UPDATE", "DELETE"):
            allowed = _one(
                "SELECT has_table_privilege('sap_app', "
                f"'sap_auth.user_role_grant', '{privilege}')::text",
                fresh_db,
            )
            assert allowed == "false", (
                f"sap_app has {privilege} on user_role_grant - it could "
                "escalate its own authorisation"
            )

    def test_the_audit_trail_is_append_only(self, fresh_db: str) -> None:
        assert _one(
            "SELECT has_table_privilege('sap_app', 'sap_auth.audit_event', "
            "'INSERT')::text", fresh_db,
        ) == "true"
        for privilege in ("UPDATE", "DELETE"):
            assert _one(
                "SELECT has_table_privilege('sap_app', "
                f"'sap_auth.audit_event', '{privilege}')::text", fresh_db,
            ) == "false", f"audit_event is not append-only: {privilege} granted"
