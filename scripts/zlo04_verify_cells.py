"""ZLO04 (purchasing orgs 9004 + 9009): full-population check of the 7 package tables against the 14
delivered `;`-separated CSVs. Read-only.

Columns: every delivered header cell is `Label (TECH)`; each package column is resolved through
`schema/zlo04_column_catalog.csv` `sap_field` -> TECH. Never by position or value.
Rows: the package keeps the source order (9004 file, then 9009 file). Each package row is paired with
the next source row and its key columns are checked, so an order assumption that fails shows up as
KEY_MISMATCH, never as silent value differences. EINA: a 9009 row whose INFNR was already delivered by
9004 must be identical cell-for-cell to that 9004 row (the package says it merged 10,027 such rows and
marks the kept row `9004,9009`); it is checked, not assumed.

Usage: python zlo04_verify_cells.py OUT.json
"""
from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

import fbl1n_verify_cells as base

csv.field_size_limit(1 << 30)
DATA = Path(__file__).resolve().parents[1] / "Data"
SRC = DATA / "ZLO04_9004_9009_Export/ZLO04_9004_9009_Export"
PKG = DATA / "ZLO04"
TABLES = [("zlo04_info_record_list", "list", ["LIFNR", "MATNR"]), ("zlo04_a017_plant_condition", "A017", ["KNUMH"]),
          ("zlo04_a018_org_condition", "A018", ["KNUMH"]), ("zlo04_eina_info_record", "EINA", ["INFNR"]),
          ("zlo04_eine_purchasing_org", "EINE", ["INFNR", "EKORG"]), ("zlo04_konh_condition_header", "KONH", ["KNUMH"]),
          ("zlo04_konp_condition_item", "KONP", ["KNUMH", "KOPOS"])]
TECH = re.compile(r"\(([A-Z0-9_/]+)\)\s*$")
NOT_SOURCED = {"SURROGATE_ID", "SRC_EKORG", "SRC_CURR", "AUDIT_TS"}


def ptype(sql: str) -> str:
    s = sql.upper()
    if s.startswith("DATE"):
        return "date"
    if s.startswith(("NUMERIC", "INTEGER", "BIGINT", "DOUBLE", "SMALLINT")):
        return "numeric"
    if s.startswith("BOOLEAN"):
        return "boolean"
    return "text"


def read(name: str) -> tuple[list[str], list[list[str]]]:
    with open(SRC / name, encoding="utf-8-sig", newline="") as fh:
        rd = csv.reader(fh, delimiter=";")
        hdr = next(rd)
        return [(TECH.search(h).group(1) if TECH.search(h) else ("IN_LIST" if h.startswith("In ZLO04 list") else "EXTRACTOR:" + h)) for h in hdr], list(rd)


def key_norm(tech: str, v: str) -> str:
    v = v.strip()
    return v.lstrip("0") or v if tech in ("KNUMH", "INFNR", "LIFNR", "KOPOS") else v


def verify(table: str, suffix: str, keys: list[str], cat: list[dict]) -> dict:
    cols = [(c["column_name"], c["sap_field"], ptype(c["sql_type"])) for c in cat
            if c["table_name"] == table and c["sap_field"] not in NOT_SOURCED]
    org_col = next(c["column_name"] for c in cat if c["table_name"] == table and c["sap_field"] == "SRC_EKORG")
    cur_col = next((c["column_name"] for c in cat if c["table_name"] == table and c["sap_field"] == "SRC_CURR"), None)
    src = []
    techs_by_org = {}
    for org in ("9004", "9009"):
        techs, rows = read(f"ZLO04_{org}_{suffix}.csv")
        techs_by_org[org] = techs
        pos = {t: i for i, t in enumerate(techs)}
        missing = [t for _, t, _ in cols if t not in pos]
        assert not missing, (table, org, missing)
        src += [(org, pos, r) for r in rows]
    assert techs_by_org["9004"] == techs_by_org["9009"], f"{table}: the two exports differ in layout"
    used = {t for _, t, _ in cols}
    fill = Counter()
    for _, pos, r in src:
        for t, i in pos.items():
            if i < len(r) and r[i].strip():
                fill[t] += 1
    merged = merged_identical = 0
    seen_eina: dict[str, list[str]] = {}
    expected = []
    for org, pos, r in src:
        if suffix == "EINA":
            k = r[pos["INFNR"]].strip()
            if k in seen_eina:
                merged += 1
                merged_identical += seen_eina[k] == r
                continue
            seen_eina[k] = r
        expected.append((org, pos, r))
    res = base.Result()
    key_mismatch = []
    orgs = Counter()
    stot: Counter = Counter()
    ptot: Counter = Counter()
    n = 0
    with open(PKG / "data" / f"{table}.csv", encoding="utf-8-sig", newline="") as fh:
        prows = list(csv.DictReader(fh))
    for prow, (org, pos, r) in zip(prows, expected):
        n += 1
        kref = tuple(r[pos[t]].strip() for t in keys)
        for c, t, _ in cols:
            if t in keys and key_norm(t, prow[c]) != key_norm(t, r[pos[t]]):
                key_mismatch.append((n, kref, c, prow[c]))
        orgs[(org, prow[org_col])] += 1
        if cur_col:
            prow.setdefault("source_document_currency_code", prow[cur_col])
            prow.setdefault("source_currency_code", prow[cur_col])
        for c, t, ty in cols:
            s, p = r[pos[t]], prow[c]
            if ty == "boolean":
                res.cells += 1
                if p != ("true" if s.strip() == "X" else "") and not (s.strip() == "" and p == "false"):
                    res.note(c, "DIFF", (kref, repr(s), repr(p)))
                continue
            if ty == "text" and s.strip() == "RMB" and p == "CNY":
                res.cells += 1
                res.note(c, "RMB_TO_CNY_PRESERVED" if cur_col and prow[cur_col] == "RMB" else "RMB_TO_CNY_NOT_PRESERVED",
                         (kref, s, p))
                continue
            base.compare_cell(res, c, ty, t, s, p, prow, kref)
            if ty == "numeric":
                try:
                    stot[c] += base.dec(s) or 0
                    ptot[c] += base.dec(p) or 0
                except ValueError:
                    pass
    return {"table": table, "source_rows": len(src), "eina_merged": merged, "eina_merged_identical": merged_identical,
            "expected_package_rows": len(expected), "package_rows": len(prows), "paired": n,
            "key_mismatches": len(key_mismatch), "key_mismatch_examples": key_mismatch[:5],
            "org_provenance": {f"{a}->{b}": v for (a, b), v in orgs.items()},
            "cells_compared": res.cells,
            "difference_classes": dict(sum((c for c in res.classes.values()), Counter())),
            "differences_by_column": {c: dict(v) for c, v in res.classes.items()},
            "examples": {k: [str(x) for x in v] for k, v in res.examples.items()},
            "totals_differing": {c: [str(stot[c]), str(ptot[c])] for c in stot if stot[c] != ptot[c]},
            "populated_source_columns_not_in_package": {t: fill[t] for t in fill if t not in used}}


def main(out: str) -> None:
    cat = list(csv.DictReader(open(PKG / "schema/zlo04_column_catalog.csv", encoding="utf-8-sig")))
    res = [verify(t, s, k, cat) for t, s, k in TABLES]
    Path(out).write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    for r in res:
        print(r["table"], {k: r[k] for k in ("source_rows", "eina_merged", "eina_merged_identical", "expected_package_rows",
                                             "package_rows", "key_mismatches", "cells_compared")})
        print("  provenance", r["org_provenance"], "| classes", r["difference_classes"], "| totals", r["totals_differing"])
        print("  diffs", {c: v for c, v in r["differences_by_column"].items() if set(v) - {"TRIM", "WHITESPACE_COLLAPSED", "CTRL_SANITISED", "RMB_TO_CNY_PRESERVED"}})
        print("  not carried", r["populated_source_columns_not_in_package"])


if __name__ == "__main__":
    main(sys.argv[1])
