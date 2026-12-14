"""Apply the evidence-backed FBL1N_6400 date decisions to the processed package Data/FBL1N.

Owner instruction 2026-12-09: "fix that record with proper data fix with strong reason"; write
access to Data/FBL1N granted. The ORIGINAL extracts (Data/FBL1N_6400, Data/FBL1N_1885) are not
touched. Every file changed is first copied to <name>.before_fix (refused if that copy exists).

Input: the decisions CSV written by fbl1n_date_fix_decide.py.
  UNIQUE    -> the cell keeps/gets the single evidence-backed date (all 270 already equal).
  AMBIGUOUS -> the cell is set NULL; the raw value stays in anomalous_date_fields_json.
data_quality_notes is rewritten to say what was really done (it said NULLIFIED for corrected
cells). The 10 inverted /X rates keep their value (verified: DMSHB/WRSHB = 1/X); their note is
corrected. Data/quarantine_remediation_report.csv + _summary.csv FBL1N rows are updated to match.
After writing, the new file is re-read against the backup: every row except the intended ones must
be identical, and only the intended cells may differ.
"""

from __future__ import annotations

import csv
import json
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

csv.field_size_limit(1 << 30)
DATA = Path(__file__).resolve().parents[1] / "Data"
PKG = DATA / "FBL1N" / "data" / "fbl1n_vendor_line_item_6400.csv"
REPORT = DATA / "quarantine_remediation_report.csv"
SUMMARY = DATA / "quarantine_remediation_summary.csv"
TECH = {"document_date": "BLDAT", "net_due_date": "FAEDT", "payment_date": "ZALDT",
        "baseline_payment_date": "ZFBDT"}
RATE_NOTE = "INDIRECT_EXCHANGE_RATE_INVERTED_1_OVER_X_VERIFIED_BY_DMSHB_OVER_WRSHB"


def backup(p: Path) -> Path:
    b = p.with_name(p.name + ".before_fix")
    if b.exists():
        raise SystemExit(f"refusing: backup already exists {b}")
    shutil.copy2(p, b)
    return b


def main(decisions_path: str) -> None:
    dec: dict[str, dict[str, dict]] = defaultdict(dict)
    with open(decisions_path, encoding="utf-8", newline="") as fh:
        for d in csv.DictReader(fh):
            dec[d["business_key"]][d["column_name"]] = d

    b_pkg = backup(PKG)
    changed_rows: dict[int, list[tuple[str, str, str]]] = {}
    with open(b_pkg, encoding="utf-8", newline="") as src, \
            open(PKG, "w", encoding="utf-8", newline="") as dst:
        r = csv.reader(src)
        w = csv.writer(dst, lineterminator="\r\n")
        h = next(r)
        w.writerow(h)
        ix = {c: i for i, c in enumerate(h)}
        for n, row in enumerate(r, start=1):
            bk = (f"{row[ix['company_code']]}/{row[ix['accounting_document_number']]}/"
                  f"{row[ix['fiscal_year']]}/{row[ix['line_item_number']]}")
            before = list(row)
            if bk in dec:
                raw = json.loads(row[ix["anomalous_date_fields_json"]])
                corrected, nulled = [], []
                for col, tech in TECH.items():
                    if tech not in raw:
                        continue
                    d = dec[bk].get(col)
                    if d and d["evidence_class"] == "UNIQUE":
                        assert row[ix[col]] == d["decided_value"], (bk, col)
                        corrected.append(tech)
                    else:
                        row[ix[col]] = ""
                        nulled.append(tech)
                parts = []
                if corrected:
                    parts.append("DATE_YEAR_CORRECTED_SINGLE_EVIDENCE_CANDIDATE[" + ",".join(corrected) + "]")
                if nulled:
                    parts.append("DATE_NULLIFIED_" + ("AMBIGUOUS" if any(
                        dec[bk].get(c, {}).get("evidence_class") == "AMBIGUOUS"
                        for c in TECH if TECH[c] in nulled) else "NO_YEAR") + "[" + ",".join(nulled) + "]")
                row[ix["data_quality_notes"]] = "; ".join(parts)
            if row[ix["data_quality_notes"]] == "INDIRECT_EXCHANGE_RATE_NULLIFIED":
                row[ix["data_quality_notes"]] = RATE_NOTE
            if row != before:
                changed_rows[n] = [(h[i], before[i], row[i]) for i in range(len(h)) if before[i] != row[i]]
            w.writerow(row)

    # independent re-read: only intended rows/cells differ
    diffs = Counter()
    with open(b_pkg, encoding="utf-8", newline="") as a, open(PKG, encoding="utf-8", newline="") as b:
        ra, rb = csv.reader(a), csv.reader(b)
        assert next(ra) == next(rb)
        n = 0
        for x, y in zip(ra, rb, strict=True):
            n += 1
            if x != y:
                got = [(h[i], x[i], y[i]) for i in range(len(h)) if x[i] != y[i]]
                assert changed_rows.get(n) == got, ("unexpected change", n, got)
                for c, _, _ in got:
                    diffs[c] += 1
            else:
                assert n not in changed_rows
    print("rows", n, "rows changed", len(changed_rows), "cells changed by column", dict(diffs))

    # remediation report + summary, FBL1N rows only
    for p in (REPORT, SUMMARY):
        backup(p)
    with open(REPORT, encoding="utf-8-sig", newline="") as fh:
        rr = csv.DictReader(fh)
        fields = rr.fieldnames
        rep = list(rr)
    upd = Counter()
    for x in rep:
        if x["tcode"] != "FBL1N" or x["status"] != "FIXED":
            continue
        if x["column_name"] == "document_exchange_rate":
            x["reason"] += "; VERIFIED 2026-12-09: DMSHB/WRSHB equals 1/X to 5 dp in all 10 rows"
            upd["rate verified"] += 1
            continue
        d = dec[x["business_key"]][x["column_name"]]
        if d["evidence_class"] == "UNIQUE":
            x["reason"] += "; CONFIRMED 2026-12-09: " + d["reason"]
            upd["confirmed"] += 1
        else:
            x["new_value"] = ""
            x["status"] = "KEPT_NULL"
            x["reason"] = ("REVERSED 2026-12-09: correction not supported by evidence - " + d["reason"]
                           + "; raw value preserved in anomalous_date_fields_json")
            upd["reversed to KEPT_NULL"] += 1
    with open(REPORT, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, lineterminator="\r\n")
        w.writeheader()
        w.writerows(rep)
    print("remediation report:", dict(upd))

    with open(SUMMARY, encoding="utf-8-sig", newline="") as fh:
        sr = csv.DictReader(fh)
        sfields = sr.fieldnames
        summ = [s for s in sr if s["tcode"] != "FBL1N"]
    groups: Counter = Counter()
    for x in rep:
        if x["tcode"] == "FBL1N":
            groups[(x["tcode"], x["column_name"], x["column_no"], x["old_value"], x["new_value"],
                    x["status"], x["reason"])] += 1
    fbl = [dict(zip(sfields, [*k, str(v)])) for k, v in groups.items()]
    with open(SUMMARY, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=sfields, lineterminator="\r\n")
        w.writeheader()
        w.writerows(fbl + summ)
    print("summary FBL1N rows regenerated:", len(fbl),
          Counter(s["status"] for s in fbl), "rows", sum(groups.values()))


if __name__ == "__main__":
    main(sys.argv[1])
