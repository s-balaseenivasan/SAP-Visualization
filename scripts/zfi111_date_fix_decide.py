"""Decide, cell by cell, the evidence-backed value for ZFI111's 57 corrected service-period dates.
Read-only. Same standard as fbl1n_date_fix_decide.py.

Rules, each MEASURED on the clean rows first (printed):
  P1 invoice_period_from_date <= invoice_period_to_date
  P2 period length (to - from) inside the clean rows' [p0.1%, p99.9%] band
  P3 the corrected date - invoice_date inside the clean rows' band for that column
  T  the typed year is one keystroke from the candidate year (fbl1n_date_fix_decide.one_keystroke)
The typed day and month are kept; only the year is in doubt. Years invoice_year-3 .. +3 tested.
Exactly one surviving year -> UNIQUE, else AMBIGUOUS (the cell must be NULL; raw is preserved in
metadata/zfi111_quarantined_records.csv).
"""

from __future__ import annotations

import csv
import datetime as dt
import sys
from collections import Counter
from pathlib import Path

from fbl1n_date_fix_decide import one_keystroke, safe_date, split_raw

csv.field_size_limit(1 << 30)
DATA = Path(__file__).resolve().parents[1] / "Data"
PKG = DATA / "ZFI111" / "data" / "zfi111_billing_tax_line.csv"
Q = DATA / "ZFI111" / "metadata" / "zfi111_quarantined_records.csv"
COL = {"ZFEFACT_DESDE": "invoice_period_from_date", "ZFEFACT_HASTA": "invoice_period_to_date"}


def D(s: str) -> dt.date:
    return dt.date.fromisoformat(s)


def band(v: list[int]) -> tuple[int, int]:
    v.sort()
    return v[int(len(v) * 0.001)], v[min(len(v) - 1, int(len(v) * 0.999))]


def main(out: str) -> None:
    with open(Q, encoding="utf-8", newline="") as fh:
        q = {(r["business_key"], r["sap_field"]): r for r in csv.DictReader(fh)}
    keys_fixed = {k for k, _ in q}
    rows = list(csv.DictReader(open(PKG, encoding="utf-8", newline="")))
    length, f_inv, t_inv = [], [], []
    rule = Counter()
    for r in rows:
        bk = f"{r['invoice_number']}/{r['invoice_item_number']}"
        if bk in keys_fixed:
            continue
        f, t, i = r["invoice_period_from_date"], r["invoice_period_to_date"], r["invoice_date"]
        if f and t:
            rule["P1 from<=to " + str(f <= t)] += 1
            length.append((D(t) - D(f)).days)
        if f and i:
            f_inv.append((D(f) - D(i)).days)
        if t and i:
            t_inv.append((D(t) - D(i)).days)
    b_len, b_f, b_t = band(length), band(f_inv), band(t_inv)
    print("measured on clean rows:", dict(rule), "length band", b_len, "from-invoice band", b_f,
          "to-invoice band", b_t)

    by_key = {f"{r['invoice_number']}/{r['invoice_item_number']}": r for r in rows}
    decisions = []
    for (bk, fld), qr in q.items():
        r = by_key[bk]
        col = COL[fld]
        other_col = COL["ZFEFACT_HASTA" if fld == "ZFEFACT_DESDE" else "ZFEFACT_DESDE"]
        other = r[other_col]
        inv = D(r["invoice_date"])
        y, m, d = split_raw(qr["raw_value"])
        cands = []
        for Y in range(inv.year - 3, inv.year + 4):
            v = safe_date(Y, m, d)
            why = one_keystroke(y, Y)
            if not v or not why:
                continue
            f, t = (v, D(other) if other else None) if fld == "ZFEFACT_DESDE" else (D(other) if other else None, v)
            lo, hi = b_f if fld == "ZFEFACT_DESDE" else b_t
            if not lo <= (v - inv).days <= hi:
                continue
            if f and t and (f > t or not b_len[0] <= (t - f).days <= b_len[1]):
                continue
            cands.append((v, why))
        if len(cands) == 1:
            v, why = cands[0]
            status = "UNIQUE"
            reason = (f"only year {v.year} is one keystroke from '{y}' ({why}) and keeps from<=to, the period "
                      f"length ({other_col} {other}) and the distance to invoice date {inv} inside the clean bands")
        else:
            v, status = None, "AMBIGUOUS"
            reason = f"{len(cands)} candidate years fit: {[c[0].isoformat() for c in cands]}"
        decisions.append((bk, col, qr["raw_value"], r[col], v.isoformat() if v else "", status, reason))
    with open(out, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["business_key", "column_name", "source_value", "package_value", "decided_value",
                    "evidence_class", "reason"])
        w.writerows(decisions)
    print(Counter((x[5], x[3] == x[4]) for x in decisions))
    for x in decisions:
        if x[5] != "UNIQUE" or x[3] != x[4]:
            print(x[:6], x[6][:90])


if __name__ == "__main__":
    main(sys.argv[1])
