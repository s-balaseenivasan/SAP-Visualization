"""SQL predicates for the same archived object keys used by record details."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from app.attachments.archive_index import ArchiveFile, read_archive_index
from app.attachments.record_links import RECORD_SOURCES
from app.attachments.serving import EXECUTABLE_SUFFIXES, MAX_SERVED_BYTES
from app.attachments.trace import TRACE_DATASET


@dataclass(frozen=True)
class RecordAttachmentFilter:
    sql: str
    params: dict[str, object]


def supports_record_filter(dataset: str, table: str) -> bool:
    source = RECORD_SOURCES.get(dataset)
    if source is not None:
        return source.table == table
    return dataset == TRACE_DATASET and table == "custom_reports.zqm36"


def _files(root: Path, dataset: str, withheld: set[str]) -> list[ArchiveFile]:
    folders = {"QM03_DR509", "QM03_NCR_DETAILS"} if dataset == "QM03_6400" else {dataset}
    result = []
    root = root.resolve()
    for file in read_archive_index(root).values():
        if (file.folder not in folders or file.suffix in EXECUTABLE_SUFFIXES
                or file.sha256 in withheld or file.size_bytes > MAX_SERVED_BYTES):
            continue
        try:
            target = (root / file.relative_path).resolve()
            if target.is_relative_to(root) and target.is_file() and target.stat().st_size == file.size_bytes:
                result.append(file)
        except OSError:
            continue
    return result


def _database_evidence(dataset: str, table: str) -> str:
    # `table` was matched to a fixed entry in the record-source registry.
    stamp = "concat_ws(chr(31), {}, a.{}, a.{}) = ANY(:record_att_evidence)"
    path = "replace(a.relative_file_path, chr(92), '/')"
    if dataset == "QM03_6400":
        identity = stamp.format("'QM03_' || a.source_dataset || '/' || " + path, "file_size_bytes", "file_sha256")
        return ("EXISTS (SELECT 1 FROM quality_management.qm03_attachment a "  # noqa: S608
                f"WHERE a.dataset_version_id = {table}.dataset_version_id "
                f"AND a.notification_number = {table}.notification_number AND {identity})")
    if dataset == "VCUST_6400":
        identity = stamp.format("'VCUST_6400/' || " + path, "file_size_bytes", "file_sha256")
        return ("EXISTS (SELECT 1 FROM sales_distribution.vcust_attachment a "  # noqa: S608
                f"WHERE a.dataset_version_id = {table}.dataset_version_id "
                f"AND a.customer_account_number = {table}.customer_account_number AND {identity})")
    identity = stamp.format("a.archive_relative_path", "size_bytes", "content_sha256")
    vendor = f"lpad({table}.vendor_code, 10, '0')"
    purchase = f"lpad({table}.purchasing_document_number, 10, '0')"
    return ("EXISTS (SELECT 1 FROM materials_management.me2m_attachment a "  # noqa: S608
            f"WHERE a.line_item_version_id = {table}.dataset_version_id AND a.company_code = {table}.company_code "
            f"AND {table}.record_source = 'me2m_item' AND {identity} AND ("
            f"(a.sap_object_type = 'BUS2012' AND a.object_key = {purchase}) OR "
            f"(a.sap_object_type = 'LFA1' AND a.object_key = {vendor}) OR "
            f"(a.sap_object_type = 'LFM1' AND a.object_key = {vendor} || {table}.purchasing_organization_code) OR "
            f"(a.sap_object_type = 'LFB1' AND a.object_key = {vendor} || {table}.company_code) OR "
            f"(a.sap_object_type = 'BUS1001006' AND a.object_key = {table}.material_code)))")


def record_attachment_filter(
    root: Path, dataset: str, table: str, company: str, withheld: set[str],
) -> RecordAttachmentFilter:
    if not supports_record_filter(dataset, table):
        raise ValueError("No record attachment filter for this table")
    files = _files(root, dataset, withheld)
    if not files:
        return RecordAttachmentFilter("FALSE", {})
    if dataset in {"QM03_6400", "VCUST_6400", "ME2M_1885", "ME2M_6400"}:
        evidence = [f"{file.relative_path}\x1f{file.size_bytes}\x1f{file.sha256}" for file in files]
        return RecordAttachmentFilter(_database_evidence(dataset, table), {"record_att_evidence": evidence})

    relative_paths = [PurePosixPath(file.relative_path).relative_to(dataset) for file in files]
    parents = {path.parent.as_posix() for path in relative_paths}
    conditions: list[str] = []
    params: dict[str, object] = {}

    def col(name: str) -> str:
        return f"btrim({table}.{name}::text)"

    def number(name: str) -> str:
        return f"ltrim({col(name)}, '0')"

    def contains(expr: str, values: set[str], guard: str = "") -> None:
        if values:
            name = f"record_att_{len(params)}"
            params[name] = sorted(values)
            conditions.append(f"({guard + ' AND ' if guard else ''}{expr} = ANY(:{name}))")

    def keys(prefix: str) -> set[str]:
        return {parent[len(prefix):] for parent in parents if parent.startswith(prefix)}

    def vendor_keys(vendor: str, organization: str | None, guard: str = "") -> None:
        contains(vendor, keys("LFA1_"), guard)
        contains(vendor, {key[:-4] for key in keys("LFB1_") if key.endswith(company)}, guard)
        if organization:
            contains(f"{vendor} || {organization}", keys("LFM1_"), guard)

    def vendor_org_from_po(vendor: str, guard: str = "") -> None:
        organizations = keys("LFM1_")
        if not organizations:
            return
        # Only inspect purchasing rows for vendors actually named by the LFM1 index.
        owners = {key[:-4] for key in organizations}
        po_vendor = ("(SELECT CASE WHEN count(DISTINCT m.purchasing_organization_code) = 1 "  # noqa: S608
                     "THEN min(m.purchasing_organization_code) END FROM materials_management.me2m m "
                     f"WHERE m.company_code = {table}.company_code AND m.record_source = 'me2m_item' "
                     f"AND m.purchasing_document_number = {table}.purchasing_document_number "
                     f"AND ltrim(m.vendor_code, '0') = {vendor})")
        owner_param = f"record_att_{len(params)}"
        params[owner_param] = sorted(owners)
        contains(f"{vendor} || {po_vendor}", organizations,
                 f"{guard + ' AND ' if guard else ''}{vendor} = ANY(:{owner_param})")

    purchase = number("purchasing_document_number")
    ref_number = number("originating_document_number")
    ref_year = col("reference_fiscal_year")
    if dataset in {"CJI3_6400", "ME2J_6400", "ME2N_1885"}:
        contains(purchase, {parent for parent in parents if parent.isdigit()})
    if dataset == "ME2J_1885":
        contains(purchase, keys("Purchase/"))
    if dataset == "CJI3_1885":
        contains(purchase, keys("PO/"))
        contains(f"{col('reference_company_code')} || '_' || {ref_number} || '_' || {ref_year}",
                 {key for key in keys("FI/") if key.startswith(company + "_")},
                 f"{col('reference_document_type')} = 'R'")
    if dataset.startswith("KSB1_"):
        code = col("reference_transaction_code")
        origin = f"lpad({ref_number}, 10, '0') || {ref_year}"
        contains(f"{col('reference_company_code')} || {origin}", keys("BKPF_"),
                 f"{code} = 'BKPF' AND {col('reference_company_code')} = {table}.company_code")
        contains(origin, keys("BUS2081_"), f"{code} = 'RMRP'")
        contains(origin, keys("BUS2017_"), f"{code} = 'MKPF'")
        vendor = number("offsetting_account_code")
        vendor_guard = f"{col('offsetting_account_type_code')} = 'K'"
        vendor_keys(vendor, None, vendor_guard)
        vendor_org_from_po(vendor, vendor_guard)
        contains(vendor, keys("KNA1_"), f"{col('offsetting_account_type_code')} = 'D'")
        contains(purchase, keys("BUS2012_"))
        contains(col("material_code"), keys("BUS1001006_"))
    if dataset in {"MB51_1885", "ME2K_1885", "MKVZ_6400", "ME80FN_6400"}:
        contains(purchase, keys("BUS2012_"))
        contains(col("material_code"), keys("BUS1001006_"))
        vendor = number("vendor_code")
        org = col("purchasing_organization_code") if dataset in {"ME2K_1885", "MKVZ_6400"} else None
        vendor_keys(vendor, org)
        if dataset == "MB51_1885":
            vendor_org_from_po(vendor)
    if dataset == "MB51_6400":
        contains(f"lpad({number('material_document_number')}, 10, '0') || '-' || {col('material_document_year')}", parents)
    if dataset == "ZMM173_6400":
        contains(number("plant_customer_account_number"), keys("related_objects/KNA1_"))
        contains(number("plant_vendor_account_number"), keys("related_objects/LFA1_"))
    if dataset == "VA05_6400":
        contains(number("customer_code"), keys("related_objects/KNA1_"))
        contains(col("material_code"), keys("related_objects/BUS1001006_"))
        orders = {path.name.split("__", 1)[0] for path in relative_paths if len(path.parts) == 1 and "__" in path.name}
        contains(f"lpad({number('sales_document_number')}, 10, '0')", orders)
    if dataset == TRACE_DATASET:
        contains(number("vendor_number"), keys("related_objects/LFA1_"))
        contains(purchase, keys("related_objects/BUS2012_"))
        materials = keys("related_objects/BUS1001006_")
        contains(col("component_material_number"), materials)
        contains(col("final_material_number"), materials)
    if dataset == "KE5Z_1885":
        origin = f"lpad({number('source_reference_document_number')}, 10, '0') || '_' || {ref_year}"
        transaction = col("reference_transaction_type")
        contains(origin, keys("mir4_invoices/"), f"{transaction} = 'RMRP'")
        refs = {
            f"{match[1]}_{match[2]}" for path in relative_paths
            if path.parts[0] == "fb03_fi" and (match := re.match(r"^\d+_1885_(\d{10})_(\d{4})__", path.name))
            and path.parent.name == match[1]
        }
        contains(origin, refs, f"{transaction} = 'BKPF'")
    return RecordAttachmentFilter(" OR ".join(conditions) or "FALSE", params)
