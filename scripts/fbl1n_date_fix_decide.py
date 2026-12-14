"""Decide, cell by cell, the evidence-backed value for FBL1N_6400 anomalous dates. Read-only.

Every rule used is MEASURED on the clean rows of the same file first (printed), never assumed:
  R1 payment_date == net_due_date                       (exact on clean rows)
  R2 net_due_date - baseline_payment_date in {0, ZBD1T}  (exact on clean rows)
  R3 document_date <= posting_date                       (99.94% of clean rows)
  R4 document_date is a HEADER field (BLDAT): every line item of one document carries one value,
     so a clean sibling line item of the same document gives the value exactly.
  B  value - posting_date inside the clean rows' [p0.1%, p99.9%] band for that column.
  T  the typed year is ONE keystroke from the candidate year: one substituted digit, two adjacent
     digits swapped, one digit dropped (SAP zero-pads to 4) or one extra digit typed (SAP keeps 4).

Decision per row (the slip keeps day+month; only the year is in doubt):
  document_date : R4 sibling -> EXACT. Else candidates years P-2..P+1 passing T, R3, B; one -> UNIQUE.
  baseline/net/payment : solve together. A candidate baseline B must pass T and B-band; net = B + d
     with d the row's ZBD1T or 0, and must reproduce the typed net due date's day+month with a
     T-reachable year (R2); payment = net (R1). Exactly one surviving (baseline, net) -> UNIQUE.
  more than one or none -> AMBIGUOUS: the cell stays NULL, raw value already preserved.
Writes decisions to OUT (CSV).
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

csv.field_size_limit(1 << 30)
DATA = Path(__file__).resolve().parents[1] / "Data"
PKG = DATA / "FBL1N" / "data" / "fbl1n_vendor_line_item_6400.csv"
COLS = {"BLDAT": "document_date", "FAEDT": "net_due_date", "ZALDT": "payment_date",
        "ZFBDT": "baseline_payment_date"}


def D(s: str) -> dt.date:
    return dt.date.fromisoformat(s)


def split_raw(raw: str) -> tuple[str, int, int]:
    """(typed_year, month, day). ISO yyyy-mm-dd or month-first mm/dd/yyyy (proven for 6400)."""
    raw = raw.strip()
    if "/" in raw:
        m, d, y = raw.split("/")
    elif "." in raw:
        d, m, y = raw.split(".")
    else:
        y, m, d = raw.split("-")
    return y, int(m), int(d)


def one_keystroke(typed: str, cand: int) -> str | None:
    c = f"{cand:04d}"
    if typed == c:
        return None
    if len(typed) == 4 and sum(a != b for a, b in zip(typed, c)) == 1:
        return "one digit mistyped"
    for i in range(3):
        if typed == c[:i] + c[i + 1] + c[i] + c[i + 2:]:
            return "two adjacent digits swapped"
    for i in range(4):
        if typed == ("0" + c[:i] + c[i + 1:])[-4:] or typed == (c[:i] + c[i + 1:]).rjust(4, "0"):
            return "one digit dropped"
    for i in range(5):
        for x in "0123456789":
            if typed == (c[:i] + x + c[i:])[:4]:
                return "one extra digit typed, SAP kept 4"
    return None


def safe_date(y: int, m: int, d: int) -> dt.date | None:
    try:
        return dt.date(y, m, d)
    except ValueError:
        return None


def pct(vals: list[int], p: float) -> int:
    vals.sort()
    return vals[min(len(vals) - 1, int(len(vals) * p))]


def main(out: str) -> None:
    gaps: dict[str, list[int]] = defaultdict(list)
    rules = Counter()
    header_doc: dict[tuple, set] = defaultdict(set)
    bad: list[dict] = []
    with open(PKG, encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            key = (r["accounting_document_number"], r["fiscal_year"])
            js = r["anomalous_date_fields_json"]
            raw = json.loads(js) if js else {}
            if "BLDAT" not in raw and r["document_date"]:
                header_doc[key].add(r["document_date"])
            if raw:
                if any(r[COLS[t]] for t in raw):  # a cell the package FIXED
                    bad.append({**r, "_raw": raw})
                continue
            p = D(r["posting_date"])
            for c in ("document_date", "net_due_date", "baseline_payment_date"):
                if r[c]:
                    gaps[c].append((D(r[c]) - p).days)
            if r["net_due_date"]:
                rules["R1 payment==net " + str(r["payment_date"] == r["net_due_date"])] += 1
                if r["baseline_payment_date"]:
                    d = (D(r["net_due_date"]) - D(r["baseline_payment_date"])).days
                    rules["R2 net-base in {0,ZBD1T} " + str(d in (0, int(r["cash_discount_days_one"] or 0)))] += 1
            if r["document_date"]:
                rules["R3 doc<=post " + str(D(r["document_date"]) <= p)] += 1
    band = {c: (pct(v, 0.001), pct(v, 0.999)) for c, v in gaps.items()}
    rules["R4 docs whose clean lines disagree on BLDAT"] = sum(1 for s in header_doc.values() if len(s) > 1)
    print("measured on clean rows:", dict(rules))
    print("bands [p0.1%, p99.9%] days vs posting:", band)

    decisions = []
    for r in bad:
        key = (r["accounting_document_number"], r["fiscal_year"])
        p = D(r["posting_date"])
        bk = f"6400/{key[0]}/{key[1]}/{r['line_item_number']}"
        raw = r["_raw"]
        years = range(p.year - 2, p.year + 2)

        if "BLDAT" in raw:
            y, m, d = split_raw(raw["BLDAT"])
            sib = header_doc.get(key, set())
            if len(sib) == 1:
                val = next(iter(sib))
                ok = (D(val).month, D(val).day) == (m, d)
                decisions.append((bk, "document_date", raw["BLDAT"], r["document_date"],
                                  val if ok else "", "EXACT" if ok else "CONFLICT",
                                  f"R4: clean sibling line items of this document carry BLDAT {val}"
                                  + ("" if ok else " but its day/month differs from the typed value")))
            else:
                cands = []
                for Y in years:
                    v = safe_date(Y, m, d)
                    why = one_keystroke(y, Y)
                    if v and why and v <= p and band["document_date"][0] <= (v - p).days <= band["document_date"][1]:
                        cands.append((v, why))
                if len(cands) == 1:
                    v, why = cands[0]
                    decisions.append((bk, "document_date", raw["BLDAT"], r["document_date"], v.isoformat(), "UNIQUE",
                                      f"only year {v.year} is one keystroke from '{y}' ({why}), on/before posting "
                                      f"{p} (R3) and inside the clean band; years {years.start}..{years.stop - 1} tested"))
                else:
                    decisions.append((bk, "document_date", raw["BLDAT"], r["document_date"], "", "AMBIGUOUS",
                                      f"{len(cands)} candidate years fit: {[c[0].isoformat() for c in cands]}"))

        if "ZFBDT" in raw or "FAEDT" in raw:
            terms = {0, int(r["cash_discount_days_one"] or 0)}
            fb = raw.get("ZFBDT")
            fa = raw.get("FAEDT")
            base_opts = []
            if fb:
                yb, mb, db = split_raw(fb)
                for Y in years:
                    v = safe_date(Y, mb, db)
                    if v and one_keystroke(yb, Y) and band["baseline_payment_date"][0] <= (v - p).days <= band["baseline_payment_date"][1]:
                        base_opts.append(v)
            else:
                base_opts = [D(r["baseline_payment_date"])] if r["baseline_payment_date"] else []
            pairs = set()
            for b in base_opts:
                for t in terms:
                    n = b + dt.timedelta(days=t)
                    if fa:
                        yn, mn, dn = split_raw(fa)
                        if (n.month, n.day) != (mn, dn) or not one_keystroke(yn, n.year):
                            continue
                    if not band["net_due_date"][0] <= (n - p).days <= band["net_due_date"][1]:
                        continue
                    pairs.add((b, n))
            status = "UNIQUE" if len(pairs) == 1 else "AMBIGUOUS"
            b, n = next(iter(pairs)) if len(pairs) == 1 else (None, None)
            why = (f"only baseline {b} + terms {(n - b).days if b else ''}d -> net due {n} reproduces the typed "
                   f"day/month with a one-keystroke year and lies in the clean band (R2); payment = net due (R1)"
                   if status == "UNIQUE" else f"{len(pairs)} (baseline, net due) pairs fit: "
                   + str(sorted((x.isoformat(), y.isoformat()) for x, y in pairs)))
            for tech, col, val in (("ZFBDT", "baseline_payment_date", b), ("FAEDT", "net_due_date", n),
                                   ("ZALDT", "payment_date", n)):
                if tech in raw:
                    decisions.append((bk, col, raw[tech], r[col], val.isoformat() if val else "", status, why))

    with open(out, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["business_key", "column_name", "source_value", "package_value", "decided_value",
                    "evidence_class", "reason"])
        w.writerows(decisions)
    c = Counter((x[1], x[5]) for x in decisions)
    agree = Counter((x[5], x[3] == x[4]) for x in decisions)
    print("rows", len(bad), "cells", len(decisions))
    for k in sorted(c):
        print(c[k], k)
    print("decided value == package's value:", dict(agree))


if __name__ == "__main__":
    main(sys.argv[1])
