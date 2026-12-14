"""Wave C5 - PostgreSQL COPY loading (unit level).

These tests cover the policy and encoding decisions without a database;
`tests/integration/test_copy_loading_db.py` proves the same behaviour
against real PostgreSQL, because a unit test cannot show that RLS
refuses a direct COPY or that a checkpoint survived a rollback.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.importer.conversion import (
    AbsenceKind,
    ConvertedRow,
    ConvertedValue,
    QuarantineReason,
    ValueStatus,
)
from app.importer.loading import (
    BENCHMARK_BATCH_SIZES,
    COPY_NULL,
    CRITICAL_KINDS,
    PROTECTED_DATABASES,
    RESUMABLE_STATES,
    BatchPlan,
    CancellationToken,
    CancelledError,
    Checkpoint,
    CopyLoader,
    FieldCriticality,
    FieldPolicy,
    LoadError,
    LoadState,
    LoadStats,
    LoadTarget,
    QuarantineLevel,
    RowOutcome,
    RowPlanner,
    assert_target_is_disposable,
    batched,
    encode_copy_text,
    qualified_table,
    quote_identifier,
    staging_ddl,
    transfer_sql,
)

DATASET = "FBL1N@6400"


def target(columns: tuple[str, ...] = ("company_code", "posting_date")) -> LoadTarget:
    return LoadTarget(
        schema="sap_synthetic",
        table="fbl1n_line_item_synthetic",
        staging_schema="sap_staging",
        columns=columns,
        dataset_version_id="dsv-1",
        mapping_version="map-1",
        source_file_id="sf-1",
        import_run_id="run-1",
    )


def cv(
    bid: int,
    name: str,
    *,
    value: object = None,
    status: ValueStatus = ValueStatus.CONVERTED,
    reason: QuarantineReason | None = None,
    absence: AbsenceKind | None = None,
) -> ConvertedValue:
    return ConvertedValue(
        business_column_id=bid,
        canonical_name=name,
        source_position=0,
        raw="raw",
        status=status,
        value=value,  # type: ignore[arg-type]
        reason=reason,
        absence=absence,
    )


def row(*values: ConvertedValue) -> ConvertedRow:
    return ConvertedRow(values=values, source_line=1)


class TestIdentifiersAreValidatedNotInterpolated:
    def test_a_safe_identifier_is_quoted(self) -> None:
        assert quote_identifier("company_code") == '"company_code"'

    @pytest.mark.parametrize(
        "bad",
        [
            'x"; DROP TABLE t; --',
            "Company_Code",
            "1col",
            "",
            "a" * 64,
            "col-name",
            "col name",
            "sap_synthetic.t",
        ],
    )
    def test_an_unsafe_identifier_is_refused(self, bad: str) -> None:
        with pytest.raises(LoadError, match="unsafe SQL identifier"):
            quote_identifier(bad)

    def test_a_non_string_is_refused(self) -> None:
        with pytest.raises(LoadError, match="unsafe SQL identifier"):
            quote_identifier(None)  # type: ignore[arg-type]

    def test_quoting_alone_would_not_be_enough(self) -> None:
        """A name containing a quote could close the quoting. Validation
        rejects it before quoting is relied on."""
        with pytest.raises(LoadError):
            quote_identifier('a"b')

    def test_both_parts_of_a_qualified_name_are_validated(self) -> None:
        assert qualified_table("sap_synthetic", "t") == (
            '"sap_synthetic"."t"'
        )
        with pytest.raises(LoadError):
            qualified_table("bad-schema", "t")

    def test_the_copy_statement_names_columns_explicitly(self) -> None:
        """A bare `COPY table FROM STDIN` binds to the table's current
        column ORDER, so a later added column shifts every value."""
        stmt = target().copy_statement()
        assert '("company_code", "posting_date")' in stmt
        assert "FROM STDIN" in stmt
        assert "FORMAT text" in stmt

    def test_the_copy_target_is_staging_never_the_fact_table(self) -> None:
        """Measured: sap_worker COPYing into the RLS-FORCED fact table
        raises "new row violates row-level security policy"."""
        stmt = target().copy_statement()
        assert '"sap_staging"' in stmt
        assert "fbl1n_line_item_synthetic" in stmt
        assert '"sap_synthetic"."fbl1n_line_item_synthetic"' not in stmt


class TestProtectedDatabaseIsRefused:
    def test_sap_bench_is_refused_as_a_target(self) -> None:
        with pytest.raises(LoadError, match="PROTECTED"):
            assert_target_is_disposable("sap_bench")

    def test_a_disposable_database_is_permitted(self) -> None:
        assert assert_target_is_disposable("sap_provision_test") is None

    def test_the_loader_refuses_at_construction(self) -> None:
        """Not at first write: a loader that exists pointed at sap_bench
        is one mistake away from destroying the benchmark evidence."""
        with pytest.raises(LoadError, match="PROTECTED"):
            CopyLoader(
                target(),
                RowPlanner(
                    target(),
                    [
                        FieldPolicy(
                            1001,
                            "company_code",
                            FieldCriticality.AUTHORIZATION,
                        ),
                        FieldPolicy(
                            1002,
                            "posting_date",
                            FieldCriticality.PARTITIONING,
                        ),
                    ],
                ),
                database="sap_bench",
            )

    def test_the_protected_set_is_pinned(self) -> None:
        assert sorted(PROTECTED_DATABASES) == ["sap_bench"]


class TestCopyTextEncoding:
    def test_none_becomes_the_copy_null_sentinel(self) -> None:
        assert encode_copy_text(None) == COPY_NULL == "\\N"

    def test_a_decimal_keeps_its_exact_digits(self) -> None:
        assert encode_copy_text(Decimal("-1091062891.25")) == (
            "-1091062891.25"
        )

    def test_a_decimal_never_becomes_a_float(self) -> None:
        enc = encode_copy_text(Decimal("90071992547409.93"))
        assert enc == "90071992547409.93"
        assert "e" not in enc.lower()

    def test_a_date_is_iso_formatted(self) -> None:
        assert encode_copy_text(date(2019, 3, 31)) == "2019-03-31"

    def test_a_leading_zero_identifier_survives(self) -> None:
        """`lifnr` is stored unpadded; a zero-padded query returns 0
        rows. COPY must not renumber it."""
        assert encode_copy_text("0000123456") == "0000123456"

    def test_a_tab_is_escaped_not_emitted(self) -> None:
        """A raw TAB would become an extra COPY column. 202 real MB51
        rows contain exactly this."""
        assert encode_copy_text("AB\tCD") == "AB\\tCD"

    def test_a_newline_is_escaped(self) -> None:
        """A raw newline would end the COPY record early."""
        assert encode_copy_text("AB\nCD") == "AB\\nCD"

    def test_a_carriage_return_is_escaped(self) -> None:
        assert encode_copy_text("AB\rCD") == "AB\\rCD"

    def test_a_backslash_is_escaped_first(self) -> None:
        r"""Escaping `\t` before `\\` would turn a literal backslash-t
        into a TAB. Order matters, so it is asserted."""
        assert encode_copy_text("A\\tB") == "A\\\\tB"

    def test_a_literal_backslash_n_is_not_a_null(self) -> None:
        r"""The text `\N` must not be read back as SQL NULL."""
        assert encode_copy_text("\\N") == "\\\\N"
        assert encode_copy_text("\\N") != COPY_NULL

    def test_a_bool_is_not_rendered_as_an_integer(self) -> None:
        """bool is a subclass of int; order of isinstance checks
        matters."""
        assert encode_copy_text(True) == "true"
        assert encode_copy_text(False) == "false"

    def test_an_integer_is_rendered_plainly(self) -> None:
        assert encode_copy_text(2019) == "2019"


class TestFieldPolicyCriticality:
    def test_criticality_has_no_default(self) -> None:
        """Defaulting to OPTIONAL would silently permit a NULL in a
        partitioning or authorization column."""
        with pytest.raises(TypeError):
            FieldPolicy(1001, "company_code")  # type: ignore[call-arg]

    @pytest.mark.parametrize("kind", sorted(CRITICAL_KINDS, key=str))
    def test_a_critical_field_is_row_level(
        self, kind: FieldCriticality
    ) -> None:
        p = FieldPolicy(1001, "company_code", kind)
        assert p.level is QuarantineLevel.ROW

    def test_an_optional_field_is_field_level(self) -> None:
        p = FieldPolicy(1003, "document_date", FieldCriticality.OPTIONAL)
        assert p.level is QuarantineLevel.FIELD

    @pytest.mark.parametrize("kind", sorted(CRITICAL_KINDS, key=str))
    def test_null_substitution_on_a_critical_field_is_refused(
        self, kind: FieldCriticality
    ) -> None:
        """A NULL company_code would silently escape company
        authorization; a NULL posting_date would break partitioning."""
        with pytest.raises(ValueError, match="null substitution"):
            FieldPolicy(
                1001,
                "company_code",
                kind,
                null_substitution_permitted=True,
            )

    def test_authorization_is_a_critical_kind(self) -> None:
        assert FieldCriticality.AUTHORIZATION in CRITICAL_KINDS
        assert FieldCriticality.PARTITIONING in CRITICAL_KINDS
        assert FieldCriticality.OPTIONAL not in CRITICAL_KINDS


class TestLoadTargetInvariants:
    def test_no_columns_is_refused(self) -> None:
        with pytest.raises(ValueError, match="COPY nothing"):
            LoadTarget(
                schema="s",
                table="t",
                staging_schema="st",
                columns=(),
                dataset_version_id="d",
                mapping_version="m",
                source_file_id="f",
                import_run_id="r",
            )

    def test_duplicate_columns_are_refused(self) -> None:
        with pytest.raises(ValueError, match="duplicate target columns"):
            target(("company_code", "company_code"))

    @pytest.mark.parametrize(
        "missing",
        [
            "dataset_version_id",
            "mapping_version",
            "source_file_id",
            "import_run_id",
        ],
    )
    def test_every_identity_field_is_required(self, missing: str) -> None:
        kw = {
            "schema": "s",
            "table": "t",
            "staging_schema": "st",
            "columns": ("company_code",),
            "dataset_version_id": "d",
            "mapping_version": "m",
            "source_file_id": "f",
            "import_run_id": "r",
        }
        kw[missing] = ""
        with pytest.raises(ValueError, match=missing):
            LoadTarget(**kw)  # type: ignore[arg-type]

    def test_the_staging_table_is_per_run(self) -> None:
        """Two concurrent runs must not share a staging table."""
        a = target()
        b = LoadTarget(
            schema="sap_synthetic",
            table="fbl1n_line_item_synthetic",
            staging_schema="sap_staging",
            columns=("company_code",),
            dataset_version_id="dsv-1",
            mapping_version="map-1",
            source_file_id="sf-1",
            import_run_id="run-2",
        )
        assert a.staging_table != b.staging_table

    def test_the_staging_name_is_a_safe_identifier(self) -> None:
        t = LoadTarget(
            schema="sap_synthetic",
            table="fbl1n_line_item_synthetic",
            staging_schema="sap_staging",
            columns=("company_code",),
            dataset_version_id="d",
            mapping_version="m",
            source_file_id="f",
            import_run_id="RUN-1/../../etc",
        )
        assert quote_identifier(t.staging_table)


class TestStagingArchitecture:
    def test_staging_copies_types_but_not_constraints(self) -> None:
        """Staging holds rows mid-validation; a constraint failure there
        would abort the COPY for the whole batch instead of letting the
        transfer report which rows failed."""
        ddl = staging_ddl(target())
        assert "INCLUDING DEFAULTS" in ddl
        assert "INCLUDING CONSTRAINTS" not in ddl
        assert "INCLUDING INDEXES" not in ddl

    def test_staging_is_unlogged(self) -> None:
        """Rebuilt on resume, never recovered - so its WAL cost is
        removed from the load."""
        assert "UNLOGGED" in staging_ddl(target())

    def test_staging_ddl_is_idempotent_for_resume(self) -> None:
        assert "IF NOT EXISTS" in staging_ddl(target())

    def test_the_transfer_targets_the_protected_table(self) -> None:
        sql = transfer_sql(target())
        assert 'INSERT INTO "sap_synthetic"."fbl1n_line_item_synthetic"' in sql
        assert '"sap_staging"' in sql

    def test_the_transfer_never_disables_a_security_control(self) -> None:
        """Owner §9: COPY loading must not create an authorization
        bypass, and R-52 must not be reintroduced."""
        sql = transfer_sql(target()) + staging_ddl(target())
        upper = sql.upper()
        for forbidden in (
            "BYPASSRLS",
            "DISABLE ROW LEVEL SECURITY",
            "NO FORCE ROW LEVEL SECURITY",
            "DISABLE TRIGGER",
            "SET ROLE POSTGRES",
            "SECURITY DEFINER",
            "DROP POLICY",
            "ALTER TABLE",
        ):
            assert forbidden not in upper, forbidden


class TestRowPlannerQuarantineLevels:
    def planner(self) -> RowPlanner:
        t = target(("company_code", "posting_date", "document_date"))
        return RowPlanner(
            t,
            [
                FieldPolicy(
                    1001, "company_code", FieldCriticality.AUTHORIZATION
                ),
                FieldPolicy(
                    1002, "posting_date", FieldCriticality.PARTITIONING
                ),
                FieldPolicy(
                    1003,
                    "document_date",
                    FieldCriticality.OPTIONAL,
                    null_substitution_permitted=True,
                ),
            ],
            amount_column_id=1009,
        )

    def clean_row(self) -> ConvertedRow:
        return row(
            cv(1001, "company_code", value="6400"),
            cv(1002, "posting_date", value=date(2019, 3, 31)),
            cv(1003, "document_date", value=date(2019, 3, 30)),
            cv(1009, "amount", value=Decimal("100.00")),
        )

    def test_a_clean_row_loads_with_no_quarantine(self) -> None:
        outcome, line = self.planner().plan_row(
            self.clean_row(), record_number=1
        )
        assert outcome.loaded
        assert outcome.level is None
        assert line == "6400\t2019-03-31\t2019-03-30"

    def test_a_bad_optional_date_keeps_the_record(self) -> None:
        """The measured reason this matters: 96 FBL1N records carry
        -26,718,793.56 (2.45% of the total). Rejecting them at row level
        would understate an exact reference by 2.45%."""
        bad = row(
            cv(1001, "company_code", value="6400"),
            cv(1002, "posting_date", value=date(2019, 3, 31)),
            cv(
                1003,
                "document_date",
                status=ValueStatus.QUARANTINED,
                reason=QuarantineReason.DATE_IMPLAUSIBLE_YEAR,
            ),
            cv(1009, "amount", value=Decimal("100.00")),
        )
        outcome, line = self.planner().plan_row(bad, record_number=1)
        assert outcome.loaded
        assert outcome.level is QuarantineLevel.FIELD
        assert outcome.nulled_columns == ("document_date",)
        assert line == "6400\t2019-03-31\t\\N"
        assert "DATE_IMPLAUSIBLE_YEAR" in outcome.reasons[0]

    def test_a_bad_partitioning_date_rejects_the_record(self) -> None:
        bad = row(
            cv(1001, "company_code", value="6400"),
            cv(
                1002,
                "posting_date",
                status=ValueStatus.QUARANTINED,
                reason=QuarantineReason.DATE_IMPLAUSIBLE_YEAR,
            ),
            cv(1003, "document_date", value=date(2019, 3, 30)),
        )
        outcome, line = self.planner().plan_row(bad, record_number=7)
        assert not outcome.loaded
        assert outcome.level is QuarantineLevel.ROW
        assert line is None
        assert outcome.source_record_number == 7
        assert "PARTITIONING" in outcome.reasons[0]

    def test_an_absent_authorization_field_rejects_the_record(
        self,
    ) -> None:
        """Owner §6: where company identity is missing or ambiguous,
        fail closed."""
        bad = row(
            cv(
                1001,
                "company_code",
                status=ValueStatus.ABSENT,
                absence=AbsenceKind.EMPTY_STRING,
            ),
            cv(1002, "posting_date", value=date(2019, 3, 31)),
            cv(1003, "document_date", value=date(2019, 3, 30)),
        )
        outcome, _ = self.planner().plan_row(bad, record_number=1)
        assert not outcome.loaded
        assert outcome.level is QuarantineLevel.ROW
        assert "AUTHORIZATION" in outcome.reasons[0]

    def test_a_sentinel_optional_date_is_null_without_quarantine(
        self,
    ) -> None:
        """SAP's null date means "no date" - absent, not defective."""
        r = row(
            cv(1001, "company_code", value="6400"),
            cv(1002, "posting_date", value=date(2019, 3, 31)),
            cv(
                1003,
                "document_date",
                status=ValueStatus.ABSENT,
                absence=AbsenceKind.SENTINEL_NULL_DATE,
            ),
        )
        outcome, line = self.planner().plan_row(r, record_number=1)
        assert outcome.loaded
        assert outcome.level is None
        assert line is not None and line.endswith("\\N")

    def test_a_quarantined_field_without_permission_rejects_the_row(
        self,
    ) -> None:
        """Owner §3: do not automatically approve field-level null
        substitution for every date column."""
        t = target(("company_code", "document_date"))
        planner = RowPlanner(
            t,
            [
                FieldPolicy(
                    1001, "company_code", FieldCriticality.AUTHORIZATION
                ),
                FieldPolicy(
                    1003,
                    "document_date",
                    FieldCriticality.OPTIONAL,
                    null_substitution_permitted=False,
                ),
            ],
        )
        bad = row(
            cv(1001, "company_code", value="6400"),
            cv(
                1003,
                "document_date",
                status=ValueStatus.QUARANTINED,
                reason=QuarantineReason.DATE_IMPLAUSIBLE_YEAR,
            ),
        )
        outcome, _ = planner.plan_row(bad, record_number=1)
        assert not outcome.loaded
        assert "NOT permitted" in outcome.reasons[0]

    def test_a_mapped_column_missing_from_the_row_rejects_it(
        self,
    ) -> None:
        """A mapping/layout inconsistency, not a data defect - but it
        must never load a silent NULL."""
        r = row(cv(1001, "company_code", value="6400"))
        outcome, _ = self.planner().plan_row(r, record_number=1)
        assert not outcome.loaded
        assert "mapping inconsistency" in outcome.reasons[0]

    def test_an_unpoliced_target_column_is_refused(self) -> None:
        with pytest.raises(LoadError, match="without a field policy"):
            RowPlanner(
                target(("company_code", "posting_date")),
                [
                    FieldPolicy(
                        1001,
                        "company_code",
                        FieldCriticality.AUTHORIZATION,
                    )
                ],
            )

    def test_no_policies_at_all_is_refused(self) -> None:
        with pytest.raises(LoadError, match="no field policies"):
            RowPlanner(target(), [])

    def test_duplicate_policies_are_refused(self) -> None:
        with pytest.raises(LoadError, match="duplicate policy"):
            RowPlanner(
                target(("company_code",)),
                [
                    FieldPolicy(
                        1001,
                        "company_code",
                        FieldCriticality.AUTHORIZATION,
                    ),
                    FieldPolicy(
                        1001,
                        "company_code",
                        FieldCriticality.AUTHORIZATION,
                    ),
                ],
            )

    def test_column_order_follows_the_target_not_the_policy_list(
        self,
    ) -> None:
        """COPY binds by position; a planner that emitted policy order
        would silently transpose columns."""
        t = target(("posting_date", "company_code"))
        planner = RowPlanner(
            t,
            [
                FieldPolicy(
                    1001, "company_code", FieldCriticality.AUTHORIZATION
                ),
                FieldPolicy(
                    1002, "posting_date", FieldCriticality.PARTITIONING
                ),
            ],
        )
        r = row(
            cv(1001, "company_code", value="6400"),
            cv(1002, "posting_date", value=date(2019, 3, 31)),
        )
        _, line = planner.plan_row(r, record_number=1)
        assert line == "2019-03-31\t6400"


class TestRowOutcomeInvariants:
    def test_not_loaded_and_not_quarantined_is_refused(self) -> None:
        """Such a record has been silently discarded."""
        with pytest.raises(ValueError, match="silently discarded"):
            RowOutcome(source_record_number=1, loaded=False)

    def test_a_quarantine_without_a_reason_is_refused(self) -> None:
        with pytest.raises(ValueError, match="without a reason"):
            RowOutcome(
                source_record_number=1,
                loaded=False,
                level=QuarantineLevel.ROW,
            )


class TestCheckpointIsLogicalNotPhysical:
    def make(self) -> Checkpoint:
        return Checkpoint(
            import_run_id="run-1",
            source_file_id="sf-1",
            source_layout_fingerprint="sha256:aaa",
            mapping_version="map-1",
            state=LoadState.IMPORTING,
        )

    def test_it_counts_records_not_bytes_or_lines(self) -> None:
        """A quoted field may contain a newline, so a physical offset
        does not identify a record."""
        c = self.make()
        assert hasattr(c, "records_committed")
        assert not hasattr(c, "byte_offset")
        assert not hasattr(c, "line_offset")

    def test_advancing_accumulates_records_and_batches(self) -> None:
        c = self.make()
        c.advance(records=1000)
        c.advance(records=500)
        assert c.records_committed == 1500
        assert c.batches_committed == 2

    def test_a_checkpoint_cannot_move_backwards(self) -> None:
        with pytest.raises(LoadError, match="backwards"):
            self.make().advance(records=-1)

    def test_a_changed_layout_refuses_resume(self) -> None:
        c = self.make()
        c.advance(records=1000)
        with pytest.raises(LoadError, match="source layout changed"):
            c.may_resume_from(
                fingerprint="sha256:bbb", mapping_version="map-1"
            )

    def test_a_changed_mapping_refuses_resume(self) -> None:
        c = self.make()
        with pytest.raises(LoadError, match="mapping version changed"):
            c.may_resume_from(
                fingerprint="sha256:aaa", mapping_version="map-2"
            )

    def test_a_matching_identity_permits_resume(self) -> None:
        c = self.make()
        assert (
            c.may_resume_from(
                fingerprint="sha256:aaa", mapping_version="map-1"
            )
            is None
        )

    @pytest.mark.parametrize(
        "state",
        [
            LoadState.FAILED,
            LoadState.RECONCILIATION_FAILED,
            LoadState.PUBLISHED,
            LoadState.SUPERSEDED,
            LoadState.REGISTERED,
        ],
    )
    def test_a_non_resumable_state_refuses_resume(
        self, state: LoadState
    ) -> None:
        c = self.make()
        c.state = state
        with pytest.raises(LoadError, match="not resumable"):
            c.may_resume_from(
                fingerprint="sha256:aaa", mapping_version="map-1"
            )

    def test_only_importing_and_interrupted_are_resumable(self) -> None:
        assert sorted(s.value for s in RESUMABLE_STATES) == [
            "IMPORTING",
            "INTERRUPTED",
        ]

    def test_every_owner_listed_state_exists(self) -> None:
        """Owner §13 enumerated these; reuse them rather than inventing
        a competing model."""
        for name in (
            "REGISTERED",
            "IMPORTING",
            "INTERRUPTED",
            "FAILED",
            "LOADED",
            "VALIDATING",
            "RECONCILIATION_FAILED",
            "READY_FOR_APPROVAL",
            "PUBLISHED",
            "SUPERSEDED",
        ):
            assert hasattr(LoadState, name)


class TestStatsAreMutuallyExclusive:
    def test_buckets_account_for_every_record(self) -> None:
        s = LoadStats()
        s.records_discovered = 100
        s.records_accepted_clean = 90
        s.records_accepted_with_field_quarantine = 7
        s.records_rejected_row_level = 3
        assert s.accounted_for == 100
        assert s.reconciles()

    def test_a_lost_record_fails_the_identity(self) -> None:
        s = LoadStats()
        s.records_discovered = 100
        s.records_accepted_clean = 90
        assert not s.reconciles()

    def test_accepted_sums_both_accepted_buckets(self) -> None:
        s = LoadStats()
        s.records_accepted_clean = 10
        s.records_accepted_with_field_quarantine = 5
        assert s.records_accepted == 15

    def test_there_is_no_success_flag(self) -> None:
        """Owner §8: do not rely on PASS labels or success messages."""
        assert not hasattr(LoadStats(), "success")

    def test_amount_totals_are_decimal(self) -> None:
        s = LoadStats()
        assert isinstance(s.amount_total_accepted, Decimal)
        assert isinstance(s.amount_total_rejected, Decimal)


class TestBatching:
    def test_a_stream_is_grouped_without_materialising(self) -> None:
        import types

        out = batched(iter([]), 10)
        assert isinstance(out, types.GeneratorType)

    def test_the_last_partial_batch_is_yielded(self) -> None:
        rows = [row(cv(1, "x", value="a")) for _ in range(7)]
        chunks = list(batched(rows, 3))
        assert [len(c) for c in chunks] == [3, 3, 1]

    def test_no_records_are_lost_across_batches(self) -> None:
        rows = [row(cv(1, "x", value=str(i))) for i in range(1000)]
        assert sum(len(c) for c in batched(rows, 37)) == 1000

    @pytest.mark.parametrize("size", [0, -1])
    def test_a_non_positive_batch_size_is_refused(self, size: int) -> None:
        """Zero would loop forever or commit nothing while reporting
        success."""
        with pytest.raises(LoadError, match="must be positive"):
            list(batched([], size))

    def test_the_benchmark_candidates_are_the_owner_list(self) -> None:
        assert BENCHMARK_BATCH_SIZES == (
            1_000,
            5_000,
            10_000,
            25_000,
            50_000,
        )


class TestCancellation:
    def test_a_fresh_token_is_not_cancelled(self) -> None:
        assert not CancellationToken().cancelled

    def test_cancelling_raises_on_check(self) -> None:
        t = CancellationToken()
        t.cancel()
        with pytest.raises(CancelledError, match="rolled back"):
            t.raise_if_cancelled()

    def test_cancellation_is_distinct_from_failure(self) -> None:
        """An interrupted run is resumable; a failed one needs
        diagnosis."""
        assert issubclass(CancelledError, LoadError)
        assert CancelledError is not LoadError


class TestBatchPlan:
    def test_loadable_counts_only_loaded_rows(self) -> None:
        plan = BatchPlan(
            copy_payload="a\n",
            outcomes=(
                RowOutcome(source_record_number=1, loaded=True),
                RowOutcome(
                    source_record_number=2,
                    loaded=False,
                    level=QuarantineLevel.ROW,
                    reasons=("bad",),
                ),
            ),
            record_count=2,
        )
        assert plan.loadable == 1
        assert plan.record_count == 2

    def test_a_batch_payload_ends_each_record_with_a_newline(self) -> None:
        t = target(("company_code",))
        planner = RowPlanner(
            t,
            [
                FieldPolicy(
                    1001, "company_code", FieldCriticality.AUTHORIZATION
                )
            ],
        )
        plan = planner.plan_batch(
            [
                row(cv(1001, "company_code", value="6400")),
                row(cv(1001, "company_code", value="1885")),
            ],
            first_record_number=1,
        )
        assert plan.copy_payload == "6400\n1885\n"

    def test_a_row_quarantined_record_is_absent_from_the_payload(
        self,
    ) -> None:
        t = target(("company_code",))
        planner = RowPlanner(
            t,
            [
                FieldPolicy(
                    1001, "company_code", FieldCriticality.AUTHORIZATION
                )
            ],
        )
        plan = planner.plan_batch(
            [
                row(cv(1001, "company_code", value="6400")),
                row(
                    cv(
                        1001,
                        "company_code",
                        status=ValueStatus.ABSENT,
                        absence=AbsenceKind.EMPTY_STRING,
                    )
                ),
            ],
            first_record_number=1,
        )
        assert plan.copy_payload == "6400\n"
        assert plan.record_count == 2
        assert plan.loadable == 1

    def test_record_numbers_continue_across_batches(self) -> None:
        """So a quarantine report points at the right source record."""
        t = target(("company_code",))
        planner = RowPlanner(
            t,
            [
                FieldPolicy(
                    1001, "company_code", FieldCriticality.AUTHORIZATION
                )
            ],
        )
        plan = planner.plan_batch(
            [row(cv(1001, "company_code", value="6400"))],
            first_record_number=5001,
        )
        assert plan.outcomes[0].source_record_number == 5001


class TestAmountMeasurement:
    def test_the_amount_is_read_for_reconciliation(self) -> None:
        t = target(("company_code",))
        planner = RowPlanner(
            t,
            [
                FieldPolicy(
                    1001, "company_code", FieldCriticality.AUTHORIZATION
                )
            ],
            amount_column_id=1009,
        )
        r = row(
            cv(1001, "company_code", value="6400"),
            cv(1009, "amount", value=Decimal("-26718793.56")),
        )
        assert planner.amount_of(r) == Decimal("-26718793.56")

    def test_an_unparseable_amount_contributes_zero(self) -> None:
        t = target(("company_code",))
        planner = RowPlanner(
            t,
            [
                FieldPolicy(
                    1001, "company_code", FieldCriticality.AUTHORIZATION
                )
            ],
            amount_column_id=1009,
        )
        r = row(
            cv(1001, "company_code", value="6400"),
            cv(
                1009,
                "amount",
                status=ValueStatus.QUARANTINED,
                reason=QuarantineReason.NUMERIC_UNPARSEABLE,
            ),
        )
        assert planner.amount_of(r) == Decimal("0")

    def test_no_amount_column_contributes_zero(self) -> None:
        t = target(("company_code",))
        planner = RowPlanner(
            t,
            [
                FieldPolicy(
                    1001, "company_code", FieldCriticality.AUTHORIZATION
                )
            ],
        )
        r = row(cv(1001, "company_code", value="6400"))
        assert planner.amount_of(r) == Decimal("0")
