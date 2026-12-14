"""Independent full-population check: original FBL1N extracts vs the processed Data/FBL1N package.

Read-only on both trees. The package combines both companies in one folder:
    Data/FBL1N/data/fbl1n_vendor_line_item_6400.csv  <- Data/FBL1N_6400/FBL1N_6400_2009-07-01_2024-03-31.csv
    Data/FBL1N/data/fbl1n_vendor_line_item_1885.csv  <- Data/FBL1N_1885/<run>/deliverables/csv/FBL1N_final_dataset.csv

Column resolution is by SAP technical name, never by the package's own positions:
  * 1885 - the delivered header carries `Label (TECH)`, so the name is read from the header;
  * 6400 - the delivered header is LABEL_ONLY with duplicate labels, so the name comes from
    FBL1N_6400/Columns.xlsx, which is FIRST checked position by position against the delivered
    header (heading equal) AND against the data (its `Lines filled` equal to the measured
    non-empty count at that position). Only if both hold for all 177 positions is it used.

Row pairing: 6400 by `source_row_number` == data-row index of the source CSV (real CSV reader);
1885 by `source_row_number` == the deliverable's `Row no.`, with `source_file_name` == `Source file`.
Every source row must be paired exactly once and no package row may lack a source row.

Per cell the expected value is recomputed by an independently written rule (by the package
column's declared postgres type) and every difference is CLASSIFIED:
  date    - DD.MM.YYYY, MM/DD/YYYY (proven month-first for 6400), YYYY-MM-DD -> ISO. A source date
            the package nulled is QUARANTINED_PRESERVED only if anomalous_date_fields_json holds the
            exact raw source value; otherwise LOST.
  numeric - Decimal; thousands commas removed; trailing minus moved. `/rate` nulled with the raw
            value kept in source_exchange_rate_raw is QUARANTINED_PRESERVED.
  text    - exact; else TRIM (equal after strip), CTRL (equal after CR/LF/TAB/NUL -> space), OTHER.
  WAERS/PSWSL - RMB -> CNY allowed only when the source_* companion holds RMB.
Also: per-column Decimal totals source vs package, DMSHB by HWAER, WRSHB by WAERS.
Prints one JSON document; writes it to OUT if given.
"""

from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

csv.field_size_limit(1 << 30)

ROOT = Path(__file__).resolve().parents[1] / "Data"
PKG = ROOT / "FBL1N"
SRC_6400 = ROOT / "FBL1N_6400" / "FBL1N_6400_2009-07-01_2024-03-31.csv"
MAP_6400 = ROOT / "FBL1N_6400" / "Columns.xlsx"
SRC_1885_RUNS = sorted((ROOT / "FBL1N_1885").glob("FBL1N_1885_*"))
TECH_RE = re.compile(r"^(.*)\(([A-Z0-9_/]+)\)\s*$")
BARE_TECH_RE = re.compile(r"^[A-Z][A-Z0-9_/]+$")  # SAP delivered some columns with no label
MAX_EXAMPLES = 5


def dec(raw: str) -> Decimal | None:
    s = raw.strip().replace(",", "")
    if s == "":
        return None
    if s.endswith("-"):
        s = "-" + s[:-1]
    try:
        return Decimal(s)
    except InvalidOperation:
        raise ValueError(raw) from None


def iso_date(raw: str) -> str | None:
    s = raw.strip()
    if s == "":
        return None
    m = re.fullmatch(r"(\d{2})\.(\d{2})\.(\d{4})", s)
    if m:
        return f"{m[3]}-{m[2]}-{m[1]}"
    m = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", s)
    if m:  # month-first, proven for FBL1N_6400 (CLAUDE.md)
        return f"{m[3]}-{m[1]}-{m[2]}"
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return s
    raise ValueError(raw)


def ctrl(s: str) -> str:
    return re.sub(r"[\r\n\t\x00]", " ", s)


class Result:
    def __init__(self) -> None:
        self.classes: dict[str, Counter] = defaultdict(Counter)
        self.examples: dict[str, list] = defaultdict(list)
        self.cells = 0

    def note(self, col: str, cls: str, ex: object) -> None:
        self.classes[col][cls] += 1
        key = f"{col}:{cls}"
        if len(self.examples[key]) < MAX_EXAMPLES:
            self.examples[key].append(ex)


def compare_cell(res: Result, col: str, ptype: str, tech: str, src: str, pkg: str,
                 prow: dict, rowref: object) -> None:
    res.cells += 1
    if ptype == "date":
        try:
            exp = iso_date(src)
        except ValueError:
            exp = "UNPARSEABLE"
        got = pkg or None
        if exp == got:
            return
        if got is None and src.strip():
            js = prow.get("anomalous_date_fields_json") or ""
            try:
                kept = json.loads(js).get(tech) if js else None
            except json.JSONDecodeError:
                kept = None
            if kept == src.strip():
                res.note(col, "QUARANTINED_PRESERVED", (rowref, src))
                return
        res.note(col, "DIFF", (rowref, src, pkg))
        return
    if ptype.startswith(("numeric", "integer", "smallint", "bigint")):
        try:
            exp_d = dec(src)
        except ValueError:
            if pkg == "" and prow.get("source_exchange_rate_raw", "") == src.strip():
                res.note(col, "QUARANTINED_PRESERVED", (rowref, src))
                return
            res.note(col, "UNPARSEABLE_SOURCE", (rowref, src, pkg))
            return
        try:
            got_d = dec(pkg)
        except ValueError:
            res.note(col, "UNPARSEABLE_PACKAGE", (rowref, src, pkg))
            return
        if exp_d != got_d:
            res.note(col, "DIFF", (rowref, src, pkg))
        return
    # text / code
    if src == pkg:
        return
    if tech in ("WAERS", "PSWSL") and src.strip() == "RMB" and pkg == "CNY":
        comp = "source_document_currency_code" if tech == "WAERS" else "source_general_ledger_currency_code"
        kept = prow.get(comp) == "RMB" or prow.get("source_currency_code") == "RMB"
        res.note(col, "RMB_TO_CNY_PRESERVED" if kept else "RMB_TO_CNY_NOT_PRESERVED",
                 (rowref, src, pkg))
        return
    if src.strip() == pkg.strip():
        res.note(col, "TRIM", (rowref, repr(src), repr(pkg)))
    elif ctrl(src).strip() == ctrl(pkg).strip() or ctrl(src).strip() == pkg.strip():
        res.note(col, "CTRL_SANITISED", (rowref, repr(src), repr(pkg)))
    elif " ".join(src.split()) == " ".join(pkg.split()):  # str.split() also splits on NBSP
        res.note(col, "WHITESPACE_COLLAPSED", (rowref, repr(src), repr(pkg)))
    else:
        res.note(col, "DIFF", (rowref, repr(src), repr(pkg)))


def load_map() -> list[dict]:
    with open(PKG / "metadata" / "fbl1n_columns.csv", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def totals_add(tot: dict, key: str, val: str) -> None:
    try:
        d = dec(val)
    except ValueError:
        return
    if d is not None:
        tot[key] += d


def verify_6400(cmap: list[dict]) -> dict:
    import openpyxl

    wb = openpyxl.load_workbook(MAP_6400, read_only=True)
    xrows = [r for r in wb.worksheets[0].iter_rows(values_only=True)][1:]
    xrows = [r for r in xrows if r and r[0] is not None]
    out: dict = {"source": str(SRC_6400), "map_entries": len(xrows)}

    with open(SRC_6400, encoding="utf-8-sig", newline="") as fh:
        header = next(csv.reader(fh))
    out["source_columns"] = len(header)
    head_mismatch = [(int(r[0]), r[1], header[int(r[0]) - 1]) for r in xrows
                     if (r[1] or "").strip() != header[int(r[0]) - 1].strip()]
    out["map_heading_mismatches"] = head_mismatch
    techs = [r[2] for r in xrows]
    out["map_duplicate_tech_names"] = [t for t, c in Counter(techs).items() if c > 1]
    pos_of = {r[2]: int(r[0]) - 1 for r in xrows}

    sap_cols = [c for c in cmap if c["sap_field_name"]]
    unmapped_pkg = [c["column_name"] for c in sap_cols if c["sap_field_name"] not in pos_of]
    unmapped_src = [t for t in pos_of if t not in {c["sap_field_name"] for c in sap_cols}]
    out["package_columns_without_source"] = unmapped_pkg
    out["source_columns_not_in_package"] = unmapped_src
    heading_vs_pkg = [(c["column_name"], c["sap_heading_6400"], header[pos_of[c["sap_field_name"]]])
                      for c in sap_cols if c["sap_field_name"] in pos_of
                      and (c["sap_heading_6400"] or "") != header[pos_of[c["sap_field_name"]]].strip()]
    out["package_heading_vs_delivered_header"] = heading_vs_pkg

    filled = Counter()
    res = Result()
    src_tot: dict = defaultdict(Decimal)
    pkg_tot: dict = defaultdict(Decimal)
    width = Counter()
    pairing_errors: list = []
    src_n = pkg_n = 0
    pkg_path = PKG / "data" / "fbl1n_vendor_line_item_6400.csv"
    with open(SRC_6400, encoding="utf-8-sig", newline="") as sf, \
            open(pkg_path, encoding="utf-8", newline="") as pf:
        sr = csv.reader(sf)
        next(sr)
        pr = csv.DictReader(pf)
        out["package_header_equals_map"] = pr.fieldnames == [c["column_name"] for c in cmap]
        for srow in sr:
            src_n += 1
            width[len(srow)] += 1
            for i, v in enumerate(srow):
                if v.strip():
                    filled[i] += 1
            prow = next(pr, None)
            if prow is None:
                pairing_errors.append(("SOURCE_ROW_WITHOUT_PACKAGE_ROW", src_n))
                continue
            pkg_n += 1
            if (prow["source_row_number"] != str(src_n) or prow["source_company_code"] != "6400"
                    or prow["source_file_name"] != SRC_6400.name):
                if len(pairing_errors) < 50:
                    pairing_errors.append(("PAIRING", src_n, prow["source_row_number"],
                                           prow["source_file_name"]))
                continue
            if len(srow) != len(header):
                res.note("_row", "WIDTH", (src_n, len(srow)))
                continue
            for c in sap_cols:
                p = pos_of.get(c["sap_field_name"])
                if p is None:
                    continue
                col = c["column_name"]
                compare_cell(res, col, c["postgres_type"], c["sap_field_name"], srow[p], prow[col],
                             prow, src_n)
                if c["postgres_type"].startswith("numeric"):
                    totals_add(src_tot, col, srow[p])
                    totals_add(pkg_tot, col, prow[col])
            totals_add(src_tot, "DMSHB|" + srow[pos_of["HWAER"]].strip(), srow[pos_of["DMSHB"]])
            totals_add(pkg_tot, "DMSHB|" + prow["local_currency_code"], prow["local_currency_amount"])
            w = srow[pos_of["WAERS"]].strip()
            totals_add(src_tot, "WRSHB|" + ("CNY" if w == "RMB" else w), srow[pos_of["WRSHB"]])
            totals_add(pkg_tot, "WRSHB|" + prow["document_currency_code"], prow["document_currency_amount"])
        extra = sum(1 for _ in pr)
    out.update(source_rows=src_n, package_rows=pkg_n + extra, package_rows_without_source=extra,
               source_widths=dict(width), pairing_errors=pairing_errors)
    lf = [(int(r[0]), r[2], r[4], filled[int(r[0]) - 1]) for r in xrows
          if r[4] is not None and int(r[4]) != filled[int(r[0]) - 1]]
    out["map_lines_filled_mismatches"] = lf
    out["map_position_verified"] = not head_mismatch and not lf and len(xrows) == len(header)
    out.update(_summarise(res, src_tot, pkg_tot))
    return out


def verify_1885(cmap: list[dict]) -> dict:
    out: dict = {"runs": []}
    src_rows: dict[str, list] = {}
    tech_pos: dict[str, int] | None = None
    for run in SRC_1885_RUNS:
        f = run / "deliverables" / "csv" / "FBL1N_final_dataset.csv"
        with open(f, encoding="utf-8-sig", newline="") as fh:
            r = csv.reader(fh)
            h = next(r)
            rows = list(r)
        out["runs"].append({"file": str(f), "columns": len(h), "rows": len(rows)})
        if not rows:
            continue
        tp: dict[str, int] = {}
        for i, cell in enumerate(h):
            m = TECH_RE.match(cell)
            tech = m[2] if m else (cell.strip() if BARE_TECH_RE.match(cell.strip()) else None)
            if tech:
                if tech in tp:
                    out.setdefault("duplicate_tech_in_header", []).append(tech)
                tp[tech] = i
        tp["_ROWNO"] = h.index("Row no.")
        tp["_FILE"] = h.index("Source file")
        tp["_DUP"] = h.index("Duplicate status")
        tp["_DUPGRP"] = h.index("Duplicate group")
        tp["_CHECK"] = h.index("Checks")
        if tech_pos is not None and tp != tech_pos:
            out["runs_differ_in_layout"] = True
        tech_pos = tp
        for row in rows:
            key = row[tp["_ROWNO"]]
            if key in src_rows:
                out.setdefault("duplicate_row_no", []).append(key)
            src_rows[key] = row
    assert tech_pos is not None
    sap_cols = [c for c in cmap if c["sap_field_name"]]
    out["package_columns_without_source"] = [c["column_name"] for c in sap_cols
                                             if c["sap_field_name"] not in tech_pos]
    mapped = {c["sap_field_name"] for c in sap_cols}
    out["source_columns_not_in_package"] = [t for t in tech_pos if not t.startswith("_") and t not in mapped]

    res = Result()
    src_tot: dict = defaultdict(Decimal)
    pkg_tot: dict = defaultdict(Decimal)
    seen: Counter = Counter()
    pairing_errors: list = []
    pkg_n = 0
    with open(PKG / "data" / "fbl1n_vendor_line_item_1885.csv", encoding="utf-8", newline="") as pf:
        pr = csv.DictReader(pf)
        out["package_header_equals_map"] = pr.fieldnames == [c["column_name"] for c in cmap]
        for prow in pr:
            pkg_n += 1
            key = prow["source_row_number"]
            srow = src_rows.get(key)
            seen[key] += 1
            if srow is None or srow[tech_pos["_FILE"]] != prow["source_file_name"] \
                    or prow["source_company_code"] != "1885":
                pairing_errors.append(("PAIRING", key, prow["source_file_name"]))
                continue
            for pcol, sk in (("source_duplicate_status", "_DUP"), ("source_duplicate_group", "_DUPGRP"),
                             ("source_check_status", "_CHECK")):
                compare_cell(res, pcol, "text", sk, srow[tech_pos[sk]], prow[pcol], prow, key)
            for c in sap_cols:
                p = tech_pos.get(c["sap_field_name"])
                if p is None:
                    continue
                col = c["column_name"]
                compare_cell(res, col, c["postgres_type"], c["sap_field_name"], srow[p], prow[col],
                             prow, key)
                if c["postgres_type"].startswith("numeric"):
                    totals_add(src_tot, col, srow[p])
                    totals_add(pkg_tot, col, prow[col])
            totals_add(src_tot, "DMSHB|" + srow[tech_pos["HWAER"]].strip(), srow[tech_pos["DMSHB"]])
            totals_add(pkg_tot, "DMSHB|" + prow["local_currency_code"], prow["local_currency_amount"])
            w = srow[tech_pos["WAERS"]].strip()
            totals_add(src_tot, "WRSHB|" + ("CNY" if w == "RMB" else w), srow[tech_pos["WRSHB"]])
            totals_add(pkg_tot, "WRSHB|" + prow["document_currency_code"], prow["document_currency_amount"])
    out.update(source_rows=len(src_rows), package_rows=pkg_n,
               source_rows_never_paired=sorted(set(src_rows) - set(seen), key=int)[:50],
               source_rows_paired_more_than_once=[k for k, v in seen.items() if v > 1][:50],
               pairing_errors=pairing_errors[:50], pairing_error_count=len(pairing_errors))
    out.update(_summarise(res, src_tot, pkg_tot))
    return out


def _summarise(res: Result, src_tot: dict, pkg_tot: dict) -> dict:
    tot_diff = {k: [str(src_tot.get(k, 0)), str(pkg_tot.get(k, 0))]
                for k in set(src_tot) | set(pkg_tot) if src_tot.get(k, 0) != pkg_tot.get(k, 0)}
    by_class = Counter()
    for cnt in res.classes.values():
        by_class.update(cnt)
    return {
        "cells_compared": res.cells,
        "difference_classes": dict(by_class),
        "differences_by_column": {k: dict(v) for k, v in res.classes.items()},
        "examples": res.examples,
        "totals_compared": len(set(src_tot) | set(pkg_tot)),
        "totals_differing": tot_diff,
        "currency_totals_source": {k: str(v) for k, v in sorted(src_tot.items()) if "|" in k},
    }


def main() -> None:
    cmap = load_map()
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    result = {}
    if which in ("all", "1885"):
        result["1885"] = verify_1885(cmap)
    if which in ("all", "6400"):
        result["6400"] = verify_6400(cmap)
    text = json.dumps(result, indent=1, default=str)
    if len(sys.argv) > 2:
        Path(sys.argv[2]).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
