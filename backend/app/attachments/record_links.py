"""SAP object keys carried by the report rows and the archive index."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any, Final

from app.attachments.archive_index import ArchiveFile


@dataclass(frozen=True)
class RecordSource:
    table: str
    columns: tuple[str, ...]


_PURCHASE = ("purchasing_document_number",)
_ME2M_ROW = (*_PURCHASE, "vendor_code", "purchasing_organization_code", "material_code", "record_source")
_REFERENCE = ("originating_document_number", "reference_company_code", "reference_fiscal_year", "reference_document_type")
RECORD_SOURCES: Final = {
    "CJI3_1885": RecordSource("project_system.cji3", (*_PURCHASE, *_REFERENCE)),
    "CJI3_6400": RecordSource("project_system.cji3", _PURCHASE),
    "KE5Z_1885": RecordSource("profit_center_accounting.ke5z", (
        "source_reference_document_number", "reference_fiscal_year", "reference_transaction_type",
    )),
    "KSB1_1885": RecordSource("controlling.ksb1", (*_PURCHASE, *_REFERENCE, "reference_transaction_code",
        "material_code", "offsetting_account_code", "offsetting_account_type_code")),
    "KSB1_6400": RecordSource("controlling.ksb1", (*_PURCHASE, *_REFERENCE, "reference_transaction_code",
        "material_code", "offsetting_account_code", "offsetting_account_type_code")),
    "MB51_1885": RecordSource("materials_management.mb51", (*_PURCHASE, "material_code", "vendor_code")),
    "MB51_6400": RecordSource("materials_management.mb51", ("material_document_number", "material_document_year")),
    "ME2J_1885": RecordSource("materials_management.me2j", _PURCHASE),
    "ME2J_6400": RecordSource("materials_management.me2j", _PURCHASE),
    "ME2K_1885": RecordSource("materials_management.me2k", (
        *_PURCHASE, "material_code", "vendor_code", "purchasing_organization_code",
    )),
    "ME2M_1885": RecordSource("materials_management.me2m", _ME2M_ROW),
    "ME2M_6400": RecordSource("materials_management.me2m", _ME2M_ROW),
    "ME2N_1885": RecordSource("materials_management.me2n", _PURCHASE),
    "ME80FN_6400": RecordSource("materials_management.me80fn_report", _PURCHASE),
    "MKVZ_6400": RecordSource("materials_management.mkvz", ("vendor_code", "purchasing_organization_code")),
    "QM03_6400": RecordSource("quality_management.qm03", ("notification_number",)),
    "VA05_6400": RecordSource("sales_distribution.va05", ("sales_document_number", "customer_code", "material_code")),
    "VCUST_6400": RecordSource("sales_distribution.vcust", ("customer_account_number",)),
    "ZMM173_6400": RecordSource("custom_reports.zmm173", ("plant_customer_account_number", "plant_vendor_account_number")),
}


def _value(row: dict[str, Any], field: str) -> str:
    value = row.get(field)
    return "" if value is None else str(value).strip()


def _number(value: str) -> str:
    return value.lstrip("0") if value.isascii() and value.isdigit() else ""


def _vendor_keys(vendor: str, company: str, organization: str = "") -> set[str]:
    if not vendor:
        return set()
    keys = {f"LFA1_{vendor}", f"LFB1_{vendor}{company}"}
    if organization:
        keys.add(f"LFM1_{vendor}{organization}")
    return keys


def _objects(row: dict[str, Any], company: str, vendor: str) -> set[str]:
    links = _vendor_keys(vendor, company, _value(row, "purchasing_organization_code"))
    if purchase := _number(_value(row, "purchasing_document_number")):
        links.add(f"BUS2012_{purchase}")
    if material := _value(row, "material_code"):
        links.add(f"BUS1001006_{material}")
    return links


def _reference(row: dict[str, Any]) -> tuple[str, str, str]:
    document = _number(_value(row, "originating_document_number"))
    year = _value(row, "reference_fiscal_year")
    company = _value(row, "reference_company_code")
    return document, year, company


def matching_files(
    dataset: str, company: str, row: dict[str, Any], files: dict[int, ArchiveFile],
) -> list[ArchiveFile]:
    """Link only the object type and complete object key proved by this row."""
    candidates = [file for file in files.values() if file.folder == dataset]
    purchase = _number(_value(row, "purchasing_document_number"))
    keys: set[str] = set()
    if dataset in {"CJI3_6400", "ME2J_6400", "ME2N_1885"} and purchase:
        keys.add(purchase)
    if dataset == "ME2J_1885" and purchase:
        keys.add(f"Purchase/{purchase}")
    if dataset == "CJI3_1885":
        if purchase:
            keys.add(f"PO/{purchase}")
        document, year, ref_company = _reference(row)
        if document and year and ref_company == company and _value(row, "reference_document_type") == "R":
            keys.add(f"FI/{company}_{document}_{year}")
    if dataset.startswith("KSB1_"):
        account = _number(_value(row, "offsetting_account_code"))
        account_type = _value(row, "offsetting_account_type_code")
        keys.update(_objects(row, company, account if account_type == "K" else ""))
        if account and account_type == "D":
            keys.add(f"KNA1_{account}")
        document, year, ref_company = _reference(row)
        transaction = _value(row, "reference_transaction_code")
        if document and year:
            if transaction == "BKPF" and ref_company == company:
                keys.add(f"BKPF_{company}{document.zfill(10)}{year}")
            elif transaction == "RMRP":
                keys.add(f"BUS2081_{document.zfill(10)}{year}")
            elif transaction == "MKPF":
                keys.add(f"BUS2017_{document.zfill(10)}{year}")
    if dataset in {"MB51_1885", "ME2K_1885", "MKVZ_6400", "ME80FN_6400"}:
        keys.update(_objects(row, company, _number(_value(row, "vendor_code"))))
    if dataset == "MB51_6400":
        document = _number(_value(row, "material_document_number"))
        year = _value(row, "material_document_year")
        if document and year:
            keys.add(f"{document.zfill(10)}-{year}")
    if dataset == "ZMM173_6400":
        for field, prefix in (("plant_customer_account_number", "KNA1"), ("plant_vendor_account_number", "LFA1")):
            if account := _number(_value(row, field)):
                keys.add(f"related_objects/{prefix}_{account}")
    if dataset == "VA05_6400":
        if customer := _number(_value(row, "customer_code")):
            keys.add(f"related_objects/KNA1_{customer}")
        if material := _value(row, "material_code"):
            keys.add(f"related_objects/BUS1001006_{material}")
    if dataset == "KE5Z_1885":
        return _profit_center_files(row, candidates)
    order = _number(_value(row, "sales_document_number")) if dataset == "VA05_6400" else ""
    matches = []
    for file in candidates:
        path = PurePosixPath(file.relative_path).relative_to(dataset)
        if path.parent.as_posix() in keys or (order and len(path.parts) == 1 and path.name.startswith(f"{order.zfill(10)}__")):
            matches.append(file)
    return matches


def _profit_center_files(row: dict[str, Any], candidates: list[ArchiveFile]) -> list[ArchiveFile]:
    document = _number(_value(row, "source_reference_document_number"))
    year = _value(row, "reference_fiscal_year")
    kind = _value(row, "reference_transaction_type")
    if not document or not year:
        return []
    if kind == "RMRP":
        return [file for file in candidates if PurePosixPath(file.relative_path).parent.as_posix() ==
                f"KE5Z_1885/mir4_invoices/{document.zfill(10)}_{year}"]
    if kind == "BKPF":
        prefix = re.compile(rf"^\d+_1885_{document.zfill(10)}_{year}__")
        return [file for file in candidates if PurePosixPath(file.relative_path).parent.as_posix() ==
                f"KE5Z_1885/fb03_fi/{document.zfill(10)}" and prefix.match(file.title)]
    return []
