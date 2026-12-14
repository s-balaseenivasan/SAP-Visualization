"""KSB1_6400: return the 3 document_date repairs the audit could not prove to quarantine.

Evidence: scripts/ksb1_date_fix_decide.py (no year that is one keystroke from the typed year lies
inside the clean bands measured over 47,046,550 rows; no clean line item of the same CO document
exists in KSB1 or CJI3). The quarantined form is the package's own: document_date empty,
document_date_dq_flag = the original flag (the `repaired_` prefix removed), document_date_raw kept.
Backups `.before_fix`; untouched lines verified byte-identical by a full round trip.

Usage: python ksb1_revert_unproven_dates.py [--dry-run]
"""
from __future__ import annotations

import csv
import io
import shutil
import sys
from pathlib import Path

csv.field_size_limit(1 << 30)
PKG = Path(__file__).resolve().parents[1] / "Data/KSB1/data/6400"
REVERT = {  # (file, BELNR, BUZEI) -> (raw, original flag)
    ("ksb1_6400_2010-12.csv", "107605227", "1"): ("1010-01-29", "sap_internal_iso"),
    ("ksb1_6400_2012-01.csv", "109863426", "1"): ("12.12.2209", "implausible_year"),
    ("ksb1_6400_2012-01.csv", "109863426", "2"): ("12.12.2209", "implausible_year"),
}


def main(dry: bool) -> None:
    done = set()
    for name in sorted({k[0] for k in REVERT}):
        f = PKG / name
        text = f.read_bytes().decode("utf-8")
        le = "\r\n" if "\r\n" in text else "\n"
        rows = list(csv.reader(io.StringIO(text, newline="")))
        b = io.StringIO()
        csv.writer(b, lineterminator=le).writerows(rows)
        assert b.getvalue() == text, f"round trip not byte-identical: {name}"
        ix = {c: i for i, c in enumerate(rows[0])}
        for r in rows[1:]:
            k = (name, r[ix["controlling_document_number"]], r[ix["line_item_number"]])
            if k in REVERT:
                raw, flag = REVERT[k]
                assert r[ix["document_date_raw"]] == raw and r[ix["document_date_dq_flag"]] == "repaired_" + flag, (k, r[ix["document_date_dq_flag"]])
                print(k, r[ix["document_date"]], "->", "''", "| flag", r[ix["document_date_dq_flag"]], "->", flag)
                r[ix["document_date"]] = ""
                r[ix["document_date_dq_flag"]] = flag
                done.add(k)
        if not dry:
            bak = f.with_name(name + ".before_fix")
            if not bak.exists():
                shutil.copy2(f, bak)
            o = io.StringIO()
            csv.writer(o, lineterminator=le).writerows(rows)
            f.write_bytes(o.getvalue().encode("utf-8"))
    assert done == set(REVERT), set(REVERT) - done


if __name__ == "__main__":
    main("--dry-run" in sys.argv)
