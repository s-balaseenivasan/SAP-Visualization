"""Every RECORDED attachment path must resolve under the root that serves it.

MEASURED DEFECT, 2026-12-07. `GET /reports/FBL1N@1885/attachments/2242`
answered `FILE_001` 404 in production for a file that is present on disk,
hash-verified, 734,401 bytes. Nothing was broken in the serving layer:
`app/attachments/serving.py` does one containment-checked `root /
relative_path` join and re-measures size and SHA-256 before sending. The
defect was in the recorded DATA.

`attachment_evidence.py` assembles the path as `SOURCES[ds]['directory']`
plus `f"{attachments_dir.name}/{entry.name}/{filename}"`, which for
FBL1N_1885 yields

    FBL1N_1885/attachments/FI_1885_2022_1900000608/001_I_8166.pdf

while the file really sits under the SECOND extraction run:

    FBL1N_1885/FBL1N_1885_20100401_20240331/attachments/FI_.../001_...pdf

The extraction-run directory is dropped. Measured over all 503 AVAILABLE
rows carrying a path:

    resolve under `Data/` as stored       215   (all FBL3N -- flat source dir)
    resolve under NEITHER root            288   (all FBL1N_1885)
    resolve under `Attachments/`          503   after dropping `attachments/`

The 503 were re-hashed from disk: 0 absent, 0 wrong size, 0 wrong hash.

FIXED BY REVISION `0041`, which rewrites the recorded path to the store's
layout (verified by round-trip on `sap_provision_test`: downgrade and
re-upgrade return the column to a byte-identical state). These tests now
assert the corrected invariant; the third one pins that the defect does
not return through a new evidence import.

⚠ WHY THE EXISTING TESTS COULD NOT SEE THIS. `tests/unit/
test_attachment_serving.py` builds its own `Data/FBL3N_1885/attachments/`
tree, so its fixture path matches the stored shape BY CONSTRUCTION. A
fixture that reproduces the recorded convention cannot discover that the
convention disagrees with the archive. Only the real recorded rows can,
which is why this test is an integration test over the real database and
the real store.

⚠ NEVER RESOLVE THESE BY `content_sha256`. Measured: 258 of the 503 files
exist byte-identically under a second T-Code, and 8 are attached to a
DIFFERENT document under the same T-Code. A sha256 lookup against
`Attachments/_index.tsv` therefore returns a sibling document's path or
another T-Code's copy -- for attachment 2242 it returns a `CJI3_1885`
path. The row's own stored path is the only authority; the sha is for
verifying the bytes once resolved, which is what `serving.py` does.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.database]

psycopg = pytest.importorskip("psycopg")

#: The repository root, which holds both candidate archive roots.
REPO = Path(__file__).resolve().parents[3]


def _dsn() -> str:
    """Connect as the application's own restricted login, never as a superuser.

    RLS is enforced by `rolbypassrls` on `current_user`, so a superuser
    connection would prove nothing about what the request path can read.
    """
    secrets = Path(os.environ.get("SECRETS_DIR", REPO / "secrets"))
    password_file = secrets / "DB_PASSWORD"
    if not password_file.is_file():
        pytest.skip(
            f"no application password at {password_file}; run "
            "scripts/provision_runtime_logins.py"
        )
    # `sap_provision_test`, like every other suite here -- a test must
    # measure the database it runs against. Pointing the default at
    # production made the suite fail for a TRUE reason (production's paths
    # are uncorrected until `0041` is applied there) while saying nothing
    # about the code under test. Override with ATTACHMENT_PATH_DB to audit
    # production deliberately; that is a deployment check, not a unit of
    # the suite.
    database = os.environ.get("ATTACHMENT_PATH_DB", "sap_provision_test")
    user = os.environ.get("DB_USER", "sap_app_local")
    return (
        f"host=127.0.0.1 dbname={database} user={user} "
        f"password={password_file.read_text(encoding='utf-8').strip()}"
    )


def _recorded() -> list[tuple[int, str, str, str, int]]:
    """Every AVAILABLE attachment carrying a path, read through RLS."""
    with psycopg.connect(_dsn()) as conn, conn.cursor() as cur:
        cur.execute("SET ROLE sap_app")
        # Both companies, so the measurement covers the whole store rather
        # than one company's slice.
        cur.execute(
            "SELECT set_config('app.company_codes', '1885,6400', false), "
            "set_config('app.source_systems', 'SAP-ECC', false)"
        )
        cur.execute(
            "SELECT attachment_id, t_code, archive_relative_path, "
            "content_sha256, size_bytes "
            "FROM financial_accounting.document_attachment "
            "WHERE availability = 'AVAILABLE' "
            "AND archive_relative_path IS NOT NULL "
            "ORDER BY attachment_id"
        )
        return list(cur.fetchall())


@pytest.fixture(scope="module")
def recorded() -> list[tuple[int, str, str, str, int]]:
    rows = _recorded()
    if not rows:
        pytest.fail(
            "no AVAILABLE attachment carries a path in this database. Import "
            "the evidence first (scripts/provision_attachment_evidence.py, or "
            "app/importer/attachment_evidence.py for the real archive) -- "
            "skipping here would report a pass for a measurement that never "
            "ran."
        )
    return rows


def _store_path(relative_path: str) -> str:
    """The path as the store serves it -- now simply the recorded path.

    HISTORY, kept because it is the finding. Before revision `0041` the
    recorded path carried a `/attachments/` segment that exists under
    `Data/` but not in the store, so this function had to remove it. `0041`
    corrected the recorded data, so the transform is the identity and the
    recorded path is true for the root that serves it. Kept as a named
    function so the two tests below read the same way across the change,
    and so this note has somewhere to live.
    """
    return relative_path


def test_the_store_root_resolves_every_recorded_path(
    recorded: list[tuple[int, str, str, str, int]],
) -> None:
    """The invariant whose absence let the 404 ship.

    A recorded path is DATA, and this asserts the data is true for the
    root that serves it. Stated over the whole population, not a sample:
    the defect was 288 of 503 rows, so a sample could have missed it
    entirely while reporting a pass.
    """
    store = REPO / "Attachments"
    if not store.is_dir():
        pytest.fail(
            f"the attachment store is absent at {store}. It holds the served "
            "payloads (8,805 files measured 2026-12-07); without it no "
            "attachment can be served, so this is a failure, not a skip."
        )

    unresolved = [
        (aid, path)
        for aid, _t, path, _sha, _size in recorded
        if not (store / _store_path(path)).is_file()
    ]
    assert unresolved == [], (
        f"{len(unresolved)} of {len(recorded)} recorded attachment paths do "
        f"not resolve under {store}. The archive cannot serve these files, "
        f"and the route answers FILE_001 404 for each. First few: "
        f"{unresolved[:5]}"
    )


def test_each_resolved_file_is_the_recorded_file(
    recorded: list[tuple[int, str, str, str, int]],
) -> None:
    """Resolving is not enough: the bytes must be the recorded bytes.

    Both halves are required. A path that resolves to the WRONG file would
    satisfy the test above and serve one document's attachment under
    another's -- and with 258 byte-identical cross-T-Code duplicates in the
    store, pointing at the wrong copy is a live possibility, not a
    hypothetical.
    """
    store = REPO / "Attachments"
    if not store.is_dir():
        pytest.fail(f"the attachment store is absent at {store}")

    wrong: list[tuple[int, str]] = []
    for aid, _t, path, sha, size in recorded:
        target = store / _store_path(path)
        if not target.is_file():
            continue  # reported by the test above; not re-reported here
        if target.stat().st_size != size:
            wrong.append((aid, f"size {target.stat().st_size} != {size}"))
            continue
        measured = hashlib.sha256(target.read_bytes()).hexdigest()
        if measured != sha.strip().lower():
            wrong.append((aid, f"sha256 {measured[:16]}... != {sha[:16]}..."))

    assert wrong == [], (
        f"{len(wrong)} resolved files are not the recorded file. "
        f"First few: {wrong[:5]}"
    )


def test_no_recorded_path_carries_the_pre_0041_attachments_segment(
    recorded: list[tuple[int, str, str, str, int]],
) -> None:
    """The REWRITTEN negative control -- the defect must not come back.

    ⚠ ITS FIRST VERSION BECAME IMPOSSIBLE, AND THAT WAS THE RESULT. It
    asserted that NO recorded path resolves verbatim, which was true while
    the recorded paths were wrong: it existed so nobody removed the
    `_store_path` transform as redundant. Once `0041` corrected the data it
    failed with *"215 of 215 recorded paths now resolve VERBATIM"* -- the
    fix landing, reported as a failure. Rewritten rather than deleted,
    because the project's rule is that a negative control which becomes
    impossible is a result worth keeping.

    What it pins now is the thing that can regress: the importer still
    writes the old shape (`attachment_evidence.py` assembles
    `SOURCES[ds]['directory']` + `attachments/...`), so a FUTURE evidence
    import would reintroduce exactly the paths `0041` corrected. This
    fails the moment that happens, naming the importer rather than the
    migration.
    """
    offenders = [
        (aid, path)
        for aid, _t, path, _s, _z in recorded
        if "/attachments/" in path
    ]
    assert offenders == [], (
        f"{len(offenders)} of {len(recorded)} recorded paths carry a "
        "'/attachments/' segment, the pre-0041 shape that resolves under no "
        "archive root. These were almost certainly written by a NEW evidence "
        "import: app/importer/attachment_evidence.py still builds the path "
        "as SOURCES[dataset]['directory'] + 'attachments/<doc>/<file>'. Fix "
        "the importer to write the store layout; do not re-run 0041, which "
        "Alembic will not replay. First few: "
        f"{offenders[:5]}"
    )
