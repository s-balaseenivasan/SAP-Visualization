"""R-48 fiscal profile of CJI3 (both companies) over the FULL Data/CJI3 package population.

Read-only. For every row, (fiscal_year, fiscal_period) [SAP GJAHR, PERIO] is compared with the
rule measured for company 6400 (`app/selection/fiscal.py`): calendar year for postings before
2017-10-01 (FY2017 is the nine-month stub ending 2017-09-30), Oct-Sep from 2017-10-01 with the
year named for its ending calendar year. Nothing is assumed for 1885 or any other company: each
is counted separately, by the row's own `company_code` and by `selection_company_code`.

Periods 13-16 are counted as SPECIAL, never as violations or matches, and only when the fiscal
year agrees with the rule and the posting date falls in that fiscal year's last month.
The 11,239 CJI3_6400 rows shifted by the EBTXT TAB defect (holds item CJI3-5) do not affect
these three columns: GJAHR, PERIO and BUDAT all precede EBTXT in the delivered layout.

Usage: python scripts/cji3_fiscal_profile.py
"""
from __future__ import annotations

import csv
import sys
from collections import Counter
from datetime import date
from multiprocessing import Pool
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "backend"))

from app.selection.fiscal import VARIANT_CALENDAR, VARIANT_OCT_SEP  # noqa: E402

csv.field_size_limit(1 << 30)
SWITCH = date(2017, 10, 1)


def expected(d: date) -> tuple[int, int]:
    v = VARIANT_CALENDAR if d < SWITCH else VARIANT_OCT_SEP
    return v.fiscal_year_of(d), v.period_of(d)


def profile(path: str) -> tuple[Counter[tuple[str, ...]], list[tuple[str, ...]]]:
    out: Counter[tuple[str, ...]] = Counter()
    bad: list[tuple[str, ...]] = []
    with open(path, encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            company = r["company_code"]
            sel = r["selection_company_code"]
            if not r["posting_date"] or not r["fiscal_year"] or not r["fiscal_period"]:
                out[(sel, company, "MISSING")] += 1
                continue
            d = date.fromisoformat(r["posting_date"])
            fy, p = int(r["fiscal_year"]), int(r["fiscal_period"])
            efy, ep = expected(d)
            if 13 <= p <= 16:
                ok = fy == efy and ep == 12
                out[(sel, company, f"SPECIAL_P{p}" if ok else "SPECIAL_UNEXPLAINED")] += 1
                if not ok and len(bad) < 20:
                    bad.append((path, r["source_row_no"], r["posting_date"], str(fy), str(p)))
            elif (fy, p) == (efy, ep):
                out[(sel, company, "MATCH")] += 1
            else:
                out[(sel, company, "VIOLATION")] += 1
                if len(bad) < 20:
                    bad.append((path, r["source_row_no"], r["posting_date"], str(fy), str(p)))
    return out, bad


if __name__ == "__main__":
    files = sorted(str(p) for p in (REPO / "Data/CJI3/data").rglob("*.csv"))
    total: Counter[tuple[str, ...]] = Counter()
    examples: list[tuple[str, ...]] = []
    with Pool(12) as pool:
        for c, b in pool.imap_unordered(profile, files):
            total.update(c)
            examples.extend(b)
    for k in sorted(total):
        print(f"selection={k[0]:5s} company={k[1]:5s} {k[2]:22s} {total[k]:>10,}")
    print(f"rows {sum(total.values()):,}")
    for e in examples[:20]:
        print("example", e)
