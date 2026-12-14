"""ME80FN EKBE document_date (BLDAT): cross-T-Code consistency fix (2026-12-09). Backups: .before_fix.

Rule (used for KE5Z/MB51/FBL1N): one originating document carries ONE document date in every T-Code. The FI side is
governed by the owner's FBL1N ruling; the material-document side by the MB51 decisions. Checked all 114 EKBE BLDAT
remediations: 104 agree (37 with FBL1N, 67 with MB51). These 7 cells contradicted them:
  SET from FBL1N (owner-ruled, UNIQUE): 5100539095 (FI doc 5100003937) 03.01.2100 -> 2010-01-03
  REVERT to NULL (FBL1N kept it NULL, AMBIGUOUS): 5100688056 (FI doc 5100005112) 1111-04-23 was 2011-04-23
  SET from MB51 (CONFIRMED_SINGLE_CANDIDATE): 5003906236 x2 -> 2016-03-18, 5004039077 x2 -> 2016-05-20,
                                             5005272339 -> 2017-11-21
Refuses to write unless every target row holds exactly the expected current values.
"""
import csv, io, shutil, sys

D = sys.argv[1]
E = f"{D}/ME80FN/data/ekbe/me80fn_po_history_6400_{{}}.csv"
SRC = "ME80FN_6400_Jul2009-Mar2024_po_history_EKBE_{}.csv"
FIX = [  # (year, source_row, material doc, raw, current, new, evidence)
    ("2011", "29407", "5100539095", "03.01.2100", "", "2010-01-03", "FBL1N FI doc 5100003937 document_date 2010-01-03 (owner-ruled, UNIQUE)"),
    ("2011", "102250", "5100688056", "1111-04-23", "2011-04-23", "", "FBL1N FI doc 5100005112 kept NULL (AMBIGUOUS): two candidate years"),
    ("2016", "71226", "5003906236", "18.03.2101", "", "2016-03-18", "MB51 material document 5003906236 CONFIRMED_SINGLE_CANDIDATE 2016-03-18"),
    ("2016", "71234", "5003906236", "18.03.2101", "", "2016-03-18", "MB51 material document 5003906236 CONFIRMED_SINGLE_CANDIDATE 2016-03-18"),
    ("2016", "568516", "5004039077", "20.05.2201", "", "2016-05-20", "MB51 material document 5004039077 CONFIRMED_SINGLE_CANDIDATE 2016-05-20"),
    ("2016", "569295", "5004039077", "20.05.2201", "", "2016-05-20", "MB51 material document 5004039077 CONFIRMED_SINGLE_CANDIDATE 2016-05-20"),
    ("2017", "446343", "5005272339", "1201-11-21", "", "2017-11-21", "MB51 material document 5005272339 CONFIRMED_SINGLE_CANDIDATE 2017-11-21"),
]
for year in sorted({f[0] for f in FIX}):
    path = E.format(year)
    raw = open(path, "rb").read()
    crlf = b"\r\n" in raw[:65536]; bom = raw.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline="")))
    s = io.StringIO(); csv.writer(s, lineterminator="\r\n" if crlf else "\n").writerows(rows)
    if (("﻿" if bom else "") + s.getvalue()).encode() != raw:
        sys.exit(f"{path}: csv round trip is not byte-identical; refusing")
    h = rows[0]; c = {k: i for i, k in enumerate(h)}
    idx = {r[c["source_row_number"]]: r for r in rows[1:] if r[c["source_file_name"]] == SRC.format(year)}
    for y, n, doc, rawv, cur, new, ev in [f for f in FIX if f[0] == year]:
        r = idx[n]
        if r[c["material_document_number"]] != doc or r[c["document_date"]] != cur:
            sys.exit(f"{path} row {n}: expected doc {doc} date '{cur}', found {r[c['material_document_number']]} '{r[c['document_date']]}'")
        r[c["document_date"]] = new
        if new:
            r[c["anomalous_date_fields_json"]] = ""
            r[c["data_quality_notes"]] = f"BLDAT: {rawv}->{new} (cross-check: {ev})"
        else:
            r[c["anomalous_date_fields_json"]] = '{"BLDAT": "%s"}' % rawv
            r[c["data_quality_notes"]] = f"BLDAT: quarantined {rawv} (cross-check: {ev})"
    shutil.copy2(path, path + ".before_fix")
    s = io.StringIO(); csv.writer(s, lineterminator="\r\n" if crlf else "\n").writerows(rows)
    open(path, "wb").write((("﻿" if bom else "") + s.getvalue()).encode())
    print(path, "rows changed", sum(1 for f in FIX if f[0] == year))

# remediation log
p = f"{D}/ME80FN/metadata/me80fn_date_remediation.csv"
raw = open(p, "rb").read(); crlf = b"\r\n" in raw; bom = raw.startswith(b"\xef\xbb\xbf")
rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline="")))
h = rows[0]; c = {k: i for i, k in enumerate(h)}
n = 0
for r in rows[1:]:
    for y, sr, doc, rawv, cur, new, ev in FIX:
        if r[c["source_file_name"]] == SRC.format(y) and r[c["source_row_number"]] == sr and r[c["sap_field"]] == "BLDAT":
            r[c["action"]] = "FIXED" if new else "QUARANTINED_NULL"
            r[c["new_value"]] = new
            r[c["reason"]] = ("Cross-T-Code consistency 2026-12-09: " + ev)
            n += 1
if n != len(FIX): sys.exit(f"remediation log: matched {n} of {len(FIX)}")
shutil.copy2(p, p + ".before_fix")
s = io.StringIO(); csv.writer(s, lineterminator="\r\n" if crlf else "\n").writerows(rows)
open(p, "wb").write((("﻿" if bom else "") + s.getvalue()).encode())
print("remediation log rows updated", n)
