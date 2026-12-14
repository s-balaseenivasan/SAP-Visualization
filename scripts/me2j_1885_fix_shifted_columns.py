"""ME2J_1885: repair the 20 package columns whose 1885 source position was taken one place to the LEFT.

Defect (measured): me2j_column_mapping.csv gives ZEKKN pos_1885_csv = 63, which is its 6400 position.
The 1885 deliverable's own Columns.xlsx, whose 123 headings equal the delivered header position by
position, puts ZEKKN ('SAA', 2066 lines filled) at 82 and PACKNO ('Number', 0 filled) at 63. So every
package column mapped to 1885 positions 63..82 read its left neighbour: vendor names landed in
issuing_storage_location, tax codes in vendor_account_name, LAMNG in incomplete_indicator, ZEKKN in
smart_number. Positions 59..62 and 83+ are correct (they agree with Columns.xlsx).

Fix: every one of those 20 columns is re-derived from the source cell at its Columns.xlsx position,
with the package's own transformation rule (text: trim; numeric: strip commas, trailing minus to
leading). Only data/1885/*.csv and the 1885 rows of sample/me2j_sample_1000_rows.csv change; the
mapping's pos_1885_csv is corrected. Every changed file is backed up as *.before_fix first and must
round-trip byte-identically through csv.writer before anything is written.

Usage: python me2j_1885_fix_shifted_columns.py [--apply]
"""
from __future__ import annotations

import csv
import io
import shutil
import sys
from collections import Counter
from pathlib import Path

import openpyxl

csv.field_size_limit(1 << 30)
DATA = Path(__file__).resolve().parents[1] / "Data"
PKG = DATA / "ME2J"
SRC = DATA / "ME2J_1885/1_Purchasing_documents_per_project_1885.csv"
OUT = PKG / "data/1885/me2j_1885_2012-03_to_2024-03.csv"
SAMPLE = PKG / "sample/me2j_sample_1000_rows.csv"
MAPF = PKG / "metadata/me2j_column_mapping.csv"


def num(raw: str) -> str:
    t = raw.strip().replace(",", "")
    return "-" + t[:-1] if t.endswith("-") else t


def read(path: Path):
    b = path.read_bytes()
    bom = b.startswith(b"\xef\xbb\xbf")
    text = b.decode("utf-8-sig")
    term = "\r\n" if "\r\n" in text else "\n"
    rows = list(csv.reader(io.StringIO(text, newline="")))
    return b, bom, term, rows


def write_bytes(rows, bom: bool, term: str) -> bytes:
    s = io.StringIO(newline="")
    csv.writer(s, lineterminator=term).writerows(rows)
    return (b"\xef\xbb\xbf" if bom else b"") + s.getvalue().encode("utf-8")


def main(apply: bool) -> None:
    xl = list(openpyxl.load_workbook(DATA / "ME2J_1885/Columns.xlsx", read_only=True)["Columns"]
              .iter_rows(values_only=True))[1:]
    src = list(csv.reader(open(SRC, encoding="utf-8-sig", newline="")))
    hs, src = src[0], src[1:]
    for r in xl:
        assert hs[r[2] - 1] == r[3], r
    tpos = {r[4]: r[2] for r in xl}  # 1-based
    mb, mbom, mterm, mrows = read(MAPF)
    mh = mrows[0]
    ci = {c: i for i, c in enumerate(mh)}
    fix = []
    for m in mrows[1:]:
        p = m[ci["pos_1885_csv"]]
        if p.isdigit() and 63 <= int(p) <= 82:
            fix.append((m[ci["english_column_name"]], m[ci["sap_technical_name"]], m[ci["postgres_type"]], int(p)))
    assert len(fix) == 20
    for _, t, _, p in fix:
        print(f"{t}: package pos {p} -> Columns.xlsx pos {tpos[t]}")
    changes: Counter = Counter()
    out_files = {}
    for path, only_1885 in ((OUT, False), (SAMPLE, True)):
        b, bom, term, rows = read(path)
        assert write_bytes(rows, bom, term) == b, f"{path} does not round-trip"
        h = rows[0]
        ix = {c: i for i, c in enumerate(h)}
        for r in rows[1:]:
            if only_1885 and r[ix["company_code"]] != "1885":
                continue
            s = src[int(r[ix["source_row_no"]]) - 1]
            for name, tech, typ, _ in fix:
                raw = s[tpos[tech] - 1]
                v = num(raw) if typ.startswith("numeric") else raw.strip()
                if r[ix[name]] != v:
                    changes[(path.name, name)] += 1
                    r[ix[name]] = v
        out_files[path] = (b, write_bytes(rows, bom, term))
    for (f, c), n in sorted(changes.items()):
        print(f"{f}: {c} {n} cells")
    for m in mrows[1:]:
        t = m[ci["sap_technical_name"]]
        if any(t == x[1] for x in fix):
            m[ci["pos_1885_csv"]] = str(tpos[t])
    assert write_bytes(mrows[:1] + mrows[1:], mbom, mterm) != mb
    out_files[MAPF] = (mb, write_bytes(mrows, mbom, mterm))
    if not apply:
        print("dry run; pass --apply to write")
        return
    for path, (old, new) in out_files.items():
        bk = path.with_name(path.name + ".before_fix")
        if not bk.exists():
            shutil.copy2(path, bk)
        assert bk.read_bytes() == old
        path.write_bytes(new)
        print("wrote", path)


if __name__ == "__main__":
    main("--apply" in sys.argv)
