"""ZMM67_6400: SAP raw list exports (raw/*.txt) vs the extraction deliverable ZMM67_final_dataset.csv.

Read-only. Columns are resolved by the export's own header labels, checked against the technical
names in each file's .meta.tsv (blank-headed padding columns are reported, never assumed empty).
Rows pair by (source file, order within file). Values compare after stripping SAP's list padding;
anything else is a DIFF. Each file's SAP total line (Count + quantity per unit) is re-summed.

Usage: python zmm67_verify_raw.py <run_dir> <OUT.json>
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

csv.field_size_limit(1 << 30)


def dec(s: str) -> Decimal:
    s = s.strip().replace(",", "")
    neg = s.endswith("-")
    d = Decimal(s.rstrip("-") or "0")
    return -d if neg else d


def read_meta(p: Path) -> list[tuple[str, str]]:
    raw = p.read_bytes()
    txt = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8-sig")
    return [(f[1], f[2]) for f in (l.split("\t") for l in txt.splitlines()) if f[0] == "col"]


def parse_raw(p: Path, meta: list[tuple[str, str]], issues: list):
    lines = p.read_bytes().decode("cp1252").split("\r\n")
    hdr_i = next(i for i, l in enumerate(lines) if l.startswith("\t\t") and "Delivery note" in l)
    hdr = lines[hdr_i].split("\t")
    idx = [(i, h.strip()) for i, h in enumerate(hdr) if h.strip()]
    if len(idx) != len(meta):
        issues.append((p.name, "HEADER_COUNT", len(idx), len(meta)))
    for (i, h), (tech, label) in zip(idx, meta):
        if h != label.strip() and not label.strip().startswith(h):
            issues.append((p.name, "HEADER_LABEL", i, h, tech, label))
    pos = {tech: i for (i, _), (tech, _) in zip(idx, meta)}
    blanks = [i for i, h in enumerate(hdr) if not h.strip()]
    rows, total = [], None
    for ln, l in enumerate(lines[hdr_i + 1:], start=hdr_i + 2):
        if not l.strip():
            continue
        f = l.split("\t")
        if l == lines[hdr_i]:
            continue
        if len(f) > 1 and f[1] == "*":
            if total is not None:
                issues.append((p.name, "SECOND_TOTAL_LINE", ln))
            total = f
            continue
        if len(f) > len(hdr):
            issues.append((p.name, "LONG_ROW", ln, len(f)))
        for b in blanks:
            if b < len(f) and f[b].strip():
                issues.append((p.name, "BLANK_HEADED_COLUMN_HAS_VALUE", ln, b, f[b]))
        rows.append({t: (f[i] if i < len(f) else "") for t, i in pos.items()})
    return rows, total, pos


def main() -> None:
    run, out = Path(sys.argv[1]), Path(sys.argv[2])
    final = run / "deliverables" / "csv" / "ZMM67_final_dataset.csv"
    issues: list = []
    by_file: dict[str, list[dict]] = defaultdict(list)
    with open(final, encoding="utf-8-sig", newline="") as fh:
        r = csv.reader(fh)
        head = next(r)
        tech = [h[h.rfind("(") + 1:-1] if h.endswith(")") else h for h in head]
        for row in r:
            d = dict(zip(tech, row))
            by_file[d["Source file"]].append(d)
    diffs: Counter = Counter()
    examples: dict = defaultdict(list)
    cells = rows_total = 0
    total_checks = Counter()
    raw_files = sorted(p for p in (run / "raw").glob("ZMM67_*.txt"))
    seen = set()
    for p in raw_files:
        meta = read_meta(p.with_name(p.name + ".meta.tsv"))
        rows, total, pos = parse_raw(p, meta, issues)
        seen.add(p.name)
        fin = by_file.get(p.name, [])
        if len(rows) != len(fin):
            issues.append((p.name, "ROW_COUNT", len(rows), len(fin)))
        rows_total += len(rows)
        for a, b in zip(rows, fin):
            for t, v in a.items():
                if t == "%ALVCOUNT":
                    continue
                cells += 1
                w = b.get(t, "<MISSING>")
                if v == w:
                    continue
                if v.strip() == w:
                    diffs[(t, "PADDING_STRIPPED")] += 1
                    continue
                diffs[(t, "DIFF")] += 1
                if len(examples[t]) < 5:
                    examples[t].append((p.name, b.get("Row no."), v, w))
        # SAP total line: Count and quantity per unit
        if total is not None:
            cnt = int(total[pos["%ALVCOUNT"]].strip().replace(",", "") or 0) if pos["%ALVCOUNT"] < len(total) else None
            total_checks["count_match" if cnt == len(rows) else "count_DIFF"] += 1
            if cnt != len(rows):
                issues.append((p.name, "SAP_COUNT", cnt, len(rows)))
            unit = total[pos["MEINS"]].strip()
            q = sum((dec(x["%Z_0003"]) for x in rows if x["MEINS"].strip() == unit), Decimal(0))
            sq = dec(total[pos["%Z_0003"]])
            total_checks["qty_match" if q == sq else "qty_DIFF"] += 1
            if q != sq:
                issues.append((p.name, "SAP_QTY", unit, str(sq), str(q),
                               sorted({x["MEINS"].strip() for x in rows})))
        else:
            total_checks["no_total_line"] += 1
    for fname in by_file:
        if fname not in seen:
            issues.append((fname, "FINAL_FILE_WITHOUT_RAW", len(by_file[fname])))
    res = {
        "raw_files": len(raw_files), "raw_rows": rows_total,
        "final_rows": sum(len(v) for v in by_file.values()), "cells_compared": cells,
        "classes": {f"{t}|{c}": n for (t, c), n in sorted(diffs.items())},
        "diff_examples": examples, "sap_total_checks": dict(total_checks),
        "issues_by_kind": dict(Counter(i[1] for i in issues)), "issues_first": issues[:60],
    }
    out.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "issues_first"}, indent=1,
                     ensure_ascii=False)[:6000])
    print(issues[:30])


if __name__ == "__main__":
    main()
