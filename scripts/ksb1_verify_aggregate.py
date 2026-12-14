"""Aggregate per-file comparison results; reconcile against SAP's own validation workbooks."""
import csv
import os
import json
import sys
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import openpyxl

DATA = Path(r"c:\Users\balas\Desktop\SAP Visualization\Data")
#: Where the ORIGINAL KSB1_1885 / KSB1_6400 extracts live. Defaults to Data/; set
#: KSB1_ORIGINALS_ROOT (e.g. D:/SAP/Data) to verify against an off-disk copy.
ORIG = Path(os.environ.get("KSB1_ORIGINALS_ROOT", str(DATA)))
RES = Path(sys.argv[1] if len(sys.argv) > 1 else "results")

# --- SAP workbook controls (6400: per month lines + WKGBTR) ---
sap = {}
for wbp in (ORIG / "KSB1_6400/KSB1_6400_Validation.xlsx", ORIG / "KSB1_6400/Jul2009-Mar2019/KSB1_6400_Validation.xlsx"):
    ws = openpyxl.load_workbook(wbp, read_only=True, data_only=True)["Rows per month"]
    for r in list(ws.iter_rows(values_only=True))[1:]:
        if r[0]:
            # the float in the cell is an Excel artefact; compare at 2dp via its repr
            sap[f"6400_{r[0]}"] = (int(r[1]), Decimal(repr(r[2])).quantize(Decimal("0.01")), r[3])
sap["1885_Jul2009-Mar2019"] = (18079, None, None)
sap["1885_Apr2019-Mar2024"] = (19456, None, None)

# --- package's own claim (summary csv), for comparison only ---
pkg = {}
for r in csv.DictReader(open(DATA / "KSB1/metadata/ksb1_validation_summary.csv", encoding="utf-8-sig")):
    key = f"1885_{r['extraction_run_id']}" if r["dataset_id"] == "KSB1_1885" else f"6400_{r['output_file'][10:17]}"
    pkg[key] = r

tot = Counter()
agg_o = {"WKGBTR": Decimal(0), "WOGBTR": defaultdict(Decimal), "WTGBTR": defaultdict(Decimal)}
agg_p = {"WKGBTR": Decimal(0), "WOGBTR": defaultdict(Decimal), "WTGBTR": defaultdict(Decimal)}
by_company = defaultdict(lambda: {"rows": 0, "WKGBTR": Decimal(0), "WOGBTR": defaultdict(Decimal), "WTGBTR": defaultdict(Decimal)})
problems = []
diff_cols = Counter()
examples = {}
quar = Counter()
other = Counter()
files = 0
for f in sorted(RES.glob("*.json")):
    d = json.loads(f.read_text())
    files += 1
    k = d["job"]
    if not d.get("ok") or d.get("error"):
        problems.append((k, "ERROR", d.get("error", "")[:300]))
        continue
    comp = k[:4]
    n = d["original_rows"]
    tot["rows"] += n
    tot["cells"] += d["cells_compared"]
    if d["processed_trailing_extra"]:
        problems.append((k, "processed has extra rows", d["processed_trailing_extra"]))
    if d["provenance_rowno_mismatch"]:
        problems.append((k, "source_row_no mismatch", d["provenance_rowno_mismatch"]))
    if d["width_anomalies"]:
        problems.append((k, "width anomalies", d["width_anomalies"]))
    if d["unsourced_columns_nonempty"]:
        problems.append((k, "unsourced column non-empty", d["unsourced_columns_nonempty"]))
    if d["source_currency_mismatch"]:
        problems.append((k, "source currency mismatch", d["source_currency_mismatch"]))
    if d["quarantine_evidence_bad"]:
        problems.append((k, "quarantine without raw evidence", d["quarantine_evidence_bad"]))
    for kk in ("whitespace_trimmed", "leading_zero_lost_in_int", "excess_scale"):
        for c, v in d[kk].items():
            other[(kk, c)] += v
    if d["duplicate_keys"] or d["identical_lines"]:
        problems.append((k, "duplicates", d["duplicate_keys"], d["identical_lines"]))
    for c, v in d["diff_by_column"].items():
        diff_cols[(k, c)] += v
        examples[(k, c)] = d["diff_examples"].get(c)
    for c, v in d["quarantined"].items():
        quar[c] += v
    tot["rmb"] += d["rmb_to_cny"]
    tot["repaired"] += len(d["repaired_rows"])
    # sums
    os_, ps_ = d["orig_sums"], d["proc_sums"]
    if os_["WKGBTR"] != ps_["WKGBTR"]:
        problems.append((k, "WKGBTR orig != proc", os_["WKGBTR"], ps_["WKGBTR"]))
    for col in ("WOGBTR", "WTGBTR"):
        o = {("CNY" if c == "RMB" else c): Decimal(0) for c in os_[col]}
        for c, v in os_[col].items():
            o["CNY" if c == "RMB" else c] += Decimal(v)
        p = {c: Decimal(v) for c, v in ps_[col].items()}
        if {c: v for c, v in o.items() if v} != {c: v for c, v in p.items() if v} or set(o) != set(p):
            problems.append((k, f"{col} per-currency orig != proc", o, p))
    agg_o["WKGBTR"] += Decimal(os_["WKGBTR"])
    by_company[comp]["rows"] += n
    by_company[comp]["WKGBTR"] += Decimal(os_["WKGBTR"])
    for col in ("WOGBTR", "WTGBTR"):
        for c, v in os_[col].items():
            agg_o[col][c] += Decimal(v)
            by_company[comp][col][c] += Decimal(v)
        for c, v in ps_[col].items():
            agg_p[col][c] += Decimal(v)
    agg_p["WKGBTR"] += Decimal(ps_["WKGBTR"])
    # SAP workbook
    s = sap.get(k)
    if s is None:
        problems.append((k, "no SAP control row"))
    else:
        if s[0] != n:
            problems.append((k, "rows != SAP workbook", n, s[0]))
        if s[1] is not None and Decimal(os_["WKGBTR"]) != s[1]:
            problems.append((k, "WKGBTR != SAP workbook", os_["WKGBTR"], str(s[1])))
        tot["sap_checked"] += 1
    # package claim
    pc = pkg.get(k)
    if pc and (int(pc["source_rows"]) != n or Decimal(pc["sum_wkgbtr"]) != Decimal(os_["WKGBTR"])):
        problems.append((k, "package summary claim wrong", pc["source_rows"], pc["sum_wkgbtr"]))
missing_sap = [k for k in sap if not (RES / f"{k}.json").exists()]

print(f"files: {files}   rows: {tot['rows']:,}   cells compared: {tot['cells']:,}")
print(f"SAP workbook controls checked: {tot['sap_checked']}   SAP controls with no result file: {missing_sap}")
print(f"RMB->CNY rows: {tot['rmb']:,}   repaired rows: {tot['repaired']}   quarantined: {dict(quar)}")
print(f"other observations: {dict(other)}")
print("\n--- by company (ORIGINAL files) ---")
for c, v in sorted(by_company.items()):
    print(f"{c}: rows {v['rows']:,}  WKGBTR {v['WKGBTR']}")
    print(f"     WOGBTR by currency: {dict(sorted((k, str(x)) for k, x in v['WOGBTR'].items()))}")
    print(f"     WTGBTR by currency: {dict(sorted((k, str(x)) for k, x in v['WTGBTR'].items()))}")
print(f"\nWKGBTR all: original {agg_o['WKGBTR']}  processed {agg_p['WKGBTR']}")
print("\n--- cell differences (outside declared transformations) ---")
for (k, c), v in sorted(diff_cols.items()):
    print(f"  {k} {c}: {v}  e.g. {examples[(k, c)][:2]}")
print(f"\n--- problems: {len(problems)} ---")
for p in problems:
    print("  ", p)
