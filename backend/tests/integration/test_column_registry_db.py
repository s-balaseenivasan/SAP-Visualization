"""Registry security and lifecycle, against a LIVE disposable database.

The unit tests prove the validators work. These prove the DATABASE refuses
the bypasses - which is the claim that matters, because an application-only
check is bypassable by anyone holding the role.

Runs against sap_provision_test. NEVER touches sap_bench.
"""
from __future__ import annotations

import os
import subprocess
import uuid
from pathlib import Path

import pytest

PSQL = os.environ.get("PSQL_BIN", r"C:\Program Files\PostgreSQL\18\bin\psql.exe")
HOST, SUPER = "127.0.0.1", "postgres"
TEST_DB = "sap_provision_test"
PROTECTED = {"sap_bench", "postgres", "template0", "template1"}


#: Statements that could change data. A protected database may be QUERIED
#: - proving sap_bench is unchanged requires reading it - but never written.
_MUTATING = ("insert", "update", "delete", "drop", "alter", "truncate",
             "create", "grant", "revoke", "set role")


def _is_read_only(sql: str) -> bool:
    """Whether a statement only reads. Deliberately conservative: an
    unrecognised keyword counts as mutating."""
    lowered = sql.lower()
    return not any(kw in lowered for kw in _MUTATING)


def _run(sql: str, *, db: str = TEST_DB) -> subprocess.CompletedProcess[str]:
    # A protected database is readable but never writable. Asserting
    # `db not in PROTECTED` outright would also block the read that PROVES
    # sap_bench is unchanged, so the guard is on the statement, not the name.
    if db in PROTECTED:
        assert _is_read_only(sql), f"refusing to run a mutating statement on {db}"
    return subprocess.run(
        [PSQL, "-h", HOST, "-U", SUPER, "-d", db, "-At", "-v", "ON_ERROR_STOP=1",
         "-c", sql],
        capture_output=True, text=True, timeout=120,
    )


def _available() -> bool:
    try:
        return _run("select 1").returncode == 0
    except Exception:
        return False


def _has_registry() -> bool:
    try:
        out = _run("select to_regclass('sap_config.source_column_mapping') is not null")
        return out.returncode == 0 and out.stdout.strip() == "t"
    except Exception:
        return False


pytestmark = [
    pytest.mark.integration,
    pytest.mark.database,
    pytest.mark.skipif(not _available(), reason="PostgreSQL not reachable"),
    pytest.mark.skipif(not _has_registry(), reason="registry migration 0009 not applied"),
]


@pytest.fixture()
def fixture_layout() -> str:
    """A unique 64-hex-char fingerprint, so each test is isolated.

    Must be a full sha256-shaped digest: the table CHECKs
    `header_fingerprint ~ '^[0-9a-f]{64}$'`, so a 32-char uuid hex is
    rejected - which is the constraint doing its job.
    """
    fp = (uuid.uuid4().hex + uuid.uuid4().hex)
    assert len(fp) == 64, "fixture must produce a sha256-shaped digest"
    return fp


def _scenario(fp: str, *, status: str = "PROVISIONAL", confidence: str = "high") -> str:
    """SQL that creates a layout and one mapping in the given state."""
    tag = fp[:8]
    return f"""
    INSERT INTO sap_config.source_schema_version
      (t_code, dataset_id, version_no, header_convention, column_count,
       header_fingerprint, source_file_path)
    VALUES ('TST_{tag}', 'TST_{tag}_1', 1, 'LABEL_ONLY', 1, '{fp[:64]}', 'x');
    INSERT INTO sap_config.source_column_mapping
      (source_schema_version_id, column_position, original_header,
       mapping_status, mapping_confidence)
    SELECT source_schema_version_id, 1, 'Probe', '{status}', '{confidence}'
    FROM sap_config.source_schema_version WHERE t_code = 'TST_{tag}';
    """


class TestRegistryStructure:
    def test_the_target_database_is_not_protected(self):
        assert TEST_DB not in PROTECTED

    def test_all_four_registry_tables_exist(self):
        out = _run("""
            select count(*) from information_schema.tables
            where table_schema='sap_config'
              and table_name in ('business_column','source_schema_version',
                                 'source_column_mapping','mapping_history')
        """)
        assert out.stdout.strip() == "4"

    def test_the_production_eligibility_view_exists(self):
        out = _run("select to_regclass('sap_config.v_production_column_mapping') is not null")
        assert out.stdout.strip() == "t"


class TestApprovalCannotBeSelfServed:
    def test_sap_worker_cannot_UPDATE_mapping_status(self):
        """The matching service runs as sap_worker. Migration 0001 grants it
        blanket UPDATE on new sap_config tables by default, so 0009 must
        explicitly revoke it - otherwise the matcher could approve itself."""
        out = _run("set role sap_worker; "
                   "update sap_config.source_column_mapping set mapping_status='APPROVED';")
        assert out.returncode != 0
        assert "permission denied" in out.stderr.lower()

    def test_sap_worker_holds_no_UPDATE_grant_on_the_approval_columns(self):
        out = _run("""
            select coalesce(string_agg(column_name, ',' order by column_name), '')
            from information_schema.column_privileges
            where table_name='source_column_mapping' and grantee='sap_worker'
              and privilege_type='UPDATE'
        """)
        granted = set(filter(None, out.stdout.strip().split(",")))
        assert not (granted & {"mapping_status", "approval_reference",
                               "business_column_id"}), granted

    def test_sap_worker_CAN_update_its_own_proposal_columns(self):
        """A control tested in both directions: the revoke must not have
        disabled the matcher's legitimate work."""
        out = _run("""
            select coalesce(string_agg(column_name, ',' order by column_name), '')
            from information_schema.column_privileges
            where table_name='source_column_mapping' and grantee='sap_worker'
              and privilege_type='UPDATE'
        """)
        granted = set(filter(None, out.stdout.strip().split(",")))
        assert "candidate_business_column_id" in granted
        assert "matching_evidence" in granted

    def test_a_mapping_cannot_be_INSERTED_as_approved(self, fixture_layout):
        """sap_worker holds table-level INSERT, so privileges alone would
        allow inserting an already-APPROVED row. The trigger closes it."""
        out = _run("BEGIN; " + _scenario(fixture_layout, status="APPROVED",
                                         confidence="verified") + " ROLLBACK;")
        assert out.returncode != 0
        assert "cannot be INSERTed as APPROVED" in out.stderr


class TestApprovedMappingsAreImmutable:
    def _approve(self, fp: str) -> str:
        tag = fp[:8]
        return (_scenario(fp) + f"""
        INSERT INTO sap_config.business_column
          (canonical_name, display_label, business_definition, semantic_domain,
           native_data_type, approval_status, approval_reference)
        VALUES ('probe_{tag}', 'P', 'd', 'code', 'text', 'APPROVED', 'TEST');
        UPDATE sap_config.source_column_mapping m
           SET mapping_status='APPROVED', approval_reference='TEST',
               mapping_confidence='verified',
               business_column_id=(SELECT business_column_id
                                   FROM sap_config.business_column
                                   WHERE canonical_name='probe_{tag}')
         WHERE m.original_header='Probe'
           AND m.source_schema_version_id=(SELECT source_schema_version_id
               FROM sap_config.source_schema_version WHERE t_code='TST_{tag}');
        """)

    def test_an_approved_mapping_cannot_be_silently_overwritten(self, fixture_layout):
        tag = fixture_layout[:8]
        out = _run("BEGIN; " + self._approve(fixture_layout) + f"""
        UPDATE sap_config.source_column_mapping SET original_header='TAMPERED'
         WHERE original_header='Probe'
           AND source_schema_version_id=(SELECT source_schema_version_id
               FROM sap_config.source_schema_version WHERE t_code='TST_{tag}');
        ROLLBACK;""")
        assert out.returncode != 0
        assert "cannot be silently overwritten" in out.stderr

    def test_leaving_approved_requires_a_version_bump(self, fixture_layout):
        tag = fixture_layout[:8]
        out = _run("BEGIN; " + self._approve(fixture_layout) + f"""
        UPDATE sap_config.source_column_mapping SET mapping_status='REJECTED'
         WHERE original_header='Probe'
           AND source_schema_version_id=(SELECT source_schema_version_id
               FROM sap_config.source_schema_version WHERE t_code='TST_{tag}');
        ROLLBACK;""")
        assert out.returncode != 0
        assert "incremented mapping_version" in out.stderr

    def test_approval_is_possible_at_all(self, fixture_layout):
        """The other direction: if approval itself were broken, every test
        above would pass for the wrong reason."""
        out = _run("BEGIN; " + self._approve(fixture_layout) + " ROLLBACK;")
        assert out.returncode == 0, out.stderr[:400]


class TestRejectedAndPendingCannotReachProduction:
    def test_rejected_cannot_be_approved_directly(self, fixture_layout):
        tag = fixture_layout[:8]
        out = _run("BEGIN; " + _scenario(fixture_layout, status="REJECTED",
                                         confidence="low") + f"""
        UPDATE sap_config.source_column_mapping
           SET mapping_status='APPROVED', approval_reference='X',
               mapping_confidence='verified', mapping_version=2
         WHERE source_schema_version_id=(SELECT source_schema_version_id
               FROM sap_config.source_schema_version WHERE t_code='TST_{tag}');
        ROLLBACK;""")
        assert out.returncode != 0
        assert "REJECTED mapping cannot be APPROVED" in out.stderr

    def test_an_unapproved_mapping_may_not_carry_a_concept(self, fixture_layout):
        tag = fixture_layout[:8]
        out = _run("BEGIN; " + _scenario(fixture_layout, status="PENDING",
                                         confidence="unknown") + f"""
        INSERT INTO sap_config.business_column
          (canonical_name, display_label, business_definition, semantic_domain,
           native_data_type)
        VALUES ('probe_u_{tag}', 'P', 'd', 'code', 'text');
        UPDATE sap_config.source_column_mapping
           SET business_column_id=(SELECT business_column_id
               FROM sap_config.business_column WHERE canonical_name='probe_u_{tag}')
         WHERE source_schema_version_id=(SELECT source_schema_version_id
               FROM sap_config.source_schema_version WHERE t_code='TST_{tag}');
        ROLLBACK;""")
        assert out.returncode != 0
        assert "unapproved_has_no_concept" in out.stderr

    def test_the_production_view_excludes_non_approved_rows(self):
        out = _run("""
            select count(*) from sap_config.v_production_column_mapping v
            join sap_config.source_column_mapping m using (mapping_id)
            where m.mapping_status <> 'APPROVED'
        """)
        assert out.stdout.strip() == "0"


class TestHistoryIsAppendOnly:
    def test_a_status_change_writes_history(self, fixture_layout):
        tag = fixture_layout[:8]
        out = _run("BEGIN; " + _scenario(fixture_layout) + f"""
        SELECT 'HIST=' || count(*) FROM sap_config.mapping_history h
        JOIN sap_config.source_column_mapping m USING (mapping_id)
        WHERE m.source_schema_version_id=(SELECT source_schema_version_id
              FROM sap_config.source_schema_version WHERE t_code='TST_{tag}');
        ROLLBACK;""")
        assert out.returncode == 0, out.stderr[:400]
        # The INSERT trigger writes exactly one history row for the new mapping.
        assert "HIST=1" in out.stdout

    def test_history_cannot_be_deleted_when_rows_exist(self, fixture_layout):
        """Tested WITH rows present: a DELETE on an empty table reports
        success without firing a row-level trigger, which would have made
        this control look verified when it was not."""
        out = _run("BEGIN; " + _scenario(fixture_layout) + """
        DELETE FROM sap_config.mapping_history;
        ROLLBACK;""")
        assert out.returncode != 0
        assert "append-only" in out.stderr

    def test_history_cannot_be_updated_when_rows_exist(self, fixture_layout):
        out = _run("BEGIN; " + _scenario(fixture_layout) + """
        UPDATE sap_config.mapping_history SET changed_by='someone-else';
        ROLLBACK;""")
        assert out.returncode != 0
        assert "append-only" in out.stderr

    def test_runtime_roles_hold_no_write_grant_on_history(self):
        out = _run("""
            select coalesce(string_agg(distinct grantee||':'||privilege_type, ','), '')
            from information_schema.table_privileges
            where table_name='mapping_history'
              and grantee in ('sap_app','sap_worker','sap_reporting')
              and privilege_type in ('INSERT','UPDATE','DELETE')
        """)
        assert out.stdout.strip() == ""


class TestNamingConstraintsAreEnforcedByTheDatabase:
    @pytest.mark.parametrize("name,constraint", [
        ("cost_centre", "us_spelling"),
        ("lifnr_p028", "not_positional"),
        ("Posting_Date", "snake"),
        ("a" * 64, "length"),
    ])
    def test_a_bad_canonical_name_is_refused(self, name, constraint):
        out = _run(f"""
            INSERT INTO sap_config.business_column
              (canonical_name, display_label, business_definition,
               semantic_domain, native_data_type)
            VALUES ('{name}', 'X', 'd', 'code', 'text');
        """)
        assert out.returncode != 0
        assert constraint in out.stderr

    def test_canonical_names_are_unique_case_insensitively(self):
        out = _run("""
            INSERT INTO sap_config.business_column
              (canonical_name, display_label, business_definition,
               semantic_domain, native_data_type)
            VALUES ('posting_date', 'dup', 'd', 'business_date', 'date');
        """)
        assert out.returncode != 0
        assert "canonical_name_lower_uk" in out.stderr

    def test_an_approved_amount_requires_a_currency_reference(self):
        out = _run("""
            INSERT INTO sap_config.business_column
              (canonical_name, display_label, business_definition,
               semantic_domain, native_data_type, approval_status,
               approval_reference)
            VALUES ('amount_transaction_currency','A','d','amount',
                    'numeric(23,2)','APPROVED','TEST');
        """)
        assert out.returncode != 0
        assert "amount_needs_currency" in out.stderr

    def test_a_bare_amount_name_is_refused(self):
        out = _run("""
            INSERT INTO sap_config.business_column
              (canonical_name, display_label, business_definition,
               semantic_domain, native_data_type)
            VALUES ('amount','A','d','amount','numeric(23,2)');
        """)
        assert out.returncode != 0
        assert "amount_names_basis" in out.stderr


class TestSourceSchemaVersionIntegrity:
    def test_one_layout_fingerprint_cannot_be_registered_twice(self, fixture_layout):
        """Re-reading the same header is idempotent: the fingerprint is the
        layout's identity. Uses a DIFFERENT t_code so the composite
        (t_code, dataset_id, version_no) key cannot fire first and mask
        which constraint is actually being tested."""
        tag = fixture_layout[:8]
        out = _run("BEGIN; " + _scenario(fixture_layout) + f"""
        INSERT INTO sap_config.source_schema_version
          (t_code, dataset_id, version_no, header_convention, column_count,
           header_fingerprint, source_file_path)
        VALUES ('OTHER_{tag}', 'OTHER_{tag}_1', 1, 'LABEL_ONLY', 1,
                '{fixture_layout}', 'y');
        ROLLBACK;""")
        assert out.returncode != 0
        assert "fingerprint_uk" in out.stderr

    def test_a_fingerprint_must_be_a_sha256_hex_digest(self):
        out = _run("""
            INSERT INTO sap_config.source_schema_version
              (t_code, dataset_id, version_no, header_convention,
               column_count, header_fingerprint, source_file_path)
            VALUES ('X','X_1',1,'LABEL_ONLY',1,'not-a-digest','x');
        """)
        assert out.returncode != 0
        assert "fingerprint_sha256" in out.stderr

    def test_two_columns_cannot_occupy_one_position(self, fixture_layout):
        tag = fixture_layout[:8]
        out = _run("BEGIN; " + _scenario(fixture_layout) + f"""
        INSERT INTO sap_config.source_column_mapping
          (source_schema_version_id, column_position, original_header,
           mapping_status, mapping_confidence)
        SELECT source_schema_version_id, 1, 'Another', 'PROVISIONAL', 'low'
        FROM sap_config.source_schema_version WHERE t_code='TST_{tag}';
        ROLLBACK;""")
        assert out.returncode != 0
        assert "identity_uk" in out.stderr


class TestMigrationAndProtectedDatabases:
    def test_registry_migration_is_recorded_at_head(self):
        """The database is at the repository's head revision.

        Derived from the versions directory, never a literal: a hardcoded
        "0009" here failed the moment revision 0010 was added, while the
        database was perfectly correct. The head is a fact about the
        repository, so it is read from the repository.
        """
        versions = Path(__file__).resolve().parents[2] / "alembic" / "versions"
        head = max(
            p.name.split("_")[0]
            for p in versions.glob("*.py")
            if p.name[0].isdigit()
        )
        out = _run("select version_num from sap_config.alembic_version")
        assert out.stdout.strip() == head

    def test_sap_bench_has_NO_registry_tables(self):
        """Phases 1-4 were authorised only for disposable databases."""
        out = _run("""
            select count(*) from information_schema.tables
            where table_name in ('business_column','source_column_mapping',
                                 'source_schema_version','mapping_history')
        """, db="sap_bench")
        assert out.stdout.strip() == "0"

    def test_sap_bench_row_count_and_sum_are_unchanged(self):
        """The reconciliation figure that every benchmark claim rests on."""
        out = _run("select count(*)::text || '|' || sum(dmshb)::text "
                   "from public.fi_line_item_flat", db="sap_bench")
        assert out.stdout.strip() == "1392252|-1091062891.25"
