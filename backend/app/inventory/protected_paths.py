"""Protected source directories, enforced in code (owner decision §1/§16).

Why this module exists
----------------------
Before it, source-path protection was `.gitignore` plus prose in CLAUDE.md.
A `.gitignore` entry prevents a COMMIT; it does not prevent a WRITE. The
project's one proven protection mechanism is `PROTECTED_DATABASES` in
`app/db/migration_safety.py`, which refuses destructive operations
"independently of configuration" - and that independence is exactly why it
has held. This module is the filesystem equivalent.

What is protected, and why each entry is here
---------------------------------------------
| directory | why |
|---|---|
| `Data/` | 232,172 original SAP extracts, 312.75 GB |
| `Templates/` | original SAP report templates |
| `UI Refer/` | original UI references |
| `SAP-ECC-Integration/` | the extraction tool: app, `data/`, `Template/`, **`backend/.env`** |
| `SAP-ECC-Integration-main-2/` | another tool copy (+ `node_modules`) |
| `SAP-ECC-Integration-3/` | the ONLY copy holding the per-T-Code extractors |
| `SAP-ECC-Integration-4/` | another tool copy (+ a Python venv) |

Directory names were verified byte-exact against the filesystem on
2026-12-05 before this list was written, as §1 requires. A name invented
from the owner's message would protect nothing.

Boundaries this module encodes
------------------------------
* **Read-only.** `assert_readable` permits reads; `assert_writable` always
  refuses for a protected path. There is no override flag, deliberately:
  the databases module needed one for legitimate Alembic work, and nothing
  legitimate writes to these trees.
* **Secrets stay shut.** `backend/.env` under any tool copy is refused even
  for READING (§1: "Do not read backend/.env without a separately
  authorized requirement"). The refusal names the authorization it lacks
  rather than pretending the file is absent.
* **No runtime dependency.** §1: "The historical visualization application
  must remain independent of them at runtime." `is_tool_path` lets a test
  assert that no shipped code path resolves into a tool directory.

This module does not execute anything, does not import from the tools, and
holds no path to any interpreter or script inside them.
"""
from __future__ import annotations

import os
from collections.abc import Iterable
from enum import Enum
from pathlib import Path, PurePosixPath
from typing import Final


class Protection(str, Enum):
    """Why a path is protected. Different reasons, different messages."""

    #: Original SAP source data and references.
    SOURCE_ARCHIVE = "source_archive"
    #: An extraction-tool copy: a read-only technical reference.
    EXTRACTION_TOOL = "extraction_tool"
    #: Secret-bearing configuration inside a tool copy.
    # noqa justification: S105 flags the member NAME containing "SECRET".
    # This is an enum label describing a KIND of protected file, not a
    # credential. No secret value appears anywhere in this module - it
    # exists precisely to keep such files shut.
    SECRET_CONFIG = "secret_config"  # noqa: S105


#: Original SAP source trees. Never modified, per the standing constraint.
SOURCE_DIRECTORIES: Final[tuple[str, ...]] = (
    "Data",
    "Templates",
    "UI Refer",
)

#: The four extraction-tool copies. Names verified byte-exact 2026-12-05
#: against the filesystem; `-main-2` really does carry that suffix.
TOOL_DIRECTORIES: Final[tuple[str, ...]] = (
    "SAP-ECC-Integration",
    "SAP-ECC-Integration-main-2",
    "SAP-ECC-Integration-3",
    "SAP-ECC-Integration-4",
)

#: Every protected top-level directory.
PROTECTED_DIRECTORIES: Final[tuple[str, ...]] = (
    *SOURCE_DIRECTORIES,
    *TOOL_DIRECTORIES,
)

#: Files inside a tool copy that must not be read without separate
#: authorization. Matched on the path tail, so any copy is covered.
SECRET_RELATIVE_PATHS: Final[tuple[str, ...]] = (
    "backend/.env",
    "backend/.env.local",
    ".env",
)


class ProtectedPathError(PermissionError):
    """An operation was refused because the path is protected.

    A `PermissionError` rather than a bespoke type: callers that already
    handle OS permission failures do the right thing with it, and the
    message carries the reason a bare `EACCES` would not.
    """

    def __init__(self, path: str, protection: Protection, detail: str) -> None:
        self.path = path
        self.protection = protection
        super().__init__(
            f"{protection.value}: refused for {path!r}. {detail}"
        )


def _parts(path: str | os.PathLike[str]) -> tuple[str, ...]:
    """Path segments, separator-normalised, with no empty segments."""
    text = str(path).replace("\\", "/")
    return tuple(p for p in PurePosixPath(text).parts if p not in ("", "/"))


def protected_root(path: str | os.PathLike[str]) -> str | None:
    """The protected top-level directory this path lies in, if any.

    Matches on a path SEGMENT, never a string prefix: `DataWarehouse/x`
    must not match `Data`, and `my/Data/x` must. Comparison is
    case-insensitive because this project runs on Windows, where
    `data/` and `Data/` are the same directory - a case-sensitive check
    would be bypassable by typing a different case.
    """
    lowered = {d.lower() for d in PROTECTED_DIRECTORIES}
    for part in _parts(path):
        if part.lower() in lowered:
            for original in PROTECTED_DIRECTORIES:
                if original.lower() == part.lower():
                    return original
    return None


def is_protected(path: str | os.PathLike[str]) -> bool:
    return protected_root(path) is not None


def is_tool_path(path: str | os.PathLike[str]) -> bool:
    """True if the path lies inside an extraction-tool copy.

    Used to assert the runtime-independence requirement: no shipped code
    path may resolve into one of these trees.
    """
    root = protected_root(path)
    return root is not None and root in TOOL_DIRECTORIES


def is_secret_config(path: str | os.PathLike[str]) -> bool:
    """True for secret-bearing configuration inside a tool copy."""
    if not is_tool_path(path):
        return False
    tail = "/".join(p.lower() for p in _parts(path))
    return any(tail.endswith(s.lower()) for s in SECRET_RELATIVE_PATHS)


def classify(path: str | os.PathLike[str]) -> Protection | None:
    """What kind of protection applies, if any."""
    if is_secret_config(path):
        return Protection.SECRET_CONFIG
    root = protected_root(path)
    if root is None:
        return None
    if root in TOOL_DIRECTORIES:
        return Protection.EXTRACTION_TOOL
    return Protection.SOURCE_ARCHIVE


def assert_writable(path: str | os.PathLike[str]) -> None:
    """Refuse any write to a protected path. No override exists.

    `PROTECTED_DATABASES` needs an `allow_protected` escape hatch because
    Alembic legitimately writes to managed databases. Nothing legitimate
    writes into these trees, so offering a flag would only create a way
    to defeat the control.
    """
    kind = classify(path)
    if kind is None:
        return
    if kind is Protection.SOURCE_ARCHIVE:
        raise ProtectedPathError(
            str(path), kind,
            "Original SAP source files are read-only, always. Write the "
            "output elsewhere (the inventory and all derived artefacts "
            "live outside the source directories).",
        )
    raise ProtectedPathError(
        str(path), kind,
        "Extraction-tool copies are read-only technical references "
        "(owner decision 2026-12-05 §1). Do not modify the tools, their "
        "dependencies, their virtual environments or their node_modules.",
    )


def assert_readable(path: str | os.PathLike[str]) -> None:
    """Permit reads, EXCEPT of secret-bearing configuration.

    The tool copies exist to be read - that is how the KE5Z parser defect
    was traced. Only `.env` is withheld, and the error names the missing
    authorization instead of implying the file does not exist.
    """
    if is_secret_config(path):
        raise ProtectedPathError(
            str(path), Protection.SECRET_CONFIG,
            "Secret-bearing configuration. Owner decision 2026-12-05 §1: "
            "do not read backend/.env without a separately authorized "
            "requirement, and never copy confidential configuration into "
            "documentation or test fixtures.",
        )


def assert_no_tool_dependency(paths: Iterable[str | os.PathLike[str]]) -> None:
    """Refuse if any runtime path resolves into an extraction-tool copy.

    Enforces §1: "The historical visualization application must remain
    independent of them at runtime."
    """
    offenders = [str(p) for p in paths if is_tool_path(p)]
    if offenders:
        raise ProtectedPathError(
            ", ".join(sorted(offenders)[:5]), Protection.EXTRACTION_TOOL,
            f"{len(offenders)} runtime path(s) resolve into an "
            "extraction-tool directory. The application must not depend "
            "on the extraction tools at runtime.",
        )


def workspace_root(start: Path | None = None) -> Path:
    """The workspace root: the directory holding the protected trees.

    Resolved by walking up from `start` until a directory contains at
    least one protected source directory, rather than hardcoding a depth
    that breaks when a module moves.

    The walk STOPS at the first directory that does not exist. Without
    that guard the search climbs past a nonexistent path and keeps going
    until it happens to reach the real workspace - so
    `workspace_root(Path("/tmp/nowhere/deep"))` would cheerfully return
    this project's root. A function that answers for a tree it was not
    asked about is worse than one that fails: it would silently make a
    protection check pass against the wrong workspace. Found by a test
    that expected a refusal and got an answer.
    """
    here = (start or Path(__file__)).resolve()
    for candidate in (here, *here.parents):
        if not candidate.exists():
            raise FileNotFoundError(
                f"{candidate} does not exist, so no workspace root can be "
                f"resolved from {here}. Refusing to continue walking up: "
                "that would return an unrelated workspace."
            )
        if not candidate.is_dir():
            continue
        if any((candidate / d).is_dir() for d in SOURCE_DIRECTORIES):
            return candidate
    raise FileNotFoundError(
        "no workspace root above "
        f"{here}: none of {SOURCE_DIRECTORIES} was found"
    )
