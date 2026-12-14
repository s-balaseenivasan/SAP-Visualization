"""Least-privilege runtime identities, measured against PostgreSQL (§2, §3).

§2: *"Verify actual PostgreSQL role attributes, role memberships, grants
and effective privileges. Do not rely solely on configuration names."*

So every test here connects as a real login user and executes a real
statement. Nothing is asserted from `information_schema` grant rows
alone: a grant is a claim about what should happen, and the measured
history of this project is that claims and behaviour diverge.

WHY THE TEST LOGINS ARE CREATED HERE

The cluster has login members for `sap_app` (`it_app`, `w3_app`,
`test_app_user`) and `sap_reporting` (`it_rpt`, `test_rpt_user`), but
**none** for `sap_worker` or `sap_migration` - measured 2026-12-05. The
import worker and migration runner therefore have no least-privilege
identity today and run as `postgres`.

These tests create disposable `lp_test_*` logins rather than use or
modify the existing ones, because §19 forbids modifying production
credentials. They are named so they cannot be mistaken for deployment
identities, the password is test-only and never a real credential, and
they are created only in the disposable test database.

WHAT THIS SUITE PROVES, AND WHAT IT DOES NOT

It proves the privilege separation that migrations define is real and
holds under execution. It does NOT prove the application is deployed
with such an identity - it is not; the pool still connects as
`postgres` in this environment, which is why `assert_connection_is_safe`
exists and why §2 says the SET ROLE correction *"is not the final
production connection architecture."*
"""
from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

BACKEND = Path(__file__).resolve().parents[2]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import psycopg  # noqa: E402

from app.db.connection_safety import (  # noqa: E402
    KNOWN_RUNTIME_ROLES,
    read_effective_identity,
)
from app.db.migration_safety import PROTECTED_DATABASES  # noqa: E402
from app.importer.loading import drop_staging_sql  # noqa: E402

TEST_DB = os.environ.get("TEST_DB_NAME", "sap_provision_test")
ADMIN_DSN = f"host=127.0.0.1 user=postgres dbname={TEST_DB}"
FACT = "sap_synthetic.fbl1n_line_item_synthetic"

#: Test-only. Not a credential for any deployed system.
TEST_PASSWORD = "lp-test-only-2026"

#: login name -> the group role it should inherit
TEST_LOGINS: dict[str, str] = {
    "lp_test_app": "sap_app",
    "lp_test_worker": "sap_worker",
    "lp_test_migration": "sap_migration",
    "lp_test_reporting": "sap_reporting",
}


def login_dsn(user: str) -> str:
    return (
        f"host=127.0.0.1 user={user} password={TEST_PASSWORD} "
        f"dbname={TEST_DB}"
    )


@contextmanager
def cursor_as(user: str) -> Iterator[Any]:
    """A cursor on a fresh connection as `user`.

    A helper rather than nested `with` blocks in every test: each probe
    here is "connect as this identity, run one statement, see what
    PostgreSQL says", and that intent should not be buried in
    connection plumbing.

    A FRESH connection each time, deliberately. These tests measure
    what an identity may do on connecting; reusing one connection
    would let a `SET ROLE` or a scope variable from an earlier probe
    decide a later one.
    """
    with psycopg.connect(login_dsn(user), autocommit=True) as conn, conn.cursor() as cur:
        yield cur


@contextmanager
def admin_cursor() -> Iterator[Any]:
    """A cursor as the connecting superuser, for measuring the cluster.

    Used to READ role attributes and to establish the unscoped row
    counts the scoped comparisons are measured against - never to stand
    in for a runtime connection.
    """
    with psycopg.connect(ADMIN_DSN, autocommit=True) as conn, conn.cursor() as cur:
        yield cur


@pytest.fixture(scope="module", autouse=True)
def refuse_a_protected_database() -> None:
    """A suite that creates roles must never point at `sap_bench`."""
    assert TEST_DB not in PROTECTED_DATABASES, (
        f"{TEST_DB} is protected; this suite creates login roles and "
        f"must only run against a disposable database"
    )


@pytest.fixture(scope="module")
def demonstration_run(
    refuse_a_protected_database: None,
) -> Iterator[str]:
    """Import a real demonstration run for this suite to measure.

    WHY THIS SUITE PROVISIONS ITS OWN

    These tests first relied on whatever `provision_demonstration.py`
    had left behind, and in a full suite run they SKIPPED - the earlier
    integration suites truncate the fact table by design. A test that
    only runs after a manual step is weak evidence, and §18 requires
    the new areas in the gate.

    It runs the real engine (`provision_published_demonstration`), not
    an INSERT: §8 of the earlier decision forbids substituting
    pre-seeded rows for engine output, and a hand-inserted row could
    not demonstrate the quarantine that makes 101 become 100.

    Returns the `import_run_id`, so every count below is scoped to one
    run rather than to `count(*)` over a shared table.
    """
    from app.synthetic.demonstrate import DEMO_DATASET_ID, provision_published_demonstration
    from tests.integration.test_end_to_end_synthetic import (
        run_import,
        target,
    )

    work = Path(os.environ.get("TEMP", ".")) / "vayona-identity-suite"
    with psycopg.connect(ADMIN_DSN, autocommit=False) as conn:
        # Clear any previous demonstration first.
        #
        # `dataset_version_source_unique` refuses a second registration
        # of the same (dataset_id, extraction_run, source_checksum) -
        # the already-imported guard, working correctly. The source
        # bytes are deterministic, so the checksum repeats on every run
        # and a re-provision would be refused.
        #
        # Deleted rather than superseded, because the previous run's
        # FACT rows are deleted too: a published version pointing at
        # absent rows is worse than no published version.
        with conn.cursor() as cur:
            cur.execute(f"DELETE FROM {FACT}")
            cur.execute(
                "DELETE FROM sap_config.dataset_version_history "
                " WHERE dataset_version_id IN ("
                "   SELECT dataset_version_id "
                "     FROM sap_config.dataset_version "
                "    WHERE dataset_id = %s)",
                (DEMO_DATASET_ID,),
            )
            cur.execute(
                "DELETE FROM sap_config.dataset_version "
                " WHERE dataset_id = %s",
                (DEMO_DATASET_ID,),
            )
        conn.commit()

        result = provision_published_demonstration(
            conn,
            database=TEST_DB,
            import_one_file=run_import,
            make_target=target,
            work_dir=work,
        )

    run_id = str(result.run_id)
    yield run_id

    # Drop this run's staging table.
    #
    # `CopyLoader.load` deliberately does NOT drop it - an interrupted
    # run still needs it to resume, so an automatic drop would turn a
    # recoverable interruption into a lost one. But a fixture whose run
    # COMPLETED has no such need, and without this the gate leaks one
    # table per execution. Measured before adding it: 11 orphans in
    # `sap_staging`, which is how the project's earlier 57-orphan leak
    # began - and that one surfaced as an unrelated conformance count
    # climbing from 18 to 75.
    #
    # Dropped via the loader's OWN name derivation rather than a
    # rebuilt literal: `staging_table()` truncates to 63 characters,
    # and a C5 fixture that rebuilt the name by hand missed exactly
    # that and cleaned up nothing.
    load_target = target(run_id)
    with psycopg.connect(ADMIN_DSN, autocommit=True) as conn, conn.cursor() as cur:
        cur.execute(drop_staging_sql(load_target))


@pytest.fixture(scope="module")
def logins(refuse_a_protected_database: None) -> dict[str, str]:
    """Create the disposable least-privilege logins.

    Idempotent (§7: *"Make demonstration provisioning repeatable and
    idempotent."*). Each is created with every escalation attribute
    explicitly negated, so the test cannot pass because of an attribute
    the cluster happened to default off.
    """
    with psycopg.connect(ADMIN_DSN, autocommit=True) as conn, conn.cursor() as cur:
        for login, group in TEST_LOGINS.items():
            cur.execute(
                "SELECT 1 FROM pg_roles WHERE rolname = %s", (login,)
            )
            if cur.fetchone() is None:
                # Identifiers are module constants matching
                # ^lp_test_[a-z]+$; asserted below so a future edit
                # cannot smuggle something else into the DDL.
                assert login.replace("_", "").isalnum()
                cur.execute(
                    f"CREATE ROLE {login} LOGIN "
                    f"PASSWORD '{TEST_PASSWORD}' "
                    f"NOSUPERUSER NOCREATEDB NOCREATEROLE "
                    f"NOBYPASSRLS NOREPLICATION INHERIT"
                )
            assert group.replace("_", "").isalnum()
            cur.execute(f"GRANT {group} TO {login}")
            cur.execute(
                f"GRANT CONNECT ON DATABASE {TEST_DB} TO {login}"
            )
    return dict(TEST_LOGINS)


class TestTheRuntimeIdentitiesHaveNoEscalationPath:
    """§2: runtime identities must not possess SUPERUSER, BYPASSRLS,
    unrestricted role escalation or unrestricted schema modification."""

    @pytest.mark.parametrize("login", sorted(TEST_LOGINS))
    def test_no_dangerous_attribute(
        self, logins: dict[str, str], login: str
    ) -> None:
        with admin_cursor() as cur:
            cur.execute(
                "SELECT rolsuper, rolbypassrls, rolcreaterole, "
                "       rolcreatedb, rolreplication "
                "  FROM pg_roles WHERE rolname = %s",
                (login,),
            )
            attrs = cur.fetchone()
        assert attrs is not None
        assert attrs == (False, False, False, False, False), (
            f"{login} holds an escalation attribute: "
            f"super/bypassrls/createrole/createdb/replication = {attrs}"
        )

    @pytest.mark.parametrize("login", sorted(TEST_LOGINS))
    def test_cannot_set_role_to_a_superuser(
        self, logins: dict[str, str], login: str
    ) -> None:
        """The one escalation that would undo everything else.

        Executed, not inferred from `pg_auth_members`: a membership
        table says who is a member, while this says what PostgreSQL
        actually permits.
        """
        with cursor_as(login) as cur, pytest.raises(psycopg.errors.InsufficientPrivilege):
            cur.execute("SET ROLE postgres")

    @pytest.mark.parametrize("login", sorted(TEST_LOGINS))
    def test_cannot_read_password_hashes(
        self, logins: dict[str, str], login: str
    ) -> None:
        with cursor_as(login) as cur, pytest.raises(psycopg.errors.InsufficientPrivilege):
            cur.execute("SELECT rolpassword FROM pg_authid")

    @pytest.mark.parametrize("login", sorted(TEST_LOGINS))
    def test_cannot_create_a_table_in_public(
        self, logins: dict[str, str], login: str
    ) -> None:
        """§2: *"unrestricted schema modification."*"""
        with cursor_as(login) as cur, pytest.raises(psycopg.errors.InsufficientPrivilege):
            cur.execute(
                f"CREATE TABLE public.lp_probe_{login} (x int)"
            )


class TestTheIdentitiesAreSeparatedByFunction:
    """Each identity may do its own job and not another's.

    Measured per role rather than asserted as a policy, because the
    project has already found a migration silently removing a grant that
    another migration added (`db/migrations/V003` vs the Alembic
    definition).
    """

    def test_the_application_identity_cannot_reach_staging(
        self, logins: dict[str, str]
    ) -> None:
        """Unpublished, mid-validation rows must be unreachable from the
        request path - the reason `sap_staging` exists (migration 0013).
        """
        with cursor_as("lp_test_app") as cur, pytest.raises(
            psycopg.errors.InsufficientPrivilege
        ):
            cur.execute("CREATE TABLE sap_staging.lp_probe (x int)")

    def test_the_application_identity_cannot_publish(
        self, logins: dict[str, str]
    ) -> None:
        """§6: a direct state transition must not bypass the publication
        prerequisites. The request path cannot write the lifecycle at
        all, so it cannot attempt one."""
        with cursor_as("lp_test_app") as cur, pytest.raises(
            psycopg.errors.InsufficientPrivilege
        ):
            cur.execute(
                "UPDATE sap_config.dataset_version SET state = 'PUBLISHED'"
            )

    def test_the_migration_identity_cannot_read_business_data(
        self, logins: dict[str, str]
    ) -> None:
        """A migration runner needs DDL, not financial records."""
        with psycopg.connect(
            login_dsn("lp_test_migration"), autocommit=True
        ) as c, c.cursor() as cur, pytest.raises(psycopg.errors.InsufficientPrivilege):
            cur.execute(f"SELECT * FROM {FACT} LIMIT 1")

    def test_the_worker_identity_cannot_delete_its_own_history(
        self, logins: dict[str, str]
    ) -> None:
        """*"A role that can erase its own import history can make a
        replay look like a first import."*"""
        # One connection PER TABLE. A refused statement aborts the
        # transaction, and the helper is autocommit, so continuing on
        # the same cursor would raise InFailedSqlTransaction for the
        # next table - a refusal for the wrong reason, which would read
        # as a pass.
        for table in (
            "sap_config.import_run_claim",
            "sap_config.dataset_version",
            "sap_config.dataset_version_history",
        ):
            with cursor_as("lp_test_worker") as cur, pytest.raises(
                psycopg.errors.InsufficientPrivilege
            ):
                # WHERE false: the refusal must come from the privilege,
                # so the statement must be harmless even if it were
                # permitted.
                cur.execute(f"DELETE FROM {table} WHERE false")


class TestRlsIsEnforcedByPrivilegeNotByRoleName:
    """THE MEASUREMENT THAT SHAPED `connection_safety.is_safe`.

    A first version of the safety check refused any session whose
    `current_user` was not a known runtime role name. This suite is why
    it does not: a login holding neither `rolsuper` nor `rolbypassrls`
    is protected by RLS *without* a SET ROLE, so a name check would
    refuse a correct least-privilege deployment.

    It also pins the converse, which is the hazard a name check cannot
    see at all: a role keeps its name when granted BYPASSRLS.
    """

    @pytest.fixture
    def published_rows(self, demonstration_run: str) -> int:
        """Rows from THIS suite's own import run.

        It no longer skips. An earlier version read whatever was in the
        fact table and skipped when empty, which made these - the tests
        that justify `is_safe` checking privileges rather than names -
        silently absent from a full gate run.

        It still ASSERTS that an out-of-scope row exists: without one,
        every "0 out-of-scope rows visible" assertion below would pass
        whether or not RLS worked at all.
        """
        with admin_cursor() as cur:
            cur.execute(
                f"SELECT count(*) FROM {FACT} WHERE import_run_id = %s",
                (demonstration_run,),
            )
            total = cur.fetchone()[0]
            cur.execute(
                f"SELECT count(*) FROM {FACT} "
                f" WHERE import_run_id = %s AND company_code = '1885'",
                (demonstration_run,),
            )
            out_of_scope = cur.fetchone()[0]
        assert total > 0, "the provisioned run loaded no rows"
        assert out_of_scope > 0, (
            "the run holds no out-of-scope company row, so an RLS "
            "assertion of '0 visible' would pass vacuously"
        )
        return total

    def test_an_inheriting_login_is_protected_without_set_role(
        self, logins: dict[str, str], published_rows: int
    ) -> None:
        with cursor_as("lp_test_app") as cur:
                cur.execute(
                    "SELECT set_config('app.company_codes','6400',false)"
                )
                cur.execute(
                    "SELECT set_config("
                    "  'app.source_systems','SYNTH-DEV',false)"
                )
                cur.execute("SELECT current_user")
                who = cur.fetchone()[0]
                cur.execute(
                    f"SELECT count(*) FROM {FACT} "
                    f" WHERE company_code = '1885'"
                )
                out_of_scope = cur.fetchone()[0]

        assert who == "lp_test_app", (
            "no SET ROLE was issued, so current_user must still be the "
            "login - otherwise this is not the case being measured"
        )
        assert who not in KNOWN_RUNTIME_ROLES, (
            "the point of this test is an identity a NAME check would "
            "reject; if the login became a known role name it proves "
            "nothing"
        )
        assert out_of_scope == 0, (
            "RLS did not apply to a login holding neither rolsuper nor "
            "rolbypassrls. If this fails, `is_safe` checking privileges "
            "rather than names is no longer justified"
        )

    def test_the_same_query_leaks_for_a_superuser(
        self, published_rows: int
    ) -> None:
        """The paired control. Same query, same scope, same database -
        only the connecting identity differs, and the leak appears."""
        with admin_cursor() as cur:
            cur.execute(
                "SELECT set_config('app.company_codes','6400',false)"
            )
            cur.execute(
                "SELECT set_config('app.source_systems','SYNTH-DEV',false)"
            )
            identity = read_effective_identity(cur)
            cur.execute(
                f"SELECT count(*) FROM {FACT} WHERE company_code = '1885'"
            )
            leaked = cur.fetchone()[0]

        assert identity.is_superuser and not identity.is_safe
        assert leaked > 0, (
            "the superuser control did not leak, so the comparison "
            "above proves less than it appears to"
        )

    def test_the_privileged_and_unprivileged_results_differ(
        self, logins: dict[str, str], published_rows: int
    ) -> None:
        """*"Compare the same query under two identities and require
        them to DIFFER, rather than checking one returns the expected
        rows."*"""
        sql = f"SELECT count(*) FROM {FACT}"
        with admin_cursor() as cur:
            cur.execute(sql)
            as_superuser = cur.fetchone()[0]
        with cursor_as("lp_test_app") as cur:
                cur.execute(
                    "SELECT set_config('app.company_codes','6400',false)"
                )
                cur.execute(
                    "SELECT set_config("
                    "  'app.source_systems','SYNTH-DEV',false)"
                )
                cur.execute(sql)
                as_scoped = cur.fetchone()[0]
        assert as_scoped < as_superuser, (
            f"scoped identity saw {as_scoped} rows and the superuser "
            f"saw {as_superuser}; if they are equal, RLS is not "
            f"filtering anything and both numbers are meaningless"
        )


class TestEveryRecordIsAccountedFor:
    """§15: *"Explain all differences between the 100 loaded records and
    the 98 records returned to the analyst. Do not assume the remaining
    two records are missing or unauthorized without verifying the
    selection scope."*

    Measured 2026-12-05. The two records are neither missing nor
    withheld: their `posting_date` falls in 2017, outside the requested
    2019 range. They are fixture design - they straddle the FY2017
    stub boundary (2017-09-28 = FY2017/P9, the last month of the
    9-month stub; 2017-10-02 = FY2018/P1, the first month of the
    Oct-Sep year) and exist to exercise the fiscal calendar.

    The arithmetic, each step attributable to one cause:

        101 source records
        100 loaded                  (1 quarantined)
         98 inside the 2019 range   (2 excluded by posting_date)
         98 returned to the analyst (granted both companies)
         97 returned to the viewer  (1 company-1885 row withheld by RLS)

    This is pinned because *"do not claim all 100 loaded records are
    visible unless the applicable authorized query actually returns
    them"* cuts both ways: an unexplained gap must not be dismissed,
    and a reconciled one must not later drift unnoticed.
    """

    RANGE = ("2019-01-01", "2019-12-31")

    #: The reconciliation is scoped to ONE import run.
    #:
    #: Not to `count(*)` over the fact table. Measured the hard way: the
    #: first version of these tests counted the whole table and failed
    #: in a full suite run with `loaded: 400`, because other integration
    #: suites load their own fixtures into it. A reconciliation that
    #: silently includes another run's rows is not a reconciliation -
    #: and "100 loaded" was never a statement about the table, it was a
    #: statement about import run DEMO*.
    #:
    #: This mirrors the project's own finding that source-file selection
    #: must be scoped to the extraction run: a count is meaningless
    #: until you say which run it counts.
    @pytest.fixture
    def demo_run(self, demonstration_run: str) -> str:
        """This suite's own import run - never another's leftovers."""
        return demonstration_run

    @pytest.fixture
    def counts(self, demo_run: str) -> dict[str, int]:
        with admin_cursor() as cur:
            cur.execute(
                f"SELECT count(*) FROM {FACT} WHERE import_run_id = %s",
                (demo_run,),
            )
            loaded = cur.fetchone()[0]
            cur.execute(
                f"SELECT count(*) FROM {FACT} "
                f" WHERE import_run_id = %s "
                f"   AND posting_date BETWEEN %s AND %s",
                (demo_run, *self.RANGE),
            )
            in_range = cur.fetchone()[0]
            cur.execute(
                f"SELECT count(*) FROM {FACT} "
                f" WHERE import_run_id = %s "
                f"   AND posting_date BETWEEN %s AND %s "
                f"   AND company_code = '6400'",
                (demo_run, *self.RANGE),
            )
            in_range_6400 = cur.fetchone()[0]
        return {
            "loaded": loaded,
            "in_range": in_range,
            "in_range_6400": in_range_6400,
        }

    def test_the_run_loaded_one_hundred_records(
        self, counts: dict[str, int]
    ) -> None:
        """The baseline the other assertions subtract from. Stated
        separately so a changed fixture size fails HERE, naming the
        cause, rather than making the gap arithmetic look wrong."""
        assert counts["loaded"] == 100, (
            f"the demonstration run holds {counts['loaded']} records, "
            f"not the 100 the §1 baseline records"
        )

    def test_the_gap_is_the_date_range_not_loss(
        self, counts: dict[str, int]
    ) -> None:
        excluded = counts["loaded"] - counts["in_range"]
        assert excluded == 2, (
            f"expected exactly 2 records outside the 2019 range, found "
            f"{excluded}; the §15 reconciliation no longer holds"
        )

    def test_the_excluded_records_exist_and_are_dated_2017(
        self, demo_run: str
    ) -> None:
        """Named individually. *"Do not assume the remaining two
        records are missing."* - so prove they are present and say
        why they were not selected."""
        with admin_cursor() as cur:
            cur.execute(
                f"SELECT accounting_document_number, posting_date, "
                f"       fiscal_year, fiscal_period, company_code "
                f"  FROM {FACT} "
                f" WHERE import_run_id = %s "
                f"   AND posting_date NOT BETWEEN %s AND %s "
                f" ORDER BY posting_date",
                (demo_run, *self.RANGE),
            )
            rows = cur.fetchall()
        assert len(rows) == 2
        # Present in the table - not lost.
        assert all(r[1].year == 2017 for r in rows), rows
        # And they straddle the FY2017 stub boundary, which is why the
        # fixture contains them at all.
        fiscal = {(r[2], r[3]) for r in rows}
        assert fiscal == {(2017, 9), (2018, 1)}, (
            f"the excluded pair no longer straddles the FY2017 stub "
            f"boundary: {fiscal}"
        )
        # Both are company 6400, so neither is withheld for
        # authorization reasons - the exclusion is purely the date.
        assert {r[4] for r in rows} == {"6400"}

    def test_the_viewers_single_missing_record_is_the_1885_one(
        self, counts: dict[str, int], demo_run: str
    ) -> None:
        withheld = counts["in_range"] - counts["in_range_6400"]
        assert withheld == 1, (
            f"expected exactly 1 record withheld from a 6400-only user, "
            f"found {withheld}"
        )
        with admin_cursor() as cur:
            cur.execute(
                f"SELECT DISTINCT company_code FROM {FACT} "
                f" WHERE import_run_id = %s "
                f"   AND posting_date BETWEEN %s AND %s "
                f"   AND company_code <> '6400'",
                (demo_run, *self.RANGE),
            )
            others = [r[0] for r in cur.fetchall()]
        assert others == ["1885"], others


class TestTheConfiguredRuntimeIdentityIsRestricted:
    """§3: *"The actual application pool must authenticate using the
    restricted application login identity... Do not merely demonstrate
    that a temporary restricted login works."*

    So these assert on the identity the TEST POOLS actually use - the
    same `runtime_dsn()` the API suites' pools are built from - rather
    than on a login created just for this file.
    """

    @pytest.mark.parametrize(
        "which,group",
        [
            ("app", "sap_app"),
            ("import", "sap_worker"),
            ("export", "sap_reporting"),
            ("migration", "sap_migration"),
        ],
    )
    def test_each_runtime_identity_is_powerless(
        self, which: str, group: str
    ) -> None:
        from tests.integration.runtime_dsn import runtime_dsn

        with psycopg.connect(
            runtime_dsn(which), autocommit=True
        ) as conn, conn.cursor() as cur:
                identity = read_effective_identity(cur)
        assert identity.is_safe, identity.describe()
        assert not identity.is_superuser
        assert not identity.can_bypass_rls
        assert not identity.authenticated_is_superuser, (
            "the connection AUTHENTICATED as a superuser; a SET ROLE "
            "would not fix that because RESET ROLE undoes it"
        )
        assert not identity.authenticated_can_bypass_rls

    def test_the_application_identity_is_not_postgres(self) -> None:
        """The specific thing §3 forbids: *"Ordinary application
        requests must never authenticate as postgres."*"""
        from tests.integration.runtime_dsn import runtime_dsn

        with psycopg.connect(
            runtime_dsn("app"), autocommit=True
        ) as conn, conn.cursor() as cur:
                cur.execute("SELECT session_user")
                authenticated = cur.fetchone()[0]
        assert authenticated != "postgres"
        assert authenticated.startswith("sap_app_"), authenticated

    def test_the_runtime_dsn_refuses_to_fall_back_to_postgres(self) -> None:
        """A missing secret must FAIL, not silently use the admin DSN.

        A fallback would make the whole suite pass against a superuser
        pool again - the exact condition under which the measured
        777.00 INR leak passed 2,437 tests. A suite that quietly tests
        the wrong thing is worse than one that fails.
        """
        import tests.integration.runtime_dsn as rd

        original = rd._SECRETS_DIR
        try:
            rd._SECRETS_DIR = Path("/nonexistent-secrets-dir-for-this-test")
            with pytest.raises(rd.RuntimeLoginUnavailable):
                rd.runtime_dsn("app")
        finally:
            rd._SECRETS_DIR = original

    def test_a_superuser_after_set_role_is_rejected_on_a_real_connection(
        self,
    ) -> None:
        """§4, measured rather than mocked.

        `current_user` is `sap_app` and RLS genuinely applies, so an
        effective-identity check alone accepts this. It must still be
        refused, because `RESET ROLE` restores the superuser - proven
        in the same test.
        """
        from app.db.connection_safety import assert_connection_is_safe
        from app.errors.taxonomy import AppError

        with psycopg.connect(ADMIN_DSN, autocommit=True) as conn, conn.cursor() as cur:
            cur.execute("SET ROLE sap_app")
            cur.execute("SELECT current_user, session_user")
            effective, authenticated = cur.fetchone()
            assert effective == "sap_app"
            assert authenticated == "postgres"

            with pytest.raises(AppError):
                assert_connection_is_safe(cur)

            # And here is why refusing it is right, not pedantic.
            cur.execute("RESET ROLE")
            cur.execute("SELECT current_user")
            assert cur.fetchone()[0] == "postgres", (
                "RESET ROLE did not restore the superuser, so this "
                "connection was not the hazard this test describes"
            )
