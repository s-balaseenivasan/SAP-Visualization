"""One inventory row, and the identity rules behind it (Wave B1).

Owner instruction 2026-12-05 Wave B1 lists the fields this must capture.
Two of its constraints shape the design more than the field list does:

    "Do not infer company identity from a folder name alone."
    "Distinguish unique T-Codes from directories and dataset
     combinations."

Both are about not turning a convention into a fact. `FBL1N_6400` looks
like company 6400, and for FBL1N it happens to be - but `ZLO04_9004_9009_Export`
and `QM03_DR509` do not parse that way at all, and CLAUDE.md records a
measured case where company and plant were confused with each other at a
cost of ~90% of valid rows. So the directory name yields a *candidate*
company code, marked unverified, and nothing downstream may filter on it
until it is corroborated against the data.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any, Final

from app.inventory.classification import FileClass


class Verification(str, Enum):
    """How strongly a value is held. Never cosmetic: the import engine
    refuses to act on anything that is not VERIFIED."""

    #: Corroborated against file content or an approved source document.
    VERIFIED = "verified"
    #: Derived from a naming convention. A hypothesis, not a fact.
    INFERRED = "inferred"
    #: No evidence either way.
    UNKNOWN = "unknown"


class IntegrityStatus(str, Enum):
    """Wave B3: never let an unhashed file look verified."""

    #: SHA-256 computed and recorded.
    HASHED = "hashed"
    #: Seen and sized, but NOT hashed. Explicitly not integrity-verified.
    CATALOGUED = "catalogued"
    #: Hashing started and did not finish (interrupted, cancelled).
    PARTIAL = "partial"
    #: Could not be read - permissions, lock, I/O error.
    UNREADABLE = "unreadable"
    #: Present in a previous inventory and now absent.
    MISSING = "missing"
    #: Size or mtime changed between cataloguing and hashing.
    CHANGED_DURING_SCAN = "changed_during_scan"


class ProcessingStatus(str, Enum):
    """Where a file sits in the pipeline. Separate from integrity: a file
    can be hashed and still never be imported."""

    DISCOVERED = "discovered"
    CLASSIFIED = "classified"
    LAYOUT_VERIFIED = "layout_verified"
    APPROVED_FOR_IMPORT = "approved_for_import"
    IMPORTED = "imported"
    QUARANTINED = "quarantined"
    EXCLUDED = "excluded"


class AuthoritativeStatus(str, Enum):
    """Wave B4. Which of several extraction runs is the one to use."""

    #: The file to import.
    AUTHORITATIVE = "authoritative"
    #: Replaced by another file (a corrected deliverable, a later run).
    SUPERSEDED = "superseded"
    #: Both halves are required - the KE5Z two-run case, where FY2019 is
    #: split across runs by the 31.03.2019 boundary and BOTH are needed.
    COMPLEMENTARY = "complementary"
    #: Not yet decided.
    UNDETERMINED = "undetermined"


#: A T-Code directory is conventionally `<TCODE>_<COMPANY>`, but only
#: conventionally. Measured exceptions in the real archive:
#:   ZLO04_9004_9009_Export  - two numbers and a word
#:   QM03_DR509 / QM03_NCR   - not company codes at all
#:   VCUST_6400 / MKVZ_6400  - master data, company suffix present
_DIR_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^(?P<tcode>[A-Z][A-Z0-9]*)_(?P<rest>.+)$"
)
#: An SAP company code in this archive is 4 digits. `9004_9009` is two of
#: them, and `DR509`/`NCR` are neither.
_COMPANY_PATTERN: Final[re.Pattern[str]] = re.compile(r"^\d{4}$")


@dataclass(frozen=True)
class DirectoryIdentity:
    """What a T-Code directory name does and does NOT tell us."""

    directory: str
    t_code: str | None
    t_code_verification: Verification
    company_code: str | None
    company_verification: Verification
    note: str

    @property
    def logical_dataset(self) -> str:
        """The dataset key: T-Code plus company scope where known.

        Deliberately the DIRECTORY name when identity is uncertain, so a
        dataset count never silently merges two directories that happen
        to share a T-Code prefix.
        """
        if self.t_code and self.company_code:
            return f"{self.t_code}@{self.company_code}"
        return self.directory


def identify_directory(directory: str) -> DirectoryIdentity:
    """Parse a T-Code directory name without over-claiming.

    Returns INFERRED for anything taken from the name, never VERIFIED:
    Wave B1 says not to infer company identity from a folder name alone,
    and the only way to honour that in a data structure is to mark it.
    """
    match = _DIR_PATTERN.match(directory)
    if not match:
        return DirectoryIdentity(
            directory=directory,
            t_code=None, t_code_verification=Verification.UNKNOWN,
            company_code=None, company_verification=Verification.UNKNOWN,
            note="directory name does not follow <TCODE>_<SUFFIX>",
        )

    t_code = match.group("tcode")
    rest = match.group("rest")

    if _COMPANY_PATTERN.match(rest):
        return DirectoryIdentity(
            directory=directory,
            t_code=t_code, t_code_verification=Verification.INFERRED,
            company_code=rest, company_verification=Verification.INFERRED,
            note="company code INFERRED from the directory name; must be "
                 "corroborated against RBUKRS/BUKRS in the data before any "
                 "filtering or authorisation uses it",
        )

    # Several numbers, or a non-numeric suffix: not a single company.
    parts = rest.split("_")
    numeric = [p for p in parts if _COMPANY_PATTERN.match(p)]
    if len(numeric) > 1:
        return DirectoryIdentity(
            directory=directory,
            t_code=t_code, t_code_verification=Verification.INFERRED,
            company_code=None, company_verification=Verification.UNKNOWN,
            note=f"directory names {len(numeric)} candidate company codes "
                 f"({', '.join(numeric)}); a single company cannot be "
                 "inferred and the data must decide",
        )

    return DirectoryIdentity(
        directory=directory,
        t_code=t_code, t_code_verification=Verification.INFERRED,
        company_code=None, company_verification=Verification.UNKNOWN,
        note=f"suffix {rest!r} is not a 4-digit company code, so it "
             "carries no company identity",
    )


@dataclass
class FileRecord:
    """One file in the archive. Every Wave B1 field, plus provenance.

    Mutable by design: the scanner creates it, classification fills a
    field, hashing fills another. Each stage records what it actually
    established rather than a later stage re-deriving it.
    """

    # --- identity -----------------------------------------------------
    relative_path: str
    file_name: str
    extension: str
    size_bytes: int
    modified_utc: str

    # --- dataset identity ---------------------------------------------
    t_code: str | None = None
    t_code_verification: Verification = Verification.UNKNOWN
    source_system: str | None = None
    company_code: str | None = None
    company_verification: Verification = Verification.UNKNOWN
    logical_dataset: str | None = None
    extraction_run: str | None = None
    coverage_note: str | None = None

    # --- classification -----------------------------------------------
    file_class: FileClass = FileClass.UNKNOWN
    classification_reason: str = ""

    # --- status -------------------------------------------------------
    processing_status: ProcessingStatus = ProcessingStatus.DISCOVERED
    authoritative_status: AuthoritativeStatus = (
        AuthoritativeStatus.UNDETERMINED
    )
    authoritative_reason: str = ""

    # --- integrity ----------------------------------------------------
    integrity_status: IntegrityStatus = IntegrityStatus.CATALOGUED
    sha256: str | None = None
    verification_method: str = "size_and_mtime_only"
    verified_at_utc: str | None = None

    #: Populated only when a hash collision groups several paths.
    duplicate_of: str | None = None

    def to_row(self) -> dict[str, Any]:
        """A flat JSON-safe row, for the durable store."""
        row = asdict(self)
        for key, value in row.items():
            if isinstance(value, Enum):
                row[key] = value.value
        return row

    @property
    def is_integrity_verified(self) -> bool:
        """True ONLY for a file whose content was actually hashed.

        Wave B3: "Do not silently mark an unhashed file as integrity
        verified." Size and mtime are change-detection HINTS, not
        cryptographic proof, so a CATALOGUED file is not verified however
        complete its metadata looks.
        """
        return (
            self.integrity_status is IntegrityStatus.HASHED
            and self.sha256 is not None
        )
