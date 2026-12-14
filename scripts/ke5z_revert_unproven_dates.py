"""KE5Z_6400: revert 19 document_date repairs that the evidence does not support. Back to NULL; raw value kept.

Evidence (scripts/ke5z_date_fix_decide.py + the cross-T-Code check against the same originating document):
  * 5 lines: no year that is one keystroke from the typed year keeps posting_date and entry_date inside
    the clean KE5Z bands (posting - document [-34, 232], entry - document [-1, 234], over 88,051,374
    clean rows), and no clean sibling exists. 32453940/001 references MKPF 4911236698/2014, whose MB51
    document_date was already REVERSED_TO_NULL for the same reason.
  * 14 lines (3 FI documents): KE5Z's band admits one year, but FBL1N holds the SAME FI document
    (source_reference_document_number + reference_fiscal_year, BKPF) and its audit, under the owner's
    relayed rulings, kept the date NULL because two candidate years fit. BLDAT is a document-header
    field, so one document cannot carry two dates in the archive.
Not reverted: 18999863/001 (FI 1700000408/2010, FBL1N CONFIRMED 2010-01-29, the same value).

Edit: document_date -> '', document_date_quarantine_reason 'repaired_implausible_year' -> 'implausible_year'
(the value the package uses for its own unrepaired rows). Untouched lines are copied byte for byte; each
edited line must round-trip through csv.writer before it is changed. Each file is backed up as
*.before_fix first.

Usage: python ke5z_revert_unproven_dates.py [--apply]
"""
from __future__ import annotations

import csv
import io
import os
import shutil
import sys
from pathlib import Path

csv.field_size_limit(1 << 30)
PKG = Path(__file__).resolve().parents[1] / "Data" / "KE5Z" / "data" / "6400"
REVERT = {
    "ke5z_6400_run1_fy2011.csv": {("2011", "19961289", "001"), ("2011", "20202723", "001"),
                                  ("2011", "20025054", "001"), ("2011", "23328557", "001")},
    "ke5z_6400_run1_fy2012.csv": {("2012", "24078096", "001"), ("2012", "24078096", "002")},
    "ke5z_6400_run1_fy2014.csv": {("2014", "32453940", "001")}
    | {("2014", "36102107", f"{i:03d}") for i in range(1, 13)},
}


def main(apply: bool) -> None:
    total = 0
    for name, keys in REVERT.items():
        path = PKG / name
        tmp = path.with_name(name + ".tmp_revert")
        done = set()
        with open(path, "rb") as fi, open(tmp, "wb") as fo:
            head = fi.readline()
            fo.write(head)
            h = next(csv.reader([head.decode("utf-8-sig")]))
            ix = {c: h.index(c) for c in ("fiscal_year", "profit_center_document_number", "line_item_number",
                                          "document_date", "document_date_quarantine_reason")}
            needles = {k[1].encode() for k in keys}
            for line in fi:
                if b"repaired_implausible_year" in line and any(n in line for n in needles):
                    text = line.decode("utf-8")
                    term = "\r\n" if text.endswith("\r\n") else "\n"
                    rows = list(csv.reader(io.StringIO(text, newline="")))
                    assert len(rows) == 1
                    r = rows[0]
                    k = (r[ix["fiscal_year"]], r[ix["profit_center_document_number"]], r[ix["line_item_number"]])
                    if k in keys:
                        s = io.StringIO(newline="")
                        csv.writer(s, lineterminator=term).writerow(r)
                        assert s.getvalue() == text, f"{k} does not round-trip"
                        assert r[ix["document_date_quarantine_reason"]] == "repaired_implausible_year"
                        old = r[ix["document_date"]]
                        r[ix["document_date"]] = ""
                        r[ix["document_date_quarantine_reason"]] = "implausible_year"
                        s = io.StringIO(newline="")
                        csv.writer(s, lineterminator=term).writerow(r)
                        line = s.getvalue().encode("utf-8")
                        done.add(k)
                        print(f"{name} {'/'.join(k)}: {old} -> NULL")
                fo.write(line)
        assert done == keys, keys - done
        total += len(done)
        if apply:
            bk = path.with_name(name + ".before_fix")
            if not bk.exists():
                shutil.copy2(path, bk)
            os.replace(tmp, path)
        else:
            tmp.unlink()
    print(f"{total} lines {'reverted' if apply else 'would be reverted (dry run)'}")


if __name__ == "__main__":
    main("--apply" in sys.argv)
