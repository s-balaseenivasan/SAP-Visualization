"""Field-level diff of NON-clean rebuilt rows (values stored in rebuilt_detail.jsonl) vs the deliverable.

Usage: python scripts/cji3_diff_detail.py <work>
"""
from __future__ import annotations

import collections
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cji3_raw_rebuild as rb  # noqa: E402

csv.field_size_limit(1 << 30)


def norm_ws(s: str) -> str:
    return "\t".join(p.strip() for p in s.split("\t"))


def classify(a: str, b: str) -> str:
    try:
        a2 = a.encode("latin-1").decode("cp1252")
    except (UnicodeDecodeError, UnicodeEncodeError):
        a2 = a
    if a2 == b:
        return "ENCODING_ONLY" if a != a2 else "EQUAL"
    if norm_ws(a2) == norm_ws(b):
        return "WHITESPACE_AROUND_TAB"
    if a2.strip() == b.strip():
        return "WHITESPACE_EDGE"
    if a2 == "" and b != "":
        return "REBUILT_EMPTY"
    if b == "" and a2 != "":
        return "DELIVERED_EMPTY"
    return "VALUE"


def main() -> None:
    work = Path(sys.argv[1])
    diff = json.loads((work / "different_keys.json").read_text())
    detail = {}
    with open(work / "rebuilt_detail.jsonl", encoding="utf-8") as fh:
        for ln in fh:
            d = json.loads(ln)
            k = f"{d['unit']}|{d['line_key']}"
            if diff.get(k) in ("REPAIRED", "AMBIGUOUS"):
                detail[k] = d
    rows = collections.Counter()
    cells = collections.Counter()
    by_col = collections.Counter()
    ex: dict[str, list] = collections.defaultdict(list)
    with open(rb.DELIV, encoding="utf-8-sig", newline="") as fh:
        rd = csv.reader(fh)
        header = next(rd)
        for r in rd:
            k = f"{r[0]}|{r[1]}"
            d = detail.get(k)
            if d is None:
                continue
            st = diff[k]
            kinds = set()
            for c, b in zip(header[3:], r[3:], strict=True):
                a = d["values"][c]
                if a == b:
                    continue
                kd = classify(a, b)
                if kd == "EQUAL":
                    continue
                kinds.add(kd)
                cells[(st, kd)] += 1
                by_col[(st, c, kd)] += 1
                if len(ex[f"{st}:{kd}"]) < 5:
                    ex[f"{st}:{kd}"].append({"key": k, "col": c, "rebuilt": a[:70], "delivered": b[:70],
                                             "halves": [(h["half"], h["status"], h["how"]) for h in d["halves"]]})
            rows[(st, "+".join(sorted(kinds)))] += 1
    print(json.dumps({
        "rows": {f"{s}|{k}": n for (s, k), n in rows.most_common()},
        "cells": {f"{s}|{k}": n for (s, k), n in cells.most_common()},
        "top_columns": [[s, c, k, n] for (s, c, k), n in by_col.most_common(20)],
        "examples": ex}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
