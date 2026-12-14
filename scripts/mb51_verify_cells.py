"""Independent full-population check: original MB51 extracts vs processed Data/MB51 CSVs.

Read-only on both trees. For every package file:
  * counts rows with a real CSV reader in BOTH files, checks widths;
  * maps each package column to its source position (pos_6400_template / pos_1885_all_fields
    in the package map - those positions were checked against 1885's own column_names.csv
    and against the 6400 header labels before this ran);
  * recomputes every expected cell with an independently written normalisation and compares;
  * checks columns the source does not carry are EMPTY in the package (6400: 69..216);
  * checks provenance columns against the source row;
  * sums DMBTR and MENGE (Decimal) from the ORIGINAL (signed per SAP MB51 convention) and from
    the PACKAGE, separately;
  * checks (MBLNR, MJAHR, ZEILE) uniqueness and fully identical source lines.
Negation for 1885 'H' rows is measured, not assumed: each numeric column records how many
cells equal the plain value, the negated value, or neither.
One JSON result per package file in OUT.
"""
from __future__ import annotations

import csv
import json
import os
import re
import sys
import traceback
from collections import Counter
from decimal import Decimal
from multiprocessing import Pool
from pathlib import Path

csv.field_size_limit(1 << 30)
DATA = Path(r"c:\Users\balas\Desktop\SAP Visualization\Data")
ORIG = Path(os.environ.get("MB51_ORIGINALS_ROOT", str(DATA)))
PKG = DATA / "MB51"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("results")

MAPPING = list(csv.DictReader(open(PKG / "metadata/mb51_column_mapping.csv", encoding="utf-8-sig")))
#: README_HANDOVER.md §2 names exactly these as negated for SHKZG='H' in 1885.
README_NEGATED = {"ERFMG", "DMBTR", "EXBWR", "BPMNG", "BSTMG", "MENGE", "EXVKW", "VKWRT"}
#: The package's `trim` strips ASCII whitespace only, and keeps a NO-BREAK SPACE SAP delivered
#: (measured: 98 cells). `str.strip()` would remove U+00A0 too and report the faithful value as
#: a difference.
#: Measured further: it keeps a leading TAB too (e.g. "\tFleet-RH-Jul20-..."), so its trim is
#: SPACES only.
ASCII_WS = " "
DATE_RE = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")
TIME_RE = re.compile(r"^\d{2}:\d{2}:\d{2}$")
QUAR = {}
for r in csv.DictReader(open(PKG / "metadata/mb51_quarantined_records.csv", encoding="utf-8-sig")):
    QUAR[(r["source_file"], int(r["source_row_no"]))] = r


def dec(s: str) -> Decimal | None:
    t = s.strip().replace(",", "")
    if t == "":
        return None
    if t.endswith("-"):
        t = "-" + t[:-1]
    return Decimal(t)


def kind(pg_type: str) -> str:
    if pg_type.startswith("numeric"):
        return "num"
    if pg_type in ("integer", "smallint"):
        return "int"
    return {"date": "date", "time": "time"}.get(pg_type, "text")


def check(job: tuple[str, str, str]) -> dict:
    company, src_rel, pkg_rel = job
    res: dict = {"company": company, "source": src_rel, "package": pkg_rel}
    try:
        pos_key = "pos_6400_template" if company == "6400" else "pos_1885_all_fields"
        cols = [(r["english_column_name"], kind(r["postgres_type"]),
                 int(r[pos_key]) - 1 if r[pos_key] else None, r["sap_technical_name"])
                for r in MAPPING]
        f_src = open(ORIG / src_rel, encoding="utf-8-sig", newline="")
        f_pkg = open(PKG / pkg_rel, encoding="utf-8-sig", newline="")
        rs, rp = csv.reader(f_src), csv.reader(f_pkg)
        hs, hp = next(rs), next(rp)
        res["src_width"], res["pkg_width"] = len(hs), len(hp)
        res["pkg_header_ok"] = hp == [c[0] for c in cols]
        ix = {n: i for i, n in enumerate(hp)}
        shkzg_src = next(c[2] for c in cols if c[3] == "SHKZG")
        src_name = Path(src_rel).name
        mism: Counter = Counter()
        samples: dict = {}
        neg_obs: dict = {}
        widths_s: Counter = Counter()
        widths_p: Counter = Counter()
        nonempty_unmapped: Counter = Counter()
        prov_bad: Counter = Counter()
        untrimmed: Counter = Counter()
        years: Counter = Counter()
        keys: Counter = Counter()
        lines: Counter = Counter()
        sums = {"src_dmbtr": Decimal(0), "src_menge": Decimal(0),
                "pkg_dmbtr": Decimal(0), "pkg_menge": Decimal(0)}
        quarantined_seen = 0
        n = 0

        def bad(col: str, row: int, exp: str, got: str) -> None:
            mism[col] += 1
            samples.setdefault(col, [])
            if len(samples[col]) < 4:
                samples[col].append([row, exp, got])

        for s in rs:
            p = next(rp, None)
            n += 1
            if p is None:
                res["pkg_short"] = True
                break
            widths_s[len(s)] += 1
            widths_p[len(p)] += 1
            if len(s) != len(hs) or len(p) != len(hp):
                bad("_width", n, str(len(s)), str(len(p)))
                continue
            lines[tuple(s)] += 1
            is_h = s[shkzg_src].strip() == "H"
            for name, k, pos, tech in cols:
                got = p[ix[name]]
                if pos is None:
                    if tech != "-" and got != "":
                        nonempty_unmapped[name] += 1
                    continue
                raw = s[pos]
                if raw != raw.strip(ASCII_WS):
                    untrimmed[name] += 1
                if k == "text":
                    if got != raw.strip(ASCII_WS):
                        bad(name, n, raw, got)
                elif k == "time":
                    t = raw.strip()
                    if t and not TIME_RE.match(t):
                        bad(name + ":badtime", n, raw, got)
                    if got != t:
                        bad(name, n, raw, got)
                elif k == "int":
                    t = raw.strip().replace(",", "")
                    exp = "" if t == "" else str(int(t))
                    if (got if got == "" else str(int(got))) != exp:
                        bad(name, n, raw, got)
                elif k == "num":
                    v = dec(raw)
                    g = None if got == "" else Decimal(got)
                    if v is None or g is None:
                        if v != g:
                            bad(name, n, raw, got)
                        continue
                    if company == "1885" and is_h:
                        o = neg_obs.setdefault(name, Counter())
                        o["plain" if g == v else "negated" if g == -v else "neither"] += 1
                        if v == 0:
                            o["zero"] += 1
                        exp_v = -v if tech in README_NEGATED else v
                    else:
                        exp_v = v
                    if g != exp_v:
                        bad(name, n, raw, got)
                    if g.as_tuple().exponent != v.as_tuple().exponent:
                        mism[name + ":scale_changed"] += 1
                elif k == "date":
                    t = raw.strip()
                    m = DATE_RE.match(t)
                    if t == "":
                        exp = ""
                    elif m:
                        exp = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
                        years[(name, int(m.group(3)))] += 1
                    else:
                        exp = None
                    q = QUAR.get((src_name, n)) if name == "document_date" else None
                    if q is not None:
                        quarantined_seen += 1
                        if got != "" or p[ix["document_date_raw"]] != t or \
                                p[ix["document_date_dq_flag"]] != q["dq_flag"] or q["raw_value"] != t:
                            bad(name + ":quarantine", n, raw, got)
                        continue
                    if exp is None or got != exp:
                        bad(name, n, raw, got)
            # provenance
            if company == "6400":
                if p[ix["source_run_number"]] != s[68] or p[ix["source_run_period"]] != s[69]:
                    prov_bad["run"] += 1
            if p[ix["source_file"]] != src_name:
                prov_bad["source_file"] += 1
            if p[ix["source_row_no"]] != str(n):
                prov_bad["source_row_no"] += 1
            if p[ix["dataset_id"]] != f"MB51_{company}" or p[ix["t_code"]] != "MB51":
                prov_bad["dataset"] += 1
            exp_sign = "negated_from_debit_credit_indicator" if company == "1885" and is_h else ""
            if p[ix["sign_normalization_dq_flag"]] != exp_sign:
                prov_bad["sign_flag"] += 1
            if (src_name, n) not in QUAR and (p[ix["document_date_dq_flag"]] or p[ix["document_date_raw"]]):
                prov_bad["unexpected_dq"] += 1
            # key, sums
            kpos = {c[3]: c[2] for c in cols if c[2] is not None}
            keys[(s[kpos["MBLNR"]].strip(), s[kpos["MJAHR"]].strip(), s[kpos["ZEILE"]].strip())] += 1
            sign = -1 if company == "1885" and is_h else 1
            d = dec(s[kpos["DMBTR"]])
            q_ = dec(s[kpos["MENGE"]])
            sums["src_dmbtr"] += sign * (d or 0)
            sums["src_menge"] += sign * (q_ or 0)
            sums["pkg_dmbtr"] += Decimal(p[ix["amount_local_currency"]] or 0)
            sums["pkg_menge"] += Decimal(p[ix["quantity"]] or 0)
        extra = sum(1 for _ in rp)
        res.update({
            "src_rows": n, "pkg_extra_rows": extra, "mismatches": dict(mism), "samples": samples,
            "negation_observed": {k: dict(v) for k, v in neg_obs.items()},
            "widths_src": dict(widths_s), "widths_pkg": dict(widths_p),
            "nonempty_unmapped": dict(nonempty_unmapped), "provenance_bad": dict(prov_bad),
            "untrimmed_source_cells": dict(untrimmed),
            "implausible_years": {f"{c}:{y}": v for (c, y), v in years.items() if y < 1990 or y > 2050},
            "duplicate_keys": sum(1 for v in keys.values() if v > 1),
            "identical_lines": sum(v - 1 for v in lines.values() if v > 1),
            "quarantined_seen": quarantined_seen,
            "sums": {k: str(v) for k, v in sums.items()},
        })
    except Exception:  # noqa: BLE001 - recorded in the result, never swallowed
        res["error"] = traceback.format_exc()
    return res


def jobs() -> list[tuple[str, str, str]]:
    out = [("1885", "MB51_1885/MB51_1885_Jul2009-Mar2024_flat_list_all_fields.csv",
            "data/1885/mb51_1885_2012-01_to_2024-03.csv")]
    base = "MB51_6400/MB51_6400_Jul2009-Mar2024/1_Data"
    for f in sorted((ORIG / base).glob("FY*/MB51_6400_*.csv")):
        ym = f.stem.split("_")[-1]
        out.append(("6400", f"{base}/{f.parent.name}/{f.name}", f"data/6400/mb51_6400_{ym}.csv"))
    return out


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    js = jobs()
    pkg_files = sorted(p.name for p in (PKG / "data/6400").glob("*.csv"))
    print(f"{len(js)} jobs; package 6400 files {len(pkg_files)}", flush=True)
    with Pool(int(os.environ.get("WORKERS", "4"))) as pool:
        for r in pool.imap_unordered(check, js):
            name = Path(r["package"]).stem
            (OUT / f"{name}.json").write_text(json.dumps(r, indent=1))
            print(name, r.get("src_rows"), "ERR" if "error" in r else
                  sum(v for k, v in r["mismatches"].items()), flush=True)
