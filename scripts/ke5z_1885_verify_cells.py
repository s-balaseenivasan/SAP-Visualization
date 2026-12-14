"""KE5Z_1885: full-population check of the package file against 1_Data/..._all_lines.csv. Read-only.

The 1885 delivery is LABEL_ONLY. A label's technical name is taken from the 6400 delivery's own
`Label (TECH)` header (same KE5Z ALV field catalogue). A label carried by several technical names
(`Document Type` = DOCCT/BLART/DOCTY, `Sales Document` = AUBEL/VBELN) is assigned per position by the
data: each candidate technical name is tried against the package column it maps to, over every row,
and the assignment with the most exact matches wins (it must be a strict winner).

Rows are paired by (Source file, Row in file) = (original_source_file, original_source_row_number).
Cell rules: fbl1n_verify_cells.compare_cell; the package's documented XLSX zero-placeholder rule
(`0` -> NULL where the companion field is empty) is classified ZERO_PLACEHOLDER_NULLED only when the
companion really is empty, else DIFF.

Usage: python ke5z_1885_verify_cells.py OUT.json
"""
from __future__ import annotations

import csv
import itertools
import json
import os
import re
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

import fbl1n_verify_cells as base

csv.field_size_limit(1 << 30)
DATA = Path(__file__).resolve().parents[1] / "Data"
ROOT = Path(os.environ.get("KE5Z_ORIGINALS_ROOT", "D:/SAP/Data"))
SRC = ROOT / "KE5Z_1885/KE5Z_1885_Apr2009-Mar2024/1_Data/KE5Z_1885_Apr2009-Mar2024_all_lines.csv"
H6400 = ROOT / "KE5Z_6400/KE5Z_6400/KE5Z_6400_20190401_20240331/deliverables/csv/KE5Z_final_FY2020.csv"
PKG = DATA / "KE5Z/data/1885/ke5z_1885_2010-12_to_2024-03.csv"
TECH = re.compile(r"^(.*?)\s*\(([A-Z0-9_/]+)\)\s*$")
# README §3.6: companion field per placeholder column (the placeholder is nulled only when it is empty)
COMPANION = {"MSL": "RUNIT", "TSL": "RTCUR", "EBELP": "EBELN", "POSNR": "VBELN", "AUPOS": "AUBEL",
             "KDPOS": "KDAUF", "AFABE": "ANLN1", "SHOART": "SBUKRS", "REFDOCLN": None, "AUFPL": None}


def ptype(pg: str) -> str:
    s = pg.lower()
    if s.startswith("date"):
        return "date"
    if s.startswith(("numeric", "integer", "bigint", "smallint")):
        return "numeric"
    return "text"


def main(out: str) -> None:
    mp = list(csv.DictReader(open(DATA / "KE5Z/metadata/ke5z_column_mapping.csv", encoding="utf-8-sig")))
    t2c = {m["sap_technical_name"]: (m["canonical_column_name"], ptype(m["postgres_data_type"])) for m in mp}
    lab2tech: dict[str, list[str]] = {}
    for h in next(csv.reader(open(H6400, encoding="utf-8-sig"))):
        m = TECH.match(h)
        if m:
            lab2tech.setdefault(m.group(1), []).append(m.group(2))
    src = list(csv.reader(open(SRC, encoding="utf-8-sig", newline="")))
    hdr, src = src[0], src[1:]
    pkg = {(r["original_source_file"], r["original_source_row_number"]): r
           for r in csv.DictReader(open(PKG, encoding="utf-8", newline=""))}
    si = {h: i for i, h in enumerate(hdr) if hdr.count(h) == 1}
    pairs = [(r, pkg.get((r[si["Source file"]], r[si["Row in file"]]))) for r in src]
    unpaired = sum(1 for _, p in pairs if p is None)
    pos2tech: dict[int, str] = {}
    unknown = []
    for lab in dict.fromkeys(hdr):
        if lab in ("Source run", "Source file", "Row in file"):
            continue
        positions = [i for i, h in enumerate(hdr) if h == lab]
        techs = [t for t in lab2tech.get(lab, []) if t in t2c]
        if not techs:
            unknown.append(lab)
            continue
        if len(positions) == 1 and len(techs) == 1:
            pos2tech[positions[0]] = techs[0]
            continue
        best = []
        for perm in itertools.permutations(techs, len(positions)):
            score = sum(1 for r, p in pairs if p is not None for i, t in zip(positions, perm)
                        if (r[i].strip() or "") == (p[t2c[t][0]] or ""))
            best.append((score, perm))
        best.sort(reverse=True)
        assert len(best) == 1 or best[0][0] > best[1][0], (lab, best[:3])
        for i, t in zip(positions, best[0][1]):
            pos2tech[i] = t
    tech2pos = {t: i for i, t in pos2tech.items()}
    res = base.Result()
    stot: Counter = Counter()
    ptot: Counter = Counter()
    for r, p in pairs:
        if p is None:
            continue
        key = (r[si["Source file"]], r[si["Row in file"]])
        for i, t in pos2tech.items():
            col, ty = t2c[t]
            sv, pv = r[i], p[col]
            if t in COMPANION and sv.strip() in ("0", "0.000", "0.00") and pv == "":
                comp = COMPANION[t]
                ok = comp is None or not r[tech2pos[comp]].strip() if comp in tech2pos or comp is None else False
                res.cells += 1
                res.note(col, "ZERO_PLACEHOLDER_NULLED" if ok else "DIFF", (key, sv, pv))
                continue
            if t == "BLDAT" and sv.strip() and p.get("document_date_source_value") == sv.strip():
                res.cells += 1
                res.note(col, "QUARANTINED_PRESERVED" if pv == "" else "REMEDIATED", (key, sv, pv))
                continue
            base.compare_cell(res, col, ty, t, sv, pv, p, key)
            if t in ("HSL", "KSL", "TSL", "MSL"):
                try:
                    stot[col] += base.dec(sv) or 0
                    ptot[col] += base.dec(pv) or 0
                except ValueError:
                    pass
    carried = set(pos2tech)
    not_carried = [(i + 1, hdr[i], sum(1 for r in src if r[i].strip())) for i in range(len(hdr))
                   if i not in carried and hdr[i] not in ("Source run", "Source file", "Row in file")]
    result = {"source_rows": len(src), "package_rows": len(pkg), "unpaired": unpaired, "cells": res.cells,
              "labels_without_tech": unknown, "duplicate_label_assignment": {hdr[i]: [pos2tech[j] for j in range(len(hdr)) if hdr[j] == hdr[i] and j in pos2tech] for i in range(len(hdr)) if hdr.count(hdr[i]) > 1},
              "classes": {c: dict(v) for c, v in res.classes.items()},
              "examples": {k: [str(x) for x in v] for k, v in res.examples.items()},
              "source_totals": {k: str(v) for k, v in stot.items()}, "package_totals": {k: str(v) for k, v in ptot.items()},
              "source_columns_not_carried": not_carried}
    Path(out).write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "examples"}, indent=1, ensure_ascii=False))
    for k, v in result["examples"].items():
        if "DIFF" in k or "UNPARSE" in k:
            print(k, v[:3])


if __name__ == "__main__":
    main(sys.argv[1])
