"""QM03 SG145 trace fix (2026-12-09). root_production_order is defined by the package's own catalog as
'Root top-level production order carried from level 1'. In 5,796 rows (level >= 2, ALV trailing column
selected_root_order filled) the package wrote the row's own sub-assembly order instead, while that row's own
children kept the level-1 order. Recompute: the level-1 row's order (supplying, else receiving), carried forward
within each source file. selected_root_order (the source value) is untouched. Backup: .before_fix.
Refuses to write unless the change count equals the expected figure and every change is of that one pattern."""
import csv, shutil, sys

def fix(path, expect):
    rows = list(csv.reader(open(path, encoding="utf-8-sig", newline="")))
    h = rows[0]; c = {k: i for i, k in enumerate(h)}
    root = None; f0 = None; n = 0
    for r in rows[1:]:
        if r[c["source_file"]] != f0: f0 = r[c["source_file"]]; root = None
        if r[c["bom_level_number"]] == "1":
            root = r[c["supplying_production_order"]] or r[c["receiving_production_order"]]
        want = root or ""
        if r[c["root_production_order"]] != want:
            if r[c["bom_level_number"]] == "1" or r[c["root_production_order"]] != r[c["selected_root_order"]]:
                sys.exit(f"unexpected pattern {r[:6]}")
            r[c["root_production_order"]] = want; n += 1
    if expect is not None and n != expect: sys.exit(f"{path}: {n} != {expect}")
    raw = open(path, "rb").read(4096)
    shutil.copy2(path, path + ".before_fix")
    with open(path, "w", encoding="utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8", newline="") as fh:
        csv.writer(fh, lineterminator="\r\n" if b"\r\n" in raw else "\n").writerows(rows)
    print(path, "root_production_order corrected", n)

D = sys.argv[1]
fix(f"{D}/QM03/data/qm03_sg145_po_trace.csv", 5796)
fix(f"{D}/QM03/sample/sample_qm03_sg145_po_trace.csv", None)
