"""Full-population check of a processed package against a delivered extract that carries NO
technical names the package can be joined on. Read-only.

Column resolution is by DATA, never by name or position: on a sample of paired rows, every package
column is compared (with the rules of fbl1n_verify_cells.compare_cell) against every source column;
the source column reproducing it in the most sample rows is chosen. Then EVERY row and cell is
compared with that fixed mapping, and every populated source column the package does not carry is
listed with its fill count.

Usage:
  python value_resolved_verify.py PACKAGE_CSV SOURCE_CSV OUT.json
      --pkg-key source_file_name,source_row_number --src-key "Source file,Row in file"
      [--types catalog.csv]   (table_name,column_name,sql_type,...: DATE->date, numeric/int->numeric)
      [--skip col,col] [--sample 20000] [--pkg-filter col=value]
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import fbl1n_verify_cells as base

csv.field_size_limit(1 << 30)
PROVENANCE = {"id", "created_at", "updated_at", "data_quality_notes", "anomalous_date_fields_json"}


def type_of(col: str, sql: dict[str, str]) -> str:
    t = sql.get(col, "").upper()
    if t.startswith("DATE"):
        return "date"
    if re.match(r"(NUMERIC|DECIMAL|INTEGER|BIGINT|SMALLINT|INT\b)", t):
        return "numeric"
    if t:
        return "text"
    if col.endswith("_date"):
        return "date"
    return "text"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("package")
    ap.add_argument("source")
    ap.add_argument("out")
    ap.add_argument("--pkg-key", required=True)
    ap.add_argument("--src-key", required=True)
    ap.add_argument("--types")
    ap.add_argument("--table")
    ap.add_argument("--skip", default="")
    ap.add_argument("--sample", type=int, default=20000)
    ap.add_argument("--src-encoding", default="utf-8-sig")
    ap.add_argument("--src-skip", default="", help="source headers that are provenance, not data")
    ap.add_argument("--drop-positions", default="", help="1-based source positions the package documents as dropped")
    a = ap.parse_args()

    sql: dict[str, str] = {}
    if a.types:
        with open(a.types, encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                if not a.table or r.get("table_name") == a.table:
                    sql[r["column_name"]] = r["sql_type"]
    pk_cols = a.pkg_key.split(",")
    sk_cols = a.src_key.split(",")
    skip = set(filter(None, a.skip.split(","))) | PROVENANCE | set(pk_cols)

    with open(a.source, encoding=a.src_encoding, newline="") as fh:
        sr = csv.reader(fh)
        sh = next(sr)
        sk_idx = [sh.index(c) for c in sk_cols]
        src: dict[tuple, list[str]] = {}
        dup_src = 0
        for row in sr:
            k = tuple(row[i].strip() for i in sk_idx)
            if k in src:
                dup_src += 1
            src[k] = row
    out: dict = {"package": a.package, "source": a.source, "source_rows": len(src),
                 "source_duplicate_keys": dup_src, "source_columns": len(sh)}

    with open(a.package, encoding="utf-8", newline="") as fh:
        pr = csv.DictReader(fh)
        ph = pr.fieldnames or []
        cols = [c for c in ph if c not in skip and not c.startswith("source_")]
        out["package_columns_compared"] = cols
        out["package_columns_not_compared"] = [c for c in ph if c not in cols]
        # pass 1: resolve on a sample
        score: dict[str, Counter] = defaultdict(Counter)
        sampled = 0
        for prow in pr:
            k = tuple(prow[c].strip() for c in pk_cols)
            s = src.get(k)
            if s is None:
                continue
            for col in cols:
                t = type_of(col, sql)
                for i, v in enumerate(s):
                    r = base.Result()
                    base.compare_cell(r, col, t, "WAERS" if col.endswith("currency_code") else "", v, prow[col], prow, 0)
                    if not r.classes or set(r.classes[col]) <= {"TRIM", "CTRL_SANITISED", "QUARANTINED_PRESERVED",
                                                                 "RMB_TO_CNY_PRESERVED"}:
                        score[col][i] += 1
            sampled += 1
            if sampled >= a.sample:
                break
    src_skip = set(filter(None, a.src_skip.split(",")))
    dropped = {int(x) - 1 for x in filter(None, a.drop_positions.split(","))}
    order = [i for i in range(len(sh)) if i not in sk_idx and sh[i] not in src_skip and i not in dropped]
    hint = dict(zip(cols, order)) if len(order) == len(cols) else {}
    out["order_hint_available"] = bool(hint)
    mapping: dict[str, int] = {}
    resolution = {}
    for col in cols:
        best = score[col].most_common()
        if not best:
            resolution[col] = {"source": None}
            continue
        top = best[0][1]
        ties = [sh[i] for i, c in best if c == top]
        tied_idx = [i for i, c in best if c == top]
        pick = hint[col] if hint.get(col) in tied_idx else best[0][0]
        best = [(pick, top)] + [x for x in best if x[0] != pick]
        mapping[col] = pick
        resolution[col] = {"source_position": best[0][0] + 1, "source_header": sh[best[0][0]],
                           "sample_match": f"{top}/{sampled}", "tied_with": ties[1:6]}
    # a source column chosen twice must be justified (equal data), flag it
    used = Counter(mapping.values())
    out["source_column_used_by_several_package_columns"] = {sh[i]: [c for c, p in mapping.items() if p == i]
                                                           for i, n in used.items() if n > 1}
    out["resolution"] = resolution

    # pass 2: full population with the fixed mapping
    res = base.Result()
    s_tot: dict = defaultdict(Decimal)
    p_tot: dict = defaultdict(Decimal)
    seen: set = set()
    unpaired_pkg: list = []
    with open(a.package, encoding="utf-8", newline="") as fh:
        for prow in csv.DictReader(fh):
            k = tuple(prow[c].strip() for c in pk_cols)
            s = src.get(k)
            if s is None:
                unpaired_pkg.append(k)
                continue
            if k in seen:
                res.note("_row", "PAIRED_TWICE", k)
            seen.add(k)
            for col, i in mapping.items():
                t = type_of(col, sql)
                base.compare_cell(res, col, t, "WAERS" if col.endswith("currency_code") else "", s[i], prow[col], prow, k)
                if t == "numeric":
                    base.totals_add(s_tot, col, s[i])
                    base.totals_add(p_tot, col, prow[col])
    filled: Counter = Counter()
    for k, row in src.items():
        for i, v in enumerate(row):
            if v.strip():
                filled[i] += 1
    used_pos = set(mapping.values()) | set(sk_idx)
    out.update(
        package_rows_paired=len(seen), package_rows_without_source=len(unpaired_pkg),
        package_rows_without_source_examples=unpaired_pkg[:20],
        source_rows_without_package_row=len(src) - len(seen),
        source_rows_without_package_examples=[k for k in src if k not in seen][:20],
        populated_source_columns_not_in_package=[(i + 1, sh[i], filled[i]) for i in range(len(sh))
                                                 if filled[i] and i not in used_pos],
        empty_source_columns_not_in_package=[(i + 1, sh[i]) for i in range(len(sh))
                                             if not filled[i] and i not in used_pos],
    )
    out.update(base._summarise(res, s_tot, p_tot))
    Path(a.out).write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
    for k in ["source_rows", "source_duplicate_keys", "package_rows_paired", "package_rows_without_source",
              "source_rows_without_package_row", "source_column_used_by_several_package_columns",
              "populated_source_columns_not_in_package", "empty_source_columns_not_in_package",
              "cells_compared", "difference_classes", "differences_by_column", "totals_compared",
              "totals_differing"]:
        print(k, "=", out.get(k))
    weak = {c: r for c, r in resolution.items() if r.get("sample_match") and
            int(r["sample_match"].split("/")[0]) < sampled}
    print("columns whose best sample match is below 100%:", weak)
    for k, v in out["examples"].items():
        print("  ex", k, v[:3])


if __name__ == "__main__":
    main()
