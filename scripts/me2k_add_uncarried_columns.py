"""Add to the ME2K package every populated ME2K_1885 source column it did not carry (owner 2026-12-09: "build fix it me2k").

Writes Data/ME2K/data/me2k_account_assignment.csv and me2k_unassigned_po_item.csv in place (a .before_fix_me2k_columns copy is
kept). Originals are read from D:/SAP/Data/ME2K_1885 and are never modified.

Columns come from docs/reports/me2k-1885-name-proposal-2026-12-09.csv (243 rows = every populated source column not carried,
except `Vendor/suppl. plant` and `Short Text`, which ARE carried and differ only by TAB->space in 2-3 rows). The 3 columns
with no known meaning (decision PROVENANCE_ONLY) go into `source_unnamed_fields_json` instead of getting an invented name.
A source column is found by its exact delivered header `<TABLE>-<FIELD>` (unique in the header, asserted).

Value rules, the package's own: DATS DD.MM.YYYY -> ISO (00.00.0000 -> empty); TIMS kept HH:MM:SS (validated); CURR/QUAN/DEC/
INT4 thousands separators removed, trailing minus moved to the front (Decimal-validated, scale kept as delivered); every other
type is text: control characters -> space, then trimmed. Any value that fails its rule stops the build (nothing is guessed).
Company 6400 rows get empty new columns: its extract has none of these fields.

Usage: python me2k_add_uncarried_columns.py [--dry-run]
"""
from __future__ import annotations

import csv
import io
import json
import re
import shutil
import sys
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

csv.field_size_limit(1 << 30)
ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "Data" / "ME2K"
SRC = Path("D:/SAP/Data/ME2K_1885")
PROPOSAL = ROOT / "docs" / "reports" / "me2k-1885-name-proposal-2026-12-09.csv"
TABLES = {
    "A": ("me2k (items with account assignment)", "data/me2k_account_assignment.csv", {
        "ME2K_1885_Jul2009-Mar2021.csv": SRC / "Jul2009-Mar2021" / "ME2K_1885_Jul2009-Mar2021.csv",
        "ME2K_1885_Apr2021-Mar2024.csv": SRC / "ME2K_1885_Apr2021-Mar2024.csv"}),
    "U": ("me2k_unassigned_item (items without account assignment)", "data/me2k_unassigned_po_item.csv", {
        "ME2K_1885_Jul2009-Mar2021_items_without_account_assignment.csv":
            SRC / "Jul2009-Mar2021" / "ME2K_1885_Jul2009-Mar2021_items_without_account_assignment.csv",
        "ME2K_1885_Apr2021-Mar2024_items_without_account_assignment.csv":
            SRC / "ME2K_1885_Apr2021-Mar2024_items_without_account_assignment.csv"}),
}
JSON_COL = "source_unnamed_fields_json"
CTRL = re.compile(r"[\x00-\x1f\x7f]")
NUMERIC = {"CURR", "QUAN", "DEC", "INT4", "FLTP"}


def convert(v: str, typ: str) -> str:
    s = v.strip()
    if s == "":
        return ""
    if typ == "DATS":
        if s in ("00.00.0000", "00000000"):
            return ""
        m = re.fullmatch(r"(\d{2})\.(\d{2})\.(\d{4})", s)
        if not m:
            raise ValueError(f"date {v!r}")
        return date(int(m[3]), int(m[2]), int(m[1])).isoformat()
    if typ == "TIMS":
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d:[0-5]\d", s):
            raise ValueError(f"time {v!r}")
        return s
    if typ in NUMERIC:
        t = s.replace(",", "")
        if t.endswith("-"):
            t = "-" + t[:-1]
        try:
            Decimal(t)
        except InvalidOperation as e:
            raise ValueError(f"number {v!r}") from e
        return t
    return CTRL.sub(" ", v).strip()


def sql_type(typ: str, length: str) -> str:
    n = max(int(x) for x in re.findall(r"\d+", length or "0") or ["0"])
    if typ == "DATS":
        return "date"
    if typ == "TIMS":
        return "time"
    if typ == "CURR":
        return "numeric(23,2)"
    if typ == "QUAN":
        return "numeric(23,3)"
    if typ in ("DEC", "FLTP"):
        return "numeric"
    if typ == "INT4":
        return "integer"
    return f"varchar({max(n, 1)})"


def main(dry: bool) -> None:
    prop = list(csv.DictReader(open(PROPOSAL, encoding="utf-8-sig")))
    report: dict = {}
    added_catalog = []
    for key, (target, rel, sources) in TABLES.items():
        cols = [p for p in prop if p["target_table"] == target]
        named = [p for p in cols if p["owner_decision_2026_12_09"] != "PROVENANCE_ONLY"]
        unnamed = [p for p in cols if p["owner_decision_2026_12_09"] == "PROVENANCE_ONLY"]
        assert all(p["proposed_name"] for p in named), "a carried column has no name"
        f = PKG / rel
        raw = f.read_bytes()
        rows = list(csv.reader(io.StringIO(raw.decode("utf-8"), newline="")))
        hdr = rows[0]
        names = [p["proposed_name"] for p in named]
        clash = (set(names) & set(hdr)) | {n for n in names if names.count(n) > 1}
        assert not clash, f"name collision {clash}"
        assert JSON_COL not in hdr
        ins = hdr.index("period_scope")
        jpos = hdr.index("data_quality_notes")
        i_file, i_row = hdr.index("source_file_name"), hdr.index("source_row_number")
        # source rows, column positions by exact header
        src_rows: dict[str, list[list[str]]] = {}
        src_pos: dict[str, int] = {}
        for name, path in sources.items():
            srows = list(csv.reader(open(path, encoding="utf-8-sig", newline="")))
            h = srows[0]
            for p in cols:
                hd = f"{p['sap_table']}-{p['sap_field']}"
                idx = [i for i, x in enumerate(h) if x == hd]
                assert len(idx) == 1, (name, hd, idx)
                assert src_pos.setdefault(hd, idx[0]) == idx[0], f"{hd} at different positions across runs"
            src_rows[name] = srows
        filled = {p["proposed_name"] or f"{p['sap_table']}-{p['sap_field']}": 0 for p in cols}
        used = {n: 0 for n in sources}
        out = [hdr[:ins] + names + hdr[ins:jpos] + [JSON_COL] + hdr[jpos:]]
        for r in rows[1:]:
            add, extra = [""] * len(named), ""
            if r[i_file] in sources:
                s = src_rows[r[i_file]][int(r[i_row])]
                used[r[i_file]] += 1
                for j, p in enumerate(named):
                    v = convert(s[src_pos[f"{p['sap_table']}-{p['sap_field']}"]], p["sap_type"])
                    add[j] = v
                    filled[p["proposed_name"]] += bool(v)
                ex = {}
                for p in unnamed:
                    hd = f"{p['sap_table']}-{p['sap_field']}"
                    v = s[src_pos[hd]].strip()
                    if v:
                        ex[hd] = v
                        filled[hd] += 1
                extra = json.dumps(ex, ensure_ascii=False, sort_keys=True) if ex else ""
            out.append(r[:ins] + add + r[ins:jpos] + [extra] + r[jpos:])
        for n, srows in src_rows.items():
            assert used[n] == len(srows) - 1, f"{n}: {used[n]} package rows for {len(srows) - 1} source rows"
        buf = io.StringIO()
        csv.writer(buf, lineterminator="\n").writerows(out)
        report[rel] = {"rows": len(out) - 1, "columns_before": len(hdr), "columns_after": len(out[0]),
                       "added_named": len(named), "into_json": [f"{p['sap_table']}-{p['sap_field']}" for p in unnamed],
                       "source_rows_used": used, "filled": filled}
        for p in named:
            added_catalog.append({"table_file": rel, "column_name": p["proposed_name"],
                                  "postgres_type": sql_type(p["sap_type"], p["length"]),
                                  "sap_table": p["sap_table"], "sap_field_name": p["sap_field"],
                                  "source_header": f"{p['sap_table']}-{p['sap_field']}", "sap_type": p["sap_type"],
                                  "filled_count_1885": filled[p["proposed_name"]], "filled_count_6400": 0,
                                  "name_status": "APPROVED" if p["owner_decision_2026_12_09"].startswith("ACCEPT")
                                  else "PENDING_OWNER_" + p["owner_decision_2026_12_09"],
                                  "name_basis": p["basis"]})
        if not dry:
            bak = f.with_name(f.name + ".before_fix_me2k_columns")
            if not bak.exists():
                shutil.copy2(f, bak)
            f.write_bytes(buf.getvalue().encode("utf-8"))
    cat = PKG / "metadata" / "me2k_added_source_columns.csv"
    if not dry:
        with open(cat, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(added_catalog[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(added_catalog)
    print(json.dumps(report, indent=1)[:4000])


if __name__ == "__main__":
    main("--dry-run" in sys.argv)
