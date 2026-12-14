"""Independent full-population check: original CJI3 extracts vs processed Data/CJI3 CSVs.

Read-only. Source columns are resolved by SAP technical name, never by the package's own
`pos_*_csv`:
  * 6400 - the delivered header IS the technical names (`BLDAT`, `OBART`, ...), all unique;
  * 1885 - label-only with duplicate labels, so names come from its own Columns.xlsx, whose 88
    headings equal the delivered header position by position (measured 88/88).
The package's `pos_*_csv` is then compared with that evidence and every disagreement listed:
ME2J's package had shifted 20 columns this way, so it is checked, not assumed.

6400's source is ONE file of 8,823,036 rows while the package splits it into 177 monthly files.
The source is streamed once; each row pulls the next row of its posting month's package file,
and the package's `source_row_no` must equal the source row number - which proves the split is
a partition that preserves order, rather than assuming it.

Rules (independently written): dates per company form; BLDAT quarantine (package NULL + flag +
raw kept); numbers as Decimal; TWAER RMB->CNY with raw kept; text with SPACES trimmed.
Prints JSON.
"""
from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

import openpyxl

csv.field_size_limit(1 << 30)
DATA = Path(__file__).resolve().parent.parent / "Data"
PKG = DATA / "CJI3"
SRC6 = DATA / "CJI3_6400/CJI3_6400/CJI3_6400_20090701_20240331/deliverables/csv/CJI3_final_dataset.csv"
SRC1 = DATA / "CJI3_1885/CJI3_1885_Jul2009_to_Mar2024/1_Actual_cost_line_items_1885.csv"
COLS1 = DATA / "CJI3_1885/CJI3_1885_Jul2009_to_Mar2024/Columns.xlsx"
MAP = list(csv.DictReader(open(PKG / "metadata/cji3_column_mapping.csv", encoding="utf-8-sig")))
QUAR = {(r.get("source_file"), r.get("source_row_no")): r for r in
        csv.DictReader(open(PKG / "metadata/cji3_quarantined_records.csv", encoding="utf-8-sig"))}
FORM = {"6400": (re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$"), (3, 2, 1)),
        "1885": (re.compile(r"^(\d{2})/(\d{2})/(\d{4})$"), (3, 1, 2))}


def dec(s: str) -> Decimal | None:
    t = s.strip().replace(",", "")
    if t.endswith("-"):
        t = "-" + t[:-1]
    try:
        return Decimal(t) if t else None
    except InvalidOperation:
        return None


def iso(company: str, raw: str) -> str | None:
    t = raw.strip()
    if not t:
        return ""
    rx, (y, m, d) = FORM[company]
    mm = rx.match(t)
    return f"{mm.group(y)}-{mm.group(m)}-{mm.group(d)}" if mm else None


def kind(m: dict) -> str:
    t = m["postgres_type"]
    if t == "date":
        return "date"
    if t.startswith(("numeric", "integer", "bigint", "smallint")):
        return "num"
    if m["sap_technical_name"] == "TWAER":
        return "cur"
    return "text"


class Checker:
    def __init__(self, company: str, header: list[str]) -> None:
        self.company = company
        if company == "6400":
            pos = {h: i for i, h in enumerate(header)}
        else:
            rows = list(openpyxl.load_workbook(COLS1, read_only=True).worksheets[0].iter_rows(values_only=True))[1:]
            assert all(header[r[2] - 1] == r[3] for r in rows)
            pos = {r[4]: r[2] - 1 for r in rows}
        self.pos_disagree = []
        self.plan = []
        key = "pos_6400_csv" if company == "6400" else "pos_1885_csv"
        for m in MAP:
            tech = m["sap_technical_name"]
            if tech in ("-", ""):
                continue
            si = pos.get(tech)
            claimed = int(m[key]) - 1 if m[key] else None
            if claimed != si:
                self.pos_disagree.append([m["english_column_name"], tech, claimed, si])
            self.plan.append((m["english_column_name"], kind(m), si, tech))
        self.mism: Counter = Counter()
        self.absent_nonempty: Counter = Counter()
        self.samples: dict = {}
        self.quarantined = 0

    def row(self, s: list[str], p: list[str], px: dict[str, int], src_name: str, n: int) -> None:
        for name, k, si, tech in self.plan:
            got = p[px[name]]
            if si is None:
                if got != "":
                    self.absent_nonempty[name] += 1
                continue
            raw = s[si]
            if raw == got:
                continue
            ok = True
            if k == "date":
                e = iso(self.company, raw)
                if tech == "BLDAT" and p[px["document_date_quarantined"]].lower() in ("t", "true"):
                    self.quarantined += 1
                    ok = got == "" and p[px["document_date_source_value"]] == raw.strip()
                else:
                    ok = e is not None and e == got
            elif k == "num":
                v = dec(raw)
                ok = (v is None and got == "") or (v is not None and got != "" and v == Decimal(got))
            elif k == "cur":
                r = raw.strip()
                ok = ("CNY" if r == "RMB" else r) == got and p[px["source_transaction_currency_code"]] == r
            else:
                ok = raw.strip(" ") == got
            if not ok:
                self.mism[name] += 1
                sm = self.samples.setdefault(name, [])
                if len(sm) < 3:
                    sm.append([src_name, n, raw, got])


def run_1885() -> dict:
    fs = csv.reader(open(SRC1, encoding="utf-8-sig", newline=""))
    fp = csv.reader(open(PKG / "data/1885/cji3_1885_2012-03_to_2024-03.csv", encoding="utf-8-sig", newline=""))
    hs, hp = next(fs), next(fp)
    px = {h: i for i, h in enumerate(hp)}
    c = Checker("1885", hs)
    n = 0
    bad_rowno = 0
    for s in fs:
        p = next(fp)
        n += 1
        if p[px["source_row_no"]] != str(n):
            bad_rowno += 1
        c.row(s, p, px, SRC1.name, n)
    return {"company": "1885", "rows": n, "pkg_extra": sum(1 for _ in fp), "row_no_mismatch": bad_rowno,
            "pos_disagreements": c.pos_disagree, "mismatches": dict(c.mism), "samples": c.samples,
            "nonempty_where_source_absent": dict(c.absent_nonempty), "quarantined_seen": c.quarantined}


def run_6400() -> dict:
    fs = csv.reader(open(SRC6, encoding="utf-8-sig", newline=""))
    hs = next(fs)
    c = Checker("6400", hs)
    budat = hs.index("BUDAT")
    files: dict[str, tuple] = {}
    n = 0
    bad_rowno = 0
    missing_month = Counter()
    for s in fs:
        n += 1
        ym = iso("6400", s[budat])[:7]
        if ym not in files:
            path = PKG / f"data/6400/cji3_6400_{ym}.csv"
            if not path.exists():
                missing_month[ym] += 1
                continue
            r = csv.reader(open(path, encoding="utf-8-sig", newline=""))
            h = next(r)
            files[ym] = (r, {x: i for i, x in enumerate(h)})
        r, px = files[ym]
        p = next(r, None)
        if p is None or p[px["source_row_no"]] != str(n):
            bad_rowno += 1
            if p is None:
                continue
        c.row(s, p, px, SRC6.name, n)
        if n % 1_000_000 == 0:
            print(f"6400 {n:,}", file=sys.stderr, flush=True)
    leftovers = {ym: sum(1 for _ in r) for ym, (r, _) in files.items()}
    return {"company": "6400", "rows": n, "pkg_month_files_opened": len(files),
            "pkg_rows_left_unread": {k: v for k, v in leftovers.items() if v},
            "months_without_pkg_file": dict(missing_month), "row_no_mismatch": bad_rowno,
            "pos_disagreements": c.pos_disagree, "mismatches": dict(c.mism), "samples": c.samples,
            "nonempty_where_source_absent": dict(c.absent_nonempty), "quarantined_seen": c.quarantined}


if __name__ == "__main__":
    which = sys.argv[1:] or ["1885", "6400"]
    print(json.dumps([run_1885() if w == "1885" else run_6400() for w in which], indent=1, default=str))
