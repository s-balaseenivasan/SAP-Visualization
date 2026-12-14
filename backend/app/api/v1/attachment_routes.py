"""Attachments proved to belong to one published report record."""
from __future__ import annotations

from dataclasses import asdict
from pathlib import PurePosixPath
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Path, Response
from psycopg import sql

from app.api.deps import AppContainer, Authenticated, container, current_user
from app.api.v1.retrieval_routes import (
    _require_entry,
    _require_published_version,
    _serve_attachment,
    me2m_link_keys,
)
from app.attachments.archive_index import ArchiveFile, read_archive_index
from app.attachments.outlook_message import MessageUnreadable, read_message
from app.attachments.record_links import RECORD_SOURCES, matching_files
from app.attachments.serving import EXECUTABLE_SUFFIXES, INLINE_MEDIA_TYPES
from app.auth.authorization import authorize_attachment, scope_for_dataset
from app.contract.envelope import CONTRACT_VERSION, ok
from app.db.session import apply_session_scope
from app.errors.taxonomy import AppError, Category

router = APIRouter(tags=["attachments"])


def _master_file_evidence(cur: Any, dataset: str, version: str, row: dict[str, Any]) -> set[tuple[str, int, str]]:
    if dataset.startswith("ME2M_"):
        if row["record_source"] != "me2m_item" or not row["purchasing_document_number"]:
            raise AppError(Category.NOT_FOUND, detail="The record is unavailable in the published report.")
        company = dataset.removeprefix("ME2M_")
        keys = me2m_link_keys(
            row["purchasing_document_number"], company,
            {(row["vendor_code"] or "", row["purchasing_organization_code"] or "")},
            {row["material_code"]} if row["material_code"] else set(),
        )
        cur.execute(
            "SELECT archive_relative_path, size_bytes, content_sha256 FROM materials_management.me2m_attachment "
            "WHERE line_item_version_id = %s AND company_code = %s AND archive_relative_path IS NOT NULL "
            "AND (sap_object_type, object_key) IN (SELECT * FROM unnest(%s::text[], %s::text[]))",
            (version, company, [kind for kind, _ in keys], [value for _, value in keys]),
        )
        return set(cur.fetchall())
    if dataset == "QM03_6400":
        cur.execute(
            "SELECT source_dataset, relative_file_path, file_size_bytes, file_sha256 "
            "FROM quality_management.qm03_attachment WHERE dataset_version_id = %s AND notification_number = %s "
            "AND file_sha256 IS NOT NULL AND relative_file_path IS NOT NULL",
            (version, row["notification_number"]),
        )
        return {
            (PurePosixPath(f"QM03_{source}", path.replace("\\", "/")).as_posix(), size, sha)
            for source, path, size, sha in cur.fetchall()
        }
    cur.execute(
        "SELECT relative_file_path, file_size_bytes, file_sha256 FROM sales_distribution.vcust_attachment "
        "WHERE dataset_version_id = %s AND customer_account_number = %s "
        "AND file_sha256 IS NOT NULL AND relative_file_path IS NOT NULL",
        (version, row["customer_account_number"]),
    )
    return {
        (PurePosixPath("VCUST_6400", path.replace("\\", "/")).as_posix(), size, sha)
        for path, size, sha in cur.fetchall()
    }


def _related_purchasing_org(cur: Any, company: str, row: dict[str, Any]) -> str | None:
    purchase = row.get("purchasing_document_number")
    vendor = row.get("vendor_code")
    if not vendor and row.get("offsetting_account_type_code") == "K":
        vendor = row.get("offsetting_account_code")
    if not purchase or not vendor:
        return None
    cur.execute(
        "SELECT DISTINCT purchasing_organization_code FROM materials_management.me2m "
        "WHERE company_code = %s AND purchasing_document_number = %s AND record_source = 'me2m_item' "
        "AND ltrim(vendor_code,'0') = %s AND purchasing_organization_code IS NOT NULL LIMIT 2",
        (company, purchase, str(vendor).strip().lstrip("0")),
    )
    matches = cur.fetchall()
    return matches[0][0] if len(matches) == 1 else None


def _record_files(
    key: str, record_id: int, auth: Authenticated, c: AppContainer,
) -> tuple[list[ArchiveFile], set[str]]:
    authorize_attachment(auth.user)
    entry = _require_entry(auth, key)
    source = RECORD_SOURCES.get(entry.dataset_id)
    if source is None:
        return [], set()
    if c.pool is None:
        raise AppError(Category.DATABASE_UNAVAILABLE)
    root = c.settings.archive_data_root
    if root is None:
        raise AppError(Category.FILE_NOT_FOUND, detail="Attachment files are not configured on this server.")

    with c.pool.connection() as conn, conn.cursor() as cur:
        apply_session_scope(cur, scope_for_dataset(auth.user, entry.t_code))
        version = _require_published_version(cur, entry.dataset_id)
        cur.execute(
            sql.SQL("SELECT {} FROM {} WHERE dataset_version_id = %s AND fact_id = %s").format(
                sql.SQL(", ").join(sql.Identifier(column) for column in source.columns),
                sql.Identifier(*source.table.split(".")),
            ),
            (version, record_id),
        )
        values = cur.fetchone()
        if values is None:
            raise AppError(Category.NOT_FOUND, detail="The record is unavailable in the published report.")
        row = dict(zip(source.columns, values, strict=True))
        has_master_evidence = entry.dataset_id in {"QM03_6400", "VCUST_6400", "ME2M_1885", "ME2M_6400"}
        master_evidence = _master_file_evidence(cur, entry.dataset_id, version, row) if has_master_evidence else set()
        if entry.dataset_id in {"MB51_1885", "KSB1_1885", "KSB1_6400"}:
            row["purchasing_organization_code"] = _related_purchasing_org(cur, entry.company_code, row)
        cur.execute(
            "SELECT content_sha256 FROM materials_management.me2m_attachment "
            "WHERE download_withheld AND content_sha256 IS NOT NULL"
        )
        withheld = {result[0].lower() for result in cur.fetchall()}

    try:
        indexed = read_archive_index(root)
    except (OSError, ValueError) as exc:
        raise AppError(Category.FILE_NOT_FOUND, detail="The attachment archive index is unavailable.") from exc
    if has_master_evidence:
        files = [file for file in indexed.values() if (file.relative_path, file.size_bytes, file.sha256) in master_evidence]
    else:
        files = matching_files(entry.dataset_id, entry.company_code, row, indexed)
    return files, withheld


def _is_withheld(file: ArchiveFile, withheld: set[str]) -> bool:
    return file.suffix in EXECUTABLE_SUFFIXES or file.sha256 in withheld


@router.get("/reports/{key}/row-attachments/{record_id}")
def row_attachments(
    key: str,
    record_id: Annotated[int, Path(ge=1, le=2**63 - 1)],
    auth: Annotated[Authenticated, Depends(current_user)],
    c: Annotated[AppContainer, Depends(container)],
) -> dict[str, Any]:
    files, withheld = _record_files(key, record_id, auth, c)
    items = []
    for file in files:
        blocked = _is_withheld(file, withheld)
        items.append({
            "attachment_id": file.attachment_id,
            "title": file.title,
            "reference": file.reference,
            "size_bytes": file.size_bytes,
            "type": file.suffix.lstrip(".").upper(),
            "inline": not blocked and (file.suffix == ".msg" or file.suffix in INLINE_MEDIA_TYPES),
            "withheld": blocked,
        })
    return ok(items, contract_version=CONTRACT_VERSION)


@router.get("/reports/{key}/row-attachments/{record_id}/{attachment_id}", response_model=None)
def row_attachment(
    key: str,
    record_id: Annotated[int, Path(ge=1, le=2**63 - 1)],
    attachment_id: Annotated[int, Path(ge=1)],
    auth: Annotated[Authenticated, Depends(current_user)],
    c: Annotated[AppContainer, Depends(container)],
    preview: Literal["message"] | None = None,
) -> Response | dict[str, Any]:
    files, withheld = _record_files(key, record_id, auth, c)
    file = next((item for item in files if item.attachment_id == attachment_id), None)
    if file is None:
        raise AppError(Category.FILE_NOT_FOUND)
    if _is_withheld(file, withheld):
        raise AppError(Category.FILE_WITHHELD)
    if preview is not None and file.suffix != ".msg":
        raise AppError(Category.SELECTION_INVALID, detail="This attachment is not an Outlook message.")
    response = _serve_attachment(
        key, attachment_id, c.settings.archive_data_root, file.relative_path,
        file.size_bytes, file.sha256, True,
    )
    if preview is None:
        return response
    try:
        message = asdict(read_message(bytes(response.body)))
    except MessageUnreadable:
        message = None
    return ok({"message": message}, contract_version=CONTRACT_VERSION)
