"""Phase F/§14: disk-space preflight and resource protection.

Insufficient-space behaviour is tested by INJECTING a `VolumeUsage`
with a low `free_bytes`. §14 is explicit: *"Test insufficient-space
behavior using controlled fixtures or safe resource-limit simulation. Do
not intentionally fill the actual disk."* Nothing in this file writes to
fill a volume.

The other property under test is that an estimate cannot exist without a
measurement. `StorageProfile` needs two observations at different
volumes, because one observation cannot separate per-record cost from
fixed overhead - which is exactly the arithmetic that produced the
earlier unreliable figures.
"""
from __future__ import annotations

import pytest

from app.importer.resources import (
    DEFAULT_RESERVE_BYTES,
    InsufficientResources,
    ResourceBudget,
    ResourceError,
    ResourceKind,
    StorageMeasurement,
    StorageProfile,
    VolumeUsage,
    preflight,
    volume_usage,
)

GIB = 1024**3


def measurement(
    *,
    records: int,
    heap: int,
    index: int = 0,
    toast: int = 0,
    wal: int = 0,
) -> StorageMeasurement:
    return StorageMeasurement(
        records=records,
        heap_bytes=heap,
        index_bytes=index,
        toast_bytes=toast,
        wal_generated_bytes=wal,
    )


def profile(*, limitations: tuple[str, ...] = ()) -> StorageProfile:
    """A profile from two synthetic observations, 600 B/record."""
    return StorageProfile.from_measurements(
        [
            measurement(
                records=10_000, heap=5_000_000, index=1_000_000,
                wal=3_000_000,
            ),
            measurement(
                records=50_000, heap=25_000_000, index=5_000_000,
                wal=15_000_000,
            ),
        ],
        limitations=limitations,
    )


def volumes(
    *, data_free: int, wal_free: int = 50 * GIB
) -> list[VolumeUsage]:
    return [
        VolumeUsage(
            kind=ResourceKind.DATA,
            path="/data",
            total_bytes=500 * GIB,
            free_bytes=data_free,
        ),
        VolumeUsage(
            kind=ResourceKind.WAL,
            path="/wal",
            total_bytes=100 * GIB,
            free_bytes=wal_free,
        ),
    ]


class TestVolumeUsage:
    def test_used_is_total_less_free(self) -> None:
        v = VolumeUsage(
            kind=ResourceKind.DATA,
            path="/d",
            total_bytes=100,
            free_bytes=40,
        )
        assert v.used_bytes == 60

    def test_free_above_total_is_refused(self) -> None:
        with pytest.raises(ResourceError, match="exceeds total"):
            VolumeUsage(
                kind=ResourceKind.DATA,
                path="/d",
                total_bytes=10,
                free_bytes=20,
            )

    def test_negative_sizes_are_refused(self) -> None:
        with pytest.raises(ResourceError, match="negative"):
            VolumeUsage(
                kind=ResourceKind.DATA,
                path="/d",
                total_bytes=-1,
                free_bytes=0,
            )

    def test_a_real_volume_can_be_measured(self, tmp_path) -> None:
        v = volume_usage(ResourceKind.TEMP, tmp_path)
        assert v.total_bytes > 0
        assert v.free_bytes <= v.total_bytes

    def test_a_nonexistent_path_walks_up_to_a_real_parent(
        self, tmp_path
    ) -> None:
        """A preflight runs BEFORE the directory exists."""
        v = volume_usage(
            ResourceKind.STAGING, tmp_path / "not" / "yet" / "there"
        )
        assert v.total_bytes > 0

    def test_the_description_names_the_kind(self) -> None:
        text = volumes(data_free=GIB)[0].describe()
        assert "data" in text
        assert "GiB free" in text


class TestStorageMeasurement:
    def test_a_zero_record_measurement_is_refused(self) -> None:
        with pytest.raises(ResourceError, match="positive record count"):
            measurement(records=0, heap=1_000)

    def test_a_negative_size_is_refused(self) -> None:
        with pytest.raises(ResourceError, match="negative"):
            measurement(records=10, heap=-1)

    def test_persistent_excludes_wal_and_temp(self) -> None:
        m = StorageMeasurement(
            records=10,
            heap_bytes=100,
            index_bytes=50,
            toast_bytes=25,
            wal_generated_bytes=9_999,
            temp_bytes=8_888,
        )
        assert m.persistent_bytes == 175


class TestAnEstimateRequiresAMeasurement:
    def test_one_measurement_cannot_make_a_profile(self) -> None:
        with pytest.raises(ResourceError, match="at least TWO"):
            StorageProfile.from_measurements(
                [measurement(records=10_000, heap=5_000_000)]
            )

    def test_no_measurement_cannot_make_a_profile(self) -> None:
        with pytest.raises(ResourceError, match="at least TWO"):
            StorageProfile.from_measurements([])

    def test_two_identical_volumes_cannot_make_a_profile(self) -> None:
        with pytest.raises(ResourceError, match="difference needed"):
            StorageProfile.from_measurements([
                measurement(records=10_000, heap=1_000),
                measurement(records=10_000, heap=2_000),
            ])

    def test_noise_dominated_measurements_are_refused(self) -> None:
        """If storage DECREASED as rows were added, the reading is
        vacuum or page-allocation noise. A per-record cost from it would
        be fabricated - which is why the earlier figures were withheld.
        """
        with pytest.raises(ResourceError, match="fabricated"):
            StorageProfile.from_measurements([
                measurement(records=10_000, heap=6_000_000),
                measurement(records=50_000, heap=4_000_000),
            ])

    def test_the_per_record_cost_comes_from_the_difference(self) -> None:
        p = profile()
        assert p.bytes_per_record_persistent == pytest.approx(600.0)
        assert p.bytes_per_record_wal == pytest.approx(300.0)

    def test_the_profile_records_its_basis(self) -> None:
        p = profile()
        assert [m.records for m in p.basis] == [10_000, 50_000]

    def test_limitations_are_carried(self) -> None:
        p = profile(limitations=("synthetic data only",))
        assert "synthetic data only" in p.describe()

    def test_a_negative_record_count_is_refused(self) -> None:
        with pytest.raises(ResourceError, match="negative"):
            profile().persistent_for(-1)

    def test_the_description_states_the_basis(self) -> None:
        text = profile().describe()
        assert "600.0 bytes/record" in text
        assert "10,000 rows" in text


class TestResourceBudget:
    def test_a_negative_reserve_is_refused(self) -> None:
        with pytest.raises(ResourceError, match="negative"):
            ResourceBudget(reserve_bytes=-1)

    def test_a_safety_factor_below_one_is_refused(self) -> None:
        with pytest.raises(ResourceError, match="LESS than"):
            ResourceBudget(safety_factor=0.9)

    def test_the_default_reserve_is_nonzero(self) -> None:
        assert ResourceBudget().reserve_bytes == DEFAULT_RESERVE_BYTES
        assert DEFAULT_RESERVE_BYTES > 0

    def test_the_default_safety_factor_exceeds_one(self) -> None:
        """Staging holds a batch and quarantine holds original values,
        so 1.0 would budget less than an import consumes."""
        assert ResourceBudget().safety_factor > 1.0


class TestPreflightRefusesWithoutFillingADisk:
    def test_ample_space_permits(self) -> None:
        verdict = preflight(
            records=1_000_000,
            profile=profile(),
            volumes=volumes(data_free=400 * GIB),
        )
        assert verdict.permitted
        verdict.raise_if_refused()

    def test_insufficient_data_space_refuses(self) -> None:
        verdict = preflight(
            records=5_000_000,
            profile=profile(),
            volumes=volumes(data_free=3 * GIB),
        )
        assert not verdict.permitted
        assert any("data volume" in r for r in verdict.reasons)

    def test_a_refusal_raises_on_demand(self) -> None:
        verdict = preflight(
            records=5_000_000,
            profile=profile(),
            volumes=volumes(data_free=3 * GIB),
        )
        with pytest.raises(InsufficientResources, match="REFUSED"):
            verdict.raise_if_refused()

    def test_the_reserve_is_what_tips_a_marginal_import(self) -> None:
        """Space that would fit the data but not the reserve refuses:
        filling a PostgreSQL data volume is unrecoverable."""
        records = 1_000_000
        need = int(profile().persistent_for(records) * 1.3)
        tight = preflight(
            records=records,
            profile=profile(),
            volumes=volumes(data_free=need + 1),
            budget=ResourceBudget(reserve_bytes=GIB),
        )
        assert not tight.permitted
        roomy = preflight(
            records=records,
            profile=profile(),
            volumes=volumes(data_free=need + 1),
            budget=ResourceBudget(reserve_bytes=0),
        )
        assert roomy.permitted

    def test_insufficient_wal_space_refuses(self) -> None:
        verdict = preflight(
            records=5_000_000,
            profile=profile(),
            volumes=volumes(data_free=400 * GIB, wal_free=1024),
        )
        assert not verdict.permitted
        assert any("WAL volume" in r for r in verdict.reasons)

    def test_a_configured_ceiling_refuses(self) -> None:
        verdict = preflight(
            records=1_000_000,
            profile=profile(),
            volumes=volumes(data_free=400 * GIB),
            budget=ResourceBudget(max_persistent_bytes=1024),
        )
        assert not verdict.permitted
        assert any("ceiling" in r for r in verdict.reasons)

    def test_no_measured_volume_refuses_rather_than_assumes(
        self,
    ) -> None:
        with pytest.raises(ResourceError, match="no capacity"):
            preflight(records=10, profile=profile(), volumes=[])

    def test_a_missing_data_volume_refuses(self) -> None:
        verdict = preflight(
            records=10,
            profile=profile(),
            volumes=[
                VolumeUsage(
                    kind=ResourceKind.WAL,
                    path="/wal",
                    total_bytes=GIB,
                    free_bytes=GIB,
                )
            ],
        )
        assert not verdict.permitted
        assert any("no data volume" in r for r in verdict.reasons)

    def test_an_unmeasured_wal_volume_is_stated_not_assumed(
        self,
    ) -> None:
        verdict = preflight(
            records=1_000,
            profile=profile(),
            volumes=[
                VolumeUsage(
                    kind=ResourceKind.DATA,
                    path="/data",
                    total_bytes=500 * GIB,
                    free_bytes=400 * GIB,
                )
            ],
        )
        assert verdict.permitted
        assert any("UNVERIFIED" in r for r in verdict.reasons)

    def test_the_safety_factor_raises_the_requirement(self) -> None:
        records = 1_000_000
        low = preflight(
            records=records,
            profile=profile(),
            volumes=volumes(data_free=400 * GIB),
            budget=ResourceBudget(safety_factor=1.0),
        )
        high = preflight(
            records=records,
            profile=profile(),
            volumes=volumes(data_free=400 * GIB),
            budget=ResourceBudget(safety_factor=2.0),
        )
        assert (
            high.estimated_persistent_bytes
            > low.estimated_persistent_bytes
        )

    def test_wal_is_reported_separately_from_persistent(self) -> None:
        """§13: generated WAL is reclaimed, so adding it to the
        persistent requirement makes a feasible import look impossible.
        """
        verdict = preflight(
            records=1_000_000,
            profile=profile(),
            volumes=volumes(data_free=400 * GIB),
        )
        assert verdict.estimated_wal_bytes > 0
        assert (
            verdict.estimated_persistent_bytes
            != verdict.estimated_wal_bytes
        )
        assert "reclaimed after checkpoint" in verdict.describe()

    def test_a_negative_record_count_is_refused(self) -> None:
        with pytest.raises(ResourceError, match="negative"):
            preflight(
                records=-1,
                profile=profile(),
                volumes=volumes(data_free=GIB),
            )

    def test_zero_records_is_permitted(self) -> None:
        verdict = preflight(
            records=0,
            profile=profile(),
            volumes=volumes(data_free=400 * GIB),
        )
        assert verdict.permitted

    def test_profile_limitations_reach_the_verdict(self) -> None:
        verdict = preflight(
            records=1_000,
            profile=profile(limitations=("synthetic only",)),
            volumes=volumes(data_free=400 * GIB),
        )
        assert verdict.profile_limitations == ("synthetic only",)
        assert "synthetic only" in verdict.describe()


class TestTheModuleDoesNotFillOrReconfigure:
    def test_no_postgresql_configuration_is_changed(self) -> None:
        """A standing project constraint and §14: server configuration
        is read to explain a verdict, never written."""
        from pathlib import Path

        import app.importer.resources as mod

        text = Path(mod.__file__).read_text(encoding="utf-8").upper()
        for forbidden in (
            "ALTER SYSTEM",
            "SET MAX_WAL_SIZE",
            "PG_RELOAD_CONF",
            "PG_CTL",
        ):
            assert forbidden not in text

    def test_nothing_writes_to_consume_space(self) -> None:
        from pathlib import Path

        import app.importer.resources as mod

        text = Path(mod.__file__).read_text(encoding="utf-8")
        for forbidden in (
            "write_bytes",
            "write_text",
            "os.truncate",
            "fallocate",
        ):
            assert forbidden not in text


class TestASharedFilesystemIsCheckedOnTheSum:
    """§12. Measured defect: data and WAL were checked INDEPENDENTLY.

    3,000,000 records against a single volume with 3.59 GiB free and a
    2 GiB reserve was **PERMITTED**: persistent (1.32 GiB) fitted the
    1.59 GiB usable and WAL (2.04 GiB) fitted the raw 3.59 GiB free, so
    both checks passed while the combined 3.36 GiB did not fit.

    This is not an edge case. On the measured server `pg_wal` is a
    SUBDIRECTORY of the data directory, so `st_dev` is identical and
    sharing is the DEFAULT layout.
    """

    #: Chosen by ARITHMETIC, not by guessing, so that each check
    #: passes on its own and only the sum fails. With the synthetic
    #: 600 B/record profile and a 1.3 safety factor, 2,000,000 records
    #: need 1.45 GiB persistent and 0.56 GiB WAL; usable after the
    #: 2 GiB reserve is 1.73 GiB, so persistent fits (1.45 < 1.73) and
    #: WAL fits the raw free space (0.56 < 3.73), while the combined
    #: 2.01 GiB does not. A value that failed the data check on its own
    #: could not isolate the shared-filesystem logic at all - the first
    #: version of this class used one and its two controls failed.
    SHARED_FREE = 4_007_483_648  # 3.73 GiB
    RECORDS = 2_000_000

    def shared(self, *, fs_id: int | None) -> list[VolumeUsage]:
        return [
            VolumeUsage(
                kind=ResourceKind.DATA,
                path="/shared",
                total_bytes=20 * GIB,
                free_bytes=self.SHARED_FREE,
                filesystem_id=fs_id,
            ),
            VolumeUsage(
                kind=ResourceKind.WAL,
                path="/shared/pg_wal",
                total_bytes=20 * GIB,
                free_bytes=self.SHARED_FREE,
                filesystem_id=fs_id,
            ),
        ]

    def test_one_filesystem_refuses_what_two_would_permit(self) -> None:
        verdict = preflight(
            records=self.RECORDS,
            profile=profile(),
            volumes=self.shared(fs_id=42),
        )
        assert not verdict.permitted
        assert any(
            "share one filesystem" in r and "ADD" in r
            for r in verdict.reasons
        ), verdict.reasons

    def test_separate_filesystems_still_permit_the_same_numbers(
        self,
    ) -> None:
        """The control. If this also refused, the fix would be a
        blanket tightening rather than a correction."""
        separate = [
            VolumeUsage(
                kind=ResourceKind.DATA,
                path="/data",
                total_bytes=20 * GIB,
                free_bytes=self.SHARED_FREE,
                filesystem_id=1,
            ),
            VolumeUsage(
                kind=ResourceKind.WAL,
                path="/wal",
                total_bytes=20 * GIB,
                free_bytes=self.SHARED_FREE,
                filesystem_id=2,
            ),
        ]
        assert preflight(
            records=self.RECORDS, profile=profile(), volumes=separate
        ).permitted

    def test_an_unknown_filesystem_id_is_never_merged(self) -> None:
        """`None` means "not measured", not "the same volume".

        Guessing that two paths share a filesystem would understate the
        free space available to one of them, so an unmeasured id must
        leave the independent checks in force rather than invent a
        constraint.
        """
        assert preflight(
            records=self.RECORDS,
            profile=profile(),
            volumes=self.shared(fs_id=None),
        ).permitted

    def test_a_shared_volume_that_fits_says_so_explicitly(self) -> None:
        """A passing shared check must still be visible in the verdict,
        or a reader cannot tell the sum was ever considered."""
        verdict = preflight(
            records=1_000,
            profile=profile(),
            volumes=self.shared(fs_id=7),
        )
        assert verdict.permitted
        assert any(
            "share one filesystem" in r and "combined" in r
            for r in verdict.reasons
        ), verdict.reasons

    def test_volume_usage_records_a_real_filesystem_id(
        self, tmp_path: object
    ) -> None:
        """`volume_usage` must populate the id, or the merge can never
        trigger on a real server and the fix is inert."""
        import pathlib

        target = pathlib.Path(str(tmp_path))
        measured = volume_usage(ResourceKind.DATA, target)
        assert measured.filesystem_id is not None
        sub = volume_usage(ResourceKind.DATA, target / "nested" / "deep")
        assert sub.filesystem_id == measured.filesystem_id


class TestTheMeasuredFBL1NProfile:
    """§12: the storage figures measured on the real archive.

    Source: 5 observations copying REAL rows from `financial_accounting.line_item`
    (1,519,956 loaded rows) into an indexed probe table, VACUUM
    ANALYZEd before each reading, 0 dead tuples. Reproduced across two
    independent runs with identical persistent sizes. Evidence:
    `docs/reports/section-12-storage-profiling-2026-12-06.md`.

    These are pinned so a schema or index change that moves the cost is
    visible as a failing test rather than a silently stale projection.
    """

    #: (records, persistent_bytes, cumulative_wal_bytes), as measured.
    OBSERVED: tuple[tuple[int, int, int], ...] = (
        (100_000, 34_086_912, 67_594_560),
        (300_000, 101_253_120, 203_046_912),
        (600_000, 208_814_080, 417_136_640),
        (1_000_000, 357_744_640, 696_068_096),
        (1_392_252, 503_226_368, 1_010_097_216),
    )

    def measured_profile(self) -> StorageProfile:
        return StorageProfile.from_measurements(
            [
                measurement(records=n, heap=p, wal=w)
                for n, p, w in self.OBSERVED
            ]
        )

    def test_the_profile_predicts_its_own_top_observation(self) -> None:
        """Within 1%. A profile that cannot reproduce the point it was
        built from is describing noise, not cost."""
        prof = self.measured_profile()
        records, actual, _ = self.OBSERVED[-1]
        predicted = prof.persistent_for(records)
        assert abs(predicted - actual) / actual < 0.01, (
            f"predicted {predicted:,} against measured {actual:,}"
        )

    def test_per_record_cost_is_in_the_measured_band(self) -> None:
        """~363 B/record persistent. Pinned as a BAND, not a constant:
        page-allocation granularity moves the last few bytes, and a
        tighter assertion would fail for a reason that is not a
        regression."""
        prof = self.measured_profile()
        assert 340.0 <= prof.bytes_per_record_persistent <= 390.0, (
            prof.bytes_per_record_persistent
        )

    def test_wal_exceeds_persistent_storage_per_record(self) -> None:
        """Measured ~729 B/record WAL against ~363 persistent - WAL is
        about TWICE the heap+index cost, because `full_page_writes=on`
        logs whole pages. A preflight that assumed WAL were the smaller
        number would under-reserve by the larger one.
        """
        prof = self.measured_profile()
        assert (
            prof.bytes_per_record_wal
            > prof.bytes_per_record_persistent
        )

    def test_fixed_overhead_is_negligible_for_this_table(self) -> None:
        """An empty probe table measured 49,152 bytes (8 KiB heap +
        40 KiB for five indexes), so the intercept should be near zero.
        A large fitted intercept would mean the slope is wrong."""
        prof = self.measured_profile()
        assert prof.fixed_overhead_bytes < 10 * 1024**2

    def test_the_target_population_projects_under_a_gib(self) -> None:
        """1,392,252 FBL1N@6400 records: ~0.47 GiB persistent. Pinned
        because §15's approval package depends on this figure."""
        prof = self.measured_profile()
        projected = prof.persistent_for(1_392_252)
        assert 0.40 * GIB < projected < 0.60 * GIB, projected
