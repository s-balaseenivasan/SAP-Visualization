"""Correct `archive_relative_path` to the attachment store's own layout.

Revision ID: 0041
Revises: 0040
Create Date: 2026-12-07

WHY
---
MEASURED DEFECT, 2026-12-07. `GET /api/v1/reports/FBL1N@1885/attachments/
2242` answered `FILE_001` 404 for a file that is present, hash-verified
and 734,401 bytes. Nothing was wrong in the serving layer:
`app/attachments/serving.py` does one containment-checked
`root / relative_path` join and re-measures size and SHA-256 before
sending a byte. The defect was in the recorded DATA.

`app/importer/attachment_evidence.py` assembles the stored path as
`SOURCES[dataset]['directory']` + `f"{attachments_dir.name}/{entry.name}/
{filename}"`. For FBL1N_1885 that yields

    FBL1N_1885/attachments/FI_1885_2022_1900000608/001_I_8166.pdf

but the file really sits under the SECOND extraction run:

    FBL1N_1885/FBL1N_1885_20100401_20240331/attachments/FI_.../001_...pdf

The extraction-run directory is dropped, so the path is true for NEITHER
archive root. Measured over all 503 `AVAILABLE` rows carrying a path:

    resolve under `Data/` as stored        215   (all FBL3N -- flat source)
    resolve under NEITHER root             288   (all FBL1N_1885)
    resolve under `Attachments/`           503   after dropping `attachments/`

The 503 were re-hashed from disk: 0 absent, 0 wrong size, 0 wrong hash.

WHAT THIS DOES
--------------
Rewrites `archive_relative_path` to the `Attachments/` store's layout,
`<T_CODE_DIR>/<document-dir>/<file>`, by removing the single
`/attachments/` path segment. The store is the production payload tree
(8,805 files / 14.136 GiB, measured 2026-12-07) and is the ONLY root
under which every recorded path resolves, so the recorded path becomes
true for the root that serves it.

WHY IN THE DATA AND NOT IN THE SERVING LAYER. A transform inside
`serving.py` would make the stored value a path that is true of no
directory anywhere -- a second, undocumented convention that every future
reader of the column has to know about. The column's job is to name the
file; a column that names it wrongly is the thing to fix.

⚠ THIS IS NOT RESOLVED BY `content_sha256`, DELIBERATELY. Measured: 258
of the 503 files exist byte-identically under a SECOND T-Code, and 8 are
attached to a DIFFERENT document under the same T-Code. A sha256 lookup
against `Attachments/_index.tsv` therefore returns a sibling document's
path or another T-Code's copy -- for attachment 2242 it returns a
`CJI3_1885` path. The row's own stored path is the only authority; the
sha verifies the bytes once resolved, which is what `serving.py` already
does.

⚠ REFUSED RATHER THAN APPLIED PARTIALLY. The UPDATE runs only if every
non-null path holds EXACTLY ONE `/attachments/` segment. A path with none
is already in store layout (so rewriting is a no-op that would make the
downgrade ambiguous), and a path with two cannot be reversed
unambiguously by re-inserting one. Measured 2026-12-07: all 503 hold
exactly one, so the guard admits the real population and refuses a shape
this migration cannot honestly reverse. The same guard runs on downgrade,
inverted.

⚠ THE DATABASE FENCE REFUSED THIS MIGRATION, MEASURED NOT ASSUMED. First
attempt raised `RestrictViolation`: *"protected write to
financial_accounting.document_attachment for run ATT452E645422 did not
declare app.fencing_token"*. The trigger is right -- `document_attachment`
is an owner-section-8 protected write, and it cannot tell an
administrator's correction from a stale worker's. Resolved with the
mechanism `0026` created for exactly this
(`app.fencing_bypass = 'migration'`, "so a MIGRATION can backfill or
correct these tables"), declared with `SET LOCAL` so it expires with this
transaction and cannot leak to a later one in the same session. The
justification is written here because a bypass whose reason is not
recorded is indistinguishable from a weakened gate: this migration writes
no business fact, declares no import run, and corrects only a path that
names a file on disk.

No source file is touched: `Data/` and `Attachments/` are read-only to
this application, and this migration writes only to a metadata column.

Reversibility: FULL. The downgrade re-inserts `attachments/` after the
first path segment, restoring the recorded value byte-for-byte -- the
transform is a single-segment removal at a known position, so it is
exactly invertible. Both directions are guarded by the same
exactly-one-segment precondition and refuse rather than corrupt.

Large-table impact: NEGLIGIBLE. `financial_accounting.document_attachment`
holds 41,451 rows in production (measured 2026-12-07) and the UPDATE
touches only those whose path contains `/attachments/`. One short
ACCESS EXCLUSIVE-free row-level UPDATE on a table no report reads in its
hot path; no index is rebuilt and no type is changed. Even at the whole
archive's eventual size this column is metadata, not fact data.
"""
from __future__ import annotations

from alembic import op

revision = "0041"
down_revision = "0040"
branch_labels = None
depends_on = None

#: Named literally rather than interpolated: an f-string SQL query is a
#: lint finding (S608) whatever the inputs are, and silencing the lint on
#: four statements is worse than writing the two identifiers out.
_EXACTLY_ONE = """
    SELECT count(*) FROM financial_accounting.document_attachment
     WHERE archive_relative_path IS NOT NULL
       AND (length(archive_relative_path)
            - length(replace(archive_relative_path, '/attachments/', '/')))
           <> length('/attachments/') - length('/')
"""

#: On downgrade, the value must have no `/attachments/` segment at all and
#: at least two segments, so re-inserting one is unambiguous.
_READY_TO_REVERSE = """
    SELECT count(*) FROM financial_accounting.document_attachment
     WHERE archive_relative_path IS NOT NULL
       AND (position('/attachments/' in archive_relative_path) <> 0
            OR position('/' in archive_relative_path) = 0)
"""

#: Removes the single `/attachments/` segment, after the guard has
#: established there is exactly one.
_FORWARD = """
    UPDATE financial_accounting.document_attachment
       SET archive_relative_path =
               replace(archive_relative_path, '/attachments/', '/'),
           updated_at = now()
     WHERE archive_relative_path IS NOT NULL
"""

#: Re-inserts the segment after the first path element, which is where
#: `upgrade` removed it from.
_REVERSE = """
    UPDATE financial_accounting.document_attachment
       SET archive_relative_path =
               split_part(archive_relative_path, '/', 1) || '/attachments/' ||
               substring(archive_relative_path
                         from position('/' in archive_relative_path) + 1),
           updated_at = now()
     WHERE archive_relative_path IS NOT NULL
"""


def _refuse_unless_zero(sql: str, what: str) -> None:
    """Refuse the whole migration rather than rewrite a shape it cannot reverse."""
    offending = op.get_bind().exec_driver_sql(sql).scalar_one()
    if offending:
        raise RuntimeError(
            f"{offending} row(s) in document_attachment.archive_relative_path "
            f"{what}. This migration rewrites the path by removing exactly "
            "one '/attachments/' segment and reverses it by re-inserting "
            "one, so a different shape cannot be transformed reversibly. "
            "Refusing rather than rewriting part of the column: inspect "
            "those rows and correct the importer that wrote them "
            "(app/importer/attachment_evidence.py)."
        )


def upgrade() -> None:
    _refuse_unless_zero(
        _EXACTLY_ONE,
        "do not hold exactly one '/attachments/' path segment",
    )
    # Scoped to THIS transaction only -- see the docstring.
    op.execute("SET LOCAL app.fencing_bypass = 'migration'")
    op.execute(_FORWARD)


def downgrade() -> None:
    _refuse_unless_zero(
        _READY_TO_REVERSE,
        "already hold an '/attachments/' segment, or hold no path separator "
        "at all, so the segment cannot be re-inserted unambiguously",
    )
    op.execute("SET LOCAL app.fencing_bypass = 'migration'")
    op.execute(_REVERSE)
