"""Independent full-population check: original KSB1 CSVs vs processed Data/KSB1 CSVs.

Read-only on both trees. For every original file:
  * counts rows with a real CSV reader, reports width anomalies;
  * maps each original position to its SAP technical name using THAT RUN'S OWN map file
    (verified 100% against the header beforehand), then to the processed column carrying the
    same technical name;
  * compares every cell after an independently written normalisation;
  * sums WKGBTR, WOGBTR by OWAER and WTGBTR by TWAER (Decimal) from the ORIGINAL, and the same
    totals from the PROCESSED file, separately;
  * checks (KOKRS, BELNR, BUZEI) uniqueness and fully identical lines within the file.
One JSON result per original file in OUT.
"""
from __future__ import annotations

import csv
import os
import json
import re
import sys
import traceback
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from multiprocessing import Pool
from operator import itemgetter
from pathlib import Path

csv.field_size_limit(1 << 30)
DATA = Path(r"c:\Users\balas\Desktop\SAP Visualization\Data")
#: Where the ORIGINAL KSB1_1885 / KSB1_6400 extracts live. Defaults to Data/; set
#: KSB1_ORIGINALS_ROOT (e.g. D:/SAP/Data) to verify against an off-disk copy.
ORIG = Path(os.environ.get("KSB1_ORIGINALS_ROOT", str(DATA)))
PKG = DATA / "KSB1"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("results")

MAPPING = list(csv.DictReader(open(PKG / "metadata/ksb1_column_mapping.csv", encoding="utf-8-sig")))
TECH_TO_ENG = {r["sap_technical_name"]: r["english_column_name"] for r in MAPPING if r["sap_technical_name"]}
ENG_TYPE = {r["english_column_name"]: r["postgres_type"] for r in MAPPING}
DATE_RE = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")


def run_map(path: Path, delim: str) -> dict[int, str]:
    rows = list(csv.reader(open(path, encoding="utf-8-sig"), delimiter=delim))[1:]
    if delim == ";":
        return {int(r[0]): r[3].strip() for r in rows}
    return {int(r[1]): r[3].strip() for r in rows}


def dec(s: str, allow_commas: bool) -> Decimal | None:
    t = s.strip()
    if t == "":
        return None
    if allow_commas:
        t = t.replace(",", "")
    if t.endswith("-"):
        t = "-" + t[:-1]
    return Decimal(t)


def scale_of(t: str) -> int:
    m = re.match(r"numeric\(\d+,(\d+)\)", t)
    return int(m.group(1)) if m else 0


def expected(raw: str, ptype: str, allow_commas: bool):
    """Return the canonical comparable form of a raw original value for a processed column type."""
    s = raw.strip()
    if s == "":
        return ("EMPTY",)
    if ptype.startswith("numeric"):
        return ("NUM", dec(s, allow_commas))
    if ptype in ("smallint", "integer", "bigint"):
        t = s.replace(",", "") if allow_commas else s
        if t.endswith("-"):
            t = "-" + t[:-1]
        return ("INT", int(t))
    if ptype == "date":
        m = DATE_RE.match(s)
        if not m:
            return ("BADDATE", s)
        return ("DATE", f"{m.group(3)}-{m.group(2)}-{m.group(1)}")
    return ("TXT", s)


def actual(val: str, ptype: str):
    if val == "":
        return ("EMPTY",)
    if ptype.startswith("numeric"):
        return ("NUM", Decimal(val))
    if ptype in ("smallint", "integer", "bigint"):
        return ("INT", int(val))
    if ptype == "date":
        return ("DATE", val)
    return ("TXT", val)


def check(job: dict) -> dict:
    res: dict = {"job": job["name"], "ok": False}
    try:
        orig, delim, mapfile = Path(job["orig"]), job["delim"], Path(job["map"])
        allow_commas = job["company"] == "1885"
        posmap = run_map(mapfile, delim)
        ofh = open(orig, encoding="utf-8-sig", newline="")
        ordr = csv.reader(ofh, delimiter=delim)
        oh = next(ordr)
        width = len(oh)
        assert len(posmap) == width, f"map {len(posmap)} != header {width}"
        pfh = open(job["proc"], encoding="utf-8-sig", newline="")
        prd = csv.DictReader(pfh)  # header names
        phdr = prd.fieldnames
        pidx = {n: i for i, n in enumerate(phdr)}
        pr = csv.reader(pfh)
        # original position i (0-based) -> processed index
        o2p = []
        for i in range(width):
            tech = posmap[i + 1]
            eng = TECH_TO_ENG.get(tech)
            if eng is None:
                raise RuntimeError(f"no processed column for tech {tech} at pos {i+1}")
            o2p.append(pidx[eng])
        if len(set(o2p)) != width:
            raise RuntimeError("two original columns map to one processed column")
        unmapped_proc = [n for n in phdr if pidx[n] not in set(o2p)]
        DERIVED = {"source_transaction_currency_code", "document_date_dq_flag", "document_date_raw",
                   "row_repair_dq_flag", "source_system", "t_code", "dataset_id", "extraction_run_id",
                   "source_file", "source_row_no"}
        must_be_empty = [pidx[n] for n in unmapped_proc if n not in DERIVED]
        nonempty_unsourced = Counter()
        srccur_bad = 0
        prov_const = Counter()
        ptypes = [ENG_TYPE[phdr[j]] for j in o2p]
        names = [phdr[j] for j in o2p]
        date_pos = [i for i, t in enumerate(ptypes) if t == "date"]
        get_proc = itemgetter(*o2p)
        p_run = pidx["extraction_run_id"]
        p_rowno = pidx["source_row_no"]
        p_srcfile = pidx["source_file"]
        p_srccur = pidx["source_transaction_currency_code"]
        p_ddraw = pidx["document_date_raw"]
        p_ddflag = pidx["document_date_dq_flag"]
        p_repair = pidx["row_repair_dq_flag"]
        idx = {posmap[i + 1]: i for i in range(width)}
        i_twaer, i_owaer = idx["TWAER"], idx["OWAER"]
        i_wkg, i_wog, i_wtg = idx["WKGBTR"], idx["WOGBTR"], idx["WTGBTR"]
        i_kokrs, i_belnr, i_buzei = idx["KOKRS"], idx["BELNR"], idx["BUZEI"]
        i_budat = idx["BUDAT"]
        pi_wkg, pi_wog, pi_wtg = pidx[TECH_TO_ENG["WKGBTR"]], pidx[TECH_TO_ENG["WOGBTR"]], pidx[TECH_TO_ENG["WTGBTR"]]
        pi_tw, pi_ow = pidx[TECH_TO_ENG["TWAER"]], pidx[TECH_TO_ENG["OWAER"]]

        rows = 0
        width_bad = Counter()
        diff_cols = Counter()
        diff_examples = defaultdict(list)
        ws_trimmed = Counter()
        lead_zero_int = Counter()
        excess_scale = Counter()
        quarantined = Counter()
        quarantine_bad = 0
        rmb = 0
        repaired_rows = []
        prov_bad = 0
        o_sum = {"WKGBTR": Decimal(0), "WOGBTR": defaultdict(Decimal), "WTGBTR": defaultdict(Decimal)}
        p_sum = {"WKGBTR": Decimal(0), "WOGBTR": defaultdict(Decimal), "WTGBTR": defaultdict(Decimal)}
        keys = set()
        dup_keys = 0
        hashes = set()
        identical = 0
        months = Counter()
        proc_rows_seen = 0
        proc_other_run = 0

        def next_proc():
            nonlocal proc_rows_seen, proc_other_run
            while True:
                pv = next(pr, None)
                if pv is None:
                    return None
                proc_rows_seen += 1
                if pv[p_run] == job["run"] and pv[p_srcfile] == orig.name:
                    return pv
                proc_other_run += 1

        for orow in ordr:
            rows += 1
            if len(orow) != width:
                width_bad[len(orow)] += 1
            prow = next_proc()
            if prow is None:
                res["error"] = f"processed ran out at original row {rows}"
                break
            if prow[p_rowno] != str(rows):
                prov_bad += 1
            for j in must_be_empty:
                if prow[j] != "":
                    nonempty_unsourced[phdr[j]] += 1
            if prow[p_srccur] != orow[i_twaer].strip():
                srccur_bad += 1
            prov_const[(prow[pidx["source_system"]], prow[pidx["t_code"]], prow[pidx["dataset_id"]])] += 1
            # sums from ORIGINAL (raw TWAER/OWAER, before any normalisation)
            try:
                o_sum["WKGBTR"] += dec(orow[i_wkg], allow_commas) or 0
                o_sum["WOGBTR"][orow[i_owaer].strip()] += dec(orow[i_wog], allow_commas) or 0
                o_sum["WTGBTR"][orow[i_twaer].strip()] += dec(orow[i_wtg], allow_commas) or 0
            except (InvalidOperation, IndexError):
                width_bad["SUM_PARSE_FAIL"] += 1
            # sums from PROCESSED
            p_sum["WKGBTR"] += Decimal(prow[pi_wkg] or 0)
            p_sum["WOGBTR"][prow[pi_ow]] += Decimal(prow[pi_wog] or 0)
            p_sum["WTGBTR"][prow[pi_tw]] += Decimal(prow[pi_wtg] or 0)
            months[orow[i_budat][3:]] += 1
            k = (orow[i_kokrs], orow[i_belnr], orow[i_buzei])
            if k in keys:
                dup_keys += 1
            else:
                keys.add(k)
            h = hash(tuple(orow))
            if h in hashes:
                identical += 1
            else:
                hashes.add(h)
            if prow[p_repair]:
                repaired_rows.append({"row": rows, "flag": prow[p_repair]})
            # fast path: convert the date columns, then whole-row equality
            o2 = list(orow[:width]) + [""] * (width - len(orow))
            for i in date_pos:
                m = DATE_RE.match(o2[i])
                if m:
                    o2[i] = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
            pv = list(get_proc(prow))
            if o2 == pv:
                continue
            # slow path, cell by cell
            for i in range(width):
                if o2[i] == pv[i]:
                    continue
                raw = orow[i] if i < len(orow) else ""
                t = ptypes[i]
                try:
                    e = expected(raw, t, allow_commas)
                    a = actual(pv[i], t)
                except (InvalidOperation, ValueError) as exc:
                    diff_cols[names[i]] += 1
                    if len(diff_examples[names[i]]) < 5:
                        diff_examples[names[i]].append([rows, raw, pv[i], f"parse:{exc}"])
                    continue
                if e[0] == "TXT" and posmap[i + 1] == "TWAER":
                    if e[1] == "RMB" and a == ("TXT", "CNY") and prow[p_srccur] == "RMB":
                        rmb += 1
                        continue
                if e == a:
                    if e[0] == "TXT" and raw != raw.strip():
                        ws_trimmed[names[i]] += 1
                    if e[0] == "INT":
                        r2 = raw.strip().replace(",", "") if allow_commas else raw.strip()
                        if len(r2) > 1 and r2.startswith("0"):
                            lead_zero_int[names[i]] += 1
                    if e[0] == "NUM":
                        q = Decimal(pv[i])
                        if -q.as_tuple().exponent > scale_of(t):
                            excess_scale[names[i]] += 1
                    continue
                if e[0] == "BADDATE" and a == ("EMPTY",):
                    quarantined[names[i]] += 1
                    if prow[p_ddraw] != raw.strip() or not prow[p_ddflag]:
                        quarantine_bad += 1
                    continue
                if e[0] == "DATE" and a == ("EMPTY",) and names[i] == "document_date":
                    # implausible-year quarantine: valid format, value withheld
                    quarantined[names[i] + "_implausible"] += 1
                    if prow[p_ddraw] != raw.strip() or not prow[p_ddflag]:
                        quarantine_bad += 1
                    if len(diff_examples["_quarantine_implausible"]) < 5:
                        diff_examples["_quarantine_implausible"].append([rows, raw, prow[p_ddflag]])
                    continue
                diff_cols[names[i]] += 1
                if len(diff_examples[names[i]]) < 5:
                    diff_examples[names[i]].append([rows, raw, pv[i]])
        # leftover processed rows for this source file?
        trailing = 0
        while True:
            pv = next(pr, None)
            if pv is None:
                break
            if pv[p_run] == job["run"] and pv[p_srcfile] == orig.name:
                trailing += 1
        res.update(
            ok=True,
            original_rows=rows,
            width=width,
            width_anomalies=dict(width_bad),
            processed_rows_matched=rows - (1 if "error" in res else 0),
            processed_trailing_extra=trailing,
            provenance_rowno_mismatch=prov_bad,
            unsourced_columns_nonempty=dict(nonempty_unsourced),
            source_currency_mismatch=srccur_bad,
            provenance_constants={"|".join(k): v for k, v in prov_const.items()},
            unmapped_processed_columns=unmapped_proc,
            cells_compared=rows * width,
            diff_by_column=dict(diff_cols),
            diff_examples=dict(diff_examples),
            whitespace_trimmed=dict(ws_trimmed),
            leading_zero_lost_in_int=dict(lead_zero_int),
            excess_scale=dict(excess_scale),
            quarantined=dict(quarantined),
            quarantine_evidence_bad=quarantine_bad,
            rmb_to_cny=rmb,
            repaired_rows=repaired_rows,
            duplicate_keys=dup_keys,
            identical_lines=identical,
            months=dict(months),
            orig_sums={"WKGBTR": str(o_sum["WKGBTR"]), "WOGBTR": {k: str(v) for k, v in o_sum["WOGBTR"].items()},
                       "WTGBTR": {k: str(v) for k, v in o_sum["WTGBTR"].items()}},
            proc_sums={"WKGBTR": str(p_sum["WKGBTR"]), "WOGBTR": {k: str(v) for k, v in p_sum["WOGBTR"].items()},
                       "WTGBTR": {k: str(v) for k, v in p_sum["WTGBTR"].items()}},
        )
    except Exception:  # noqa: BLE001 - reported, never swallowed
        res["error"] = traceback.format_exc()
    (OUT / (job["name"] + ".json")).write_text(json.dumps(res, indent=1))
    return {"job": job["name"], "ok": res.get("ok"), "rows": res.get("original_rows"), "err": res.get("error", "")[:200]}


def jobs() -> list[dict]:
    out = []
    p1885 = PKG / "data/1885/ksb1_1885_2009-07_to_2024-03.csv"
    out.append(dict(name="1885_Jul2009-Mar2019", company="1885", run="Jul2009-Mar2019", delim=",",
                    orig=str(ORIG / "KSB1_1885/Jul2009-Mar2019/KSB1_1885_Jul2009-Mar2019.csv"),
                    map=str(ORIG / "KSB1_1885/Jul2009-Mar2019/column_names.csv"), proc=str(p1885)))
    out.append(dict(name="1885_Apr2019-Mar2024", company="1885", run="Apr2019-Mar2024", delim=",",
                    orig=str(ORIG / "KSB1_1885/KSB1_1885_Apr2019-Mar2024.csv"),
                    map=str(ORIG / "KSB1_1885/column_names.csv"), proc=str(p1885)))
    for run, d in (("Jul2009-Mar2019", ORIG / "KSB1_6400/Jul2009-Mar2019"), ("Apr2019-Mar2024", ORIG / "KSB1_6400")):
        for f in sorted(d.glob("KSB1_6400_????-??.csv")):
            ym = f.stem[-7:]
            out.append(dict(name=f"6400_{ym}", company="6400", run=run, delim=";", orig=str(f),
                            map=str(d / "KSB1_6400_column_names.csv"),
                            proc=str(PKG / f"data/6400/ksb1_6400_{ym}.csv")))
    return out


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    js = jobs()
    if len(sys.argv) > 2:
        js = [j for j in js if j["name"] in sys.argv[2:]]
    # biggest first so the tail is short
    js.sort(key=lambda j: -Path(j["orig"]).stat().st_size)
    print(f"{len(js)} jobs", flush=True)
    with Pool(12) as pool:
        for r in pool.imap_unordered(check, js):
            print(json.dumps(r), flush=True)
