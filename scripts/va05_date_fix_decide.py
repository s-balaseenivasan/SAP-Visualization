"""VA05_6400: audit the 68 dates the remediation FIXED, with the standard used for FBL1N/MB51/CJI3/KSB1.
Read-only.

* Item billing period ZFEFACT_DESDE (billing_valid_from_date) / ZFEFACT_HASTA (billing_valid_to_date):
  - exact evidence: CLEAN sibling items of the same sales order whose OTHER period date equals this
    row's other date and whose same-field date has the typed day+month: if they all carry one year,
    that year is the value;
  - otherwise: keep day+month; a year is accepted only if it is ONE keystroke from the typed year
    (fbl1n_date_fix_decide.one_keystroke), from <= to, and to - from lies inside the clean band
    [p0.1, p99.9] measured over every item with both dates clean. Exactly one -> CONFIRMED.
* Header customer PO date BSTDK (customer_po_date): one-keystroke years inside the clean bands of
  created_on_date - customer_po_date and document_date - customer_po_date.
None or several candidates -> AMBIGUOUS (NULL, raw kept in metadata/va05_quarantined_records.csv).

Usage: python va05_date_fix_decide.py OUT.csv
"""
from __future__ import annotations

import csv
import datetime as dt
import sys
from collections import Counter, defaultdict
from pathlib import Path

from fbl1n_date_fix_decide import one_keystroke, pct

PKG = Path(__file__).resolve().parents[1] / "Data/VA05"


def iso(s: str) -> dt.date | None:
    try:
        return dt.date.fromisoformat(s) if s else None
    except ValueError:
        return None


def raw_parts(raw: str) -> tuple[str, int, int]:
    return raw[6:], int(raw[3:5]), int(raw[:2])


def cands(y: str, m: int, d: int, ok) -> list[tuple[str, str]]:
    out = []
    for cy in range(2000, 2031):
        how = one_keystroke(y, cy)
        if not how:
            continue
        try:
            c = dt.date(cy, m, d)
        except ValueError:
            continue
        if ok(c):
            out.append((c.isoformat(), how))
    return out


def main(out: str) -> None:
    q = list(csv.DictReader(open(PKG / "metadata/va05_quarantined_records.csv", encoding="utf-8-sig")))
    qk = {(r["business_key"], r["sap_field"]) for r in q}
    rep = {}
    for r in csv.reader(open(PKG.parent / "quarantine_remediation_report.csv", encoding="utf-8", newline="")):
        if r[0] == "VA05":
            rep[(r[4], r[2])] = r
    items: dict[str, list[dict]] = defaultdict(list)
    dur = []
    for r in csv.DictReader(open(PKG / "data/va05_sales_order_item.csv", encoding="utf-8")):
        items[r["sales_document_number"]].append(r)
        k = f"{r['sales_document_number']}/{r['sales_document_item']}"
        if (k, "ZFEFACT_DESDE") in qk or (k, "ZFEFACT_HASTA") in qk:
            continue
        f, t = iso(r["billing_valid_from_date"]), iso(r["billing_valid_to_date"])
        if f and t:
            dur.append((t - f).days)
    lo_d, hi_d = pct(dur, 0.001), pct(dur, 0.999)
    hdr = {}
    b_cr, b_doc = [], []
    for r in csv.DictReader(open(PKG / "data/va05_sales_order_header.csv", encoding="utf-8")):
        hdr[r["sales_document_number"]] = r
        if (r["sales_document_number"], "BSTDK") in qk:
            continue
        p, c, a = iso(r["customer_po_date"]), iso(r["created_on_date"]), iso(r["document_date"])
        if p and c:
            b_cr.append((c - p).days)
        if p and a:
            b_doc.append((a - p).days)
    lo_c, hi_c = pct(b_cr, 0.001), pct(b_cr, 0.999)
    lo_a, hi_a = pct(b_doc, 0.001), pct(b_doc, 0.999)
    print(f"billing period to-from band [{lo_d},{hi_d}] over {len(dur)} items; "
          f"created-po [{lo_c},{hi_c}] doc-po [{lo_a},{hi_a}] over {len(b_cr)} headers")
    rows = []
    for x in q:
        key, fld, raw = x["business_key"], x["sap_field"], x["raw_value"]
        y, m, d = raw_parts(raw)
        rp = rep.get((key, {"BSTDK": "customer_po_date", "ZFEFACT_DESDE": "billing_valid_from_date",
                            "ZFEFACT_HASTA": "billing_valid_to_date"}[fld]))
        rep_val = rp[6] if rp else ""
        if fld == "BSTDK":
            h = hdr[key]
            c, a = iso(h["created_on_date"]), iso(h["document_date"])
            cs = cands(y, m, d, lambda v: c and a and lo_c <= (c - v).days <= hi_c and lo_a <= (a - v).days <= hi_a)
            ctx = f"created {c}, document {a}"
            sib = set()
        else:
            so, it = key.split("/")
            me = next(r for r in items[so] if r["sales_document_item"] == it)
            mine, other = ("billing_valid_from_date", "billing_valid_to_date") if fld == "ZFEFACT_DESDE" else \
                ("billing_valid_to_date", "billing_valid_from_date")
            od = iso(me[other]) if (key, "ZFEFACT_HASTA" if fld == "ZFEFACT_DESDE" else "ZFEFACT_DESDE") not in qk else None
            sib = set()
            for s in items[so]:
                sk = f"{so}/{s['sales_document_item']}"
                if (sk, fld) in qk or s[other] != me[other]:
                    continue
                v = iso(s[mine])
                if v and (v.month, v.day) == (m, d):
                    sib.add(v.isoformat())
            if fld == "ZFEFACT_DESDE":
                cs = cands(y, m, d, lambda v: od is not None and v <= od and lo_d <= (od - v).days <= hi_d)
            else:
                cs = cands(y, m, d, lambda v: od is not None and od <= v and lo_d <= (v - od).days <= hi_d)
            ctx = f"other period date {od}"
        if len(sib) == 1:
            val, cls, why = next(iter(sib)), "CONFIRMED_BY_SIBLING_ITEMS", \
                f"clean sibling items of the same order with the same {ctx} carry {next(iter(sib))}"
        elif len(sib) > 1:
            val, cls, why = "", "AMBIGUOUS", f"sibling items disagree: {sorted(sib)}"
        elif len(cs) == 1:
            val, cls = cs[0][0], "CONFIRMED_SINGLE_CANDIDATE"
            why = f"only {val[:4]} is one keystroke from '{y}' ({cs[0][1]}) and fits the clean band ({ctx})"
        else:
            val, cls = "", "AMBIGUOUS"
            why = f"one-keystroke candidates fitting the clean band: {[c for c, _ in cs]} ({ctx})"
        rows.append([x["table_file"], key, fld, raw, rep_val, cls, val, why])
    with open(out, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["table_file", "business_key", "sap_field", "raw_value", "report_new_value", "evidence_class",
                    "decided_value", "reason"])
        w.writerows(rows)
    print(Counter(r[5] for r in rows))
    print("report == decided among confirmed:", Counter(r[4] == r[6] for r in rows if r[5].startswith("CONFIRMED")))


if __name__ == "__main__":
    main(sys.argv[1])
