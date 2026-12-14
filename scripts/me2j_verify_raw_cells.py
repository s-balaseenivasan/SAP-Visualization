"""ME2J_6400: SAP's raw list lines vs the extractor's ME2J_final_dataset.csv, cell by cell.

Why this exists: SAP's ME2J lists total only OFZMG and KTMGR, and all 750 of those totals are
ZERO (measured). So no SAP control total covers any amount, and the extractor's "750 match"
says nothing about NETWR, NETPR, WTLIEF... The only evidence that amounts were carried
faithfully is the cells themselves.

Method (read-only):
  * per part, the data lines of half A and half B (a data line has a DD.MM.YYYY first column
    in A; B lines are aligned to A by order), joined line by line as the extractor did;
  * a raw line followed by one or more continuation lines (no date / not a B record) is a
    multi-line record the extractor REPAIRED; such records are compared on every column
    except the text columns the repair touched, and counted separately;
  * the joined record is compared with the CSV row of the same part at the same ordinal,
    after verifying the key (EBELN, EBELP) is the same - never assumed;
  * numbers are compared as Decimal (thousands commas, trailing minus), everything else as
    stripped text.
Prints JSON.
"""
from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

csv.field_size_limit(1 << 30)
BASE = (Path(__file__).resolve().parent.parent
        / "Data/ME2J_6400/ME2J_6400/ME2J_6400_20090701_20240331")
RAW = BASE / "raw"
CSV = BASE / "deliverables/csv/ME2J_final_dataset.csv"
DATE = re.compile(r"^\d{2}\.\d{2}\.\d{4}$")
BLANK_PADDED: dict[str, int] = {}
HEADER_PROBLEMS: dict[str, str] = {}
TECH = re.compile(r"\(([^()]*)\)\s*$")


def num(s: str) -> Decimal | None:
    t = s.strip().replace(",", "")
    if t.endswith("-"):
        t = "-" + t[:-1]
    try:
        return Decimal(t) if t else None
    except InvalidOperation:
        return None


def same(a: str, b: str) -> bool:
    if a.strip() == b.strip():
        return True
    x, y = num(a), num(b)
    return x is not None and x == y


def records(path: Path, first_is_date: bool) -> tuple[dict[str, int], list[tuple[list[str], int]]]:
    """(columns, [(cells, continuation_line_count)]) for one half."""
    meta = (path.parent / (path.name + ".meta.tsv")).read_text(encoding="utf-16").splitlines()
    cols = [ln.split("\t")[1] for ln in meta if ln.startswith("col\t")]
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")
    out: list[tuple[list[str], int]] = []
    positions: dict[str, int] = {}
    started = False
    for ln in text.split("\r\n"):
        f = ln.split("\t")
        lead = 2 if first_is_date else 1  # A carries a marker column, B does not (measured)
        body = f[lead:] if len(f) > lead else []
        if not started:
            # header line: the first body cell is a label, e.g. "Doc. Date" / "Purch.Doc."
            if body and body[0].strip() and not DATE.match(body[0].strip()) and num(body[0]) is None:
                started = True
                # SAP pads some lists with BLANK-HEADED columns (measured: g002 half A has one
                # between Short Text and Quantity). The delivered header is the authority, so
                # the meta's names bind to its NON-BLANK cells in order, and must count equal.
                labelled = [i for i, c in enumerate(body) if c.strip()]
                if len(labelled) != len(cols):
                    HEADER_PROBLEMS[path.name] = f"{len(labelled)} labelled cells, meta {len(cols)}"
                else:
                    positions = dict(zip(cols, labelled, strict=True))
                BLANK_PADDED[path.name] = len(body) - len(labelled)
            continue
        if not body:
            continue
        head = body[0].strip()
        is_record = DATE.match(head) if first_is_date else re.fullmatch(r"\d{8,10}", head)
        if is_record:
            out.append((body, 0))
        elif out and ln.strip() and not (first_is_date and head == "" and any(
                num(x) is not None for x in body)):
            out[-1] = (out[-1][0], out[-1][1] + 1)
    return positions, out


def main() -> None:
    fh = open(CSV, encoding="utf-8-sig", newline="")
    rd = csv.reader(fh)
    hdr = next(rd)
    tech_ix = {TECH.search(h).group(1): i for i, h in enumerate(hdr) if TECH.search(h)}
    pg = hdr.index("Project group")
    by_part: dict[str, list[list[str]]] = defaultdict(list)
    for r in rd:
        by_part[r[pg]].append(r)
    res: dict = {"records": 0, "clean_records": 0, "repaired_records": 0, "key_mismatch": 0,
                 "count_mismatch": [], "cells_compared": 0, "cells_differing": Counter(),
                 "repaired_cells_differing": Counter(), "samples": []}
    for a_path in sorted(RAW.glob("ME2J_g*_A.txt")):
        part = a_path.name.rsplit("_", 1)[0]
        ca, ra = records(a_path, True)
        cb, rb = records(RAW / f"{part}_B.txt", False)
        rows = by_part.get(part, [])
        if not ca or not cb:
            res.setdefault("parts_with_unresolvable_header", []).append(
                [part, len(ra), len(rb), len(rows)])
            continue
        if not (len(ra) == len(rb) == len(rows)):
            res["count_mismatch"].append([part, len(ra), len(rb), len(rows)])
            continue
        for (a, ka), (b, kb), row in zip(ra, rb, rows, strict=True):
            res["records"] += 1
            repaired = ka + kb > 0
            res["repaired_records" if repaired else "clean_records"] += 1
            ia, ib = ca, cb
            if (a[ia["EBELN"]].strip(), a[ia["EBELP"]].strip()) != (row[tech_ix["EBELN"]].strip(), row[tech_ix["EBELP"]].strip()) \
                    or b[ib["EBELN"]].strip() != a[ia["EBELN"]].strip():
                res["key_mismatch"] += 1
                continue
            for half, cols, cells in (("A", ca, a), ("B", cb, b)):
                for t, i in cols.items():
                    if t not in tech_ix:
                        continue
                    v = cells[i] if i < len(cells) else ""
                    res["cells_compared"] += 1
                    if not same(v, row[tech_ix[t]]):
                        (res["repaired_cells_differing"] if repaired else res["cells_differing"])[t] += 1
                        if not repaired and len(res["samples"]) < 12:
                            res["samples"].append([part, half, t, v, row[tech_ix[t]]])
    res["header_problems"] = HEADER_PROBLEMS
    res["blank_padded_header_cells"] = {k: v for k, v in BLANK_PADDED.items() if v}
    res["cells_differing"] = dict(res["cells_differing"])
    res["repaired_cells_differing"] = dict(res["repaired_cells_differing"])
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
