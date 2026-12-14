"""Extraction-tool provenance, recorded honestly (owner decision §2).

The rule this module exists to enforce
--------------------------------------
    "Do not designate one extraction-tool copy as the authoritative
     version used against SAP without verified execution evidence."

    "The existence of different parser implementations establishes that
     multiple parser versions exist. It does not independently establish
     which exact version produced each delivered file."

That distinction is the whole design. Measured on 2026-12-05: three copies
of the extraction application exist with three different `worker.py` and
three different `export_parser.py`, and `rejoin_tab_overflow` is present in
exactly ONE. That is strong evidence about CAPABILITY and no evidence at
all about EXECUTION - nothing in the workspace records which binary ran on
which day.

So `parser_version` and `execution_evidence` default to UNKNOWN, and
`confidence` can only reach `VERIFIED` when execution evidence is actually
supplied. A provenance record that guesses is worse than one that abstains,
because the guess would later be cited as fact.

The second rule, equally important
-----------------------------------
    "Do not make an unknown extraction-tool version a global import
     blocker if the delivered file itself can be independently verified."

Hence `blocks_import()` returns False for UNKNOWN provenance. Unknown tool
provenance is the NORMAL case here and must not halt the project; what
gates an import is verification of the delivered FILE (Wave C2 layout
verification plus reconciliation), not knowledge of the tool that wrote it.
`ProvenanceRecord.gating_reason()` states that explicitly so the asymmetry
is not mistaken for an oversight.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Final

#: The literal used wherever a value cannot be established. §2: "Use
#: UNKNOWN when the actual executed version cannot be established."
UNKNOWN: Final[str] = "UNKNOWN"


class Confidence(str, Enum):
    """How well a provenance claim is supported.

    `VERIFIED` requires execution evidence - not a plausible match of
    capability to observed output. The KE5Z case is instructive: the
    parser difference explains the 88 rows beautifully and still does not
    prove which copy ran, so it is `SUPPORTED`, never `VERIFIED`.
    """

    #: Execution evidence ties this run to this tool version.
    VERIFIED = "verified"
    #: Capability evidence is consistent with the observed output, but no
    #: execution record exists.
    SUPPORTED = "supported"
    #: A tool family is identifiable; the version is not.
    FAMILY_ONLY = "family_only"
    #: Nothing is established.
    UNKNOWN = "unknown"


class ParserCapability(str, Enum):
    """A capability a parser version either has or lacks.

    Measured from the source of the three copies, so these are facts
    about CODE, which is the only thing the workspace can prove.
    """

    #: Re-joins blank-headed columns SAP inserts when a TAB splits a text
    #: field. Present in `SAP-ECC-Integration` only.
    TAB_OVERFLOW_REJOIN = "tab_overflow_rejoin"
    #: Pads short rows to the header width. Absent in the 104-line parser.
    SHORT_ROW_PADDING = "short_row_padding"
    #: Reads UTF-16/UTF-8-BOM/cp1252/latin-1 in that order.
    MULTI_ENCODING_READ = "multi_encoding_read"


@dataclass(frozen=True)
class ToolCopy:
    """One extraction-tool copy present in the workspace.

    Deliberately NOT called a "version": these are directories someone
    placed here, and their relationship to what executed against SAP is
    exactly what cannot be established.
    """

    directory: str
    worker_lines: int | None = None
    parser_lines: int | None = None
    parser_sha256_prefix: str | None = None
    capabilities: frozenset[ParserCapability] = frozenset()
    note: str = ""

    @property
    def version_identifier(self) -> str:
        """An available identifier, or UNKNOWN.

        No copy carries a version string, a tag or a build number, so the
        identifier is the directory name plus measured shape. That is an
        IDENTIFIER, not a version, and the name says so.
        """
        if self.parser_lines is None:
            return UNKNOWN
        return f"{self.directory}@parser{self.parser_lines}"


#: The copies measured on 2026-12-05. `-main-2` and `-4` additionally
#: carry installed dependency trees (node_modules, a Python venv), which
#: inflate their file counts without adding extraction logic.
#:
#: MEASURED: `export_parser.py` differs in all three copies that have it;
#: `rejoin_tab_overflow` is in `SAP-ECC-Integration` only.
MEASURED_COPIES: Final[tuple[ToolCopy, ...]] = (
    ToolCopy(
        directory="SAP-ECC-Integration",
        worker_lines=2303,
        parser_lines=147,
        parser_sha256_prefix="d5779725a318",
        capabilities=frozenset({
            ParserCapability.TAB_OVERFLOW_REJOIN,
            ParserCapability.SHORT_ROW_PADDING,
            ParserCapability.MULTI_ENCODING_READ,
        }),
        note=(
            "the only copy with the TAB rejoin; also holds data/, "
            "Template/ and secret-bearing backend/.env"
        ),
    ),
    ToolCopy(
        directory="SAP-ECC-Integration-main-2",
        worker_lines=2393,
        parser_lines=148,
        parser_sha256_prefix="51fa005ec050",
        capabilities=frozenset({ParserCapability.MULTI_ENCODING_READ}),
        note="largest worker.py; no TAB rejoin; carries node_modules",
    ),
    ToolCopy(
        directory="SAP-ECC-Integration-3",
        worker_lines=None,
        parser_lines=None,
        parser_sha256_prefix=None,
        capabilities=frozenset(),
        note=(
            "clean checkout: the ONLY copy holding the per-T-Code "
            "extractors (tools/me2k_export/, 17 scripts) but NO "
            "backend/app/sap/export_parser.py"
        ),
    ),
    ToolCopy(
        directory="SAP-ECC-Integration-4",
        worker_lines=2282,
        parser_lines=104,
        parser_sha256_prefix="f594ff0baf5a",
        capabilities=frozenset({ParserCapability.MULTI_ENCODING_READ}),
        note=(
            "the UNFIXED parser: lacks both the TAB rejoin and short-row "
            "padding; carries a Python venv"
        ),
    ),
)


@dataclass
class ProvenanceRecord:
    """Extraction-tool provenance for one delivered dataset or run.

    Carries the ten fields §2 requires. Every one defaults to UNKNOWN
    rather than to a plausible value.
    """

    #: 1. Tool family.
    tool_family: str = "SAP Attachment Hub (PAD + SAP GUI scripting)"
    #: 2. Available version identifier.
    version_identifier: str = UNKNOWN
    #: 3. Script identity.
    script_identity: str = UNKNOWN
    #: 4. Script checksum where useful.
    script_checksum: str | None = None
    #: 5. Extraction run.
    extraction_run: str = UNKNOWN
    #: 6. Parser version where verified.
    parser_version: str = UNKNOWN
    #: 7. Execution evidence.
    execution_evidence: str = UNKNOWN
    #: 8. Known parser capabilities.
    parser_capabilities: frozenset[ParserCapability] = frozenset()
    #: 9. Provenance confidence.
    confidence: Confidence = Confidence.UNKNOWN
    #: 10. Evidence reference.
    evidence_reference: str = UNKNOWN

    notes: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._enforce_confidence()

    def _enforce_confidence(self) -> None:
        """VERIFIED is unreachable without execution evidence.

        The guard is here rather than in a caller because the whole
        failure mode §2 warns about is a confident record written by
        someone who had only capability evidence.
        """
        has_exec = (
            self.execution_evidence not in (UNKNOWN, "", None)
        )
        if self.confidence is Confidence.VERIFIED and not has_exec:
            raise ValueError(
                "confidence=VERIFIED requires execution_evidence. "
                "Matching a parser capability to observed output is "
                "SUPPORTED, not VERIFIED: it shows a version COULD have "
                "produced the file, never that it DID (owner decision "
                "2026-12-05 §2)."
            )

    @property
    def tool_version_known(self) -> bool:
        return self.parser_version != UNKNOWN

    def blocks_import(self) -> bool:
        """Unknown tool provenance NEVER blocks an import.

        §2: "Do not make an unknown extraction-tool version a global
        import blocker if the delivered file itself can be independently
        verified." Unknown is the normal case here, so blocking on it
        would halt every dataset.
        """
        return False

    def gating_reason(self) -> str:
        """What actually gates the import, stated so the asymmetry is
        not read as an oversight."""
        return (
            "Extraction-tool provenance is RECORDED, not gating. What "
            "gates an import is verification of the delivered FILE: its "
            "own header (Wave C2 layout verification), its record counts "
            "and its reconciliation evidence. Tool provenance explains "
            "HOW a file came to look as it does; it is not a substitute "
            "for verifying the file."
        )

    def to_row(self) -> dict[str, Any]:
        return {
            "tool_family": self.tool_family,
            "version_identifier": self.version_identifier,
            "script_identity": self.script_identity,
            "script_checksum": self.script_checksum,
            "extraction_run": self.extraction_run,
            "parser_version": self.parser_version,
            "execution_evidence": self.execution_evidence,
            "parser_capabilities": sorted(
                c.value for c in self.parser_capabilities
            ),
            "confidence": self.confidence.value,
            "evidence_reference": self.evidence_reference,
            "notes": list(self.notes),
        }


def unknown_provenance(
    extraction_run: str = UNKNOWN, *, evidence_reference: str = UNKNOWN
) -> ProvenanceRecord:
    """The honest default for every dataset in this archive.

    Called rather than constructing a record by hand so that "we do not
    know" is the path of least resistance.
    """
    return ProvenanceRecord(
        extraction_run=extraction_run,
        evidence_reference=evidence_reference,
        confidence=Confidence.FAMILY_ONLY,
        notes=[
            "The tool family is identifiable from the archive's structure "
            "and the tool copies present in the workspace. The executed "
            "version is not recorded anywhere in the workspace.",
        ],
    )


def capability_evidence(
    *,
    extraction_run: str,
    observed: str,
    consistent_with: ToolCopy,
    inconsistent_with: tuple[ToolCopy, ...] = (),
    evidence_reference: str = UNKNOWN,
) -> ProvenanceRecord:
    """Record that an observation is CONSISTENT with a copy's capability.

    This is the strongest claim the workspace supports, and it is
    deliberately capped at `SUPPORTED`. The KE5Z case: the corrected
    overlay's content is consistent with a parser having
    TAB_OVERFLOW_REJOIN and the primary's with one lacking it - which
    explains the 88 rows and still does not prove which copy ran.
    """
    notes = [
        f"Observed: {observed}",
        f"Consistent with the capabilities of {consistent_with.directory} "
        f"({', '.join(sorted(c.value for c in consistent_with.capabilities)) or 'none recorded'}).",
    ]
    if inconsistent_with:
        notes.append(
            "Inconsistent with: "
            + ", ".join(c.directory for c in inconsistent_with)
        )
    notes.append(
        "CAPABILITY evidence only. No execution record exists, so the "
        "executed version remains UNKNOWN."
    )
    return ProvenanceRecord(
        version_identifier=consistent_with.version_identifier,
        extraction_run=extraction_run,
        parser_version=UNKNOWN,
        execution_evidence=UNKNOWN,
        parser_capabilities=consistent_with.capabilities,
        confidence=Confidence.SUPPORTED,
        evidence_reference=evidence_reference,
        notes=notes,
    )


def copies_with(capability: ParserCapability) -> tuple[ToolCopy, ...]:
    """Which measured copies have a capability."""
    return tuple(c for c in MEASURED_COPIES if capability in c.capabilities)


def copies_without(capability: ParserCapability) -> tuple[ToolCopy, ...]:
    """Which measured copies lack it, among those with a parser at all."""
    return tuple(
        c for c in MEASURED_COPIES
        if c.parser_lines is not None and capability not in c.capabilities
    )


def script_checksum(path: Path, *, chunk_bytes: int = 1 << 20) -> str:
    """SHA-256 of an extraction script, streamed.

    Reading a tool script is permitted (that is what the copies are for);
    this never writes, and the caller should pass the path through
    `protected_paths.assert_readable` first so a `.env` cannot be hashed
    into a document by accident.
    """
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(chunk_bytes):
            digest.update(chunk)
    return digest.hexdigest()
