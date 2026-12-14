"""MB51_6400: audit every document_date the remediation report says it FIXED, with the evidence standard
used for FBL1N/ZFI111/ZFI114/ME2N. Read-only.

document_date (BLDAT) is a material-document HEADER field, so clean sibling items of the same
(material_document_number, material_document_year) give the exact value when they exist.
Otherwise: keep day and month; a year is accepted only if it is ONE keystroke from the typed year
(fbl1n_date_fix_decide.one_keystroke) AND lies inside the clean-row bands, measured over every
clean row of the package: posting_date - document_date and entry_date - document_date, each
[p0.1%, p99.9%]. Exactly one such year -> CONFIRMED; none or several -> AMBIGUOUS (NULL + raw kept).

Usage: python mb51_date_fix_decide.py <OUT.csv>
"""

from __future__ import annotations

import csv
import datetime as dt
import sys
from collections import defaultdict
from pathlib import Path

from fbl1n_date_fix_decide import one_keystroke, pct

csv.field_size_limit(1 << 30)
DATA = Path(__file__).resolve().parents[1] / "Data"
PKG = DATA / "MB51" / "data" / "6400"


def iso(s: str) -> dt.date | None:
    try:
        return dt.date.fromisoformat(s) if len(s) == 10 and s[4] == "-" else None
    except ValueError:
        return None


def split_raw(raw: str) -> tuple[str, int, int]:
    if raw[2:3] == ".":  # DD.MM.YYYY
        return raw[6:], int(raw[3:5]), int(raw[:2])
    y, m, d = raw.split("-")
    return y, int(m), int(d)


def main(out: str) -> None:
    rep = [r for r in csv.reader(open(DATA / "quarantine_remediation_report.csv", encoding="utf-8", newline=""))
           if r[0] == "MB51"]
    keys = {r[4]: r for r in rep}  # 6400/MBLNR/MJAHR/ZEILE
    docs = {tuple(k.split("/")[1:3]) for k in keys}
    pd_band: list[int] = []
    ed_band: list[int] = []
    sib: dict = defaultdict(set)
    flagged: dict = {}
    for f in sorted(PKG.glob("*.csv")):
        with open(f, encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                k = f"6400/{r['material_document_number']}/{r['material_document_year']}/{r['material_document_item']}"
                doc = (r["material_document_number"], r["material_document_year"])
                if k in keys:
                    flagged[k] = r
                    continue
                d, p, e = iso(r["document_date"]), iso(r["posting_date"]), iso(r["entry_date"])
                if d and not r["document_date_dq_flag"]:
                    if doc in docs:
                        sib[doc].add(r["document_date"])
                    if p:
                        pd_band.append((p - d).days)
                    if e:
                        ed_band.append((e - d).days)
    lo_p, hi_p = pct(pd_band, 0.001), pct(pd_band, 0.999)
    lo_e, hi_e = pct(ed_band, 0.001), pct(ed_band, 0.999)
    print(f"clean rows {len(pd_band)}: posting-doc band [{lo_p},{hi_p}] days; entry-doc band [{lo_e},{hi_e}]")
    rows = []
    for k, rr in sorted(keys.items()):
        r = flagged.get(k)
        raw = rr[5]
        if r is None:
            rows.append([k, raw, rr[6], "", "ROW_NOT_FOUND", ""])
            continue
        y, m, d = split_raw(raw)
        p, e = iso(r["posting_date"]), iso(r["entry_date"])
        doc = (r["material_document_number"], r["material_document_year"])
        s = sib.get(doc, set())
        cands = []
        for cy in range(2000, 2031):
            how = one_keystroke(y, cy)
            if not how:
                continue
            try:
                c = dt.date(cy, m, d)
            except ValueError:
                continue
            if p and e and lo_p <= (p - c).days <= hi_p and lo_e <= (e - c).days <= hi_e:
                cands.append((c.isoformat(), how))
        if len(s) == 1:
            val = next(iter(s))
            ok = val[5:] == f"{m:02d}-{d:02d}"
            cls = "CONFIRMED_BY_SIBLING_ITEMS" if ok else "SIBLINGS_DISAGREE_ON_DAY_MONTH"
            why = f"clean sibling items of the same material document carry {val}"
        elif len(s) > 1:
            val, cls, why = "", "AMBIGUOUS", f"sibling items disagree: {sorted(s)}"
        elif len(cands) == 1:
            val, cls = cands[0][0], "CONFIRMED_SINGLE_CANDIDATE"
            why = (f"only {val[:4]} is one keystroke from '{y}' ({cands[0][1]}) and keeps posting {p} "
                   f"and entry {e} inside the clean bands")
        else:
            val, cls = "", "AMBIGUOUS"
            why = f"candidates inside the clean bands: {[c for c, _ in cands]} (posting {p}, entry {e})"
        rows.append([k, raw, rr[6], r["document_date"], cls, val, why])
    with open(out, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["business_key", "raw_value", "report_new_value", "package_value", "evidence_class",
                    "decided_value", "reason"])
        w.writerows(rows)
    from collections import Counter
    print(Counter(r[4] for r in rows))
    print("report value == decided:", Counter((r[2] == r[5]) for r in rows if r[4].startswith("CONFIRMED")))
    print("package value == report value:", Counter(r[3] == r[2] for r in rows if len(r) > 3))


if __name__ == "__main__":
    main(sys.argv[1])
