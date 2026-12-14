"""Generic full-population check: ONE original extract file vs ONE processed package file.

Read-only. Reuses the cell rules of fbl1n_verify_cells.py (mutation-tested there):
dates -> ISO with raw kept in anomalous_date_fields_json, numbers as Decimal, RMB->CNY only with
the source_* companion, text exact else TRIM / CTRL_SANITISED / DIFF.

Usage:
  python package_verify_cells.py <package_csv> <columns_meta_csv> <source_csv> <OUT.json>
         [--map Columns.xlsx] [--src-encoding utf-8-sig]

Source column resolution, never by the package's own positions:
  * --map given: the xlsx (#, Heading, SAP field, ..., Lines filled) is FIRST verified against the
    delivered header (heading equal at every position) AND against the data (`Lines filled` equal
    to the measured non-empty count); its verdict is printed as map_position_verified.
  * otherwise the delivered header must carry `Label (TECH)` or a bare technical name.
Row pairing: package rows whose source_file_name equals the source file's name are paired by
source_row_number == data-row index (real CSV reader). Every source row must pair exactly once.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import fbl1n_verify_cells as base

csv.field_size_limit(1 << 30)


def read_map(path: Path, source_name: str = "") -> list[tuple[int, str, str, int | None]]:
    if path.suffix.lower() == ".csv":  # column_names.csv: File,Sheet,Position,Heading...,Technical name
        with open(path, encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.DictReader(fh))
        hk = next(k for k in rows[0] if k.lower().startswith("heading"))
        tk = next(k for k in rows[0] if k.lower().startswith("technical"))
        fk = next((k for k in rows[0] if k.lower() == "file"), None)
        if fk:
            rows = [r for r in rows if r[fk] == source_name] or rows
        return [(int(r["Position"]), r[hk], r[tk].strip(), None) for r in rows]
    import openpyxl

    ws = openpyxl.load_workbook(path, read_only=True).worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    head = [str(x or "").strip().lower() for x in rows[0]]
    i_no, i_head, i_tech = head.index("#"), head.index("heading"), head.index("sap field")
    i_fill = head.index("lines filled") if "lines filled" in head else None
    out = []
    for r in rows[1:]:
        if r and r[i_no] is not None:
            out.append((int(r[i_no]), str(r[i_head] or ""), str(r[i_tech] or "").strip(),
                        int(r[i_fill]) if i_fill is not None and r[i_fill] is not None else None))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("package")
    ap.add_argument("columns")
    ap.add_argument("source")
    ap.add_argument("out")
    ap.add_argument("--map")
    ap.add_argument("--src-encoding", default="utf-8-sig")
    a = ap.parse_args()
    src = Path(a.source)
    with open(a.columns, encoding="utf-8", newline="") as fh:
        cmap = list(csv.DictReader(fh))
    sap_cols = [c for c in cmap if c["sap_field_name"]]
    out: dict = {"package": a.package, "source": str(src)}

    with open(src, encoding=a.src_encoding, newline="") as fh:
        header = next(csv.reader(fh))
    out["source_columns"] = len(header)
    xmap = None
    positions: dict[str, list[int]] = defaultdict(list)
    if a.map:
        xmap = read_map(Path(a.map), src.name)
        out["map_entries"] = len(xmap)
        out["map_heading_mismatches"] = [(n, h, header[n - 1] if n <= len(header) else None)
                                         for n, h, _, _ in xmap
                                         if n > len(header) or h.strip() != header[n - 1].strip()]
        techs = [t for _, _, t, _ in xmap]
        out["map_duplicate_tech_names"] = [t for t, c in Counter(techs).items() if c > 1]
        for n_, _, t_, _ in xmap:
            positions[t_].append(n_ - 1)
    else:
        for i, cell in enumerate(header):
            m = base.TECH_RE.match(cell)
            tech = m[2] if m else (cell.strip() if base.BARE_TECH_RE.match(cell.strip()) else None)
            if tech:
                positions[tech].append(i)
    pos_of = {t_: ps[0] for t_, ps in positions.items()}
    mapped = {c["sap_field_name"] for c in sap_cols}
    out["package_columns_without_source"] = [c["column_name"] for c in sap_cols if c["sap_field_name"] not in positions]
    out["source_columns_not_in_package"] = sorted({t_ for t_ in positions if t_ not in mapped})
    covered = {p_ for t_, ps in positions.items() if t_ in mapped for p_ in ps}
    out["source_positions_unmapped"] = [i + 1 for i in range(len(header)) if i not in covered]
    dup_groups = {t_: ps for t_, ps in positions.items() if len(ps) > 1 and t_ in mapped}

    filled: Counter = Counter()
    per: dict = defaultdict(base.Result)
    s_tot: dict = defaultdict(lambda: defaultdict(Decimal))
    p_tot: dict = defaultdict(lambda: defaultdict(Decimal))
    pair_extra: Counter = Counter()
    res = base.Result()
    src_tot: dict = defaultdict(Decimal)
    pkg_tot: dict = defaultdict(Decimal)
    width: Counter = Counter()
    pkg_rows: dict[int, dict] = {}
    other_files: Counter = Counter()
    dup_pkg: list = []
    with open(a.package, encoding="utf-8", newline="") as pf:
        pr = csv.DictReader(pf)
        out["package_header_equals_map"] = pr.fieldnames == [c["column_name"] for c in cmap]
        for prow in pr:
            if prow.get("source_file_name") != src.name:
                other_files[prow.get("source_file_name")] += 1
                continue
            k = int(prow["source_row_number"])
            if k in pkg_rows:
                dup_pkg.append(k)
            pkg_rows[k] = prow
    out["package_rows_for_this_source"] = len(pkg_rows)
    out["package_rows_for_other_sources"] = dict(other_files)
    out["package_rows_duplicated_source_row"] = dup_pkg[:50]

    n = 0
    unpaired: list = []
    amount_pairs = [("DMSHB", "HWAER"), ("WRSHB", "WAERS")]
    by_tech = {c["sap_field_name"]: c["column_name"] for c in sap_cols}
    with open(src, encoding=a.src_encoding, newline="") as sf:
        sr = csv.reader(sf)
        next(sr)
        for srow in sr:
            n += 1
            width[len(srow)] += 1
            for i, v in enumerate(srow):
                if v.strip():
                    filled[i] += 1
            prow = pkg_rows.pop(n, None)
            if prow is None:
                unpaired.append(n)
                continue
            if len(srow) != len(header):
                res.note("_row", "WIDTH", (n, len(srow)))
                continue
            for c in sap_cols:
                col = c["column_name"]
                for p in positions.get(c["sap_field_name"], ()):
                    base.compare_cell(per[(col, p)], col, c["postgres_type"], c["sap_field_name"], srow[p],
                                      prow[col], prow, n)
                    if c["postgres_type"].startswith("numeric"):
                        base.totals_add(s_tot[(col, p)], col, srow[p])
                        base.totals_add(p_tot[(col, p)], col, prow[col])
            for t_, ps in dup_groups.items():
                for p in ps:
                    for q in ps:
                        if p != q and srow[q].strip() and srow[q].strip() != srow[p].strip():
                            pair_extra[(t_, p, q)] += 1
            for amt, cur in amount_pairs:
                if amt in pos_of and cur in pos_of and amt in by_tech and cur in by_tech:
                    s_cur = srow[pos_of[cur]].strip()
                    base.totals_add(src_tot, f"{amt}|{'CNY' if s_cur == 'RMB' else s_cur}", srow[pos_of[amt]])
                    base.totals_add(pkg_tot, f"{amt}|{prow[by_tech[cur]]}", prow[by_tech[amt]])
    # choose, per package column, the source position it reproduces best
    chosen: dict = {}
    for c in sap_cols:
        col = c["column_name"]
        ps = positions.get(c["sap_field_name"], [])
        if not ps:
            continue
        best = min(ps, key=lambda p: sum(per[(col, p)].classes[col].values()))
        chosen[col] = best
        r_ = per[(col, best)]
        res.cells += r_.cells
        if col in r_.classes:
            res.classes[col] = r_.classes[col]
        for k_, v_ in r_.examples.items():
            res.examples[k_] = v_
        for k_, v_ in s_tot[(col, best)].items():
            src_tot[k_] = v_
        for k_, v_ in p_tot[(col, best)].items():
            pkg_tot[k_] = v_
    dup_report = []
    for t_, ps in dup_groups.items():
        cols = [c["column_name"] for c in sap_cols if c["sap_field_name"] == t_]
        kept = {chosen[c_] for c_ in cols if c_ in chosen}
        for q in ps:
            if q in kept:
                continue
            lost = min(pair_extra[(t_, k_, q)] for k_ in kept) if kept else filled[q]
            dup_report.append({"tech": t_, "dropped_position": q + 1, "heading": header[q],
                               "kept_positions": sorted(k_ + 1 for k_ in kept), "filled": filled[q],
                               "rows_with_value_not_in_kept_copy": lost})
    out["duplicate_tech_positions"] = dup_report
    out["duplicate_copies_carrying_extra_values"] = [d_ for d_ in dup_report if d_["rows_with_value_not_in_kept_copy"]]
    out["chosen_positions"] = {k_: v_ + 1 for k_, v_ in chosen.items()}
    out["unmapped_populated_positions"] = [(i, header[i - 1], filled[i - 1]) for i in out["source_positions_unmapped"]
                                           if filled[i - 1]]
    out.update(source_rows=n, source_widths=dict(width), source_rows_without_package_row=unpaired[:50],
               source_rows_without_package_row_count=len(unpaired),
               package_rows_without_source_row=sorted(pkg_rows)[:50],
               package_rows_without_source_row_count=len(pkg_rows))
    if xmap is not None:
        out["map_lines_filled_mismatches"] = [(no, t, f, filled[no - 1]) for no, _, t, f in xmap
                                              if f is not None and f != filled[no - 1]]
        out["map_position_verified"] = (not out["map_heading_mismatches"] and not out["map_lines_filled_mismatches"]
                                        and len(xmap) == len(header))
    out.update(base._summarise(res, src_tot, pkg_tot))
    Path(a.out).write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
    keys = ["source_rows", "package_rows_for_this_source", "package_rows_for_other_sources",
            "source_rows_without_package_row_count", "package_rows_without_source_row_count",
            "map_position_verified", "map_heading_mismatches", "map_lines_filled_mismatches",
            "package_columns_without_source", "unmapped_populated_positions", "duplicate_copies_carrying_extra_values",
            "package_header_equals_map", "source_widths", "cells_compared", "difference_classes",
            "differences_by_column", "totals_compared", "totals_differing", "currency_totals_source"]
    for k in keys:
        if k in out:
            print(k, "=", out[k])
    for k, v in out["examples"].items():
        print("  ex", k, v[:3])


if __name__ == "__main__":
    main()
