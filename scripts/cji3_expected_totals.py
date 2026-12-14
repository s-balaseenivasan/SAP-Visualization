"""Expected CJI3 amount totals, measured from the ORIGINALS (never from the package being loaded).

* 1885: the original SAP deliverable `1_Actual_cost_line_items_1885.csv`, positions by technical
  name from its own `Columns.xlsx` (the same resolution `scripts/cji3_verify_cells.py` proved
  cell-equal to the package).
* 6400: the original deliverable `CJI3_final_dataset.csv` (technical-name header) with the pinned
  repair overlay applied, so the expectation counts exactly the values the chain will store:
  a repaired amount is the raw SAP value, a cleared one is NULL and counts nowhere.

Per amount column, per reporting currency (Q19: transaction RMB -> CNY; nothing converted).
Rows whose amount is non-zero but whose currency is empty are COUNTED and reported, never keyed.

Usage: python scripts/cji3_expected_totals.py 1885
       python scripts/cji3_expected_totals.py 6400 <overlay.csv>
"""
from __future__ import annotations

import collections
import csv
import json
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

import openpyxl

csv.field_size_limit(1 << 30)
REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "Data"
SRC = {
    "1885": DATA / "CJI3_1885/CJI3_1885_Jul2009_to_Mar2024/1_Actual_cost_line_items_1885.csv",
    "6400": DATA / "CJI3_6400/CJI3_6400/CJI3_6400_20090701_20240331/deliverables/csv/CJI3_final_dataset.csv",
}
COLS_1885 = DATA / "CJI3_1885/CJI3_1885_Jul2009_to_Mar2024/Columns.xlsx"
#: (amount tech, currency tech, table amount column, table currency column)
PAIRS = (
    ("WKGBTR", "KWAER", "amount_controlling_area_currency", "controlling_area_currency_code"),
    ("WTGBTR", "TWAER", "amount_transaction_currency", "transaction_currency_code"),
    ("WOGBTR", "OWAER", "amount_object_currency", "object_currency_code"),
    ("WRGBTR", "RWAER", "amount_report_currency", "report_currency_code"),
)


def dec(s: str) -> Decimal | None:
    t = s.strip().replace(",", "")
    if t.endswith("-"):
        t = "-" + t[:-1]
    if not t:
        return None
    try:
        return Decimal(t)
    except InvalidOperation as exc:
        raise SystemExit(f"unparseable amount {s!r}") from exc


def code(tech: str, raw: str) -> str:
    v = raw.strip(" ")
    return "CNY" if tech == "TWAER" and v == "RMB" else v


def positions(company: str, header: list[str]) -> dict[str, int]:
    if company == "6400":
        return {h: i for i, h in enumerate(header)}
    rows = list(openpyxl.load_workbook(COLS_1885, read_only=True).worksheets[0]
                .iter_rows(values_only=True))[1:]
    if not all(header[r[2] - 1] == r[3] for r in rows):
        raise SystemExit("Columns.xlsx does not describe the delivered header")
    return {r[4]: r[2] - 1 for r in rows}


def load_overlay(path: Path) -> dict[int, dict[str, str]]:
    out: dict[int, dict[str, str]] = collections.defaultdict(dict)
    with path.open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["source_file"] != "CJI3_final_dataset.csv":
                raise SystemExit(f"overlay names another file {r['source_file']}")
            out[int(r["source_row_no"])][r["column"]] = r["value"]
    return out


def main() -> None:
    company = sys.argv[1]
    overlay = load_overlay(Path(sys.argv[2])) if company == "6400" else {}
    totals = {p[2]: collections.defaultdict(Decimal) for p in PAIRS}
    rows_per_code = {p[2]: collections.Counter() for p in PAIRS}
    no_currency = collections.Counter()
    applied = 0
    rows = 0
    with SRC[company].open(encoding="utf-8-sig", newline="") as fh:
        rd = csv.reader(fh)
        header = next(rd)
        pos = positions(company, header)
        for n, r in enumerate(rd, 1):
            rows += 1
            fix = overlay.get(n, {})
            applied += bool(fix)
            for at, ct, acol, ccol in PAIRS:
                if acol in fix:
                    amount = Decimal(fix[acol]) if fix[acol] != "" else None
                else:
                    amount = dec(r[pos[at]])
                cur = fix[ccol] if ccol in fix else code(ct, r[pos[ct]])
                if amount is None:
                    continue
                if not cur:
                    if amount != 0:
                        no_currency[acol] += 1
                    continue
                totals[acol][cur] += amount
                rows_per_code[acol][cur] += 1
    print(json.dumps({
        "company": company, "source": str(SRC[company].relative_to(REPO)), "rows": rows,
        "overlay_rows_applied": applied, "overlay_rows": len(overlay),
        "nonzero_amount_without_currency": dict(no_currency),
        "totals": {c: {k: str(v) for k, v in sorted(t.items())} for c, t in totals.items()},
        "rows_per_code": {c: dict(sorted(t.items())) for c, t in rows_per_code.items()},
    }, indent=1))


if __name__ == "__main__":
    main()
