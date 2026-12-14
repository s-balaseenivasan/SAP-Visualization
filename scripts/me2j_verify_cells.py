"""Independent full-population check: original ME2J extracts vs processed Data/ME2J CSVs.

Read-only on both trees. Every package column is resolved to its SOURCE column by SAP
technical name, never by the package's own `pos_*_csv`:
  * 6400: the source header carries the name, e.g. "Document Date (BEDAT)";
  * 1885: the source header is label-only, so the name comes from ME2J_1885/Columns.xlsx,
    whose 123 headings were measured equal to the delivered header position by position, with
    123/123 `Lines filled` counts agreeing.
For each cell the expected value is recomputed by an independently written rule and compared.
Also: row counts, widths, provenance, currency RMB->CNY, sums per currency, duplicate keys.
Prints one JSON document.
"""
from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

import openpyxl

csv.field_size_limit(1 << 30)
DATA = Path(__file__).resolve().parent.parent / "Data"
PKG = DATA / "ME2J"
SRC = {
    "1885": DATA / "ME2J_1885/1_Purchasing_documents_per_project_1885.csv",
    "6400": DATA / "ME2J_6400/ME2J_6400/ME2J_6400_20090701_20240331/deliverables/csv/ME2J_final_dataset.csv",
}
OUT = {
    "1885": PKG / "data/1885/me2j_1885_2012-03_to_2024-03.csv",
    "6400": PKG / "data/6400/me2j_6400_2009-07_to_2024-03.csv",
}
MAPPING = list(csv.DictReader(open(PKG / "metadata/me2j_column_mapping.csv", encoding="utf-8-sig")))
TECH = re.compile(r"\(([^()]*)\)\s*$")
TRIMS = {"spaces": " ", "ascii": " \t\r\n", "all": None}


def source_positions(company: str, header: list[str]) -> dict[str, int]:
    """0-based source position per SAP technical name, from the source's own evidence."""
    if company == "6400":
        out = {}
        for i, h in enumerate(header):
            m = TECH.search(h)
            if m:
                out[m.group(1)] = i
        return out
    rows = list(openpyxl.load_workbook(DATA / "ME2J_1885/Columns.xlsx", read_only=True)["Columns"]
                .iter_rows(values_only=True))[1:]
    for r in rows:
        assert header[r[2] - 1] == r[3], f"Columns.xlsx heading differs at {r[2]}"
    return {r[4]: r[2] - 1 for r in rows}


def dec(s: str) -> Decimal | None:
    t = s.strip().replace(",", "")
    if t == "":
        return None
    if t.endswith("-"):
        t = "-" + t[:-1]
    return Decimal(t)


def iso(company: str, s: str) -> str | None:
    t = s.strip()
    if t == "":
        return ""
    if company == "1885":
        m = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", t)
        return f"{m.group(3)}-{m.group(1)}-{m.group(2)}" if m else None
    m = re.fullmatch(r"(\d{2})\.(\d{2})\.(\d{4})", t)
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else None


def check(company: str) -> dict:
    fs = open(SRC[company], encoding="utf-8-sig", newline="")
    fp = open(OUT[company], encoding="utf-8-sig", newline="")
    rs, rp = csv.reader(fs), csv.reader(fp)
    hs, hp = next(rs), next(rp)
    pos = source_positions(company, hs)
    ix = {n: i for i, n in enumerate(hp)}
    res: dict = {"company": company, "src_width": len(hs), "pkg_width": len(hp),
                 "pkg_header_ok": hp == [m["english_column_name"] for m in MAPPING]}
    cols = [(m["english_column_name"], m["postgres_type"], m["sap_technical_name"]) for m in MAPPING]
    missing = [t for _, _, t in cols if t != "-" and t not in pos]
    res["tech_not_in_source"] = missing
    mism: Counter = Counter()
    trim_fit: Counter = Counter()
    samples: dict = {}
    sums: dict = {}
    keys: Counter = Counter()
    widths: Counter = Counter()
    n = 0

    def bad(col: str, exp: str, got: str) -> None:
        mism[col] += 1
        s = samples.setdefault(col, [])
        if len(s) < 3:
            s.append([n, exp, got])

    for s in rs:
        p = next(rp, None)
        n += 1
        if p is None:
            res["pkg_short"] = n
            break
        widths[(len(s), len(p))] += 1
        for name, typ, tech in cols:
            if tech == "-":
                continue
            raw = s[pos[tech]]
            got = p[ix[name]]
            if typ.startswith("numeric"):
                v = dec(raw)
                g = None if got == "" else Decimal(got)
                if v != g:
                    bad(name, raw, got)
            elif typ == "integer":
                t = raw.strip().replace(",", "")
                if ("" if t == "" else str(int(t))) != got:
                    bad(name, raw, got)
            elif typ == "date":
                e = iso(company, raw)
                if e is None or e != got:
                    bad(name, raw, got)
            elif tech == "WAERS":
                e = raw.strip().upper()
                if (("CNY" if e == "RMB" else e) != got
                        or p[ix["source_document_currency_code"]] != raw.strip()):
                    bad(name, raw, got)
            else:
                fits = [k for k, chars in TRIMS.items() if raw.strip(chars) == got]
                if not fits:
                    bad(name, raw, got)
                elif raw.strip(" ") != raw.strip():
                    trim_fit[",".join(fits)] += 1
        if p[ix["company_code"]] != company or p[ix["dataset_id"]] != f"ME2J_{company}" \
                or p[ix["t_code"]] != "ME2J" or p[ix["source_row_no"]] != str(n) \
                or p[ix["source_file"]] != SRC[company].name:
            mism["_provenance"] += 1
        if company == "6400" and p[ix["source_project_group"]] != s[hs.index("Project group")]:
            mism["_project_group"] += 1
        cur = p[ix["document_currency_code"]]
        for c in ("net_order_value_amount", "value_still_to_deliver", "value_still_to_invoice",
                  "order_quantity"):
            k = f"{c}:{cur}" if c != "order_quantity" else c
            sums[k] = sums.get(k, Decimal(0)) + Decimal(p[ix[c]] or 0)
        keys[(p[ix["purchasing_document_number"]], p[ix["purchasing_document_item"]],
              p[ix["account_assignment_sequence_number"]])] += 1
    extra = sum(1 for _ in rp)
    res.update({"rows": n, "pkg_extra_rows": extra, "widths": {str(k): v for k, v in widths.items()},
                "mismatches": dict(mism), "samples": samples,
                "whitespace_cells_trim_rules_fitting": dict(trim_fit),
                "duplicate_keys_doc_item_zekkn": sum(1 for v in keys.values() if v > 1),
                "sums": {k: str(v) for k, v in sorted(sums.items())}})
    return res


if __name__ == "__main__":
    print(json.dumps([check(c) for c in (sys.argv[1:] or ["1885", "6400"])], indent=1))
