"""QM03 DR509 package fix (2026-12-09). Originals are read only; package files get a .before_fix backup.

1. has_cost_flag -> false where QMEL ZZCOSTES is blank AND the GEP screen 'Non conformity costs | COST YES' = NO (316 rows).
   has_attached_data_flag -> false where QMEL ZZDATADJ is blank AND GEP 'Administrative data | Attached data' = NO (9 rows).
   Reason: both independent sources say NO; the package wrote true for every DR509 row.
2. New column planned_cost_currency, inserted after planned_cost_amount, from the GEP screen
   'Non conformity costs | Planned Cost currency' (74 rows, all INR). QMEL ZZWAERS_COSTPLAN is blank in all 509 rows,
   so the screen is the only source; the field was dropped. In 56 of the 74 rows the defect-cost currency (ZZWAERS) is EUR,
   so the planned cost currency cannot be inferred from any carried column.
Refuses to run if any precondition differs from the measured counts.
"""
import csv, os, shutil, sys

D = sys.argv[1]
PDF = f"{D}/QM03_DR509/QM03_6400_DR509_NCR_all_PDF_fields.csv"
QMEL = f"{D}/QM03_DR509/DR509_QMEL_all_fields.csv"
src = list(csv.reader(open(PDF, encoding="utf-8-sig")))
H = src[0]
I_COST, I_ATT, I_CUR = H.index("Non conformity costs | COST YES"), H.index("Administrative data | Attached data"), H.index("Non conformity costs | Planned Cost currency")
I_NUM = H.index("Header | NC SAP N.")
pdf = {r[I_NUM]: r for r in src[1:]}
q = {r["QMNUM (Notifctn)"].lstrip("0"): r for r in csv.DictReader(open(QMEL, encoding="utf-8-sig"))}


def fix(path, expect):
    with open(path, encoding="utf-8-sig", newline="") as fh:
        raw = fh.read(3)
    bom = raw.startswith("﻿")
    rows = list(csv.reader(open(path, encoding="utf-8-sig", newline="")))
    h = rows[0]
    if "planned_cost_currency" in h:
        sys.exit(f"{path}: already fixed")
    ic, ia, ip, inum, ids = (h.index(c) for c in ("has_cost_flag", "has_attached_data_flag", "planned_cost_amount", "notification_number", "source_dataset"))
    n_cost = n_att = n_cur = 0
    out = [h[: ip + 1] + ["planned_cost_currency"] + h[ip + 1 :]]
    for r in rows[1:]:
        cur = ""
        if r[ids] == "DR509":
            p, m = pdf[r[inum]], q[r[inum]]
            if m["ZZCOSTES (Cost Yes)"] == "" and p[I_COST] == "NO" and r[ic] == "true":
                r[ic] = "false"; n_cost += 1
            if m["ZZDATADJ (Attac.data)"] == "" and p[I_ATT] == "NO" and r[ia] == "true":
                r[ia] = "false"; n_att += 1
            cur = p[I_CUR].strip()
            if cur:
                if not r[ip]:
                    sys.exit(f"currency without amount {r[inum]}")
                n_cur += 1
        out.append(r[: ip + 1] + [cur] + r[ip + 1 :])
    got = (n_cost, n_att, n_cur)
    if expect is not None and got != expect:
        sys.exit(f"{path}: counts {got} != expected {expect}; nothing written")
    shutil.copy2(path, path + ".before_fix")
    with open(path, "w", encoding="utf-8-sig" if bom else "utf-8", newline="") as fh:
        csv.writer(fh, lineterminator="\r\n" if b"\r\n" in open(path + ".before_fix", "rb").read(4096) else "\n").writerows(out)
    print(path, "has_cost_flag->false", n_cost, "has_attached_data_flag->false", n_att, "planned_cost_currency", n_cur)


fix(f"{D}/QM03/data/qm03_notification.csv", (316, 9, 74))
fix(f"{D}/QM03/sample/sample_qm03_notification.csv", None)
