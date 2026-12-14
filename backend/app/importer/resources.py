"""Phase F: disk-space preflight and runtime resource protection.

WHY THE EARLIER STORAGE FIGURES WERE WITHHELD
---------------------------------------------
§13: *"The previous storage measurements were unreliable and must not be
presented as verified sizing."* They were withheld for a measurable
reason, not caution. At the benchmark's volume (50,000 rows), PostgreSQL
relation sizes are dominated by page-allocation granularity and
autovacuum timing: the same load measured twice differed by more than
the payload it added. A per-row figure divided out of that noise would
have been a fabricated constant, and §13 of the previous wave forbids
reporting what was not measured.

So this module does not contain a storage constant. It contains the
MEASUREMENT machinery and refuses to estimate without a measurement:
`StorageProfile.from_measurements` requires two observations at
different volumes, and `bytes_per_record` is derived from their
difference. One observation cannot separate per-row cost from fixed
overhead.

WHAT "ESTIMATED REQUIREMENT" MEANS HERE
---------------------------------------
§13 requires separating allocated storage from logical payload, and WAL
generated from WAL retained. Those are four different numbers and
conflating them produces a preflight that passes and then fills a disk:

* **heap / index / toast** - allocated relation size, from
  `pg_total_relation_size`. Includes free space in partially filled
  pages; always >= payload.
* **WAL generated** - bytes written to the WAL stream, from
  `pg_current_wal_lsn()` differences. Transient.
* **WAL retained** - what is actually on disk, which depends on
  `max_wal_size`, checkpoint timing, archiving and replication slots.
  A slot that is not advancing retains WAL indefinitely, so retained
  can hugely exceed generated.
* **temp** - sort/hash spill, bounded by `work_mem` per operation.

`estimate_requirement` sums the ones that persist and reports WAL
separately, because WAL space is reclaimed and double-counting it makes
a feasible import look impossible.

WHY A RESERVE, AND WHY IT IS CONFIGURABLE
-----------------------------------------
§14 requires a configurable minimum free-space reserve. Filling a
PostgreSQL data volume completely is not a recoverable condition: the
server cannot write WAL, so it cannot even roll back cleanly. The
reserve is the margin that keeps a refusal cheap. It is configurable
because the right value depends on the volume's size and what else
shares it - a fixed fraction would be wrong at both extremes.

The preflight REFUSES rather than warns. §14: *"Preflight must refuse
imports when the estimated requirement exceeds the permitted
capacity."*

WHAT THIS MODULE WILL NOT DO
----------------------------
§14: *"Do not intentionally fill the actual disk."* Nothing here writes
to fill space. Insufficient-space behaviour is tested by injecting a
`VolumeUsage` with a low `free_bytes`, which exercises the same decision
path against a fixture.

It also never modifies PostgreSQL configuration (§14, and a standing
project constraint): it READS `max_wal_size` and friends to explain a
verdict, and changing one is the owner's call.
"""
from __future__ import annotations

import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Final, Protocol

__all__ = [
    "InsufficientResources",
    "PreflightVerdict",
    "ResourceBudget",
    "ResourceError",
    # Exported because every public signature here takes one. Omitting
    # it made `from ... import *` give callers functions they could not
    # call.
    "ResourceKind",
    "StorageMeasurement",
    "StorageProfile",
    "VolumeUsage",
    "measure_relation_storage",
    "measure_wal_position",
    "preflight",
    "volume_usage",
]

#: Default free-space reserve. Chosen so a refusal happens while the
#: server can still checkpoint and roll back, not as a measured optimum -
#: which is why it is overridable and why the verdict always states it.
DEFAULT_RESERVE_BYTES: Final[int] = 2 * 1024**3  # 2 GiB

_MIB: Final[int] = 1024**2


class ResourceError(RuntimeError):
    """Raised when resource information is unusable."""


class InsufficientResources(ResourceError):
    """Raised when a preflight refuses an import."""


class ResourceKind(str, Enum):
    """The volumes §14 requires to be checked separately.

    Separate because they are frequently different filesystems, and a
    single "free space" number for the wrong one is worse than none.
    """

    DATA = "data"
    WAL = "wal"
    STAGING = "staging"
    TEMP = "temp"
    IMPORT_METADATA = "import_metadata"
    QUARANTINE = "quarantine"
    EXPORT = "export"


@dataclass(frozen=True)
class VolumeUsage:
    """Free and total space for one path's filesystem.

    `filesystem_id` identifies the underlying filesystem, so two
    entries that are really ONE volume can be recognised. On the
    measured server `pg_wal` is a SUBDIRECTORY of the data directory,
    so data and WAL share a filesystem and their requirements ADD UP.
    Checking them independently permitted an import whose combined
    requirement did not fit - measured, see `preflight`.

    It is optional because an injected fixture has no real filesystem.
    `None` means "unknown", and unknown volumes are never merged: a
    wrong merge would understate free space for one of them.
    """

    kind: ResourceKind
    path: str
    total_bytes: int
    free_bytes: int
    #: `os.stat().st_dev` of the path, or None when not measured.
    filesystem_id: int | None = None

    def __post_init__(self) -> None:
        if self.total_bytes < 0 or self.free_bytes < 0:
            raise ResourceError("volume sizes cannot be negative")
        if self.free_bytes > self.total_bytes:
            raise ResourceError(
                f"{self.path}: free {self.free_bytes} exceeds total "
                f"{self.total_bytes}"
            )

    @property
    def used_bytes(self) -> int:
        return self.total_bytes - self.free_bytes

    def describe(self) -> str:
        return (
            f"{self.kind.value} ({self.path}): "
            f"{self.free_bytes / 1024**3:.2f} GiB free of "
            f"{self.total_bytes / 1024**3:.2f} GiB"
        )


def volume_usage(kind: ResourceKind, path: str | Path) -> VolumeUsage:
    """Measure a real filesystem. Never estimates."""
    target = Path(path)
    probe = target
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    usage = shutil.disk_usage(probe)
    # st_dev is populated on Windows as well as POSIX and distinguishes
    # volumes, so it is what tells `preflight` that two paths are one
    # filesystem whose requirements must be added rather than compared
    # separately.
    return VolumeUsage(
        kind=kind,
        path=str(target),
        total_bytes=usage.total,
        free_bytes=usage.free,
        filesystem_id=probe.stat().st_dev,
    )


@dataclass(frozen=True)
class StorageMeasurement:
    """One observation of storage consumed by a known record count.

    `records` is required and must be positive: a size without the
    population that produced it cannot yield a per-record cost, which is
    exactly how the earlier unreliable figures arose.
    """

    records: int
    heap_bytes: int
    index_bytes: int = 0
    toast_bytes: int = 0
    wal_generated_bytes: int = 0
    temp_bytes: int = 0
    #: Free-text note on measurement conditions (vacuum state, etc.).
    conditions: str = ""

    def __post_init__(self) -> None:
        if self.records <= 0:
            raise ResourceError(
                "a storage measurement needs a positive record count; "
                "a size with no population cannot give a per-record cost"
            )
        for name in (
            "heap_bytes",
            "index_bytes",
            "toast_bytes",
            "wal_generated_bytes",
            "temp_bytes",
        ):
            if getattr(self, name) < 0:
                raise ResourceError(f"{name} cannot be negative")

    @property
    def persistent_bytes(self) -> int:
        """Storage that stays after the import. Excludes WAL and temp."""
        return self.heap_bytes + self.index_bytes + self.toast_bytes


@dataclass(frozen=True)
class StorageProfile:
    """Per-record storage costs derived from REAL measurements.

    Built only via `from_measurements`, which needs two observations at
    different volumes. With one observation, per-record cost and fixed
    overhead are not separable - the single-point division is precisely
    the unreliable arithmetic §13 rejects.
    """

    bytes_per_record_persistent: float
    bytes_per_record_wal: float
    fixed_overhead_bytes: int
    #: The observations behind the numbers, so a figure can be audited.
    basis: tuple[StorageMeasurement, ...]
    limitations: tuple[str, ...] = ()

    @classmethod
    def from_measurements(
        cls,
        measurements: Sequence[StorageMeasurement],
        *,
        limitations: Sequence[str] = (),
    ) -> StorageProfile:
        if len(measurements) < 2:
            raise ResourceError(
                "a storage profile needs at least TWO measurements at "
                "different record counts. One observation cannot "
                "separate per-record cost from fixed overhead, and "
                "dividing a single size by its row count produced the "
                "unreliable figures this project refused to publish."
            )
        ordered = sorted(measurements, key=lambda m: m.records)
        low, high = ordered[0], ordered[-1]
        if high.records == low.records:
            raise ResourceError(
                "all measurements have the same record count; the "
                "difference needed to isolate per-record cost is zero"
            )
        span = high.records - low.records
        per_persistent = (
            high.persistent_bytes - low.persistent_bytes
        ) / span
        per_wal = (
            high.wal_generated_bytes - low.wal_generated_bytes
        ) / span
        if per_persistent < 0:
            raise ResourceError(
                f"persistent storage DECREASED from "
                f"{low.records:,} to {high.records:,} records "
                f"({low.persistent_bytes} -> {high.persistent_bytes} "
                f"bytes). The measurement is dominated by vacuum or "
                f"page-allocation noise rather than payload; a "
                f"per-record cost derived from it would be fabricated. "
                f"Re-measure at a volume where the payload exceeds the "
                f"noise."
            )
        overhead = max(
            0,
            int(
                low.persistent_bytes
                - per_persistent * low.records
            ),
        )
        return cls(
            bytes_per_record_persistent=per_persistent,
            bytes_per_record_wal=max(0.0, per_wal),
            fixed_overhead_bytes=overhead,
            basis=tuple(ordered),
            limitations=tuple(limitations),
        )

    def persistent_for(self, records: int) -> int:
        if records < 0:
            raise ResourceError("record count cannot be negative")
        return self.fixed_overhead_bytes + int(
            self.bytes_per_record_persistent * records
        )

    def wal_for(self, records: int) -> int:
        if records < 0:
            raise ResourceError("record count cannot be negative")
        return int(self.bytes_per_record_wal * records)

    def describe(self) -> str:
        basis = ", ".join(f"{m.records:,} rows" for m in self.basis)
        out = [
            f"persistent: {self.bytes_per_record_persistent:.1f} "
            f"bytes/record (+{self.fixed_overhead_bytes:,} fixed)",
            f"WAL generated: {self.bytes_per_record_wal:.1f} "
            f"bytes/record",
            f"basis: {basis}",
        ]
        out.extend(f"limitation: {x}" for x in self.limitations)
        return "\n".join(out)


@dataclass(frozen=True)
class ResourceBudget:
    """What an import is permitted to consume."""

    reserve_bytes: int = DEFAULT_RESERVE_BYTES
    #: Hard ceiling on this import's persistent storage, if any.
    max_persistent_bytes: int | None = None
    #: Multiplier applied to the estimate, for staging + quarantine +
    #: metadata overhead. 1.0 means "no allowance", which is wrong for
    #: any real import: staging holds a batch and quarantine holds the
    #: original values of rejected fields.
    safety_factor: float = 1.3

    def __post_init__(self) -> None:
        if self.reserve_bytes < 0:
            raise ResourceError("reserve cannot be negative")
        if self.safety_factor < 1.0:
            raise ResourceError(
                "safety_factor below 1.0 would budget LESS than the "
                "measured requirement"
            )


@dataclass(frozen=True)
class PreflightVerdict:
    """Whether an import may start, with the arithmetic behind it."""

    permitted: bool
    estimated_persistent_bytes: int
    estimated_wal_bytes: int
    reasons: tuple[str, ...]
    volumes: tuple[VolumeUsage, ...]
    profile_limitations: tuple[str, ...] = ()

    def describe(self) -> str:
        head = "PERMITTED" if self.permitted else "REFUSED"
        lines = [
            f"{head}: estimated "
            f"{self.estimated_persistent_bytes / 1024**3:.2f} GiB "
            f"persistent + "
            f"{self.estimated_wal_bytes / 1024**3:.2f} GiB WAL "
            f"generated (reclaimed after checkpoint)",
        ]
        lines.extend(f"  {v.describe()}" for v in self.volumes)
        lines.extend(f"  - {r}" for r in self.reasons)
        lines.extend(
            f"  limitation: {x}" for x in self.profile_limitations
        )
        return "\n".join(lines)

    def raise_if_refused(self) -> None:
        if not self.permitted:
            raise InsufficientResources(self.describe())


def preflight(
    *,
    records: int,
    profile: StorageProfile,
    volumes: Sequence[VolumeUsage],
    budget: ResourceBudget | None = None,
) -> PreflightVerdict:
    """Decide whether an import of `records` rows may start.

    Pure: takes measured volumes and a measured profile. It cannot pass
    by accident when no measurement exists, because `StorageProfile`
    cannot be constructed without two real observations.
    """
    budget = budget or ResourceBudget()
    if records < 0:
        raise ResourceError("record count cannot be negative")
    if not volumes:
        raise ResourceError(
            "preflight needs at least one measured volume; refusing to "
            "judge capacity with no capacity information"
        )

    persistent = int(
        profile.persistent_for(records) * budget.safety_factor
    )
    wal = profile.wal_for(records)
    reasons: list[str] = []
    permitted = True

    by_kind: dict[ResourceKind, VolumeUsage] = {}
    for v in volumes:
        by_kind.setdefault(v.kind, v)

    data = by_kind.get(ResourceKind.DATA)
    if data is not None:
        available = data.free_bytes - budget.reserve_bytes
        if persistent > available:
            permitted = False
            reasons.append(
                f"data volume {data.path}: need "
                f"{persistent / 1024**3:.2f} GiB (estimate x"
                f"{budget.safety_factor} for staging, quarantine and "
                f"metadata) but only "
                f"{max(0, available) / 1024**3:.2f} GiB is usable "
                f"({data.free_bytes / 1024**3:.2f} GiB free less a "
                f"{budget.reserve_bytes / 1024**3:.2f} GiB reserve). "
                f"Filling a PostgreSQL data volume is not a "
                f"recoverable condition: the server cannot write WAL, "
                f"so it cannot roll back cleanly."
            )
        else:
            reasons.append(
                f"data volume {data.path}: "
                f"{persistent / 1024**3:.2f} GiB needed, "
                f"{available / 1024**3:.2f} GiB usable"
            )
    else:
        permitted = False
        reasons.append(
            "no data volume measured; capacity cannot be judged"
        )

    walvol = by_kind.get(ResourceKind.WAL)
    if walvol is not None:
        # WAL is compared against FREE space without the full reserve,
        # because WAL is reclaimed at checkpoint. It is still checked:
        # retained WAL can exceed generated WAL when a replication slot
        # is not advancing.
        if wal > walvol.free_bytes:
            permitted = False
            reasons.append(
                f"WAL volume {walvol.path}: this import generates about "
                f"{wal / 1024**3:.2f} GiB of WAL but only "
                f"{walvol.free_bytes / 1024**3:.2f} GiB is free. "
                f"Generated WAL is normally reclaimed at checkpoint; "
                f"RETAINED WAL can exceed it when archiving or a "
                f"replication slot is not advancing, which is not "
                f"measurable from here."
            )
        else:
            reasons.append(
                f"WAL volume {walvol.path}: about "
                f"{wal / 1024**3:.2f} GiB generated, "
                f"{walvol.free_bytes / 1024**3:.2f} GiB free"
            )
    else:
        reasons.append(
            "WAL volume not measured separately; if it shares the data "
            "volume this is covered above, otherwise it is UNVERIFIED"
        )

    # A SHARED FILESYSTEM MUST BE CHECKED ON THE SUM, NOT TWICE ON THE
    # PARTS. Measured: 3,000,000 records against a single volume with
    # 3.59 GiB free and a 2 GiB reserve was PERMITTED - persistent
    # (1.32 GiB) fitted the 1.59 GiB usable and WAL (2.04 GiB) fitted
    # the raw 3.59 GiB free, so both independent checks passed while
    # the combined 3.36 GiB did not. On the measured server `pg_wal` is
    # a subdirectory of the data directory, so this is the DEFAULT
    # layout, not an edge case.
    #
    # Only volumes with a KNOWN and EQUAL `filesystem_id` are merged.
    # An unknown id is never merged: guessing that two paths share a
    # filesystem would understate the free space available to one.
    if (
        data is not None
        and walvol is not None
        and data.filesystem_id is not None
        and data.filesystem_id == walvol.filesystem_id
    ):
        combined = persistent + wal
        available_shared = data.free_bytes - budget.reserve_bytes
        if combined > available_shared:
            permitted = False
            reasons.append(
                f"data and WAL share one filesystem ({data.path} and "
                f"{walvol.path}), so their requirements ADD: "
                f"{persistent / 1024**3:.2f} GiB persistent + "
                f"{wal / 1024**3:.2f} GiB WAL = "
                f"{combined / 1024**3:.2f} GiB against "
                f"{max(0, available_shared) / 1024**3:.2f} GiB usable. "
                f"Checking them separately would permit this import. "
                f"This treats GENERATED WAL as if all of it had to "
                f"coexist with the data, which is the conservative "
                f"reading: measured on this project's server, a load "
                f"generating 963 MiB of WAL left pg_wal at 1008 MiB, "
                f"so RETENTION tracked max_wal_size rather than "
                f"cumulative generation. Retained WAL is governed by "
                f"checkpoint timing, archiving and replication slots "
                f"and is NOT measurable from the application, so the "
                f"refusal does not assume the favourable case."
            )
        else:
            reasons.append(
                f"data and WAL share one filesystem: combined "
                f"{combined / 1024**3:.2f} GiB needed "
                f"({persistent / 1024**3:.2f} persistent + "
                f"{wal / 1024**3:.2f} GENERATED WAL, the conservative "
                f"reading), {available_shared / 1024**3:.2f} GiB usable"
            )

    if (
        budget.max_persistent_bytes is not None
        and persistent > budget.max_persistent_bytes
    ):
        permitted = False
        reasons.append(
            f"estimate {persistent / 1024**3:.2f} GiB exceeds the "
            f"configured ceiling of "
            f"{budget.max_persistent_bytes / 1024**3:.2f} GiB"
        )

    return PreflightVerdict(
        permitted=permitted,
        estimated_persistent_bytes=persistent,
        estimated_wal_bytes=wal,
        reasons=tuple(reasons),
        volumes=tuple(volumes),
        profile_limitations=profile.limitations,
    )


class _Cursor(Protocol):
    def execute(self, statement: str, params: Any = ..., /) -> Any: ...
    def fetchone(self) -> Any: ...


def measure_relation_storage(
    cur: _Cursor, *, schema: str, table: str, records: int
) -> StorageMeasurement:
    """Measure allocated storage for one relation.

    Uses PostgreSQL's own size functions, so the figure is ALLOCATED
    size - including free space in partially filled pages - not logical
    payload. §13 requires that distinction, and reporting allocated size
    as payload would understate a real requirement.
    """
    from app.importer.loading import quote_identifier

    qualified = (
        f"{quote_identifier(schema)}.{quote_identifier(table)}"
    )
    cur.execute(
        """
        SELECT pg_table_size(%s::regclass)
                   - coalesce(pg_relation_size(
                       (SELECT reltoastrelid FROM pg_class
                         WHERE oid = %s::regclass)), 0) AS heap,
               pg_indexes_size(%s::regclass)            AS idx,
               coalesce(pg_relation_size(
                   (SELECT reltoastrelid FROM pg_class
                     WHERE oid = %s::regclass)), 0)     AS toast
        """,
        (qualified, qualified, qualified, qualified),
    )
    row = cur.fetchone()
    if row is None:  # pragma: no cover - a regclass query always returns
        raise ResourceError(f"could not measure {qualified}")
    return StorageMeasurement(
        records=records,
        heap_bytes=int(row[0]),
        index_bytes=int(row[1]),
        toast_bytes=int(row[2]),
        conditions=(
            "pg_table_size/pg_indexes_size: ALLOCATED size including "
            "free space in partially filled pages, not logical payload"
        ),
    )


def measure_wal_position(cur: _Cursor) -> int:
    """Current WAL insert position, in bytes.

    Two readings around a load give WAL **generated**. WAL **retained**
    on disk is a different quantity governed by checkpoints, archiving
    and replication slots, and is not derivable from this.
    """
    cur.execute("SELECT pg_current_wal_lsn() - '0/0'::pg_lsn")
    row = cur.fetchone()
    if row is None:  # pragma: no cover
        raise ResourceError("could not read the WAL position")
    return int(row[0])
