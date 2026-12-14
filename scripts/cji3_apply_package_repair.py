"""Apply the CJI3_6400 TAB-shift repair and the date-audit result to the PROCESSED package.

Writes only `Data/CJI3/data/6400/*.csv` (backups `.before_fix`) and the sidecar
`Data/CJI3/metadata/cji3_tab_shift_repairs.csv`. The original SAP exports are never touched.

1. REPAIRED rows (1,161): the owner-approved overlay
   `etl/_work/cji3_repair/cji3_6400_repair_overlay.csv` (sha256 81d309c4...), applied as is.
2. AMBIGUOUS rows (301): remedy (b) with the competitor set corrected. Competitors are every reading
   tied at the best misfit count, plus the in-place reading when the line is no wider than its
   heading. The in-place CUT of a WIDER line is not a competitor: it truncates the line and so drops
   non-empty raw cells, which no true reading does. A column all competitors agree on takes that
   value; a column they dispute is cleared (NULL). Measured: on 123 wider lines the cut alone
   disputed company code (61), object/report amounts and currencies (64) and 30 more columns.
3. document_date: the 3 repairs the audit could not prove return to quarantine (NULL, flag true,
   reason implausible_year, raw value kept).

Every changed cell is written to the sidecar with the delivered value, the new value and the reason,
so no delivered value is lost. Every row is checked by controlling document + line item before it is
changed. Unchanged lines are verified byte-identical after rewriting.

Usage: python cji3_apply_package_repair.py <rescore.jsonl> <rebuild_work_dir> [--dry-run]
"""
from __future__ import annotations

import collections
import csv
import hashlib
import io
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cji3_build_overlay as ob  # noqa: E402

csv.field_size_limit(1 << 30)
REPO = Path(__file__).resolve().parent.parent
PKG = REPO / "Data/CJI3/data/6400"
OVERLAY = REPO / "etl/_work/cji3_repair/cji3_6400_repair_overlay.csv"
OVERLAY_SHA = "81d309c4ef849d0bc02b424ed326fe425127d6bf8f815fec7e9a0a7d689725f2"
EVIDENCE = REPO / "etl/_work/cji3_repair/cji3_6400_repair_overlay_evidence.csv"
SIDECAR = REPO / "Data/CJI3/metadata/cji3_tab_shift_repairs.csv"
DATE_REVERT = {  # source_row_no -> (BELNR/BUZEI, raw value)
    "200541": ("108136180/1", "03.01.2100"),
    "8622777": ("110207952/1", "23.04.1111"),
    "178929": ("125419694/1", "21.11.1201"),
}


def main(rescore: Path, work: Path, dry: bool) -> None:
    assert hashlib.sha256(OVERLAY.read_bytes()).hexdigest() == OVERLAY_SHA, "overlay hash changed"
    ev = {e["source_row_no"]: e for e in csv.DictReader(open(EVIDENCE, encoding="utf-8"))}
    resc = {}
    for ln in open(rescore, encoding="utf-8"):
        r = json.loads(ln)
        resc[r["line_key"]] = r
    target: dict[str, dict[str, tuple[str, str]]] = collections.defaultdict(dict)
    for r in csv.DictReader(open(OVERLAY, encoding="utf-8")):
        if ev[r["source_row_no"]]["status"] == "REPAIRED":
            target[r["source_row_no"]][r["column"]] = (r["value"], "REPAIRED_FROM_RAW")
    stats = collections.Counter()
    for no, e in ev.items():
        if e["status"] != "AMBIGUOUS":
            continue
        rr = resc[e["belnr_buzei"]]
        for tech, v in rr["cols"].items():
            if tech not in ob.TECH_TO_PKG:
                continue
            comps = set(v["tied"])
            if not rr["wider"]:
                comps.add(v["inplace"])
            col = ob.TECH_TO_PKG[tech]["english_column_name"]
            if len(comps) == 1:
                val = ob.pkg_value(tech, next(iter(comps)))
                assert val is not None, (no, tech, comps)
                target[no][col] = (val, "AGREED_BY_ALL_COMPETING_READINGS")
            else:
                val = ""
                target[no][col] = ("", "CONTESTED_CLEARED")
            if tech == "TWAER":
                raw = "" if len(comps) != 1 else next(iter(comps)).strip(" ")
                target[no]["source_transaction_currency_code"] = (raw, target[no][col][1])
        stats["ambiguous_wider" if rr["wider"] else "ambiguous_not_wider"] += 1
    side = []
    seen = set()
    changed_files = {}
    for f in sorted(PKG.glob("cji3_6400_*.csv")):
        data = f.read_bytes()
        text = data.decode("utf-8")
        rows = list(csv.reader(io.StringIO(text, newline="")))
        buf = io.StringIO()
        csv.writer(buf, lineterminator="\r\n").writerows(rows)
        assert buf.getvalue() == text, f"round trip not byte-identical: {f.name}"
        hdr = rows[0]
        ix = {c: i for i, c in enumerate(hdr)}
        nchg = 0
        for row in rows[1:]:
            no = row[ix["source_row_no"]]
            key = f"{row[ix['controlling_document_number']]}/{row[ix['line_item_number']]}"
            if no in target:
                assert ev[no]["belnr_buzei"] == key, (f.name, no, key)
                seen.add(no)
                for col, (val, why) in target[no].items():
                    old = row[ix[col]]
                    if old != val:
                        side.append((f"data/6400/{f.name}", no, key, col, old, val,
                                     ev[no]["status"], why))
                        row[ix[col]] = val
                        stats[f"cells:{why}"] += 1
                        nchg += 1
            if no in DATE_REVERT:
                assert DATE_REVERT[no][0] == key and row[ix["document_date_source_value"]] == DATE_REVERT[no][1]
                seen.add("date:" + no)
                for col, val in (("document_date", ""), ("document_date_quarantined", "true"),
                                 ("document_date_quarantine_reason", "implausible_year")):
                    if row[ix[col]] != val:
                        side.append((f"data/6400/{f.name}", no, key, col, row[ix[col]], val,
                                     "DATE_AUDIT", "REPAIR_NOT_PROVEN_RETURNED_TO_QUARANTINE"))
                        row[ix[col]] = val
                        nchg += 1
                stats["date_reverted"] += 1
        if nchg:
            out = io.StringIO()
            csv.writer(out, lineterminator="\r\n").writerows(rows)
            changed_files[f] = (out.getvalue(), nchg)
    missing = set(target) - seen
    missing_dates = {n for n in DATE_REVERT if "date:" + n not in seen}
    assert not missing and not missing_dates, (sorted(missing)[:5], missing_dates)
    stats["files_changed"] = len(changed_files)
    stats["rows_targeted"] = len(target)
    print(json.dumps(dict(sorted(stats.items())), indent=1))
    if dry:
        return
    for f, (txt, _n) in changed_files.items():
        bak = f.with_name(f.name + ".before_fix")
        if not bak.exists():
            shutil.copy2(f, bak)
        f.write_bytes(txt.encode("utf-8"))
    with open(SIDECAR, "w", encoding="utf-8", newline="") as fo:
        w = csv.writer(fo, lineterminator="\r\n")
        w.writerow(("output_file", "source_row_no", "controlling_document_number/line_item_number",
                    "column_name", "delivered_value", "new_value", "row_class", "reason"))
        w.writerows(side)
    print("sidecar rows", len(side))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), "--dry-run" in sys.argv)
