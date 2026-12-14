"""ME2J_6400: SAP's own list totals vs the PROCESSED package, independently of the extractor.

The extractor's reconciliation (reconciliation_sap_totals.csv, "750 match") compares SAP's totals
with ITS OWN reading of the lines. This script reads SAP's total lines straight from the raw
halves in raw/ME2J_gNNN_{A,B}.txt and recomputes each total from Data/ME2J's CSV, so the
package is measured against SAP and not against the tool that produced it.

Raw layout (measured): CRLF lines, TAB-separated, two leading cells then the columns in the
order of the half's .meta.tsv (UTF-16, `col<TAB>TECH<TAB>label`). A data line has a
DD.MM.YYYY date in its first column; a total line has none and carries a unit or currency in a
key column plus numeric values. Counts data lines per half too. Read-only. Prints JSON.
"""
from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

csv.field_size_limit(1 << 30)
DATA = Path(__file__).resolve().parent.parent / "Data"
RAW = DATA / "ME2J_6400/ME2J_6400/ME2J_6400_20090701_20240331/raw"
PKG = DATA / "ME2J/data/6400/me2j_6400_2009-07_to_2024-03.csv"
MAP = DATA / "ME2J/metadata/me2j_column_mapping.csv"
DATE = re.compile(r"^\d{2}\.\d{2}\.\d{4}$")
ENCODINGS: dict[str, str] = {}
KEY_COLS = {"MEINS", "WAERS", "BPRME", "LMEIN"}


def num(s: str) -> Decimal | None:
    t = s.strip().replace(",", "")
    if not t:
        return None
    if t.endswith("-"):
        t = "-" + t[:-1]
    try:
        return Decimal(t)
    except InvalidOperation:
        return None


def half(path: Path) -> tuple[list[str], list[list[str]], int, list[str]]:
    meta = (path.parent / (path.name + ".meta.tsv")).read_text(encoding="utf-16").splitlines()
    cols = [ln.split("\t")[1] for ln in meta if ln.startswith("col\t")]
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
        ENCODINGS[path.name] = "utf-8"
    except UnicodeDecodeError:
        text = raw.decode("cp1252")
        ENCODINGS[path.name] = "cp1252"
    lines = text.split("\r\n")
    totals, data, other = [], 0, []
    for ln in lines:
        f = ln.split("\t")
        if len(f) < 3:
            continue
        body = f[2:]
        if DATE.match(body[0].strip()):
            data += 1
        elif body[0].strip() == "" and any(num(x) is not None for x in body):
            totals.append(body)
        elif ln.strip() and not body[0].strip().startswith(("Doc. Date", "Purch.Doc.")):
            other.append(ln[:80])
    return cols, totals, data, other


def main() -> None:
    tech2name = {r["sap_technical_name"]: r["english_column_name"]
                 for r in csv.DictReader(open(MAP, encoding="utf-8-sig"))}
    rows_by_part: dict[str, list[dict]] = defaultdict(list)
    for r in csv.DictReader(open(PKG, encoding="utf-8-sig", newline="")):
        rows_by_part[r["source_project_group"]].append(r)
    res: dict = {"parts": {}, "totals_checked": 0, "totals_equal": 0, "differences": [],
                 "unparsed_lines": Counter()}
    parts = sorted({p.name.split("_")[1] for p in RAW.glob("ME2J_g*_A.txt")})
    for g in parts:
        part = f"ME2J_{g}"
        rows = rows_by_part.get(part, [])
        info: dict = {"package_rows": len(rows)}
        for h in "AB":
            cols, totals, data, other = half(RAW / f"ME2J_{g}_{h}.txt")
            info[f"sap_data_lines_{h}"] = data
            info[f"total_lines_{h}"] = len(totals)
            res["unparsed_lines"][f"{part}_{h}"] = len(other)
            for body in totals:
                keys = {cols[i]: body[i].strip() for i in range(min(len(cols), len(body)))
                        if cols[i] in KEY_COLS and body[i].strip()}
                for i in range(min(len(cols), len(body))):
                    v = num(body[i]) if cols[i] not in KEY_COLS else None
                    if v is None:
                        continue
                    tech = cols[i]
                    name = tech2name.get(tech)
                    if name is None:
                        res["differences"].append([part, h, tech, "unmapped column", str(v)])
                        continue
                    got = Decimal(0)
                    for r in rows:
                        if all((r[tech2name[k]] if k != "WAERS" else r["source_document_currency_code"])
                               == kv for k, kv in keys.items()):
                            got += Decimal(r[name] or 0)
                    res["totals_checked"] += 1
                    if got == v:
                        res["totals_equal"] += 1
                    else:
                        res["differences"].append([part, h, tech, keys, str(v), str(got)])
        res["parts"][part] = info
    res["unparsed_lines"] = {k: v for k, v in res["unparsed_lines"].items() if v}
    res["encodings"] = dict(Counter(ENCODINGS.values()))
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
