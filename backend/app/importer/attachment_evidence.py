"""Import the archive's attachment EVIDENCE into `financial_accounting` (revision 0035).

Owner approval 2026-12-06 of
`docs/reports/attachment-evidence-and-import-plan-2026-12-06.md`:

1. import the evidence for the published FI datasets;
2. accept the run log as the basis for "none found" - and say so;
3. never merge "recorded, not delivered" into "with attachment".

What is read, all READ-ONLY under `Data/`:

* FBL3N_1885 - `Attachment_Mapping.csv` (one row per attachment the
  archive records), the files under `attachments/`, and the `Warnings`
  sheet of `Reconciliation.xlsx` (the extraction run log).
* FBL5N_1885 - `attachment_audit.csv` (a read of SAP's link tables) and
  the export whose documents that audit checked.
* FBL1N_6400 - nothing was delivered. This module writes NO row for it:
  "nobody looked" must never be stored as "looked and found nothing".

Every rule below was measured before it was written, and each one
REFUSES rather than guesses when the evidence does not match it:

* the run log's final-pass failures must reconcile, run by run, to the
  run's own `Finished: ... N error(s)` line - otherwise the "unknown" set
  cannot be trusted and nothing is imported;
* a delivered file is re-hashed at import time - the CSV's checksum is a
  claim about the file, not proof of it;
* the evidence must cover EVERY published document, no more and no less.
"""
from __future__ import annotations

import csv
import hashlib
import re
import uuid
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Final

#: Recorded on every row, so evidence imported under a later rule set is
#: distinguishable from this one.
EVIDENCE_VERSION: Final = "attachment-evidence-v1"
WORKER_ID: Final = "attachment-evidence-importer"


class AttachmentState(str, Enum):
    FILE_AVAILABLE = "FILE_AVAILABLE"
    #: SAP lists the attachment; its content repository never delivered
    #: the bytes. NEITHER "with" NOR "without" - never merged with either.
    NOT_DELIVERED = "NOT_DELIVERED"
    NONE_FOUND = "NONE_FOUND"
    UNKNOWN = "UNKNOWN"


class EvidenceBasis(str, Enum):
    ATTACHMENT_MAPPING = "ATTACHMENT_MAPPING"
    RUN_LOG = "RUN_LOG"
    LINK_AUDIT = "LINK_AUDIT"


class EvidenceScope(str, Enum):
    #: FB03's Services-for-Object list: GOS and ArchiveLink, NOT DMS.
    FB03_ATTACHMENT_LIST = "FB03_ATTACHMENT_LIST"
    GOS_ARCHIVELINK_DMS = "GOS_ARCHIVELINK_DMS"


class EvidenceRefused(RuntimeError):
    """The evidence does not support an import. Nothing was written."""


#: (company code, accounting document number as stored, fiscal year).
DocumentKey = tuple[str, str, int]


# --------------------------------------------------------------------------
# FBL3N: the attachment mapping
# --------------------------------------------------------------------------

MAPPING_HEADER: Final = (
    "Company Code", "Document Number", "Fiscal Year",
    "Line items (BUZEI) of this document", "Attachment title", "Type",
    "Created on (SAP)", "Created by", "Size (bytes)", "SHA-256", "File",
    "Status", "SAP message",
)
STATUS_DOWNLOADED: Final = "downloaded"
STATUS_NOT_DELIVERED: Final = "exists in SAP - NOT delivered by SAP"
_SLASH_DATE = re.compile(r"^(\d{2})/(\d{2})/(\d{4})$")


@dataclass(frozen=True)
class MappingRow:
    source_record_number: int
    key: DocumentKey
    line_item_numbers: str
    title: str
    attachment_type: str
    created_date: date | None
    created_by: str
    size_bytes: int | None
    sha256: str | None
    relative_path: str | None
    available: bool
    sap_message: str


def _month_first(raw: str, record: int) -> date | None:
    value = raw.strip()
    if not value:
        return None
    m = _SLASH_DATE.match(value)
    if m is None:
        raise EvidenceRefused(
            f"record {record}: 'Created on (SAP)' {value!r} is not the "
            f"measured NN/NN/YYYY form"
        )
    return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))


def read_mapping(path: Path) -> list[MappingRow]:
    """Every row of `Attachment_Mapping.csv`, typed.

    The slash date is read MONTH-FIRST only after proving it over the
    whole file: a day-first misread is silent for days 1-12, so the
    proof is that no first field exceeds 12 (the project's measured rule
    for slash dates, applied to this file rather than assumed for it).
    """
    with path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh)
        header = tuple(next(reader))
        if header != MAPPING_HEADER:
            raise EvidenceRefused(
                f"{path.name}: header {header!r} is not the measured "
                f"layout; the delivered file is the authority on itself, "
                f"so this refuses rather than mapping by position"
            )
        raw_rows = list(reader)

    firsts = [
        int(m.group(1))
        for r in raw_rows
        if (m := _SLASH_DATE.match(r[6].strip())) is not None
    ]
    if any(f > 12 for f in firsts):
        raise EvidenceRefused(
            f"{path.name}: a 'Created on (SAP)' first field exceeds 12, so "
            f"the dates are not month-first and cannot be read as such"
        )

    rows: list[MappingRow] = []
    for number, r in enumerate(raw_rows, start=1):
        if len(r) != len(MAPPING_HEADER):
            raise EvidenceRefused(
                f"{path.name} record {number}: {len(r)} fields, expected "
                f"{len(MAPPING_HEADER)}"
            )
        status = r[11].strip()
        if status not in (STATUS_DOWNLOADED, STATUS_NOT_DELIVERED):
            raise EvidenceRefused(
                f"{path.name} record {number}: unmeasured status {status!r}"
            )
        available = status == STATUS_DOWNLOADED
        size = r[8].strip().replace(",", "")
        sha = r[9].strip().lower()
        file_ = r[10].strip()
        if available and not (size and sha and file_):
            raise EvidenceRefused(
                f"{path.name} record {number}: 'downloaded' without a "
                f"size, SHA-256 and file - availability needs all three"
            )
        if not available and file_:
            raise EvidenceRefused(
                f"{path.name} record {number}: 'NOT delivered' yet names "
                f"a file"
            )
        rows.append(MappingRow(
            source_record_number=number,
            key=(r[0].strip(), r[1].strip(), int(r[2])),
            line_item_numbers=r[3].strip(),
            title=r[4].strip(),
            attachment_type=r[5].strip(),
            created_date=_month_first(r[6], number),
            created_by=r[7].strip(),
            size_bytes=int(size) if size else None,
            sha256=sha or None,
            relative_path=(
                PurePosixPath(*PureWindowsPath(file_).parts).as_posix()
                if file_ else None
            ),
            available=available,
            sap_message=r[12].strip(),
        ))
    return rows


def _sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_files(rows: Iterable[MappingRow], dataset_dir: Path) -> int:
    """Re-verify every delivered file: inside the dataset, present, and
    byte-identical to its recorded SHA-256 and size. Returns the count.

    Any failure refuses the whole import and names every failing record:
    a file that is missing or altered is not "available", and the
    database CHECK `document_attachment_available_is_proven` would hold
    the flag to a checksum nobody re-measured.
    """
    root = dataset_dir.resolve()
    problems: list[str] = []
    verified = 0
    for row in rows:
        if not row.available:
            continue
        if row.relative_path is None:
            # read_mapping guarantees a path for an available file; refused
            # explicitly rather than asserted, because `python -O` strips an
            # assert and the record would then fail without being named.
            problems.append(f"record {row.source_record_number}: available but no path")
            continue
        target = (root / row.relative_path).resolve()
        if root not in target.parents:
            problems.append(f"record {row.source_record_number}: path leaves the dataset")
            continue
        if not target.is_file():
            problems.append(f"record {row.source_record_number}: file missing")
            continue
        if target.stat().st_size != row.size_bytes:
            problems.append(f"record {row.source_record_number}: size differs")
            continue
        if _sha256_of(target) != row.sha256:
            problems.append(f"record {row.source_record_number}: SHA-256 differs")
            continue
        verified += 1
    if problems:
        raise EvidenceRefused(
            f"{len(problems)} delivered file(s) failed verification: "
            + "; ".join(problems[:20])
        )
    return verified


# --------------------------------------------------------------------------
# FBL3N: the run log
# --------------------------------------------------------------------------

_LOG_KEY = re.compile(r"^\d+_(\d{4})_(\d{10})_(\d{4})")
_FINISHED_ERRORS = re.compile(r"(\d+) error\(s\)")
_REFUSED = re.compile(r"(\d+) whose attachments SAP refused are not opened again")


@dataclass(frozen=True)
class RunReconciliation:
    run: str
    final_pass_documents: int
    not_reopened: int
    reported_errors: int

    @property
    def reconciles(self) -> bool:
        return self.final_pass_documents + self.not_reopened == self.reported_errors


@dataclass(frozen=True)
class FinalPass:
    failures: frozenset[DocumentKey]
    runs: tuple[RunReconciliation, ...]


def final_pass_failures(log: Iterable[Sequence[Any]]) -> FinalPass:
    """Documents still FAILING after each run's last retry.

    `log` rows are the `Warnings` sheet: (run, fiscal-year-from, level,
    message). A run's passes are separated by its `Retry of ...` lines;
    the extraction tool's `retry_failed` re-reads every record whose
    status is `error` or `pending` (sourced from its `main.py`), so a
    document whose LAST pass logged no `error` row was read again and did
    not fail.

    Only `error`-level rows count. A first version also counted `warn`
    rows and reported a document whose final-pass row was only the
    warning *"... - trying again"* - an in-pass retry that then succeeded
    - as unknown. That count was wrong, and the per-run reconciliation
    below is what exposed it: with `error` rows only, every run that logs
    a `Finished` line reconciles exactly. A run that does not reconcile
    refuses the import, because an unreconciled failure set cannot say
    which documents are unknown.
    """
    by_run: dict[str, list[Sequence[Any]]] = {}
    for row in log:
        by_run.setdefault(str(row[0]), []).append(row)

    failures: set[DocumentKey] = set()
    runs: list[RunReconciliation] = []
    for run, rows in by_run.items():
        current: list[Sequence[Any]] = []
        passes: list[tuple[list[Sequence[Any]], str]] = []
        for row in rows:
            message = str(row[3] or "")
            if message.startswith(("Retry of", "Finished")):
                passes.append((current, message))
                current = []
            else:
                current.append(row)
        finished = [i for i, (_, m) in enumerate(passes) if m.startswith("Finished")]
        if not finished:
            # Logged without a `Finished` line in this sheet (runs 159 and
            # 175 measured): the `Runs` sheet records both as done with 0
            # errors. The caller checks that against `run_errors`.
            continue
        last = finished[-1]
        final_docs: set[DocumentKey] = set()
        for row in passes[last][0]:
            match = _LOG_KEY.match(str(row[3] or ""))
            if match and str(row[2]) == "error":
                final_docs.add((match.group(1), match.group(2), int(match.group(3))))
        refused = 0
        retries = [m for _, m in passes[:last] if m.startswith("Retry of")]
        if retries and (r := _REFUSED.search(retries[-1])):
            refused = int(r.group(1))
        reported = _FINISHED_ERRORS.search(passes[last][1])
        reconciliation = RunReconciliation(
            run=run,
            final_pass_documents=len(final_docs),
            not_reopened=refused,
            reported_errors=int(reported.group(1)) if reported else -1,
        )
        if not reconciliation.reconciles:
            raise EvidenceRefused(
                f"run {run}: {reconciliation.final_pass_documents} final-pass "
                f"failures + {refused} not reopened != "
                f"{reconciliation.reported_errors} reported errors; the "
                f"unknown set cannot be established"
            )
        runs.append(reconciliation)
        failures |= final_docs
    return FinalPass(frozenset(failures), tuple(runs))


def read_log(xlsx: Path, sheet: str = "Warnings") -> list[tuple[Any, ...]]:
    from openpyxl import load_workbook

    workbook = load_workbook(xlsx, read_only=True)
    try:
        rows = list(workbook[sheet].iter_rows(values_only=True))
    finally:
        workbook.close()
    return [tuple(r) for r in rows[1:]]


def run_errors(xlsx: Path) -> dict[str, int]:
    """`Runs` sheet: the error count each run reported, by run."""
    rows = read_log(xlsx, sheet="Runs")
    return {str(r[0]): int(r[6] or 0) for r in rows}


# --------------------------------------------------------------------------
# Classification
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class DocumentVerdict:
    key: DocumentKey
    state: AttachmentState
    basis: EvidenceBasis
    scope: EvidenceScope
    attachment_count: int | None


def classify_fbl3n(
    published: set[DocumentKey],
    mapping: Sequence[MappingRow],
    unresolved: frozenset[DocumentKey],
) -> dict[DocumentKey, DocumentVerdict]:
    """One verdict per published FBL3N document.

    A mapping row for a document outside the published set REFUSES the
    import (measured: 0 such rows). Dropping it would silently discard
    evidence; attaching it to nothing would store a claim about a record
    no user can retrieve.
    """
    outside = sorted({r.key for r in mapping} - published)
    if outside:
        raise EvidenceRefused(
            f"{len(outside)} mapped document(s) are not in the published "
            f"dataset, e.g. {outside[:5]}"
        )
    by_document: dict[DocumentKey, list[MappingRow]] = {}
    for row in mapping:
        by_document.setdefault(row.key, []).append(row)

    scope = EvidenceScope.FB03_ATTACHMENT_LIST
    verdicts: dict[DocumentKey, DocumentVerdict] = {}
    for key in published:
        rows = by_document.get(key)
        if rows:
            # A document with ANY delivered file is FILE_AVAILABLE; its
            # undelivered siblings (measured: none) stay visible as
            # NOT_DELIVERED rows in `document_attachment`.
            state = (
                AttachmentState.FILE_AVAILABLE
                if any(r.available for r in rows)
                else AttachmentState.NOT_DELIVERED
            )
            verdicts[key] = DocumentVerdict(
                key, state, EvidenceBasis.ATTACHMENT_MAPPING, scope, len(rows)
            )
        elif key in unresolved:
            verdicts[key] = DocumentVerdict(
                key, AttachmentState.UNKNOWN, EvidenceBasis.RUN_LOG, scope, None
            )
        else:
            verdicts[key] = DocumentVerdict(
                key, AttachmentState.NONE_FOUND, EvidenceBasis.RUN_LOG, scope, 0
            )
    return verdicts


AUDIT_HEADER: Final = (
    "Object", "Object key (in the export)", "Source", "SAP object type",
    "SAP object id", "Relation / document type", "SAP document id",
    "Already downloaded",
)


def _unpadded(value: str) -> str:
    return value.strip().lstrip("0")


def classify_fbl5n(
    published: set[DocumentKey],
    audit_csv: Path,
    audited_export: Path,
) -> dict[DocumentKey, DocumentVerdict]:
    """`NONE_FOUND` / `LINK_AUDIT` for every published FBL5N document.

    Refuses unless (1) the audit found NO link at all - a linked document
    would need per-link classification this module does not perform -
    and (2) the export the audit read covers every published document
    number. Measured 2026-12-06: the audit read the export now under
    `_superseded_20261129/`, which holds the same 720 numbers as the
    753 published keys; the audit matched by company + number in ANY
    fiscal year, so "no link" applies to every key sharing a number.
    """
    with audit_csv.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh)
        header = tuple(next(reader))
        links = [r for r in reader if any(cell.strip() for cell in r)]
    if header != AUDIT_HEADER:
        raise EvidenceRefused(f"{audit_csv.name}: unmeasured header {header!r}")
    if links:
        raise EvidenceRefused(
            f"{audit_csv.name} records {len(links)} link(s); classifying "
            f"linked documents is not implemented, so nothing is imported"
        )

    audited: set[str] = set()
    with audited_export.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh)
        head = next(reader)
        column = head.index("Document Number")
        for r in reader:
            if r[column].strip():
                audited.add(_unpadded(r[column]))
    uncovered = sorted(k for k in published if _unpadded(k[1]) not in audited)
    if uncovered:
        raise EvidenceRefused(
            f"{len(uncovered)} published document(s) were not in the "
            f"audited export, e.g. {uncovered[:5]}"
        )
    scope = EvidenceScope.GOS_ARCHIVELINK_DMS
    return {
        key: DocumentVerdict(
            key, AttachmentState.NONE_FOUND, EvidenceBasis.LINK_AUDIT, scope, 0
        )
        for key in published
    }


# --------------------------------------------------------------------------
# FBL1N: per-document manifest directories
# --------------------------------------------------------------------------

#: FBL1N_1885's evidence is NOT one delivered file. It is one directory
#: per document, each carrying `_status.tsv` and `_files.tsv` written by
#: the extraction tool, in UTF-16.
#:
#: Measured 2026-12-07 over all 12,287 directories:
#:
#:   DONE           10,037      ARCHIVE_ERROR   2,237
#:   NONE               11      PARTIAL             2
#:
#: and the FI_ directories number **9,156 - exactly the published
#: document count, with zero unmatched on either side**. Every published
#: document was checked for attachments, which is what licenses a
#: NONE_FOUND verdict rather than an UNKNOWN one.
#:
#: The 3,131 `INV_` directories are a DIFFERENT SAP object (invoices)
#: and are not line-item evidence; they are ignored here, never merged.
_FBL1N_DIR = re.compile(r"^FI_(?P<company>\d+)_(?P<year>\d{4})_(?P<doc>\w+)$")

#: `_status.tsv` status values, measured. `ARCHIVE_ERROR` is the Q5/D2
#: blocker: SAP LISTS the attachment and its content repository refused
#: to deliver the bytes - neither "has an attachment" nor "has none".
_STATUS_DONE: Final = "DONE"
_STATUS_ARCHIVE_ERROR: Final = "ARCHIVE_ERROR"
_STATUS_NONE: Final = "NONE"
_STATUS_PARTIAL: Final = "PARTIAL"

#: `_files.tsv` header, measured. An unmeasured header REFUSES.
_FILES_HEADER: Final = (
    "seq", "title", "type", "creator", "created_on", "file", "result",
    "message",
)
_DOT_DATE = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")


def _read_utf16_tsv(path: Path) -> list[list[str]]:
    """Read one of the extraction tool's manifests.

    They are UTF-16 with a BOM. `utf-16` honours the BOM; a file written
    without one would decode as mojibake rather than raise, so the
    callers validate the HEADER they get rather than trusting the decode.
    """
    try:
        text = path.read_text(encoding="utf-16")
    except (UnicodeError, ValueError) as exc:
        raise EvidenceRefused(f"{path}: not readable as UTF-16 ({exc})") from exc
    return [line.split("\t") for line in text.splitlines() if line.strip()]


def _day_first(raw: str) -> date | None:
    """`DD.MM.YYYY` as the manifests write it.

    Day-first is NOT assumed: the form is dot-separated here, where the
    FBL3N mapping is slash-separated and month-first. Reading one as the
    other is silent for days 1-12, so each reader states its own form.
    """
    m = _DOT_DATE.match(raw.strip())
    if m is None:
        return None
    day, month, year = (int(g) for g in m.groups())
    try:
        return date(year, month, day)
    except ValueError:
        return None


def read_manifests(
    attachments_dir: Path, company_code: str,
) -> tuple[dict[DocumentKey, str], list[MappingRow]]:
    """Every FI document's status, and one row per delivered file.

    Returns `(status by key, file rows)`. A directory whose status is
    unmeasured REFUSES the import: an unrecognised state silently
    classified would become a statement about the archive that nobody
    measured.
    """
    if not attachments_dir.is_dir():
        raise EvidenceRefused(f"{attachments_dir} is not a directory")

    statuses: dict[DocumentKey, str] = {}
    rows: list[MappingRow] = []
    record = 0
    for entry in sorted(attachments_dir.iterdir()):
        if not entry.is_dir():
            continue
        match = _FBL1N_DIR.match(entry.name)
        if match is None:
            # `INV_*` and anything else: a different SAP object, not
            # line-item evidence. Skipped deliberately, never merged.
            continue
        key: DocumentKey = (
            match.group("company"), match.group("doc"), int(match.group("year")),
        )
        status_file = entry / "_status.tsv"
        if not status_file.is_file():
            raise EvidenceRefused(f"{entry.name}: no _status.tsv, so its state is unknown")
        status = ""
        for line in _read_utf16_tsv(status_file):
            if line and line[0].strip() == "status" and len(line) > 1:
                status = line[1].strip()
        if status not in (
            _STATUS_DONE, _STATUS_ARCHIVE_ERROR, _STATUS_NONE, _STATUS_PARTIAL,
        ):
            raise EvidenceRefused(
                f"{entry.name}: unmeasured status {status!r}; nothing is "
                f"imported, because an unrecognised state must not be "
                f"classified as any of the four"
            )
        statuses[key] = status

        files_file = entry / "_files.tsv"
        if not files_file.is_file():
            continue
        lines = _read_utf16_tsv(files_file)
        if not lines:
            continue
        header = tuple(c.strip() for c in lines[0])
        if header != _FILES_HEADER:
            raise EvidenceRefused(
                f"{entry.name}/_files.tsv: unmeasured header {header!r}"
            )
        for cells in lines[1:]:
            padded = [*cells, *([""] * (len(_FILES_HEADER) - len(cells)))]
            _seq, title, kind, creator, created, filename, result, message = (
                c.strip() for c in padded[: len(_FILES_HEADER)]
            )
            record += 1
            delivered = bool(filename) and (entry / filename).is_file()
            size = (entry / filename).stat().st_size if delivered else None
            rows.append(
                MappingRow(
                    source_record_number=record,
                    key=key,
                    line_item_numbers="",
                    title=title,
                    attachment_type=kind,
                    created_date=_day_first(created),
                    created_by=creator,
                    size_bytes=size,
                    sha256=_sha256_of(entry / filename) if delivered else None,
                    relative_path=(
                        f"{attachments_dir.name}/{entry.name}/{filename}"
                        if delivered else None
                    ),
                    available=delivered,
                    sap_message=message or result,
                )
            )
    del company_code
    return statuses, rows


def classify_fbl1n(
    published: set[DocumentKey],
    statuses: dict[DocumentKey, str],
    rows: Sequence[MappingRow],
) -> dict[DocumentKey, DocumentVerdict]:
    """One verdict per published FBL1N document.

    REFUSES unless every published document has a manifest. A published
    document with no manifest was never checked, and recording it as
    `NONE_FOUND` would assert that SAP held no attachment for it -
    a claim nothing measured.
    """
    unchecked = sorted(published - set(statuses))
    if unchecked:
        raise EvidenceRefused(
            f"{len(unchecked)} published document(s) have no attachment "
            f"manifest, so they were never checked, e.g. {unchecked[:5]}"
        )
    by_document: dict[DocumentKey, list[MappingRow]] = {}
    for row in rows:
        by_document.setdefault(row.key, []).append(row)

    scope = EvidenceScope.GOS_ARCHIVELINK_DMS
    verdicts: dict[DocumentKey, DocumentVerdict] = {}
    for key in published:
        status = statuses[key]
        files = by_document.get(key, [])
        if any(r.available for r in files):
            state = AttachmentState.FILE_AVAILABLE
        elif status == _STATUS_ARCHIVE_ERROR:
            # SAP listed it and the content repository refused. Q5/D2.
            state = AttachmentState.NOT_DELIVERED
        elif files:
            # Files were LISTED and none is on disk. Measured 2026-12-07,
            # the two PARTIAL documents are exactly this: every row reads
            # "SAP did not deliver the file (Errors occurred when the
            # function was executed)" - the Q5/D2 cause, stated by the
            # manifest itself. Classifying them UNKNOWN would hide a
            # known refusal behind "we cannot tell", which is a weaker
            # and less true statement than the evidence supports.
            state = AttachmentState.NOT_DELIVERED
        elif status in (_STATUS_DONE, _STATUS_NONE):
            state = AttachmentState.NONE_FOUND
        else:
            # A status outside the measured four cannot reach here
            # (`read_manifests` refuses), so this is PARTIAL with NO
            # listed files - no evidence either way.
            state = AttachmentState.UNKNOWN
        verdicts[key] = DocumentVerdict(
            key, state, EvidenceBasis.RUN_LOG, scope,
            len(files) if files else 0,
        )
    return verdicts


# --------------------------------------------------------------------------
# Database
# --------------------------------------------------------------------------

#: Datasets with delivered evidence, and where it is. FBL1N_6400 is
#: deliberately absent: nothing was delivered for it.
SOURCES: Final[dict[str, dict[str, str]]] = {
    "FBL3N_1885": {
        "directory": "FBL3N_1885",
        "mapping": "FBL3N_1885/Attachment_Mapping.csv",
        "log": "FBL3N_1885/Reconciliation.xlsx",
    },
    "FBL1N_1885": {
        "directory": "FBL1N_1885",
        # One directory per document, not a delivered file. The
        # manifests live under the SECOND extraction run; the first
        # (2009-2010) has no `attachments/` directory at all.
        "manifests": "FBL1N_1885/FBL1N_1885_20100401_20240331/attachments",
    },
    "FBL5N_1885": {
        "directory": "FBL5N_1885",
        "audit": "FBL5N_1885/attachment_audit.csv",
        "audited_export": (
            "FBL5N_1885/_superseded_20261129/FBL5N_1885_Apr2010-Mar2024/"
            "FBL5N_1885_records.csv"
        ),
    },
}


def stored_archive_path(dataset_directory: str, source_relative: str) -> str:
    """The path as the SERVING store holds it, not as the source tree does.

    Two different trees, two different layouts, and conflating them was a
    measured defect (2026-12-07): every FBL1N_1885 attachment answered
    `FILE_001` 404 for a file that was present and hash-verified.

    * The SOURCE tree (`Data/`) nests a delivered attachment under its
      extraction run: `FBL1N_1885/FBL1N_1885_20100401_20240331/
      attachments/<doc>/<file>`. `MappingRow.relative_path` is relative to
      the dataset directory and is what `verify_files` joins against, so
      it must keep the source shape.
    * The SERVING store (`Attachments/`) is flat per T-Code:
      `<T_CODE_DIR>/<doc>/<file>`, with no `attachments/` level and no
      extraction-run level.

    Storing the source shape made the column true of neither tree: it
    dropped the extraction run (so it missed under `Data/`) while keeping
    `attachments/` (so it missed under `Attachments/`). Measured: 288 of
    503 rows resolved nowhere. Revision `0041` corrected the stored rows;
    this function stops a NEW import from writing them back.

    The transform is the store's rule, stated once: drop `attachments/`.
    Measured over all 503 recorded paths -- each held exactly one such
    segment, so this neither under- nor over-matches.
    """
    parts = [dataset_directory, *source_relative.split("/")]
    return "/".join(p for p in parts if p != "attachments")


@dataclass
class EvidenceReport:
    dataset_id: str
    import_run_id: str = ""
    line_item_version_id: str = ""
    published_documents: int = 0
    expected: Counter[str] = field(default_factory=Counter)
    measured: Counter[str] = field(default_factory=Counter)
    attachment_rows: int = 0
    files_verified: int = 0
    runs_reconciled: int = 0

    @property
    def reconciled(self) -> bool:
        return (
            self.expected == self.measured
            and sum(self.measured.values()) == self.published_documents
        )

    def describe(self) -> str:
        states = ", ".join(
            f"{s.value} {self.measured.get(s.value, 0):,}" for s in AttachmentState
        )
        return (
            f"{self.dataset_id}: run {self.import_run_id}, version "
            f"{self.line_item_version_id}\n"
            f"  published documents {self.published_documents:,}; {states}\n"
            f"  attachment rows {self.attachment_rows:,}; files re-verified "
            f"{self.files_verified:,}; log runs reconciled {self.runs_reconciled}\n"
            f"  reconciled: {'YES' if self.reconciled else 'NO'}"
        )


#: The tables published FI line items live in (revision 0061), one per
#: T-Code. An allow-list, because the name is interpolated into SQL.
_LINE_ITEM_TABLES: Final = frozenset({
    "financial_accounting.fbl1n",
    "financial_accounting.fbl3n",
    "financial_accounting.fbl5n",
})


def _business_table(cur: Any, dataset_id: str) -> str:
    """The dataset's own line-item table, from `sap_config.dataset`.

    The FI datasets moved out of `financial_accounting.line_item` into one
    table per T-Code (2026-12-09). Reading the old table would find no
    document of the published version and refuse every import - or, worse,
    match a stale version left behind there.
    """
    cur.execute(
        "SELECT business_table FROM sap_config.dataset WHERE dataset_id = %s",
        (dataset_id,),
    )
    found = cur.fetchone()
    if found is None or found[0] not in _LINE_ITEM_TABLES:
        raise EvidenceRefused(
            f"{dataset_id}: business table {found and found[0]!r} is not one "
            f"of {sorted(_LINE_ITEM_TABLES)}"
        )
    return str(found[0])


def published_documents(
    cur: Any, dataset_id: str
) -> tuple[str, str, str, str, set[DocumentKey]]:
    """(version, t_code, source_system, company, documents) of the PUBLISHED version."""
    cur.execute(
        "SELECT dataset_version_id FROM sap_config.dataset_version "
        "WHERE dataset_id = %s AND state = 'PUBLISHED'",
        (dataset_id,),
    )
    found = cur.fetchone()
    if found is None:
        raise EvidenceRefused(f"{dataset_id} has no published version")
    version = found[0]
    table = _business_table(cur, dataset_id)
    cur.execute(
        "SELECT DISTINCT t_code, source_system, company_code, "  # noqa: S608 - allow-listed
        f"accounting_document_number, fiscal_year FROM {table} "
        "WHERE dataset_version_id = %s",
        (version,),
    )
    rows = cur.fetchall()
    identities = {(r[0], r[1], r[2]) for r in rows}
    if len(identities) != 1:
        raise EvidenceRefused(
            f"{dataset_id} version {version} spans {sorted(identities)}; "
            f"expected exactly one (t_code, source, company)"
        )
    t_code, source_system, company = identities.pop()
    return version, t_code, source_system, company, {
        (r[2], r[3], int(r[4])) for r in rows
    }


_INSERT_STATE: Final = """
INSERT INTO financial_accounting.document_attachment_state (
    t_code, source_system, company_code, accounting_document_number,
    fiscal_year, line_item_version_id, attachment_state, evidence_basis,
    evidence_scope, attachment_count, import_run_id, source_file_id,
    evidence_version
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""

_INSERT_ATTACHMENT: Final = """
INSERT INTO financial_accounting.document_attachment (
    t_code, source_system, company_code, accounting_document_number,
    fiscal_year, line_item_version_id, line_item_numbers, attachment_title,
    attachment_type, attachment_created_date, created_by_user_id,
    availability, size_bytes, content_sha256, archive_relative_path,
    sap_message, import_run_id, source_file_id, evidence_version,
    source_record_number
) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
          %s, %s, %s, %s)
"""


def attachment_parameters(
    mapping: Sequence[MappingRow], *, dataset_directory: str,
    common: tuple[str, str, str], version: str, run_id: str,
    source_file_id: str,
) -> list[tuple[Any, ...]]:
    """One `_INSERT_ATTACHMENT` parameter tuple per mapping row.

    THE ONLY PLACE the stored `archive_relative_path` is computed.
    Measured 2026-12-07: with the path built inline inside
    `import_attachment_evidence`, reverting the insert to write the
    SOURCE-tree path (the defect `0041` corrected) passed all 67
    attachment tests - `stored_archive_path` was tested, its CALL was
    not, and nothing drives the import end to end. Named here so a test
    can assert the value that actually reaches the column.
    """
    return [
        (*common, r.key[1], r.key[2], version, r.line_item_numbers or None,
         r.title, r.attachment_type, r.created_date, r.created_by or None,
         "AVAILABLE" if r.available else "NOT_DELIVERED", r.size_bytes,
         r.sha256,
         r.relative_path
         and stored_archive_path(dataset_directory, r.relative_path),
         r.sap_message or None, run_id, source_file_id, EVIDENCE_VERSION,
         r.source_record_number)
        for r in mapping
    ]


def import_attachment_evidence(
    conn: Any, dataset_id: str, *, data_root: Path, database: str,
    dry_run: bool = False,
) -> EvidenceReport:
    """Classify, claim, write and re-measure - or refuse having written nothing.

    Everything is classified and reconciled IN MEMORY first; the claim
    and every row then land in ONE fenced transaction, and the per-state
    counts are re-measured from the database afterwards. The claim key
    includes the published line-item version, so evidence for a version
    is imported once, and a re-published dataset gets its own import.
    """
    from app.db.migration_safety import PROTECTED_DATABASES
    from app.importer.claims import ClaimStore, current_token
    from app.importer.identity import SourceVersion
    from app.importer.loading import LoadState

    if database in PROTECTED_DATABASES:
        raise EvidenceRefused(f"refusing to write to protected database {database!r}")
    source = SOURCES.get(dataset_id)
    if source is None:
        raise EvidenceRefused(
            f"no attachment evidence was delivered for {dataset_id}; "
            f"nothing is written, because no row means no evidence"
        )

    report = EvidenceReport(dataset_id=dataset_id)
    with conn.cursor() as cur:
        version, t_code, source_system, company, published = published_documents(
            cur, dataset_id
        )
    conn.rollback()
    report.line_item_version_id = version
    report.published_documents = len(published)

    mapping: list[MappingRow] = []
    if dataset_id == "FBL3N_1885":
        evidence_files = [data_root / source["mapping"], data_root / source["log"]]
        mapping = read_mapping(data_root / source["mapping"])
        report.files_verified = verify_files(mapping, data_root / source["directory"])
        log = data_root / source["log"]
        final = final_pass_failures(read_log(log))
        reconciled_runs = {r.run for r in final.runs}
        # Every run the `Runs` sheet reports WITH errors must have had its
        # final pass reconciled above; otherwise some failures are not in
        # the unknown set and their documents would read "none found".
        unreconciled = {
            run: n for run, n in run_errors(log).items()
            if n and run not in reconciled_runs
        }
        if unreconciled:
            raise EvidenceRefused(
                f"runs {sorted(unreconciled)} report errors that the log "
                f"does not reconcile, so their documents' state is unknown"
            )
        report.runs_reconciled = len(final.runs)
        verdicts = classify_fbl3n(published, mapping, final.failures)
    elif dataset_id == "FBL1N_1885":
        manifests = data_root / source["manifests"]
        statuses, mapping = read_manifests(manifests, company)
        # `read_manifests` opens and hashes every delivered file, so
        # this counts what it actually read, not what it was told.
        report.files_verified = sum(1 for r in mapping if r.available)
        verdicts = classify_fbl1n(published, statuses, mapping)
        evidence_files = []
    else:
        evidence_files = [
            data_root / source["audit"], data_root / source["audited_export"]
        ]
        verdicts = classify_fbl5n(
            published, data_root / source["audit"], data_root / source["audited_export"]
        )

    if set(verdicts) != published:
        raise EvidenceRefused(
            f"{dataset_id}: {len(verdicts)} verdicts for "
            f"{len(published)} published documents"
        )
    report.expected = Counter(v.state.value for v in verdicts.values())
    if dry_run:
        # Classified and reconciled in memory; nothing claimed or written.
        return report

    if evidence_files:
        bundle = hashlib.sha256(
            "\x1f".join(_sha256_of(p) for p in evidence_files).encode()
        ).hexdigest()
        with evidence_files[0].open(encoding="utf-8-sig", newline="") as fh:
            layout = hashlib.sha256(
                "\x1f".join(next(csv.reader(fh))).encode()
            ).hexdigest()
        claim_path = evidence_files[0].relative_to(data_root).as_posix()
    else:
        # A DIRECTORY TREE, not a delivered file, so there is no single
        # artefact to hash. The identity is every classified document
        # status plus every delivered file's own sha256: re-running
        # against CHANGED evidence is refused by the claim exactly as a
        # changed file would be, and a re-run against identical evidence
        # is recognised as the replay it is.
        bundle = hashlib.sha256(
            "\x1f".join(
                f"{k[0]}|{k[1]}|{k[2]}|{s}"
                for k, s in sorted(statuses.items())
            ).encode()
            + b"\x1e"
            + "\x1f".join(
                r.sha256 or ""
                for r in sorted(
                    mapping, key=lambda r: (r.key, r.source_record_number)
                )
            ).encode()
        ).hexdigest()
        layout = hashlib.sha256(
            "\x1f".join(_FILES_HEADER).encode()
        ).hexdigest()
        claim_path = Path(source["manifests"]).as_posix()
    run_id = "ATT" + uuid.uuid4().hex[:10].upper()
    source_file_id = f"sf-{bundle[:16]}"
    claim_version = SourceVersion(
        dataset_id=dataset_id,
        extraction_run=f"attachments:{version}",
        relative_path=claim_path,
        content_sha256=bundle,
        mapping_version=EVIDENCE_VERSION,
        layout_fingerprint=layout,
    )
    store = ClaimStore()
    common = (t_code, source_system, company)
    with conn.cursor() as cur:
        store.claim(cur, claim_version, import_run_id=run_id, worker_id=WORKER_ID)
        token = current_token(cur, run_id)
        store.declare_token(cur, fencing_token=token)
        cur.executemany(_INSERT_STATE, [
            (*common, v.key[1], v.key[2], version, v.state.value, v.basis.value,
             v.scope.value, v.attachment_count, run_id, source_file_id,
             EVIDENCE_VERSION)
            for v in sorted(verdicts.values(), key=lambda v: v.key)
        ])
        cur.executemany(_INSERT_ATTACHMENT, attachment_parameters(
            mapping, dataset_directory=source["directory"], common=common,
            version=version, run_id=run_id, source_file_id=source_file_id,
        ))
        store.advance(
            cur, import_run_id=run_id, fencing_token=token,
            records=len(verdicts) + len(mapping),
        )
        store.set_state(
            cur, import_run_id=run_id, fencing_token=token,
            state=LoadState.LOADED.value,
        )
        store.acknowledge(cur, import_run_id=run_id, fencing_token=token)
    conn.commit()
    report.import_run_id = run_id

    # Re-measured from the database, scoped to THIS run - a count over
    # the whole table would include any other run's rows.
    with conn.cursor() as cur:
        cur.execute(
            "SELECT attachment_state, count(*) FROM "
            "financial_accounting.document_attachment_state WHERE import_run_id = %s "
            "GROUP BY 1",
            (run_id,),
        )
        report.measured = Counter({r[0]: int(r[1]) for r in cur.fetchall()})
        cur.execute(
            "SELECT count(*) FROM financial_accounting.document_attachment "
            "WHERE import_run_id = %s",
            (run_id,),
        )
        report.attachment_rows = int(cur.fetchone()[0])
    conn.rollback()
    return report
