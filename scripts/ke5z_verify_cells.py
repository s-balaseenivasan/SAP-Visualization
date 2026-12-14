"""KE5Z_6400: full-population check of the 17 package files against the delivered yearly CSVs. Read-only.

Source per package file: the run's deliverables/csv/KE5Z_final_FY<yyyy>.csv, or deliverables_corrected/
when the package's validation summary says `run1_corrected` (the six-year text overlay). Originals are
read from KE5Z_ORIGINALS_ROOT (default D:/SAP/Data, where KE5Z_6400 now lives).

Columns: the delivered header is `Label (TECH)`; each package column is resolved through
metadata/ke5z_column_mapping.csv `sap_technical_name`. Never by position or value.
Rows: the package file is streamed in step with its deliverable; every row's (Source file, Row no.)
must equal the package's (original_source_file, original_source_row_number), so a reordering or a lost
or extra row is detected, never absorbed.

Cell rules: fbl1n_verify_cells.compare_cell (dates -> ISO, numbers as Decimal, text exact else TRIM /
CTRL_SANITISED / WHITESPACE_COLLAPSED). document_date (BLDAT): package NULL with the raw value in
document_date_source_value = QUARANTINED_PRESERVED; package date set with the raw kept and a
`repaired_*` reason = REMEDIATED (audited separately). Per-file Decimal totals per amount column.

Usage: python ke5z_verify_cells.py OUT_DIR [file-stem ...]
"""
from __future__ import annotations

import csv
import json
import os
import re
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from decimal import Decimal
from pathlib import Path

import fbl1n_verify_cells as base

csv.field_size_limit(1 << 30)
DATA = Path(__file__).resolve().parents[1] / "Data"
PKG = DATA / "KE5Z"
ORIG = Path(os.environ.get("KE5Z_ORIGINALS_ROOT", "D:/SAP/Data")) / "KE5Z_6400/KE5Z_6400"
TECH = re.compile(r"\(([A-Z0-9_/]+)\)\s*$")
EXTRA = {"Source file": "original_source_file", "Row no.": "original_source_row_number",
         "Duplicate status": "duplicate_status", "Checks": "extraction_checks_status"}


def ptype(pg: str) -> str:
    s = pg.lower()
    if s.startswith("date"):
        return "date"
    if s.startswith(("numeric", "integer", "bigint", "smallint")):
        return "numeric"
    return "text"


def job(args: tuple[str, str, str]) -> dict:
    out_file, variant, fy = args
    run = "KE5Z_6400_20090701_20190331" if variant.startswith("run1") else "KE5Z_6400_20190401_20240331"
    sub = "deliverables_corrected" if variant.endswith("corrected") else "deliverables"
    src_path = ORIG / run / sub / "csv" / f"KE5Z_final_FY{fy}.csv"
    mp = list(csv.DictReader(open(PKG / "metadata/ke5z_column_mapping.csv", encoding="utf-8-sig")))
    res = base.Result()
    stot: Counter = Counter()
    ptot: Counter = Counter()
    pair_bad = []
    n = 0
    with open(src_path, encoding="utf-8-sig", newline="") as fs, open(PKG / out_file, encoding="utf-8", newline="") as fp:
        rs = csv.reader(fs)
        hdr = next(rs)
        pos = {}
        for i, h in enumerate(hdr):
            m = TECH.search(h)
            pos[m.group(1) if m else h] = i
        cols = [(m["canonical_column_name"], m["sap_technical_name"], ptype(m["postgres_data_type"])) for m in mp
                if m["sap_technical_name"] in pos]
        unmapped_src = sorted(t for t in pos if t not in {m["sap_technical_name"] for m in mp} and t not in EXTRA)
        rp = csv.DictReader(fp)
        fill_src_unmapped: Counter = Counter()
        for s in rs:
            p = next(rp, None)
            if p is None:
                pair_bad.append(("PACKAGE_SHORT", n))
                break
            n += 1
            if s[pos["Source file"]] != p["original_source_file"] or s[pos["Row no."]] != p["original_source_row_number"]:
                pair_bad.append((n, s[pos["Source file"]], s[pos["Row no."]], p["original_source_file"],
                                 p["original_source_row_number"]))
                if len(pair_bad) > 20:
                    break
                continue
            for lab, col in EXTRA.items():
                if lab in ("Source file", "Row no."):
                    continue
                res.cells += 1
                if s[pos[lab]] != p[col]:
                    res.note(col, "DIFF", (n, s[pos[lab]], p[col]))
            for t in unmapped_src:
                if s[pos[t]].strip():
                    fill_src_unmapped[t] += 1
            key = (s[pos["Source file"]], s[pos["Row no."]])
            for col, tech, ty in cols:
                sv, pv = s[pos[tech]], p[col]
                if tech == "BLDAT" and sv.strip() and p.get("document_date_source_value") == sv.strip():
                    res.cells += 1
                    res.note(col, "QUARANTINED_PRESERVED" if pv == "" else "REMEDIATED", (key, sv, pv))
                    continue
                if tech.endswith("_CURR") or tech == "RTCUR":
                    if sv.strip() == "RMB" and pv == "CNY":
                        res.cells += 1
                        res.note(col, "RMB_TO_CNY", (key, sv, pv))
                        continue
                base.compare_cell(res, col, ty, tech, sv, pv, p, key)
                if tech in ("HSL", "KSL", "TSL", "MSL"):
                    try:
                        stot[col] += base.dec(sv) or 0
                        ptot[col] += base.dec(pv) or 0
                    except ValueError:
                        pass
        extra_pkg = sum(1 for _ in rp)
    return {"file": out_file, "source": str(src_path), "rows": n, "package_extra_rows": extra_pkg,
            "pair_mismatches": pair_bad[:20], "pair_mismatch_count": len(pair_bad),
            "cells": res.cells, "classes": {c: dict(v) for c, v in res.classes.items()},
            "examples": {k: [str(x) for x in v] for k, v in res.examples.items()},
            "source_totals": {k: str(v) for k, v in stot.items()}, "package_totals": {k: str(v) for k, v in ptot.items()},
            "unmapped_source_columns_populated": dict(fill_src_unmapped), "unmapped_source_columns": unmapped_src}


def main(out_dir: str, only: list[str]) -> None:
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    summ = list(csv.DictReader(open(PKG / "metadata/ke5z_validation_summary.csv", encoding="utf-8-sig")))
    jobs = [(r["output_file"], r["variant"], r["fiscal_year"]) for r in summ if r["variant"].startswith("run")]
    if only:
        jobs = [j for j in jobs if any(o in j[0] for o in only)]
    jobs.sort(key=lambda j: -(PKG / j[0]).stat().st_size)
    with ProcessPoolExecutor(max_workers=int(os.environ.get("KE5Z_WORKERS", "3"))) as ex:
        for r in ex.map(job, jobs):
            Path(out_dir, Path(r["file"]).stem + ".json").write_text(json.dumps(r, indent=1, ensure_ascii=False), encoding="utf-8")
            print(json.dumps({"file": r["file"], "rows": r["rows"], "pair_bad": r["pair_mismatch_count"],
                              "extra": r["package_extra_rows"]}), flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
