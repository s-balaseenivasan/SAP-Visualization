"""MB51_6400: the 1_Data monthly CSVs vs the UNCHANGED SAP job exports (4_SAP_original_exports).

Read-only. Per month CSV: collect its rows by "Source run"; for each run read
job<run>_MB51.txt (tab-separated, SAP column order) and check, keyed on
(Material Document, Material Doc. Year, Material Doc.Item):
  * every SAP export record is in the CSV and vice versa (counts per run, keys both ways);
  * every cell equal by header label - the twice-occurring "Sales Order" compared as an
    ordered pair (the CSV keeps SAP's own order of the two);
  * a row WIDER than the header (a TAB inside a text field) is rejoined at the one position
    that reproduces the CSV row exactly; ambiguous or impossible rejoins are reported;
  * sums of Amount in LC and Quantity from the SAP export, Decimal.
One JSON per month.
"""
from __future__ import annotations

import csv
import json
import sys
import traceback
from collections import Counter, defaultdict
from decimal import Decimal
from multiprocessing import Pool
from pathlib import Path

csv.field_size_limit(1 << 30)
BASE = Path(r"c:\Users\balas\Desktop\SAP Visualization\Data\MB51_6400\MB51_6400_Jul2009-Mar2024")
OUT = Path(sys.argv[1])
KEY = ("Material Document", "Material Doc. Year", "Material Doc.Item")


def dec(s: str) -> Decimal:
    t = s.strip().replace(",", "")
    if not t:
        return Decimal(0)
    if t.endswith("-"):
        t = "-" + t[:-1]
    return Decimal(t)


def norm(header: list[str], row: list[str]) -> dict:
    d: dict = {}
    for h, v in zip(header, row):
        if h == "Sales Order":
            d.setdefault(h, []).append(v)
        else:
            d[h] = v
    d["Sales Order"] = tuple(d.get("Sales Order", ()))
    return d


def check(csv_path: str) -> dict:
    res: dict = {"month_csv": csv_path}
    try:
        f = open(BASE / csv_path, encoding="utf-8-sig", newline="")
        r = csv.reader(f)
        ch = next(r)
        by_run: dict = defaultdict(dict)
        dup = 0
        n_csv = 0
        for row in r:
            n_csv += 1
            d = norm(ch[:68], row[:68])
            k = tuple(d[x] for x in KEY)
            run = row[68]
            if k in by_run[run]:
                dup += 1
            by_run[run][k] = d
        res["csv_rows"] = n_csv
        res["csv_dup_keys"] = dup
        runs = {}
        for run, rows in sorted(by_run.items()):
            rr: dict = {"csv_rows": len(rows)}
            p = BASE / "4_SAP_original_exports" / f"job{run}_MB51.txt"
            raw = p.read_bytes()
            try:
                text = raw.decode("utf-8-sig")
                rr["encoding"] = "utf-8"
            except UnicodeDecodeError:
                text = raw.decode("cp1252")
                rr["encoding"] = "cp1252"
            # SAP exports end each record with CRLF; a bare LF inside a text value is data.
            lines = text.split("\r\n")
            if lines and lines[-1] == "":
                lines.pop()
            sh = lines[0].split("\t")
            rr["header_width"] = len(sh)
            rr["header_labels_equal_csv"] = Counter(sh) == Counter(ch[:68])
            seen = set()
            mism: Counter = Counter()
            samples: list = []
            widths: Counter = Counter()
            rejoined = 0
            unresolved = []
            amt = Decimal(0)
            qty = Decimal(0)
            n = 0
            for ln in lines[1:]:
                parts = ln.split("\t")
                widths[len(parts)] += 1
                n += 1
                cand = None
                if len(parts) == len(sh):
                    cand = norm(sh, parts)
                elif len(parts) > len(sh):
                    extra = len(parts) - len(sh)
                    hits = []
                    for j in range(len(sh)):
                        merged = parts[:j] + ["\t".join(parts[j:j + extra + 1])] + parts[j + extra + 1:]
                        d = norm(sh, merged)
                        k = tuple(d[x] for x in KEY)
                        if rows.get(k) == d:
                            hits.append((j, d))
                    if len(hits) >= 1 and all(h[1] == hits[0][1] for h in hits):
                        cand = hits[0][1]
                        rejoined += 1
                    else:
                        unresolved.append([n, len(parts), len(hits)])
                        continue
                else:
                    unresolved.append([n, len(parts), "short"])
                    continue
                k = tuple(cand[x] for x in KEY)
                if k in seen:
                    mism["sap_dup_key"] += 1
                seen.add(k)
                amt += dec(cand["Amount in LC"])
                qty += dec(cand["Quantity"])
                c = rows.get(k)
                if c is None:
                    mism["sap_record_not_in_csv"] += 1
                    if len(samples) < 5:
                        samples.append(["missing", list(k)])
                    continue
                for h, v in cand.items():
                    if c.get(h) != v:
                        mism[h] += 1
                        if len(samples) < 5:
                            samples.append([h, list(k), v, c.get(h)])
            rr.update({
                "sap_records": n, "widths": dict(widths), "rejoined_tab_rows": rejoined,
                "unresolved": unresolved[:20], "unresolved_n": len(unresolved),
                "csv_records_not_in_sap": len(set(rows) - seen), "mismatches": dict(mism),
                "samples": samples, "sap_amount": str(amt), "sap_quantity": str(qty),
            })
            runs[run] = rr
        res["runs"] = runs
    except Exception:  # noqa: BLE001 - recorded, never swallowed
        res["error"] = traceback.format_exc()
    return res


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    files = sorted(str(p.relative_to(BASE)) for p in (BASE / "1_Data").glob("FY*/MB51_6400_*.csv"))
    print(len(files), "months", flush=True)
    with Pool(int(sys.argv[2]) if len(sys.argv) > 2 else 3) as pool:
        for r in pool.imap_unordered(check, files):
            name = Path(r["month_csv"]).stem
            (OUT / f"{name}.json").write_text(json.dumps(r, indent=1))
            bad = "ERR" if "error" in r else sum(
                sum(x["mismatches"].values()) + x["unresolved_n"] + x["csv_records_not_in_sap"]
                for x in r["runs"].values())
            print(name, r.get("csv_rows"), bad, flush=True)
