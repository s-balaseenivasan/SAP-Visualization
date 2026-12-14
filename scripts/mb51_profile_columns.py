"""Profile every column of the verified Data/MB51 package over the FULL population.

Read-only. Measures what the fact table's types must hold: integer ranges, text widths, numeric
scale and integer digits (and how many values exceed scale 2), date ranges, empties.
Usage: python scripts/mb51_profile_columns.py <out.json>
"""
from __future__ import annotations

import csv
import json
import sys
from decimal import Decimal
from multiprocessing import Pool
from pathlib import Path

csv.field_size_limit(1 << 30)
PKG = Path(__file__).resolve().parent.parent / "Data" / "MB51"
MAPPING = list(csv.DictReader(open(PKG / "metadata/mb51_column_mapping.csv", encoding="utf-8-sig")))
TYPES = {r["english_column_name"]: r["postgres_type"] for r in MAPPING}


def profile(path: str) -> dict:
    with open(path, encoding="utf-8", newline="") as fh:
        rd = csv.reader(fh)
        hdr = next(rd)
        kinds = []
        for n in hdr:
            t = TYPES[n]
            kinds.append("int" if t in ("smallint", "integer", "bigint") else
                         "num" if t.startswith("numeric") else
                         "date" if t == "date" else "text")
        st = [dict(nonempty=0, maxlen=0, imin=None, imax=None, maxscale=0, maxint=0, scale_gt2=0,
                   dmin=None, dmax=None, years_out=0, domain={}) for _ in hdr]
        rows = 0
        for row in rd:
            rows += 1
            for i, v in enumerate(row):
                if v == "":
                    continue
                s = st[i]
                s["nonempty"] += 1
                k = kinds[i]
                dm = s["domain"]
                if dm is not None:
                    dm[v] = dm.get(v, 0) + 1
                    if len(dm) > 40:
                        s["domain"] = None
                if len(v) > s["maxlen"]:
                    s["maxlen"] = len(v)
                if k == "int":
                    x = int(v)
                    s["imin"] = x if s["imin"] is None or x < s["imin"] else s["imin"]
                    s["imax"] = x if s["imax"] is None or x > s["imax"] else s["imax"]
                elif k == "num":
                    d = Decimal(v).as_tuple()
                    sc = -d.exponent if d.exponent < 0 else 0
                    if sc > s["maxscale"]:
                        s["maxscale"] = sc
                    if sc > 2:
                        s["scale_gt2"] += 1
                    ig = len(d.digits) - sc
                    if ig > s["maxint"]:
                        s["maxint"] = ig
                elif k == "date":
                    if not 1990 <= int(v[:4]) <= 2050:
                        s["years_out"] += 1
                    s["dmin"] = v if s["dmin"] is None or v < s["dmin"] else s["dmin"]
                    s["dmax"] = v if s["dmax"] is None or v > s["dmax"] else s["dmax"]
    return {"file": path, "rows": rows, "header": hdr, "kinds": kinds, "stats": st}


def merge(a: dict, b: dict) -> dict:
    out = dict(a)
    out["nonempty"] = a["nonempty"] + b["nonempty"]
    out["scale_gt2"] = a["scale_gt2"] + b["scale_gt2"]
    out["years_out"] = a["years_out"] + b["years_out"]
    if a["domain"] is None or b["domain"] is None:
        out["domain"] = None
    else:
        d = dict(a["domain"])
        for k, v in b["domain"].items():
            d[k] = d.get(k, 0) + v
        out["domain"] = d if len(d) <= 40 else None
    for k in ("maxlen", "maxscale", "maxint"):
        out[k] = max(a[k], b[k])
    for k, f in (("imin", min), ("imax", max), ("dmin", min), ("dmax", max)):
        vals = [x for x in (a[k], b[k]) if x is not None]
        out[k] = f(vals) if vals else None
    return out


if __name__ == "__main__":
    files = sorted(str(p) for p in (PKG / "data").rglob("*.csv"))
    files.sort(key=lambda p: -Path(p).stat().st_size)
    total = None
    hdr = kinds = None
    rows = 0
    with Pool(int(sys.argv[2]) if len(sys.argv) > 2 else 4) as pool:
        for r in pool.imap_unordered(profile, files):
            if hdr is None:
                hdr, kinds = r["header"], r["kinds"]
            if r["header"] != hdr:
                raise SystemExit(f"header differs in {r['file']}")
            rows += r["rows"]
            total = r["stats"] if total is None else [merge(x, y) for x, y in zip(total, r["stats"])]
    out = {"files": len(files), "rows": rows,
           "columns": {n: {"type": TYPES[n], "kind": k, **s} for n, k, s in zip(hdr, kinds, total)}}
    Path(sys.argv[1]).write_text(json.dumps(out, indent=1))
    print(f"{len(files)} files, {rows:,} rows")
