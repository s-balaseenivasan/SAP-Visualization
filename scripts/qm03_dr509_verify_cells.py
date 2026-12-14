"""QM03 DR509: package tables vs the extractor's own deliverable QM03_6400_DR509_NCR_all_PDF_fields.xlsx. Read-only.

The deliverable is label-only; each sheet label is mapped to the package column it feeds (explicit map
below, one line per label, by meaning). Rows are paired in sheet order and the notification number of
every pair is checked. Cell rules:
  * text: equal after trimming spaces; WHITESPACE_NORMALISED when only whitespace differs;
    LINE_BREAKS_AS_PIPE when the package wrote each line-break run as ' | ' and every non-whitespace
    character is otherwise equal (the package README documents this);
  * dates DD.MM.YYYY -> ISO; numbers by Decimal; flags 'X'/'YES' -> true, ''/'NO' -> false or NULL.
Every sheet column must be mapped or be empty; package columns with no sheet column are listed.
Usage: python qm03_dr509_verify_cells.py OUT.json
"""
from __future__ import annotations

import csv
import datetime
import json
import re
import sys
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

import openpyxl

DATA = Path(__file__).resolve().parents[1] / "Data"
XL = DATA / "QM03_DR509/QM03_6400_DR509_NCR_all_PDF_fields.xlsx"
PKG = DATA / "QM03/data"
SHEETS = {
    "Defects": ("qm03_defect.csv", {
        "NCR": "notification_number", "Item": "defect_item_number", "Code group": "code_group_code",
        "Defect code": "defect_code", "Defect description": "defect_description", "N Def.": "defect_count",
        "Subset (assembly)": "assembly_material", "Subset qty": "assembly_quantity", "Unit": "unit_of_measure",
        "Long text exists": "has_long_text_flag", "Fault's long description": "long_text_summary",
        "Created by": "created_by_user", "Created on": "created_on_date"}),
    "Containment actions": ("qm03_action_task.csv", {
        "NCR": "notification_number", "N.": "task_item_number", "Task code group": "task_code_group",
        "Task code": "task_code", "Task text": "task_text", "Partner function": "partner_function_code",
        "Responsible": "responsible_partner", "Planned start": "planned_start_date",
        "Planned closing": "planned_finish_date", "Actual closing": "actual_completion_date",
        "Completed by": "completed_by_user", "Created by": "created_by_user", "Created on": "created_on_date"}),
    "Partners": ("qm03_partner.csv", {
        "NCR": "notification_number", "Partner function": "partner_function_code",
        "Function (QM03)": "partner_function_name", "Partner": "partner_identifier",
        "Name (QM03, GEP)": "partner_full_name", "Counter": "partner_counter"}),
    "Long texts": ("qm03_long_text.csv", {
        "NCR": "notification_number", "Text of": "text_subject", "Text": "long_text_content"}),
    "Cost orders": ("qm03_cost_order.csv", {
        "Cost order": "cost_order_number", "Order type": "order_type_code", "Text": "order_description",
        "Company code": "company_code", "Plant": "plant_code", "Planned cost": "planned_cost_amount",
        "Actual cost": "actual_cost_amount", "Currency": "currency_code", "Created by": "created_by_user",
        "Created on": "created_on_date"}),
}


def s(v) -> str:
    if v is None:
        return ""
    if isinstance(v, datetime.datetime):
        return v.strftime("%d.%m.%Y")
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def dec(x: str):
    try:
        return Decimal(x.replace(",", "")) if x.strip() else None
    except InvalidOperation:
        return "BAD"


def same(raw: str, got: str) -> str | None:
    if raw == got or raw.strip(" ") == got:
        return "EQUAL"
    m = re.fullmatch(r"(\d{2})\.(\d{2})\.(\d{4})", raw.strip())
    if m and got == f"{m.group(3)}-{m.group(2)}-{m.group(1)}":
        return "EQUAL"
    if raw.strip().upper() in ("X", "YES") and got == "true":
        return "EQUAL"
    if raw.strip().upper() in ("", "NO") and got in ("false", ""):
        return "EQUAL"
    d1, d2 = dec(raw), dec(got)
    if d1 not in (None, "BAD") and d1 == d2:
        return "EQUAL"
    if "".join(raw.split()) == "".join(got.split()):
        return "WHITESPACE_NORMALISED"
    a = "".join(re.sub(r"\s*[\r\n]+\s*", " | ", raw).split())
    b = "".join(got.split())
    if "\n" in raw and (a == b or ("||" not in a and a == re.sub(r"\|{2,}", "|", b))):
        return "LINE_BREAKS_AS_PIPE"
    return None


def main(out: str) -> None:
    wb = openpyxl.load_workbook(XL, read_only=True)
    res = {}
    for sheet, (fname, mp) in SHEETS.items():
        rows = [[s(v) for v in r] for r in wb[sheet].iter_rows(values_only=True)]
        hs, src = rows[0], rows[1:]
        with open(PKG / fname, encoding="utf-8-sig", newline="") as fh:
            rd = csv.DictReader(fh)
            hp = rd.fieldnames
            pkg = [r for r in rd if r.get("source_dataset", "DR509") == "DR509"]
        unmapped_src = {h: sum(1 for r in src if r[i].strip()) for i, h in enumerate(hs) if h not in mp}
        diff: Counter = Counter()
        acc: Counter = Counter()
        ex: dict = defaultdict(list)
        key_bad = 0
        for r, p in zip(src, pkg):
            if "notification_number" in mp.values() and r[0].lstrip("0") != p["notification_number"].lstrip("0"):
                key_bad += 1
            for i, h in enumerate(hs):
                col = mp.get(h)
                if not col:
                    continue
                c = same(r[i], p[col])
                if c is None:
                    diff[col] += 1
                    if len(ex[col]) < 4:
                        ex[col].append([r[0], r[i][:80], p[col][:80]])
                elif c != "EQUAL":
                    acc[f"{col}:{c}"] += 1
        res[sheet] = {"package": fname, "sheet_rows": len(src), "package_rows": len(pkg), "pairs_key_mismatch": key_bad,
                      "sheet_columns_unmapped_populated": {k: v for k, v in unmapped_src.items() if v},
                      "package_columns_not_in_sheet": [c for c in hp if c not in mp.values()],
                      "differences": dict(diff), "accepted": dict(acc), "examples": dict(ex)}
    Path(out).write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    for k, v in res.items():
        print(k, {x: y for x, y in v.items() if x != "examples"})
        for c, e in v["examples"].items():
            print("   ", c, e[:3])


if __name__ == "__main__":
    main(sys.argv[1])
