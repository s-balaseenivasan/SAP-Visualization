"""KE5Z_6400: audit every document_date the remediation report says it FIXED (and the 2 it KEPT_NULL),
with the evidence standard used for FBL1N/ZFI111/ZFI114/ME2N/MB51/CJI3/KSB1. Read-only.

document_date (BLDAT) is the ORIGINATING document's header date, so two kinds of clean sibling give the
exact value when they exist:
  * other lines of the same profit-center document (fiscal_year, profit_center_document_number);
  * other KE5Z lines of the same originating document
    (source_reference_document_number, reference_fiscal_year, reference_transaction_type).
Otherwise: keep day and month; a year is accepted only if it is ONE keystroke from the typed year
(fbl1n_date_fix_decide.one_keystroke) AND lies inside the clean-row bands, measured over EVERY clean row
of the package (88 M rows): posting_date - document_date and entry_date - document_date, each
[p0.1%, p99.9%]. Exactly one such year -> CONFIRMED; none or several -> AMBIGUOUS (NULL + raw kept).

Flagged rows are located by the package's own document_date_quarantine_reason
(implausible_year / repaired_implausible_year), then matched to the report by 6400/FY/DOCNR/DOCLN.

Usage: python ke5z_date_fix_decide.py <FLAGGED.txt from grep -H> <OUT.csv>
"""

from __future__ import annotations

import csv
import datetime as dt
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from fbl1n_date_fix_decide import one_keystroke

csv.field_size_limit(1 << 30)
DATA = Path(__file__).resolve().parents[1] / "Data"
PKG = DATA / "KE5Z" / "data" / "6400"
COLS = ["fiscal_year", "posting_date", "profit_center_document_number", "source_reference_document_number",
        "reference_fiscal_year", "reference_transaction_type", "line_item_number", "document_date", "entry_date",
        "document_date_source_value", "document_date_quarantine_reason"]


def iso(s: str) -> dt.date | None:
    try:
        return dt.date.fromisoformat(s) if len(s) == 10 and s[4] == "-" else None
    except ValueError:
        return None


def scan(args):
    path, docs, refs = args
    with open(path, encoding="utf-8-sig", newline="") as fh:
        rd = csv.reader(fh)
        h = next(rd)
        ix = [h.index(c) for c in COLS]
        fy, pdt, dn, rn, ry, rt, ln, dd, ed, sv, qr = ix
        cache: dict[str, int | None] = {}

        def o(s):
            v = cache.get(s, 0)
            if v == 0:
                d = iso(s)
                v = d.toordinal() if d else None
                cache[s] = v
            return v

        pdc: Counter = Counter()
        edc: Counter = Counter()
        sd: dict = defaultdict(set)
        sr: dict = defaultdict(set)
        for r in rd:
            d = r[dd]
            if not d or r[qr]:
                continue
            do = o(d)
            if do is None:
                continue
            p = o(r[pdt])
            if p is not None:
                pdc[p - do] += 1
            e = o(r[ed])
            if e is not None:
                edc[e - do] += 1
            k = (r[fy], r[dn])
            if k in docs:
                sd[k].add(d)
            k2 = (r[rn], r[ry], r[rt])
            if k2 in refs:
                sr[k2].add(d)
    return path.name, pdc, edc, dict(sd), dict(sr)


def band(c: Counter, q: float) -> int:
    n = sum(c.values())
    t = q * (n - 1)
    acc = 0
    for k in sorted(c):
        acc += c[k]
        if acc > t:
            return k
    return max(c)


def split_raw(raw: str) -> tuple[str, int, int]:
    if raw[2:3] == ".":
        return raw[6:], int(raw[3:5]), int(raw[:2])
    y, m, d = raw.split("-")
    return y, int(m), int(d)


def main(flagged: str, out: str) -> None:
    hdr = next(csv.reader(open(next(PKG.glob("*.csv")), encoding="utf-8-sig")))
    ix = {c: hdr.index(c) for c in COLS}
    flg = {}
    for line in open(flagged, encoding="utf-8"):
        fname, rest = line.rstrip("\r\n").split(":", 1)
        r = next(csv.reader([rest]))
        key = f"6400/{r[ix['fiscal_year']]}/{r[ix['profit_center_document_number']]}/{r[ix['line_item_number']]}"
        flg[key] = (fname, {c: r[ix[c]] for c in COLS})
    rep = {r["business_key"]: r for r in csv.DictReader(open(DATA / "quarantine_remediation_report.csv", encoding="utf-8-sig"))
           if r["tcode"] == "KE5Z" and r["column_name"] == "document_date"}
    docs = {(v["fiscal_year"], v["profit_center_document_number"]) for _, v in flg.values()}
    refs = {(v["source_reference_document_number"], v["reference_fiscal_year"], v["reference_transaction_type"])
            for _, v in flg.values() if v["source_reference_document_number"]}
    pdc: Counter = Counter()
    edc: Counter = Counter()
    sd: dict = defaultdict(set)
    sr: dict = defaultdict(set)
    with ProcessPoolExecutor(8) as ex:
        for name, a, b, c, d in ex.map(scan, [(p, docs, refs) for p in sorted(PKG.glob("*.csv"))]):
            print("scanned", name, sum(a.values()), flush=True)
            pdc.update(a)
            edc.update(b)
            for k, v in c.items():
                sd[k] |= v
            for k, v in d.items():
                sr[k] |= v
    lo_p, hi_p, lo_e, hi_e = band(pdc, 0.001), band(pdc, 0.999), band(edc, 0.001), band(edc, 0.999)
    print(f"clean rows {sum(pdc.values())}: posting-doc [{lo_p},{hi_p}]; entry-doc [{lo_e},{hi_e}] ({sum(edc.values())})")
    rows = []
    for k in sorted(set(rep) | set(flg)):
        rr = rep.get(k)
        f = flg.get(k)
        if f is None or rr is None:
            rows.append([k, rr and rr["old_value"], rr and rr["new_value"], rr and rr["status"], "", "",
                         "REPORT_ONLY" if f is None else "PACKAGE_ONLY", "", ""])
            continue
        fname, r = f
        raw = r["document_date_source_value"]
        y, m, d = split_raw(raw)
        p, e = iso(r["posting_date"]), iso(r["entry_date"])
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
        s1 = sd.get((r["fiscal_year"], r["profit_center_document_number"]), set())
        s2 = sr.get((r["source_reference_document_number"], r["reference_fiscal_year"], r["reference_transaction_type"]), set())
        sib = s1 | s2
        if len(sib) == 1:
            val = next(iter(sib))
            cls = "CONFIRMED_BY_SIBLINGS" if val[5:] == f"{m:02d}-{d:02d}" else "SIBLINGS_DISAGREE_ON_DAY_MONTH"
            why = f"clean sibling lines ({'same PC document' if s1 else ''}{' + ' if s1 and s2 else ''}{'same reference document' if s2 else ''}) carry {val}"
        elif len(sib) > 1:
            val, cls, why = "", "AMBIGUOUS", f"siblings disagree: {sorted(sib)}"
        elif len(cands) == 1:
            val, cls = cands[0][0], "CONFIRMED_SINGLE_CANDIDATE"
            why = (f"no clean sibling; only {val[:4]} is one keystroke from '{y}' ({cands[0][1]}) and keeps posting {p} "
                   f"and entry {e} inside the clean bands")
        else:
            val, cls = "", "AMBIGUOUS"
            why = f"no clean sibling; candidates inside the clean bands: {[c for c, _ in cands]} (posting {p}, entry {e})"
        rows.append([k, raw, rr["new_value"], rr["status"], fname, r["document_date"], cls, val, why])
    with open(out, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["business_key", "raw_value", "report_new_value", "report_status", "package_file", "package_value",
                    "evidence_class", "decided_value", "reason"])
        w.writerows(rows)
    print(Counter(r[6] for r in rows))
    print("report status x class:", Counter((r[3], r[6]) for r in rows))
    print("CONFIRMED and report value == decided:", Counter(r[2] == r[7] for r in rows if r[6].startswith("CONFIRMED")))
    print("package value == report value:", Counter(r[5] == r[2] for r in rows))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
