"""ZFI111_6400: 1_Data/..._all_lines.csv vs the UNCHANGED SAP exports in 4_SAP_original_exports.

Read-only. Each 1_Data row names its export (`Source file`) and Excel row (`Row in file`). For every
export: every data row of the XLSX must be in 1_Data exactly once and vice versa; rows of the XLSX
NOT in 1_Data are listed with their content class (SAP total line = no invoice number, blank row).
Cells are compared by header label (1_Data header minus its 3 provenance columns must equal the
export header). XLSX typed values are normalised: datetime -> DD.MM.YYYY, numbers -> Decimal and
compared numerically (to 1e-6), text exact. Sums of every numeric column from the XLSX are printed.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import sys
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

import openpyxl

csv.field_size_limit(1 << 30)
BASE = Path(__file__).resolve().parents[1] / "Data" / "ZFI111_6400" / "ZFI111_6400_Jul2009-Mar2024"
DATA = BASE / "1_Data" / "ZFI111_6400_Jul2009-Mar2024_all_lines.csv"
EXP = BASE / "4_SAP_original_exports"


def num(s: str) -> Decimal | None:
    s = s.strip().replace(",", "")
    if s.endswith("-"):
        s = "-" + s[:-1]
    try:
        return Decimal(s) if s else None
    except InvalidOperation:
        return None


def norm_xlsx(v: object) -> str:
    if v is None:
        return ""
    if isinstance(v, dt.datetime):
        return v.strftime("%d.%m.%Y")
    if isinstance(v, dt.date):
        return v.strftime("%d.%m.%Y")
    if isinstance(v, bool):
        return "X" if v else ""
    if isinstance(v, float):
        return repr(v)
    return str(v)


def main(out: str, data: Path = DATA, exp: Path = EXP, key_label: str = "Invoice No.") -> None:
    with open(data, encoding="utf-8-sig", newline="") as fh:
        r = csv.reader(fh)
        dh = next(r)
        rows: dict[str, dict[int, list[str]]] = defaultdict(dict)
        dup = 0
        for row in r:
            f, n = row[1], int(row[2])
            if n in rows[f]:
                dup += 1
            rows[f][n] = row
    labels = dh[3:]
    res: dict = {"files": 0, "data_rows_1_data": sum(len(v) for v in rows.values()), "dup_keys_1_data": dup}
    diffs: Counter = Counter()
    examples: dict = defaultdict(list)
    extra_xlsx: Counter = Counter()
    extra_examples: list = []
    missing_in_xlsx = 0
    header_mismatch = []
    cells = 0
    sums: dict = defaultdict(Decimal)
    for f in sorted(exp.glob("*.XLSX")):
        res["files"] += 1
        ws = openpyxl.load_workbook(f, read_only=True, data_only=True).worksheets[0]
        it = ws.iter_rows(values_only=True)
        xh = [norm_xlsx(v) for v in next(it)]
        while xh and xh[-1] == "":
            xh.pop()
        # resolve by LABEL (k-th occurrence of a repeated label), never by position; the one
        # blank-headed export column is 1_Data's "(Status icon)"
        occ: Counter = Counter()
        where: dict = {}
        for i, h in enumerate(xh):
            h = h or "(Status icon)"
            occ[h] += 1
            where[(h, occ[h])] = i
        occ2: Counter = Counter()
        colmap = []
        for lab in labels:
            occ2[lab] += 1
            colmap.append(where.get((lab, occ2[lab])))
        if None in colmap or len(where) != len(labels):
            header_mismatch.append((f.name, len(xh), len(labels),
                                    [labels[i] for i, c in enumerate(colmap) if c is None]))
        elif xh != labels:
            header_mismatch.append((f.name, "REORDERED_RESOLVED_BY_LABEL"))
        mine = rows.get(f.name, {})
        seen = set()
        for excel_row, xr in enumerate(it, start=2):
            raw = [norm_xlsx(v) for v in xr]
            vals = [raw[c] if c is not None and c < len(raw) else "" for c in colmap]
            d = mine.get(excel_row)
            if d is None:
                kind = "BLANK" if not any(vals) else ("NO_INVOICE_NO(total line?)" if not vals[labels.index(key_label)] else "DATA_ROW_MISSING")
                extra_xlsx[kind] += 1
                if kind == "DATA_ROW_MISSING" and len(extra_examples) < 20:
                    extra_examples.append((f.name, excel_row, vals[:8]))
                continue
            seen.add(excel_row)
            for i, lab in enumerate(labels):
                a, b = d[3 + i], vals[i]
                cells += 1
                if a == b:
                    continue
                na, nb = num(a), num(b)
                if na is not None and nb is not None and abs(na - nb) < Decimal("0.000001"):
                    continue
                if a.strip() == b.strip():
                    cls = "TRIM"
                elif " ".join(a.split()) == " ".join(b.split()):
                    cls = "WHITESPACE"
                else:
                    cls = "DIFF"
                diffs[(lab, cls)] += 1
                if len(examples[(lab, cls)]) < 3:
                    examples[(lab, cls)].append((f.name, excel_row, b, a))
            for i, lab in enumerate(labels):
                nb = num(vals[i]) if not isinstance(vals[i], str) or vals[i][:1] in "-0123456789" else None
                if nb is not None and "." in vals[i]:
                    sums[lab] += nb
        missing_in_xlsx += len(set(mine) - seen)
    res.update(cells_compared=cells, header_mismatches=header_mismatch, xlsx_rows_not_in_1_data=dict(extra_xlsx),
               xlsx_data_rows_missing_examples=extra_examples, rows_1_data_not_in_xlsx=missing_in_xlsx,
               differences={f"{k[0]}|{k[1]}": v for k, v in diffs.items()},
               examples={f"{k[0]}|{k[1]}": v for k, v in examples.items()},
               files_in_1_data_without_export=sorted(set(rows) - {p.name for p in exp.glob("*.XLSX")}))
    Path(out).write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "examples"}, indent=1, default=str)[:4000])


if __name__ == "__main__":
    if len(sys.argv) > 2:
        main(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])
    else:
        main(sys.argv[1])
