"""Census of raw CJI3_6400 SAP list lines whose TAB count differs from their half's column list.

Read-only; read as latin-1 (byte-exact for counting TABs; the files are not UTF-8). Each raw `*_A.txt` / `*_B.txt` is one half of SAP's wide list; its `.meta.tsv`
(UTF-16) names the half's columns. A data line carries 2 leading empty cells + one cell per
column. A line WIDER than that has TABs inside a field value (measured 2026-12-08: SAP's EBTXT
holds literal TABs, e.g. 'Barrigating Tape<TAB>(roll)<TAB>').
Usage: python scripts/cji3_raw_width_census.py <out.json>
"""
from __future__ import annotations

import collections
import json
import sys
from multiprocessing import Pool
from pathlib import Path

RAW = (Path(__file__).resolve().parent.parent / "Data/CJI3_6400/CJI3_6400/"
       "CJI3_6400_20090701_20240331/raw")


def columns(meta: Path) -> list[str]:
    text = meta.read_bytes().decode("utf-16")
    return [ln.split("\t")[1] for ln in text.splitlines() if ln.startswith("col\t")]


def census(path: str) -> dict:
    p = Path(path)
    cols = columns(p.with_name(p.name + ".meta.tsv"))
    want = len(cols) + 2
    widths: collections.Counter[int] = collections.Counter()
    data = 0
    examples = []
    with open(p, encoding="latin-1", newline="") as fh:
        for raw in fh:
            line = raw.rstrip("\r\n")
            if not line.startswith("\t\t") or not line[2:3].isdigit():
                continue  # title, blank, header, subtotal lines
            data += 1
            n = line.count("\t") + 1
            if n != want:
                widths[n - want] += 1
                if len(examples) < 2:
                    examples.append(line[:300])
    return {"file": p.name, "half": p.stem[-1], "columns": cols, "data": data,
            "delta": dict(widths), "examples": examples}


if __name__ == "__main__":
    files = sorted(str(f) for f in RAW.glob("CJI3_*_[AB].txt"))
    with Pool(12) as pool:
        res = pool.map(census, files)
    tot = collections.Counter()
    data = collections.Counter()
    for r in res:
        data[r["half"]] += r["data"]
        for d, c in r["delta"].items():
            tot[(r["half"], int(d))] += c
    print("files", len(res), "data lines", dict(data))
    print("width deltas (half, extra cells): rows", sorted(tot.items()))
    colsets = collections.Counter((r["half"], tuple(r["columns"])) for r in res)
    print("distinct column lists per half:", collections.Counter(h for h, _ in colsets))
    Path(sys.argv[1]).write_text(json.dumps(res, indent=1))
