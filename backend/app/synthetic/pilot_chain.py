"""The synthetic pilot import chain, in `app/` where callers can reach it.

WHY THIS MODULE EXISTS
----------------------
Owner §10: *"Ensure the production-intended worker path does not depend
on pytest modules or synthetic-only constants."*

Measured 2026-12-05, this was violated and the violation had a second,
worse consequence. `scripts/provision_demonstration.py` - the path that
publishes the dataset the browser journey reads - contained:

    sys.path.insert(0, str(BACKEND / "tests" / "integration"))
    from test_end_to_end_synthetic import run_import, target

So a production-intended script imported a pytest module. The comment
there argued the chain was *"INJECTED rather than reimplemented, so the
browser shows what the engine really produced"* - a sound intent served
by the wrong mechanism, because the injected copy then fell behind the
engine it was standing in for:

    scripts/provision_demonstration.py reported `quarantined records: 1`
    sap_config.import_quarantine_event held 0 rows
    sap_config.import_counter      held 0 rows

The test module's `CopyLoader` was constructed WITHOUT `quarantine=`.
It predates migration `0025`, so it reported a quarantine count from
in-memory `LoadStats` while persisting no durable evidence at all -
exactly the Q-DUR failure mode `0025` exists to close, reintroduced by
a chain that lived where the Q-DUR work could not see it.

A third copy of the chain would have the same defect again on the next
migration. So the chain lives here once, and `worker.py`, the
provisioning script and the integration suite all drive THIS function.

WHAT THIS IS NOT
----------------
This is the SYNTHETIC PILOT chain. It reads `app.synthetic.pilot_mapping`,
whose business-column ids (7000-7013) are declared in the
`SYNTHETIC_PILOT` id space precisely because they are NOT approved
registry concepts. Nothing here authorises a real mapping, and the
pilot mapping carries no vendor column (Q20 unresolved) and no payment
date (Q22 unresolved).

Real datasets must come from the approved mapping registry. This
function refuses a protected database outright, and `CopyLoader`'s own
`assert_target_is_disposable` refuses one again at construction.
"""
from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

__all__ = [
    "PROCESSING_POLICY_VERSION",
    "ChainResult",
    "build_pilot_loader",
    "parse_and_convert",
    "pilot_source_version",
    "run_pilot_import",
]

#: The processing-policy version stamped onto every quarantine event
#: this chain records (owner §3). It is a VERSION of the handling
#: policy, not of the code: a change in how a field is handled must
#: change it, so evidence recorded under the old policy stays
#: interpretable.
PROCESSING_POLICY_VERSION: Final = "pilot-policy-v1"

#: The layout fingerprint for the synthetic pilot source. A real
#: dataset's fingerprint must be measured from its delivered header,
#: never borrowed from here.
LAYOUT_FINGERPRINT: Final = "fp-e2e"

#: The extraction run the synthetic source belongs to. Source-file
#: selection is scoped to its extraction run, so even a synthetic
#: source declares one rather than leaving it implicit.
EXTRACTION_RUN: Final = "RUN_1"


@dataclass(frozen=True)
class ChainResult:
    """What the ENGINE reported - never what a caller hoped.

    Counts are read off `LoadStats` after the load, so a caller cannot
    substitute its own expectation. `source_records` is the number of
    logical CSV records the parser produced, which is not the physical
    line count: a quoted field may contain a newline.
    """

    source_records: int
    records_copied: int
    records_rejected: int
    field_quarantine_occurrences: int
    batches_committed: int
    fencing_token: int

    def as_tuple(self) -> tuple[int, int, int]:
        """`(source, loaded, rejected)`, the historical return shape."""
        return (
            self.source_records,
            self.records_copied,
            self.records_rejected,
        )


def parse_and_convert(
    source: Path, expected_header: Sequence[str]
) -> tuple[list[Any], int]:
    """Verify the delivered layout, stream-parse, then convert.

    The delivered header is the authority on its own layout; a mapping
    file is only a claim about it. A mismatch refuses HERE rather than
    loading misaligned columns, because a positional mapping onto an
    unverified layout is never licensed (R-67).
    """
    from app.importer.conversion import RowConverter
    from app.importer.parsers import (
        ParseStats,
        iter_delimited,
        read_header,
        sniff_delimiter,
    )
    from app.synthetic.pilot_mapping import POSITIONS, conversions

    first = source.read_text(encoding="utf-8-sig").split("\n", 1)[0]
    delimiter = sniff_delimiter(first)
    if delimiter is None:
        raise RuntimeError(
            f"no delimiter established for {source.name}: refusing to "
            f"guess a layout"
        )
    header = read_header(
        source, delimiter=delimiter, encoding="utf-8-sig"
    )
    if tuple(header) != tuple(expected_header):
        raise RuntimeError(
            f"delivered header does not match the approved layout for "
            f"{source.name}:\n  expected {tuple(expected_header)}\n"
            f"  got      {tuple(header)}"
        )

    stats = ParseStats()
    parsed = list(
        iter_delimited(
            source,
            delimiter=delimiter,
            encoding="utf-8-sig",
            expected_columns=len(expected_header),
            stats=stats,
        )
    )
    converter = RowConverter(conversions(), positions=POSITIONS)
    converted = [
        converter.convert_row(p.cells, source_line=p.source_line)
        for p in parsed
    ]
    # The record count comes from the CSV reader, never from
    # `splitlines()`: a quoted multiline field would make a naive count
    # over-report, and a complete import would then look short.
    return converted, len(parsed)


def pilot_source_version(source: Path, *, mapping_version: str) -> Any:
    """The source version identity, checksummed from the real bytes."""
    from app.importer.identity import SourceVersion
    from app.synthetic.pilot_mapping import PILOT_DATASET_ID

    return SourceVersion(
        dataset_id=PILOT_DATASET_ID,
        extraction_run=EXTRACTION_RUN,
        relative_path=source.name,
        content_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        mapping_version=mapping_version,
        layout_fingerprint=LAYOUT_FINGERPRINT,
    )


def build_pilot_loader(
    target: Any,
    *,
    database: str,
    batch_size: int,
    fence: Any,
    source_checksum: str,
) -> Any:
    """A `CopyLoader` wired for fencing AND durable quarantine evidence.

    Both keyword arguments matter and both have been omitted by mistake
    before:

    * `fence=` - without it a stale worker's COPY still commits, and
      the refusal arrives after rows are durable (Phase D).
    * `quarantine=` - without it `LoadStats` reports a quarantine count
      that is persisted nowhere, which is the Q-DUR defect.

    Constructing the loader in ONE place is what stops the next caller
    omitting either.
    """
    from app.importer.loading import CopyLoader, RowPlanner
    from app.importer.quarantine_store import (
        EvidenceContext,
        QuarantineStore,
    )
    from app.synthetic.pilot_mapping import BID, PILOT_DATASET_ID, policies

    planner = RowPlanner(
        target,
        policies(),
        amount_column_id=BID["amount_transaction_currency"],
    )
    # The id space is declared SYNTHETIC_PILOT, not REGISTRY: measured,
    # the pilot ids 7000-7013 are DISJOINT from the application
    # registry's 1001-1021, and a synthetic pilot id must never be
    # recorded as an approved registry concept.
    quarantine = QuarantineStore(
        EvidenceContext(
            dataset_id=PILOT_DATASET_ID,
            source_checksum=source_checksum,
            processing_policy_version=PROCESSING_POLICY_VERSION,
            business_column_id_space="SYNTHETIC_PILOT",
        )
    )
    return CopyLoader(
        target,
        planner,
        database=database,
        batch_size=batch_size,
        fence=fence,
        quarantine=quarantine,
    )


def run_pilot_import(
    conn: Any,
    source: Path,
    run_id: str,
    *,
    database: str,
    batch_size: int = 10,
    excel: bool = False,
) -> ChainResult:
    """Carry one real file on disk through the whole engine.

    The caller supplies the connection and commits nothing itself: this
    function claims the source version, prepares staging, loads every
    batch inside the loader's own transactions and records the durable
    checkpoint. The fencing token comes from the DATABASE claim, never
    from the caller.
    """
    from app.db.migration_safety import PROTECTED_DATABASES
    from app.importer.claims import ClaimStore
    from app.importer.loading import Checkpoint, LoadState
    from app.synthetic.pilot_mapping import PHYSICAL, pilot_target
    from app.synthetic.sources import SOURCE_HEADER

    if database in PROTECTED_DATABASES:
        raise RuntimeError(
            f"refusing to import into protected database {database!r}"
        )

    # The DELIVERED header carries business LABELS, not canonical column
    # names: `SOURCE_HEADER` is the authority on the file and `PHYSICAL`
    # is the authority on the mapping. They are positionally aligned and
    # `POSITIONS` is derived from that alignment, so verifying against
    # `PHYSICAL` would refuse every real file.
    if len(SOURCE_HEADER) != len(PHYSICAL):
        raise RuntimeError(
            f"the pilot mapping has {len(PHYSICAL)} columns but its "
            f"source layout has {len(SOURCE_HEADER)}: a positional "
            f"mapping across differing widths is never licensed"
        )

    target = pilot_target(run_id)
    if excel:
        from app.importer.conversion import RowConverter
        from app.importer.parsers import ParseStats, iter_excel
        from app.synthetic.pilot_mapping import POSITIONS, conversions

        stats = ParseStats()
        parsed = list(iter_excel(source, stats=stats))
        converter = RowConverter(conversions(), positions=POSITIONS)
        converted = [
            converter.convert_row(p.cells, source_line=p.source_line)
            for p in parsed
        ]
        source_records = len(parsed)
    else:
        converted, source_records = parse_and_convert(
            source, SOURCE_HEADER
        )

    version = pilot_source_version(
        source, mapping_version=target.mapping_version
    )
    store = ClaimStore()

    # Claim BEFORE loading. The fence has nothing to validate against
    # otherwise and refuses the write - which is how a missing claim is
    # discovered, rather than silently loading unowned rows.
    with conn.cursor() as cur:
        claimed = store.claim(
            cur, version, import_run_id=run_id, worker_id="pilot-chain"
        )
        conn.commit()
    # Read the token off the claim the DATABASE returned. Not a
    # defaulted `getattr`: a fallback here would quietly substitute
    # token 1 if the claim shape ever changed, and a write fenced
    # against the wrong token is refused rather than silently wrong -
    # so the attribute must exist, and an AttributeError is the
    # correct outcome if it does not.
    fencing_token = claimed.fencing_token

    loader = build_pilot_loader(
        target,
        database=database,
        batch_size=batch_size,
        fence=store,
        source_checksum=version.content_sha256,
    )
    with conn.cursor() as cur:
        loader.prepare(cur)
        conn.commit()

    checkpoint = Checkpoint(
        import_run_id=run_id,
        source_file_id=target.source_file_id,
        source_layout_fingerprint=LAYOUT_FINGERPRINT,
        mapping_version=target.mapping_version,
        state=LoadState.IMPORTING,
    )
    loader.load(conn, converted, checkpoint, fencing_token=fencing_token)

    with conn.cursor() as cur:
        store.set_state(
            cur,
            import_run_id=run_id,
            fencing_token=fencing_token,
            state=LoadState.LOADED.value,
        )
        conn.commit()

    # The run reached LOADED, so it is GENUINELY finished and its
    # staging table can go. `CopyLoader.load` deliberately does not do
    # this - an interrupted run still needs its staging table to
    # resume, and dropping it on exit would turn a recoverable
    # interruption into a lost one. Releasing it HERE, only after the
    # terminal state is committed, keeps both properties.
    #
    # Measured before this call existed: 13 orphaned tables in
    # `sap_staging`, all from provisioning runs, since neither this
    # chain nor `demonstrate.py` released one. The project has hit this
    # leak twice already (57 and 11 orphans), and each time the symptom
    # appeared somewhere else - an unrelated conformance count inflating.
    # Dropped through the loader's own `finish`, never a rebuilt
    # literal: `staging_table` truncates to 63 characters, so a
    # hand-rebuilt name cleans up nothing.
    with conn.cursor() as cur:
        loader.finish(cur)
        conn.commit()

    # `records_discovered` is the ENGINE's count of logical records it
    # was presented with. The parser's own `source_records` is asserted
    # equal to it rather than returned in its place: if the two ever
    # disagree, records were lost between parsing and planning, and
    # that must surface here instead of being averaged away.
    if loader.stats.records_discovered != source_records:
        raise RuntimeError(
            f"the parser produced {source_records} logical records but "
            f"the loader was presented with "
            f"{loader.stats.records_discovered}: records went missing "
            f"between parsing and loading, which must never be "
            f"silently reconciled"
        )
    return ChainResult(
        source_records=loader.stats.records_discovered,
        records_copied=loader.stats.records_copied,
        records_rejected=loader.stats.records_rejected_row_level,
        field_quarantine_occurrences=(
            loader.stats.field_quarantine_occurrences
        ),
        batches_committed=loader.stats.batches_committed,
        fencing_token=fencing_token,
    )
