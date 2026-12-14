"""Independent check of the ME2K rebuild (read-only).

1. Every ORIGINAL package column is cell-identical to the pre-fix copy in every row (the rebuild only added columns).
2. Every POPULATED column of every ME2K_1885 source file is carried: its normalised value vector over the file's rows equals
   the vector of some package column (or, for the unnamed fields, the JSON column holds it). Matching is by whole-column
   equality, never by name or position, so a wrong mapping cannot pass.
Normalisation applied to BOTH sides: control characters -> space, whitespace collapsed and trimmed; DD.MM.YYYY -> ISO;
a value parsing as a number (commas removed, trailing minus moved) is compared as a normalised Decimal.

Usage: python me2k_verify_no_field_lost.py OUT.json
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

csv.field_size_limit(1 << 30)
ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "Data" / "ME2K" / "data"
SRC = Path("D:/SAP/Data/ME2K_1885")
SETS = {
    "me2k_account_assignment.csv": {
        "ME2K_1885_Jul2009-Mar2021.csv": SRC / "Jul2009-Mar2021" / "ME2K_1885_Jul2009-Mar2021.csv",
        "ME2K_1885_Apr2021-Mar2024.csv": SRC / "ME2K_1885_Apr2021-Mar2024.csv"},
    "me2k_unassigned_po_item.csv": {
        "ME2K_1885_Jul2009-Mar2021_items_without_account_assignment.csv":
            SRC / "Jul2009-Mar2021" / "ME2K_1885_Jul2009-Mar2021_items_without_account_assignment.csv",
        "ME2K_1885_Apr2021-Mar2024_items_without_account_assignment.csv":
            SRC / "ME2K_1885_Apr2021-Mar2024_items_without_account_assignment.csv"},
}
DATE = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")


def norm(v: str) -> str:
    s = " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", v).split())
    m = DATE.match(s)
    if m:
        return "" if s == "00.00.0000" else f"{m[3]}-{m[2]}-{m[1]}"
    t = s.replace(",", "")
    if t.endswith("-"):
        t = "-" + t[:-1]
    if re.fullmatch(r"-?\d+(\.\d+)?([Ee][+-]?\d+)?", t):
        try:
            d = Decimal(t)
            return "0" if d == 0 else format(d.normalize(), "f")
        except InvalidOperation:
            pass
    return s


def digest(values: list[str]) -> str:
    return hashlib.sha256("\x1f".join(values).encode("utf-8")).hexdigest()


def main(out: str) -> None:
    res: dict = {}
    for pkg, sources in SETS.items():
        new = list(csv.reader(open(PKG / pkg, encoding="utf-8", newline="")))
        old = list(csv.reader(open(PKG / (pkg + ".before_fix_me2k_columns"), encoding="utf-8", newline="")))
        nh, oh = new[0], old[0]
        assert len(new) == len(old)
        oi = [nh.index(c) for c in oh]
        changed = sum(1 for a, b in zip(old[1:], new[1:]) if [b[i] for i in oi] != a)
        r: dict = {"rows": len(new) - 1, "original_columns": len(oh), "columns_now": len(nh),
                   "rows_with_any_original_cell_changed": changed}
        i_f, i_r, i_j = nh.index("source_file_name"), nh.index("source_row_number"), nh.index("source_unnamed_fields_json")
        for sname, spath in sources.items():
            srows = list(csv.reader(open(spath, encoding="utf-8-sig", newline="")))
            sh, sdata = srows[0], srows[1:]
            prow = {int(x[i_r]): x for x in new[1:] if x[i_f] == sname}
            assert sorted(prow) == list(range(1, len(sdata) + 1)), f"{sname}: rows not 1:1"
            order = [prow[i + 1] for i in range(len(sdata))]
            pk_hash = defaultdict(list)
            for j, c in enumerate(nh):
                pk_hash[digest([norm(x[j]) for x in order])].append(c)
            js = [json.loads(x[i_j]) if x[i_j] else {} for x in order]
            populated = carried = in_json = 0
            missing = []
            for k, h in enumerate(sh):
                vec = [norm(s[k]) if k < len(s) else "" for s in sdata]
                if not any(vec):
                    continue
                populated += 1
                if digest(vec) in pk_hash:
                    carried += 1
                elif all((norm(j.get(h, "")) == v) for j, v in zip(js, vec)):
                    in_json += 1
                else:
                    diff = [(i + 1, sdata[i][k]) for i, v in enumerate(vec) if v not in {norm(x) for x in ()}][:0]
                    # nearest package column, for the report
                    best = max(nh, key=lambda c: sum(norm(o[nh.index(c)]) == v for o, v in zip(order, vec)))
                    eq = sum(norm(o[nh.index(best)]) == v for o, v in zip(order, vec))
                    ex = [(sdata[i][k], order[i][nh.index(best)]) for i, v in enumerate(vec)
                          if norm(order[i][nh.index(best)]) != v][:3]
                    missing.append({"position": k + 1, "header": h, "filled": sum(bool(v) for v in vec),
                                    "closest_package_column": best, "equal_rows": eq, "of": len(vec), "examples": ex})
                    del diff
            r[sname] = {"source_rows": len(sdata), "source_columns": len(sh), "populated": populated,
                        "carried_exactly": carried, "in_json": in_json, "not_carried_exactly": missing}
        res[pkg] = r
    Path(out).write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(res, indent=1, ensure_ascii=False)[:8000])


if __name__ == "__main__":
    main(sys.argv[1])
