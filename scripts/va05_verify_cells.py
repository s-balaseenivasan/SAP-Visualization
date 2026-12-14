"""VA05_6400: full-population check of the four package tables against the delivered CSVs. Read-only.

Column resolution by SAP technical name, never by package position or by value:
  * the extractor's `column_names.csv` gives each delivered CSV's heading and technical name per
    position; it is first verified heading-for-heading against the delivered header;
  * the package's `schema/va05_column_catalog.csv` gives each package column's `sap_field`.
Rows are paired by business key (VBELN; VBELN+POSNR; VBELN+POSNR+ETENR). Every source row must pair
exactly once and every package row must have a source row.

Cell rules: fbl1n_verify_cells.compare_cell (dates -> ISO, numbers as Decimal, text exact else
TRIM / CTRL_SANITISED / WHITESPACE_COLLAPSED, RMB->CNY with the source_* companion). BOOLEAN: SAP 'X'
-> 'true', blank -> '' or 'false'. Every populated source column the package does not carry is
listed with its fill count, and per-column Decimal totals are compared.

Usage: python va05_verify_cells.py OUT.json
"""
from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

import fbl1n_verify_cells as base

csv.field_size_limit(1 << 30)
DATA = Path(__file__).resolve().parents[1] / "Data"
SRC = DATA / "VA05_6400"
PKG = DATA / "VA05"
TABLES = [
    ("va05_sales_order_header", "VA05_6400_Jul2009-Mar2024_headers_VBAK.csv", ["VBELN"]),
    ("va05_sales_order_item", "VA05_6400_Jul2009-Mar2024_items_VBAP.csv", ["VBELN", "POSNR"]),
    ("va05_schedule_line", "VA05_6400_Jul2009-Mar2024_schedule_lines_all_81_fields.csv", ["VBELN", "POSNR", "ETENR"]),
    ("va05_zagt_schedule_line", "VA05_6400_Jul2009-Mar2024_ZAGT_items_schedule_lines_VBEP.csv", ["VBELN", "POSNR", "ETENR"]),
]
NOT_SOURCED = {"SURROGATE_ID", "SRC_WAERK", "AUDIT_TS"}


def ptype(sql: str) -> str:
    s = sql.upper()
    if s.startswith("DATE"):
        return "date"
    if s.startswith(("NUMERIC", "INTEGER", "BIGINT", "DOUBLE", "SMALLINT")):
        return "numeric"
    if s.startswith("BOOLEAN"):
        return "boolean"
    return "text"


def verify(table: str, src_name: str, key_tech: list[str], cn: list[dict], cat: list[dict]) -> dict:
    m = sorted((x for x in cn if x["File"] == src_name), key=lambda x: int(x["Position"]))
    with open(SRC / src_name, encoding="utf-8-sig", newline="") as fh:
        rd = csv.reader(fh)
        hdr = next(rd)
        assert [x["Heading (SAP medium text)"] for x in m] == hdr, f"{src_name}: map is not the header"
        pos = {x["Technical name"]: i for i, x in enumerate(m)}
        src = {}
        dup = 0
        fill = Counter()
        for r in rd:
            k = tuple(r[pos[t]].strip() for t in key_tech)
            if k in src:
                dup += 1
            src[k] = r
            for i, v in enumerate(r):
                if v.strip():
                    fill[i] += 1
    cols = [(c["column_name"], c["sap_field"], ptype(c["sql_type"])) for c in cat
            if c["table_name"] == table and c["sap_field"] not in NOT_SOURCED]
    used = {pos[t] for _, t, _ in cols}
    res = base.Result()
    stot: dict[str, Decimal] = Counter()
    ptot: dict[str, Decimal] = Counter()
    paired = 0
    no_src = []
    seen = set()
    with open(PKG / "data" / f"{table}.csv", encoding="utf-8-sig", newline="") as fh:
        for prow in csv.DictReader(fh):
            k = tuple(prow[c] for c, t, _ in cols if t in key_tech)
            k = tuple(prow[next(c for c, t, _ in cols if t == kt)] for kt in key_tech)
            r = src.get(k)
            if r is None:
                no_src.append(k)
                continue
            seen.add(k)
            paired += 1
            for col, tech, ty in cols:
                s, p = r[pos[tech]], prow[col]
                if ty == "boolean":
                    res.cells += 1
                    exp = "true" if s.strip() == "X" else ""
                    if not (p == exp or (exp == "" and p == "false")):
                        res.note(col, "DIFF", (k, repr(s), repr(p)))
                    continue
                base.compare_cell(res, col, ty, tech, s, p, prow, k)
                if ty == "numeric":
                    try:
                        a, b = base.dec(s), base.dec(p)
                        stot[col] += a or 0
                        ptot[col] += b or 0
                    except ValueError:
                        pass
    return {
        "table": table, "source_rows": len(src), "source_duplicate_keys": dup,
        "package_rows_paired": paired, "package_rows_without_source": len(no_src),
        "source_rows_without_package_row": len(set(src) - seen),
        "cells_compared": res.cells,
        "difference_classes": dict(sum((c for c in res.classes.values()), Counter())),
        "differences_by_column": {c: dict(v) for c, v in res.classes.items()},
        "examples": {k: [str(x) for x in v] for k, v in res.examples.items()},
        "totals_differing": {c: [str(stot[c]), str(ptot[c])] for c in stot if stot[c] != ptot[c]},
        "totals_compared": len(stot),
        "populated_source_columns_not_in_package": [
            (i + 1, m[i]["Technical name"], hdr[i], fill[i]) for i in range(len(hdr)) if i not in used and fill[i]],
    }


def main(out: str) -> None:
    cn = list(csv.DictReader(open(SRC / "column_names.csv", encoding="utf-8-sig")))
    cat = list(csv.DictReader(open(PKG / "schema/va05_column_catalog.csv", encoding="utf-8-sig")))
    res = [verify(t, s, k, cn, cat) for t, s, k in TABLES]
    Path(out).write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    for r in res:
        print(r["table"], {k: r[k] for k in ("source_rows", "package_rows_paired", "package_rows_without_source",
                                             "source_rows_without_package_row", "cells_compared")})
        print("  classes", r["difference_classes"], "| totals differing", r["totals_differing"])
        print("  diffs", {c: v for c, v in r["differences_by_column"].items() if "DIFF" in v or "UNPARSEABLE_SOURCE" in v})
        print("  not carried", r["populated_source_columns_not_in_package"])


if __name__ == "__main__":
    main(sys.argv[1])
