"""COOIS_6400: SAP raw exports (raw/COOIS_*.txt, UTF-16 tab) vs deliverables/csv/COOIS_final_dataset.csv.

Read-only. Raw headers are SAP short labels; each raw column is mapped to a technical name whose
.meta.tsv `titles` line lists that label, and the choice among label candidates is made by VALUE
over the whole file (the deliverable header carries `Label [TECH]`). Rows pair by (source file,
order within file). Values compare after trimming; numbers as Decimal; anything else is a DIFF.
Raw rows that are not data (empty order) are counted and shown, never silently skipped.

Usage: python coois_verify_raw.py <run_dir> <OUT.json>
"""

from __future__ import annotations

import csv
import io
import json
import re
import sys
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

csv.field_size_limit(1 << 30)
TECH = re.compile(r"\[([^\[\]]+)\]\s*$")


def dec(s: str) -> Decimal | None:
    t = s.strip().replace(",", "")
    if t.endswith("-"):
        t = "-" + t[:-1]
    try:
        return Decimal(t) if t else None
    except InvalidOperation:
        return None


def same(a: str, b: str) -> str | None:
    """None if equal under the stated rules, else the class."""
    if a == b:
        return None
    if a.strip() == b.strip():
        return "TRIM"
    da, db = dec(a), dec(b)
    if da is not None and db is not None and da == db:
        return "NUMBER_FORMAT"
    if " ".join(a.split()) == " ".join(b.split()):
        return "WHITESPACE"
    return "DIFF"


def main() -> None:
    run, out = Path(sys.argv[1]), Path(sys.argv[2])
    with open(run / "deliverables/csv/COOIS_final_dataset.csv", encoding="utf-8-sig", newline="") as fh:
        r = csv.reader(fh)
        head = next(r)
        tech = [(TECH.search(h)[1] if TECH.search(h) else h) for h in head]
        isf = head.index("Source file")
        by_file: dict[str, list[list[str]]] = defaultdict(list)
        for row in r:
            by_file[row[isf]].append(row)
    tix = {t: i for i, t in enumerate(tech)}
    classes: Counter = Counter()
    examples: dict = defaultdict(list)
    issues: list = []
    nondata: Counter = Counter()
    nondata_ex: list = []
    cells = rows_total = 0
    files = sorted(p for p in (run / "raw").glob("COOIS_*.txt"))
    mapping_used: Counter = Counter()
    for p in files:
        meta = p.with_name(p.name + ".meta.tsv").read_bytes().decode("utf-16").splitlines()
        titles = [l.split("\t") for l in meta if l.startswith("titles\t")]
        saved = next((int(l.split("\t")[1]) for l in meta if l.startswith("saved_rows\t")), None)
        text = p.read_bytes().decode("utf-16").lstrip("﻿")
        recs = list(csv.reader(io.StringIO(text, newline=""), delimiter="\t"))
        hdr = recs[0]
        rows = []
        for ln, f in enumerate(recs[1:], start=2):
            if not any(x.strip() for x in f):
                continue
            if not f[0].strip():
                nondata[p.name] += 1
                if len(nondata_ex) < 10:
                    nondata_ex.append((p.name, ln, [x for x in f if x.strip()][:6]))
                continue
            if len(f) != len(hdr):
                issues.append((p.name, "WIDTH", ln, len(f), len(hdr)))
            rows.append(f)
        fin = by_file.get(p.name, [])
        if len(rows) != len(fin):
            issues.append((p.name, "ROW_COUNT", len(rows), len(fin)))
        if saved is not None and saved != len(rows):
            issues.append((p.name, "SAVED_ROWS_META", saved, len(rows)))
        rows_total += len(rows)
        # resolve each raw column: label candidates from titles, chosen by value over the whole file
        colmap = {}
        taken: set = set()
        for j, lab in enumerate(hdr):
            cands = [t[1] for t in titles if lab.strip() in [x.strip() for x in t[2:]] and t[1] in tix]
            scored = []
            for c in cands:
                k = tix[c]
                bad = sum(1 for a, b in zip(rows, fin) if same(a[j] if j < len(a) else "", b[k]) not in
                          (None, "TRIM", "NUMBER_FORMAT"))
                scored.append((c in taken, bad, c))
            scored.sort()  # untaken first, then fewest mismatches
            best = (scored[0][2], scored[0][1]) if scored else None
            if best is None:
                issues.append((p.name, "NO_CANDIDATE", j, lab))
                continue
            colmap[j] = best[0]
            taken.add(best[0])
        dup = [t for t, n in Counter(colmap.values()).items() if n > 1]
        if dup:
            issues.append((p.name, "TECH_USED_TWICE", dup))
        missing = set(t[1] for t in titles) - set(colmap.values())
        if missing:
            issues.append((p.name, "META_TECH_NOT_IN_RAW_HEADER", sorted(missing)))
        mapping_used[tuple(sorted(colmap.items()))] += 1
        for a, b in zip(rows, fin):
            for j, t in colmap.items():
                cells += 1
                c = same(a[j] if j < len(a) else "", b[tix[t]])
                if c:
                    classes[(t, c)] += 1
                    if len(examples[(t, c)]) < 3:
                        examples[(t, c)].append((p.name, a[0], a[j] if j < len(a) else None, b[tix[t]]))
    for f in by_file:
        if not (run / "raw" / f).exists():
            issues.append((f, "DELIVERABLE_FILE_WITHOUT_RAW", len(by_file[f])))
    res = {"raw_files": len(files), "raw_data_rows": rows_total,
           "deliverable_rows": sum(len(v) for v in by_file.values()), "cells_compared": cells,
           "distinct_column_mappings": len(mapping_used),
           "nondata_raw_rows_total": sum(nondata.values()), "nondata_examples": nondata_ex,
           "classes": {f"{t}|{c}": n for (t, c), n in sorted(classes.items())},
           "examples": {f"{t}|{c}": v for (t, c), v in examples.items()},
           "issues_by_kind": dict(Counter(i[1] for i in issues)), "issues": issues[:60]}
    out.write_text(json.dumps(res, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    print(json.dumps(res, indent=1, ensure_ascii=False, default=str)[:8000])


if __name__ == "__main__":
    main()
