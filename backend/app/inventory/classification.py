"""File classification for the source archive (Wave B2).

Owner instruction 2026-12-05 Wave B2 names fifteen classes and one rule
that shapes the whole module:

    "Unknown files must remain unclassified until verified."
    "Do not import every CSV or Excel file automatically."

So classification is deliberately CONSERVATIVE. A `.csv` is not
transaction data because it is a `.csv` - `columns.csv`, a reconciliation
export and a 2 GB line-item extract are all `.csv`. Guessing wrong in the
permissive direction would feed a mapping file into a fact table; guessing
wrong in the cautious direction leaves a file for a human to look at.
Only one of those is recoverable, so every rule below must EARN its
classification from evidence in the name or the path, and anything else
lands in `UNKNOWN`.

WHAT THIS MODULE DOES NOT DO

It does not read file CONTENT. Classification here is from path, name and
extension only, which is what makes a 312 GB inventory affordable.
Content-based confirmation (header discovery, layout fingerprinting) is
Wave C2's job and runs only on files a human has approved for import.
A classification from this module is therefore a *candidate*, never an
authorisation to import.
"""
from __future__ import annotations

import re
from enum import Enum
from typing import Final


class FileClass(str, Enum):
    """The fifteen classes named in Wave B2, plus the honest default."""

    TRANSACTION_DATA = "transaction_data"
    MASTER_DATA = "master_data"
    REFERENCE_DATA = "reference_data"
    COLUMN_DEFINITIONS = "column_definitions"
    EXCEL_MAPPING = "excel_mapping"
    EXTRACTION_REPORT = "extraction_report"
    RECONCILIATION_REPORT = "reconciliation_report"
    ATTACHMENT_MAPPING = "attachment_mapping"
    PHYSICAL_ATTACHMENT = "physical_attachment"
    ERROR_LOG = "error_log"
    TEMPORARY = "temporary"
    PARTIAL_DOWNLOAD = "partial_download"
    SUPERSEDED_EXTRACT = "superseded_extract"
    DUPLICATE_FILE = "duplicate_file"
    #: The default. Not a failure - an instruction to look.
    UNKNOWN = "unknown"


#: Only these classes may ever be considered for import, and even then
#: only after Wave C2 layout verification and owner approval. Named as a
#: set so the import engine can assert against it rather than re-deciding.
IMPORTABLE_CLASSES: Final[frozenset[FileClass]] = frozenset({
    FileClass.TRANSACTION_DATA,
    FileClass.MASTER_DATA,
    FileClass.REFERENCE_DATA,
})

#: Extensions that are definitely not tabular business data.
_ATTACHMENT_EXT: Final[frozenset[str]] = frozenset({
    ".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".gif", ".bmp",
    ".doc", ".docx", ".msg", ".eml", ".zip", ".rar", ".7z", ".xml",
    ".htm", ".html", ".rtf", ".ppt", ".pptx",
})

_TABULAR_EXT: Final[frozenset[str]] = frozenset({
    ".csv", ".txt", ".tsv", ".xlsx", ".xls", ".xlsm",
})

#: Measured 2026-12-05: the archive contains 4 `.exe` and 13 `.vbs`
#: files. Almost certainly the extraction tooling that produced the
#: export, but an executable inside a read-only data archive is worth
#: surfacing explicitly rather than lumping in with unclassified data.
_EXECUTABLE_EXT: Final[frozenset[str]] = frozenset({
    ".exe", ".vbs", ".bat", ".cmd", ".ps1", ".sh", ".dll", ".com",
    ".scr", ".jar",
})

#: Partial-download and temp markers. Checked before anything else: a
#: `.crdownload` of a CSV is not a CSV yet, and treating it as one is how
#: a truncated file becomes a short import.
_PARTIAL_SUFFIX: Final[tuple[str, ...]] = (
    ".crdownload", ".part", ".partial", ".download", ".tmp", ".temp",
    ".filepart", ".!ut",
    # MEASURED 2026-12-05: the archive contains
    # `VA05_6400/_sap_raw/VBAP_VBELN-00220X.json.truncated`, 223 MiB.
    # The first classification pass called it UNKNOWN, which would have
    # left a visibly incomplete capture looking like a candidate for
    # inspection rather than a known-bad transfer.
    ".truncated", ".incomplete", ".aborted",
)
_TEMP_PREFIX: Final[tuple[str, ...]] = ("~$", ".~", "~")

#: Path segments that mark a whole subtree. Measured from the real
#: archive: FBL1N_1885 has `deliverables/` and `work/`, and KE5Z_6400 has
#: `deliverables_corrected/` which REPLACES the primary file (ADR-024).
_SUPERSEDED_SEGMENTS: Final[tuple[str, ...]] = (
    "superseded", "old", "obsolete", "backup", "bak", "archive_old",
    "previous", "_old", "do not use", "donotuse", "duplicate",
    # MEASURED 2026-12-05 in the real archive.
    "attachments_quarantine_swapped",   # 324 files, 1.43 GiB
    "quarantine",
)

#: Suffixes that mark a file as a pre-correction copy. Measured: four
#: `.before_redo` files exist in the archive. A pre-redo copy sitting
#: beside its redone successor is exactly the "same filename, different
#: content" trap Wave B4 warns about.
_SUPERSEDED_SUFFIX: Final[tuple[str, ...]] = (
    ".before_redo", ".before", ".orig", ".prev", ".superseded",
)

_NAME_RULES: Final[tuple[tuple[re.Pattern[str], FileClass], ...] ] = (
    # --- column definitions and mappings (checked FIRST) --------------
    # These are the files most dangerous to misclassify as data: they
    # look tabular and describe the extract rather than containing it.
    (re.compile(r"^columns?\b|\bcolumns?\.(csv|tsv|txt|xlsx?)$", re.I),
     FileClass.COLUMN_DEFINITIONS),
    (re.compile(r"column[_\s-]*names?|field[_\s-]*names?|"
                r"layout|header", re.I),
     FileClass.COLUMN_DEFINITIONS),
    # `\b` does NOT match between `g` and `_` - both are word characters -
    # so `\bmapping\b` missed `mapping_6400.xlsx` and `x_mapping.xlsx`.
    # Found by a test, and it would have filed real mapping files as
    # UNKNOWN. The boundary here is "start/end, or a non-alphanumeric".
    (re.compile(r"(?:^|[^a-z0-9])(mapping|map|dictionary|glossary)"
                r"(?:[^a-z0-9]|$)", re.I),
     FileClass.EXCEL_MAPPING),
    # --- reports -------------------------------------------------------
    (re.compile(r"reconcil|\bcontrol[_\s-]*total|\btie[_\s-]*out", re.I),
     FileClass.RECONCILIATION_REPORT),
    (re.compile(r"\bsummary\b|\bextraction[_\s-]*report|\brun[_\s-]*log|"
                r"\bstatus[_\s-]*report|\bjob[_\s-]*report", re.I),
     FileClass.EXTRACTION_REPORT),
    (re.compile(r"\berror|\bfail|\bexception|\breject|\bissue", re.I),
     FileClass.ERROR_LOG),
    # --- attachments ---------------------------------------------------
    (re.compile(r"attach|archivelink|\bdms\b|\bscan", re.I),
     FileClass.ATTACHMENT_MAPPING),
    # --- master / reference --------------------------------------------
    # Only where the name says so. A T-Code's own extract is transaction
    # data by default, and master data arrives in named master extracts.
    (re.compile(r"\bmaster\b|\bvendor[_\s-]*list|\bcustomer[_\s-]*list|"
                r"\bmaterial[_\s-]*master|\bcost[_\s-]*cent(er|re)[_\s-]*list",
                re.I),
     FileClass.MASTER_DATA),
    (re.compile(r"\breference\b|\blookup\b|\bcode[_\s-]*list|\bcurrency|"
                r"\bexchange[_\s-]*rate|\buom\b|\bunit[_\s-]*of[_\s-]*measure",
                re.I),
     FileClass.REFERENCE_DATA),
)


def classify(
    relative_path: str,
    *,
    name: str,
    extension: str,
    size_bytes: int,
) -> tuple[FileClass, str]:
    """Classify one file. Returns `(class, reason)`.

    The reason is part of the contract, not decoration: an inventory of
    232,172 rows is only auditable if each row says WHY it was labelled,
    and `UNKNOWN` in particular has to explain what was missing.
    """
    lowered_name = name.lower()
    lowered_path = relative_path.lower().replace("\\", "/")
    ext = extension.lower()

    # 0. ZERO BYTES CAN NEVER BE DATA, whatever the path says.
    #
    #    This check sits FIRST, ahead of every structural rule, because of
    #    a real defect found on 2026-12-05 by running duplicate-content
    #    detection over the completed hash baseline:
    #
    #      COOIS_6400/deliverables/COOIS_attachment_mapping.csv
    #
    #    is ZERO bytes and was classified TRANSACTION_DATA - and therefore
    #    reported IMPORTABLE - because the `/deliverables/` path rule won
    #    before the size check in the tabular-default branch could run.
    #
    #    Only 1 file is affected today, but the failure mode is the one
    #    this project cares about most: an empty file imports as zero rows,
    #    the totals come out wrong, and nothing errors. A size rule that
    #    any path rule can bypass is not a rule.
    #
    #    It is UNKNOWN rather than an error: an empty file is not
    #    necessarily wrong (an extraction run with no rows for a period
    #    legitimately writes one), it simply cannot be classified from
    #    nothing, and must never be imported.
    if size_bytes == 0:
        return (
            FileClass.UNKNOWN,
            "ZERO bytes: cannot be data whatever the path suggests, and "
            "cannot be classified without content. Never importable.",
        )

    # 1. Partial downloads and temp files, before anything reads them as
    #    data. A truncated file classified as data becomes a short import.
    for suffix in _PARTIAL_SUFFIX:
        if lowered_name.endswith(suffix):
            return (
                FileClass.PARTIAL_DOWNLOAD,
                f"name ends with {suffix!r}: an incomplete transfer, not data",
            )
    for prefix in _TEMP_PREFIX:
        if lowered_name.startswith(prefix):
            return (
                FileClass.TEMPORARY,
                f"name starts with {prefix!r}: an editor lock or temp file",
            )
    if ext in {".log"}:
        return (FileClass.ERROR_LOG, "a .log file is a run log, not data")

    # 2. A superseded SUBTREE overrides the file's own appearance.
    #    Measured: KE5Z_6400 carries `deliverables_corrected/` which
    #    REPLACES the primary file (ADR-024), so the primary is still
    #    present on disk and must not be imported alongside it.
    for suffix in _SUPERSEDED_SUFFIX:
        if lowered_name.endswith(suffix):
            return (
                FileClass.SUPERSEDED_EXTRACT,
                f"name ends with {suffix!r}: a pre-correction copy kept "
                "beside its successor, so it is not authoritative",
            )
    for segment in _SUPERSEDED_SEGMENTS:
        if f"/{segment}/" in f"/{lowered_path}/":
            return (
                FileClass.SUPERSEDED_EXTRACT,
                f"path contains the {segment!r} segment, so this file is "
                "not the authoritative extract",
            )

    # 3. STRUCTURAL path evidence, which outranks the file's own name.
    #
    #    Measured 2026-12-05: 186,021 of 232,172 files are `_status.tsv`
    #    or `_files.tsv` sitting inside an `attachments/` subtree. They
    #    are per-document attachment metadata, and leaving them UNKNOWN
    #    made 80% of the archive look unexamined when its role is in
    #    fact unambiguous from the path.
    if "/attachments/" in f"/{lowered_path}":
        if ext in _TABULAR_EXT:
            return (
                FileClass.ATTACHMENT_MAPPING,
                "a tabular file inside an attachments/ subtree is "
                "per-document attachment metadata, not business data",
            )
        return (
            FileClass.PHYSICAL_ATTACHMENT,
            "inside an attachments/ subtree",
        )

    #    `_sap_raw/` is the raw per-document SAP capture (VA05_6400 has
    #    12k+ of these). Not an extract and never importable as one.
    if "/_sap_raw/" in f"/{lowered_path}":
        return (
            FileClass.EXTRACTION_REPORT,
            "under _sap_raw/: raw per-document SAP capture, retained as "
            "provenance rather than as a tabular extract",
        )

    #    `_report/` holds per-run and per-document reports.
    if "/_report/" in f"/{lowered_path}" or "/_reports/" in f"/{lowered_path}":
        return (
            FileClass.EXTRACTION_REPORT,
            "under _report/: extraction run output, not a data extract",
        )

    #    A CORRECTED deliverable overlay REPLACES its primary (ADR-024).
    #    Measured: KE5Z_6400 FY2017 exists in BOTH `deliverables/` and
    #    `deliverables_corrected/` at 4.46 GiB each. Importing both would
    #    double that fiscal year, so the corrected tree is marked
    #    authoritative and the primary's supersession is resolved in
    #    Wave B4 - which needs the pairing, not a guess here.
    if "/deliverables_corrected/" in f"/{lowered_path}":
        if ext in _TABULAR_EXT:
            return (
                FileClass.TRANSACTION_DATA,
                "inside deliverables_corrected/: the CORRECTED overlay "
                "that replaces the same-named primary deliverable "
                "(ADR-024). Authoritative selection is Wave B4's "
                "decision, not this classification's",
            )

    #    `deliverables/` is where the delivered extract lives.
    if "/deliverables/" in f"/{lowered_path}" and ext in _TABULAR_EXT:
        return (
            FileClass.TRANSACTION_DATA,
            "inside deliverables/: the delivered extract for this "
            "T-Code. STILL requires Wave C2 layout verification and "
            "owner mapping approval before any import",
        )

    # 4. Executables and scripts have no business being imported, and
    #    their presence in a data archive is worth surfacing rather than
    #    filing under UNKNOWN.
    if ext in _EXECUTABLE_EXT:
        return (
            FileClass.UNKNOWN,
            f"{ext} is an executable or script, not data. Flagged rather "
            "than classified: its presence in a source archive should be "
            "reviewed",
        )

    # 5. Physical attachments by extension.
    if ext in _ATTACHMENT_EXT:
        return (
            FileClass.PHYSICAL_ATTACHMENT,
            f"{ext} is a document or image, never tabular business data",
        )

    # 6. Name-based rules, most specific first.
    for pattern, klass in _NAME_RULES:
        if pattern.search(lowered_name):
            return (
                klass,
                f"file name matches the {klass.value} pattern "
                f"{pattern.pattern[:48]!r}",
            )

    # 7. A tabular file with no other signal. This is the ONE case where
    #    a default of TRANSACTION_DATA would be tempting and wrong: it is
    #    the most common shape in the archive and the most expensive to
    #    get wrong, so it stays UNKNOWN until a layout is verified.
    if ext in _TABULAR_EXT:
        if size_bytes == 0:
            return (
                FileClass.UNKNOWN,
                "tabular extension but ZERO bytes: cannot be data, and "
                "cannot be classified without inspection",
            )
        return (
            FileClass.UNKNOWN,
            f"tabular extension {ext} with no naming evidence of its "
            "role; Wave B2 forbids assuming every CSV or Excel file is "
            "importable, so this needs layout verification (Wave C2)",
        )

    return (
        FileClass.UNKNOWN,
        f"extension {ext or '(none)'} is not recognised; left "
        "unclassified pending inspection",
    )


def is_importable(klass: FileClass) -> bool:
    """Whether a class MAY be considered for import.

    "May be considered" is not "may be imported": Wave C2 layout
    verification and owner mapping approval both come after this.
    """
    return klass in IMPORTABLE_CLASSES
