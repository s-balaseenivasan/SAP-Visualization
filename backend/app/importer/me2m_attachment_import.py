"""Import ME2M's attachment evidence into `materials_management.me2m_attachment` (revision 0079).

Owner 2026-12-09: "yes" to "import ME2M's attachment records into historical_data and
withhold the `firefox_2.exe` file from download".

* The manifest `Data/ME2M/metadata/me2m_attachment_metadata.csv` is refused unless its
  sha256 is the measured one; every row of the company is stored - delivered files,
  saved notes, URL entries and links SAP did not deliver ("not delivered" is never
  merged into "with attachment").
* Every file is RE-HASHED in the serving store `Attachments/ME2M_<company>/` at import:
  the manifest's checksum is a claim about the file, not proof of it.
* Rows belong to the company's PUBLISHED ME2M version; every purchase order an entry
  names must be in it, otherwise nothing is written.
* A file of an executable type is stored as evidence and marked `download_withheld`.
* Claim, rows and checkpoint land in ONE fenced transaction; counts are then
  re-measured from the database, scoped to the run. It never publishes anything.
"""
from __future__ import annotations

import csv
import hashlib
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Any, Final

from app.attachments.serving import EXECUTABLE_SUFFIXES

__all__ = [
    "MANIFEST",
    "MANIFEST_SHA256",
    "Me2mAttachmentRefused",
    "Me2mAttachmentReport",
    "attachment_rows",
    "import_me2m_attachments",
    "withheld_reason",
]

MANIFEST: Final = "ME2M/metadata/me2m_attachment_metadata.csv"
#: Measured 2026-12-09.
MANIFEST_SHA256: Final = "e0ed60b0ec6a05b1ce836e319f1454354ed991fdd28e0a3d6a63fe042990195f"
EVIDENCE_VERSION: Final = "me2m-attachment-evidence-v1"
WORKER_ID: Final = "me2m-attachment-import"
TABLE: Final = "materials_management.me2m_attachment"
FILE_STATUSES: Final = frozenset({"downloaded", "note_text_saved"})


class Me2mAttachmentRefused(RuntimeError):
    """The evidence does not support an import. Nothing was written."""


@dataclass
class Me2mAttachmentReport:
    company_code: str
    line_item_version_id: str = ""
    import_run_id: str = ""
    manifest_rows: int = 0
    files_verified: int = 0
    withheld: list[str] = field(default_factory=list)
    expected: Counter[str] = field(default_factory=Counter)
    measured: Counter[str] = field(default_factory=Counter)
    purchase_orders_checked: int = 0


def withheld_reason(store_path: str | None) -> str | None:
    """Why a file must never be served, or None. Pure."""
    if store_path and PurePosixPath(store_path).suffix.lower() in EXECUTABLE_SUFFIXES:
        return ("executable program file, kept as evidence only; never opened, never "
                "served (owner 2026-12-09)")
    return None


def _int(raw: str) -> int | None:
    return int(raw) if raw.strip() else None


def _iso(raw: str) -> date | None:
    return date.fromisoformat(raw) if raw.strip() else None


def attachment_rows(manifest: list[dict[str, str]], company: str) -> list[dict[str, Any]]:
    """The company's manifest rows as table values, in manifest order. Pure; refuses a
    row that breaks the evidence rules rather than storing it half-right."""
    out: list[dict[str, Any]] = []
    for number, r in enumerate(manifest, start=1):
        if r["company_code"] != company:
            continue
        if r["dataset_id"] != f"ME2M_{company}":
            raise Me2mAttachmentRefused(f"manifest row {number}: dataset {r['dataset_id']!r}")
        rel = r["attachment_relative_path"].replace("\\", "/")
        status = r["attachment_status"]
        if (status in FILE_STATUSES) != bool(rel):
            raise Me2mAttachmentRefused(
                f"manifest row {number}: status {status!r} with file path {rel!r}")
        if rel and not rel.startswith(f"{company}/"):
            raise Me2mAttachmentRefused(f"manifest row {number}: path {rel!r} is not under {company}/")
        store_path = f"ME2M_{company}/{rel.split('/', 1)[1]}" if rel else None
        reason = withheld_reason(store_path)
        out.append({
            "source_record_number": number,
            "object_category": r["object_category"],
            "object_key": r["object_key"],
            "sap_object_type": r["sap_object_type"],
            "entry_number": _int(r["entry_number"]),
            "attachment_status": status,
            "attachment_kind": r["attachment_kind"],
            "attachment_title": r["attachment_title"] or None,
            "created_by_user": r["created_by_user"] or None,
            "created_on_date": _iso(r["created_on_date"]),
            "archive_relative_path": store_path,
            "size_bytes": int(r["size_bytes"]) if rel else None,
            "content_sha256": r["sha256"] or None,
            "status_reason": r["status_reason"] or None,
            "linked_item_count": int(r["linked_item_count"]),
            "linked_document_count": int(r["linked_doc_count"]),
            "linked_items_preview": r["linked_items_preview"] or None,
            "download_withheld": reason is not None,
            "download_withheld_reason": reason,
        })
    return out


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _purchase_orders(row: dict[str, Any]) -> set[str]:
    found = set()
    if row["object_category"] == "purchase order":
        found.add(row["object_key"].lstrip("0"))
    for item in (row["linked_items_preview"] or "").split(";"):
        if item.strip():
            found.add(item.strip().split("/")[0].lstrip("0"))
    return found


_COLUMNS: Final = (
    "t_code", "source_system", "company_code", "line_item_version_id", "import_run_id",
    "source_file_id", "evidence_version", "source_record_number", "object_category",
    "object_key", "sap_object_type", "entry_number", "attachment_status", "attachment_kind",
    "attachment_title", "created_by_user", "created_on_date", "archive_relative_path",
    "size_bytes", "content_sha256", "status_reason", "linked_item_count",
    "linked_document_count", "linked_items_preview", "download_withheld",
    "download_withheld_reason",
)
_INSERT: Final = (
    f"INSERT INTO {TABLE} ({', '.join(_COLUMNS)}) "  # noqa: S608 - fixed constants only
    f"VALUES ({', '.join(['%s'] * len(_COLUMNS))})"
)


def import_me2m_attachments(
    conn: Any, company: str, *, data_root: Path, store_root: Path, database: str,
) -> Me2mAttachmentReport:
    """Verify, claim, write and re-measure one company's ME2M attachment evidence."""
    from app.db.migration_safety import PROTECTED_DATABASES
    from app.importer.claims import ClaimStore, current_token
    from app.importer.identity import SourceVersion
    from app.importer.loading import LoadState

    if database in PROTECTED_DATABASES:
        raise Me2mAttachmentRefused(f"refusing to write to protected database {database!r}")
    dataset_id = f"ME2M_{company}"
    report = Me2mAttachmentReport(company_code=company)
    manifest_path = data_root / MANIFEST
    got = _sha256(manifest_path)
    if got != MANIFEST_SHA256:
        raise Me2mAttachmentRefused(f"{manifest_path} has sha256 {got}, not the measured {MANIFEST_SHA256}")
    with manifest_path.open(encoding="utf-8-sig", newline="") as fh:
        manifest = list(csv.DictReader(fh))
    rows = attachment_rows(manifest, company)
    report.manifest_rows = len(rows)
    if not rows:
        raise Me2mAttachmentRefused(f"the manifest has no row for company {company}")

    for row in rows:
        if row["archive_relative_path"] is None:
            continue
        path = store_root / row["archive_relative_path"]
        if not path.is_file():
            raise Me2mAttachmentRefused(f"not in the serving store: {path}")
        if path.stat().st_size != row["size_bytes"] or _sha256(path) != row["content_sha256"]:
            raise Me2mAttachmentRefused(f"store file does not match the manifest: {path}")
        report.files_verified += 1
    report.withheld = [r["archive_relative_path"] for r in rows if r["download_withheld"]]
    report.expected = Counter(r["attachment_status"] for r in rows)

    with conn.cursor() as cur:
        cur.execute(
            "SELECT dataset_version_id FROM sap_config.dataset_version "
            "WHERE dataset_id = %s AND state = 'PUBLISHED'", (dataset_id,))
        found = cur.fetchall()
        if len(found) != 1:
            raise Me2mAttachmentRefused(f"{dataset_id} has {len(found)} published versions, not 1")
        version = found[0][0]
        cur.execute(
            "SELECT DISTINCT ltrim(purchasing_document_number, '0') FROM materials_management.me2m "
            "WHERE dataset_version_id = %s", (version,))
        in_db = {r[0] for r in cur.fetchall()}
        cur.execute(
            "SELECT DISTINCT source_system FROM materials_management.me2m "
            "WHERE dataset_version_id = %s", (version,))
        systems = [r[0] for r in cur.fetchall()]
    conn.rollback()
    if len(systems) != 1:
        raise Me2mAttachmentRefused(f"{dataset_id} version {version} has source systems {systems}")
    report.line_item_version_id = version
    named = set().union(*(_purchase_orders(r) for r in rows))
    missing = sorted(named - in_db)
    if missing:
        raise Me2mAttachmentRefused(
            f"{len(missing)} purchase order(s) named by the evidence are not in {version}: {missing[:10]}")
    report.purchase_orders_checked = len(named)

    with manifest_path.open(encoding="utf-8-sig", newline="") as fh:
        layout = hashlib.sha256("\x1f".join(next(csv.reader(fh))).encode()).hexdigest()
    run_id = "ATT" + uuid.uuid4().hex[:10].upper()
    source_file_id = f"sf-{MANIFEST_SHA256[:16]}"
    claim = SourceVersion(
        dataset_id=dataset_id,
        extraction_run=f"attachments:{version}",
        relative_path=f"{MANIFEST}#{company}",
        content_sha256=MANIFEST_SHA256,
        mapping_version=EVIDENCE_VERSION,
        layout_fingerprint=layout,
    )
    common = {
        "t_code": "ME2M", "source_system": systems[0], "company_code": company,
        "line_item_version_id": version, "import_run_id": run_id,
        "source_file_id": source_file_id, "evidence_version": EVIDENCE_VERSION,
    }
    store = ClaimStore()
    with conn.cursor() as cur:
        store.claim(cur, claim, import_run_id=run_id, worker_id=WORKER_ID)
        token = current_token(cur, run_id)
        store.declare_token(cur, fencing_token=token)
        cur.executemany(_INSERT, [tuple({**common, **r}[c] for c in _COLUMNS) for r in rows])
        store.advance(cur, import_run_id=run_id, fencing_token=token, records=len(rows))
        store.set_state(cur, import_run_id=run_id, fencing_token=token, state=LoadState.LOADED.value)
        store.acknowledge(cur, import_run_id=run_id, fencing_token=token)
    conn.commit()
    report.import_run_id = run_id

    with conn.cursor() as cur:
        cur.execute(
            f"SELECT attachment_status, count(*) FROM {TABLE} "  # noqa: S608 - fixed constant
            "WHERE import_run_id = %s GROUP BY 1", (run_id,))
        report.measured = Counter({s: int(n) for s, n in cur.fetchall()})
    conn.rollback()
    return report
