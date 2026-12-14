"""CJI3_6400: SAP's own subtotal lines (raw list halves) vs the PROCESSED package.

Independent of the extractor's reconciliation_sap_totals.csv: SAP's total lines are read from
raw/CJI3_<unit>_A.txt and each is recomputed from Data/CJI3's monthly CSVs, grouped by the
package's `source_unit`.

Raw layout (measured): CRLF, TAB-separated; cell 0 empty, cell 1 the level marker ('*', '**',
..., or '' on a data line / a continuation line), then the columns in .meta.tsv order. A data
line has a DD.MM.YYYY first column. A total line has no date; it carries the object (OBJID) on
a '*' line, or none on a higher level, plus WKGBTR+KWAER and WTGBTR+TWAER. An unmarked line
with amounts and no date continues the previous total for another currency.

Every total line is compared, per (unit, marker, object, column, currency), with the package
sum over the same scope (object-level for '*' with an object, the whole unit otherwise). Lines
the parser cannot classify are counted, never dropped. Prints JSON.
"""
from __future__ import annotations

import csv
import glob
import json
import re
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

csv.field_size_limit(1 << 30)
DATA = Path(__file__).resolve().parent.parent / "Data"
RAW = DATA / "CJI3_6400/CJI3_6400/CJI3_6400_20090701_20240331/raw"
PKG = DATA / "CJI3/data/6400"
DATE = re.compile(r"^\d{2}\.\d{2}\.\d{4}$")
VALUES = (("WKGBTR", "KWAER", "amount_controlling_area_currency", "controlling_area_currency_code"),
          ("WTGBTR", "TWAER", "amount_transaction_currency", "source_transaction_currency_code"))


def num(s: str) -> Decimal | None:
    t = s.strip().replace(",", "")
    if t.endswith("-"):
        t = "-" + t[:-1]
    try:
        return Decimal(t) if t else None
    except InvalidOperation:
        return None


def sap_totals(path: Path) -> tuple[list[tuple], int, Counter]:
    meta = (path.parent / (path.name + ".meta.tsv")).read_text(encoding="utf-16").splitlines()
    cols = [ln.split("\t")[1] for ln in meta if ln.startswith("col\t")]
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")
    out, data, odd = [], 0, Counter()
    header_seen = False
    last: tuple[str, str] | None = None
    for ln in text.split("\r\n"):
        f = ln.split("\t")
        if len(f) < 3:
            continue
        marker, body = f[1].strip(), f[2:]
        if not header_seen:
            header_seen = body[0].strip() == "Doc. Date"
            continue
        if DATE.match(body[0].strip()):
            data += 1
            last = None
            continue
        cell = {c: (body[i] if i < len(body) else "") for i, c in enumerate(cols)}
        amounts = [(v, k) for v, k, _, _ in VALUES if num(cell[v]) is not None]
        if not amounts:
            if ln.strip():
                odd["no_amount_no_date"] += 1
            continue
        if marker:
            last = (marker, cell["OBJID"].strip())
        elif last is None:
            odd["continuation_without_total"] += 1
            continue
        for v, k in amounts:
            out.append((last[0], last[1], v, cell[k].strip(), num(cell[v])))
    return out, data, odd


def main() -> None:
    by_obj: dict = defaultdict(Decimal)
    by_unit: dict = defaultdict(Decimal)
    rows_by_unit: Counter = Counter()
    for f in sorted(glob.glob(str(PKG / "cji3_6400_*.csv"))):
        for r in csv.DictReader(open(f, encoding="utf-8-sig", newline="")):
            u = r["source_unit"]
            rows_by_unit[u] += 1
            for v, _k, col, cur in VALUES:
                a = Decimal(r[col] or 0)
                by_obj[(u, r["cost_object_id"], v, r[cur])] += a
                by_unit[(u, v, r[cur])] += a
    res: dict = {"checked": 0, "equal": 0, "differences": [], "markers": Counter(),
                 "data_lines_vs_package_rows": [], "unparsed": Counter()}
    for a in sorted(RAW.glob("CJI3_*_A.txt")):
        unit = a.name[len("CJI3_"):-len("_A.txt")]
        totals, data, odd = sap_totals(a)
        res["unparsed"].update(odd)
        if data != rows_by_unit.get(unit, 0):
            res["data_lines_vs_package_rows"].append([unit, data, rows_by_unit.get(unit, 0)])
        agg: dict = defaultdict(Decimal)
        for marker, obj, v, cur, amt in totals:
            res["markers"][marker] += 1
            agg[(marker, obj, v, cur)] += amt
        for (marker, obj, v, cur), want in agg.items():
            got = by_obj.get((unit, obj, v, cur), Decimal(0)) if obj else by_unit.get((unit, v, cur), Decimal(0))
            res["checked"] += 1
            if got == want:
                res["equal"] += 1
            else:
                res["differences"].append([unit, marker, obj, v, cur, str(want), str(got)])
    res["units_in_package"] = len(rows_by_unit)
    res["package_rows"] = sum(rows_by_unit.values())
    res["differences_count"] = len(res["differences"])
    res["differences"] = res["differences"][:25]
    print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
