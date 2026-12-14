"""Annotate the KE5Z rows of Data/quarantine_remediation_report.csv and regenerate the KE5Z rows of
quarantine_remediation_summary.csv with the 2026-12-09 audit result. Other T-Codes' rows are untouched.

Inputs: the decision file of scripts/ke5z_date_fix_decide.py, plus the cross-T-Code evidence recorded in
scripts/ke5z_revert_unproven_dates.py (same originating FI/material document in FBL1N / MB51).
Usage: python ke5z_remediation_annotate.py DECIDE.csv
"""
from __future__ import annotations

import csv
import shutil
import sys
from collections import Counter
from pathlib import Path

from ke5z_revert_unproven_dates import REVERT

DATA = Path(__file__).resolve().parents[1] / "Data"
REPORT = DATA / "quarantine_remediation_report.csv"
SUMMARY = DATA / "quarantine_remediation_summary.csv"
BAND = "clean bands posting - document [-34,232], entry - document [-1,234] days over 88,051,374 rows"
FBL1N_DOCS = {"6400/2011/20025054/001": "1900001179/2011", "6400/2011/23328557/001": "1900009696/2011",
              **{f"6400/2014/36102107/{i:03d}": "1900008216/2014" for i in range(1, 13)}}
KEPT_BY_FBL1N = {"6400/2010/18999863/001": "FI document 1700000408/2010"}


def main(decide: str) -> None:
    dec = {r["business_key"]: r for r in csv.DictReader(open(decide, encoding="utf-8"))}
    reverted = {f"6400/{fy}/{dn}/{ln}" for keys in REVERT.values() for fy, dn, ln in keys}
    assert len(reverted) == 19
    for p in (REPORT, SUMMARY):
        bk = p.with_name(p.name + ".before_fix_ke5z")
        if not bk.exists():
            shutil.copy2(p, bk)
    with open(REPORT, encoding="utf-8-sig", newline="") as fh:
        rr = csv.DictReader(fh)
        fields = rr.fieldnames
        rep = list(rr)
    upd: Counter = Counter()
    for x in rep:
        if x["tcode"] != "KE5Z":
            continue
        k = x["business_key"]
        if x["column_name"] == "line_item_text":
            x["reason"] += ("; VERIFIED 2026-12-09: cell-by-cell against the deliverable KE5Z_final_FY*.csv, the "
                            "package differs from the source only by control characters / surrounding whitespace "
                            "(171 control-character + 14 trim cells, 185 in total)")
            upd["text verified"] += 1
            continue
        d = dec[k]
        if x["status"] == "KEPT_NULL":
            x["reason"] += f"; CONFIRMED 2026-12-09: no one-keystroke year inside the {BAND}; MB51 also keeps the same material document NULL"
            upd["kept null confirmed"] += 1
        elif k in reverted:
            if k in FBL1N_DOCS:
                why = (f"FBL1N holds the same FI document {FBL1N_DOCS[k]} and keeps its document date NULL because two "
                       "candidate years fit (owner's FBL1N rulings); BLDAT is a header field, one document cannot carry "
                       "two dates")
            elif k == "6400/2014/32453940/001":
                why = (f"no one-keystroke year inside the {BAND}; MB51 already REVERSED the same material document "
                       "4911236698/2014 to NULL")
            else:
                why = f"{d['reason']} ({BAND})"
            x["status"], x["new_value"] = "REVERSED_TO_NULL", ""
            x["reason"] += f"; REVERSED 2026-12-09: {why}; raw value kept in document_date_source_value"
            upd["reversed"] += 1
        elif k in KEPT_BY_FBL1N:
            x["reason"] += (f"; CONFIRMED 2026-12-09: FBL1N CONFIRMED the same {KEPT_BY_FBL1N[k]} as {x['new_value']} "
                            "(one keystroke, inside FBL1N's clean band); this KE5Z line references that document")
            upd["confirmed via FBL1N"] += 1
        else:
            assert d["evidence_class"] == "CONFIRMED_SINGLE_CANDIDATE" and d["decided_value"] == x["new_value"], k
            x["reason"] += f"; CONFIRMED 2026-12-09: {d['reason']} ({BAND})"
            upd["confirmed"] += 1
    with open(REPORT, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, lineterminator="\r\n")
        w.writeheader()
        w.writerows(rep)
    print("report:", dict(upd))

    with open(SUMMARY, encoding="utf-8-sig", newline="") as fh:
        sr = csv.DictReader(fh)
        sfields = sr.fieldnames
        summ = list(sr)
    first = next(i for i, s in enumerate(summ) if s["tcode"] == "KE5Z")
    others = [s for s in summ if s["tcode"] != "KE5Z"]
    groups: Counter = Counter()
    for x in rep:
        if x["tcode"] != "KE5Z":
            continue
        base = x["reason"].split("; CONFIRMED 2026-12-09")[0].split("; REVERSED 2026-12-09")[0].split("; VERIFIED 2026-12-09")[0]
        tag = ("; REVERSED 2026-12-09 (see report)" if "; REVERSED 2026-12-09" in x["reason"] else
               "; VERIFIED 2026-12-09 (all rows)" if "; VERIFIED 2026-12-09" in x["reason"] else
               "; CONFIRMED 2026-12-09 (all rows)")
        groups[(x["tcode"], x["column_name"], x["column_no"], x["old_value"], x["new_value"], x["status"], base + tag)] += 1
    ke = [dict(zip(sfields, [*k, str(v)])) for k, v in groups.items()]
    out = others[:first] + ke + others[first:]
    with open(SUMMARY, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=sfields, lineterminator="\r\n")
        w.writeheader()
        w.writerows(out)
    print("summary KE5Z rows:", len(ke), Counter(s["status"] for s in ke), "rows", sum(groups.values()))


if __name__ == "__main__":
    main(sys.argv[1])
