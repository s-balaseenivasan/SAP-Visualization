"""ZQM36 full-population cell check: D:/SAP/Data/ZQM36_6400/ZQM36_6400_<year>.csv vs Data/ZQM36/data/yearly. Read-only.

Layout is POSITION_VERIFIED: every 'Heading (SAP medium text)' in the delivery's own column_names.csv equals the
delivered header at its position (44/44, one header across all 16 files), so the lineage's source_position is used.
Pairing: package (source_file_name, source_row_number) against the source record's physical line number.
Also checks derived keys: hierarchy_level (= number after the dots), tree_sequence_id (+1 per level-1 row, global),
tree_line_number (1.. within a tree), top_order_number (Order In of the tree's level-1 row).
Records whose width is not 44 are collected and compared as continuation pairs.
"""
import csv, glob, json, os, re, sys, collections
from decimal import Decimal, InvalidOperation
csv.field_size_limit(1 << 30)
SRC, PKG, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
LIN = [r for r in csv.DictReader(open(f"{PKG}/metadata/zqm36_column_lineage.csv", encoding="utf-8-sig"))
       if r["table_name"] == "zqm36_traceability_line" and r["source_position"] not in ("", "0")]
COLS = [(int(r["source_position"]) - 1, r["canonical_column"], r["pg_type"]) for r in LIN]
CARRIED = {c[0] for c in COLS}
cn = list(csv.DictReader(open(f"{SRC}/column_names.csv", encoding="utf-8-sig")))
TECH = {int(r["Position"]) - 1: r["Technical name"] for r in cn}


def dec(s):
    t = s.strip().replace(",", "")
    if t.endswith("-"): t = "-" + t[:-1]
    try: return Decimal(t) if t else None
    except InvalidOperation: return None


def iso(v):
    m = re.fullmatch(r"(\d{2})\.(\d{2})\.(\d{4})", v.strip()); return f"{m[3]}-{m[2]}-{m[1]}" if m else None


diff = collections.Counter(); acc = collections.Counter(); ex = collections.defaultdict(list); dropped = collections.Counter()
derived_bad = collections.Counter(); dex = []; frag = []; pairs = 0; unpaired_src = 0; unpaired_pkg = 0; prov_bad = 0
tree = 0; line_in_tree = 0; top = None; qty = Decimal(0)
pfiles = {os.path.basename(f): f for f in glob.glob(f"{PKG}/data/yearly/*.csv")}
YEARS = set(sys.argv[4:])
for sf in sorted(glob.glob(f"{SRC}/ZQM36_6400_[0-9][0-9][0-9][0-9].csv")):
    if YEARS and sf[-8:-4] not in YEARS: continue
    name = os.path.basename(sf); year = name[-8:-4]
    pf = pfiles[f"zqm36_traceability_line_6400_{year}.csv"]
    sfh = open(sf, encoding="utf-8-sig", newline=""); sr = csv.reader(sfh); next(sr)
    pfh = open(pf, encoding="utf-8-sig", newline=""); pr = csv.DictReader(pfh)
    pend = None
    with open(pf, encoding="utf-8-sig", newline="") as fh2:
        rownums = [int(r["source_row_number"]) for r in csv.DictReader(fh2)]
    has_row = set(rownums); last_row = rownums[-1] if rownums else 0
    if YEARS and tree == 0:
        with open(pf, encoding="utf-8-sig", newline="") as fh2:
            first = next(csv.DictReader(fh2))
        tree = int(first["tree_sequence_id"]) - (1 if first["tree_line_number"] == "1" else 0)
    for s in sr:
        ln = sr.line_num - 1
        if ln not in has_row and ln <= last_row:
            # a physical line the package does not keep as its own row: continuation of the previous line
            frag[-1]["second_line"] = ln; frag[-1]["second"] = s
            continue
        if ln + 1 not in has_row and ln + 1 <= last_row:
            p = next(pr)
            frag.append({"file": name, "first_line": ln, "first": s, "package_row_number": p["source_row_number"],
                         "package": {k: p[k] for k in p}})
            if p["hierarchy_level"] == "1":
                tree += 1; line_in_tree = 0; top = p["receiving_order_number"]
            line_in_tree += 1
            continue
        p = next(pr, None)
        if p is None: unpaired_src += 1; continue
        if p["source_file_name"] != name or p["source_row_number"] != str(ln): prov_bad += 1
        pairs += 1
        for i, v in enumerate(s):
            if i not in CARRIED and v.strip(): dropped[f"{i+1}:{TECH.get(i)}"] += 1
        for i, col, typ in COLS:
            raw = s[i]; got = p[col]
            if raw == got: continue
            ok, cls = False, None
            if typ.startswith("NUMERIC"):
                a = dec(raw); ok = (a is None and got == "") or (a is not None and got != "" and dec(got) == a)
                if ok and "," in raw: cls = "THOUSANDS_SEPARATOR"
            elif typ == "DATE":
                ok = (raw.strip() in ("", "00.00.0000") and got == "") or iso(raw) == got
            else:
                ok = raw.strip(" ") == got
                if not ok and "".join(raw.split()) == "".join(got.split()): ok, cls = True, "WHITESPACE_OR_CONTROL_NORMALISED"
            if ok and cls: acc[f"{col}:{cls}"] += 1
            if not ok:
                diff[col] += 1
                if len(ex[col]) < 5: ex[col].append([name, ln, raw[:60], got[:60]])
        if p["issued_quantity"]: qty += Decimal(p["issued_quantity"])
        lvl = s[0].lstrip(".")
        if p["hierarchy_level"] != lvl: derived_bad["hierarchy_level"] += 1
        if lvl == "1":
            tree += 1; line_in_tree = 0; top = s[25]
        line_in_tree += 1
        for k, want in (("tree_sequence_id", str(tree)), ("tree_line_number", str(line_in_tree)), ("top_order_number", top or "")):
            if p[k] != want:
                derived_bad[k] += 1
                if len(dex) < 8: dex.append([name, ln, k, p[k], want])
    if pend is not None: frag.append({"file": name, "unmatched_fragment_line": pend[0], "width": len(pend[1])})
    unpaired_pkg += sum(1 for _ in pr)
    sfh.close(); pfh.close()
    print(name, "pairs", pairs, "diff", sum(diff.values()), "derived_bad", sum(derived_bad.values()), "frags", len(frag), flush=True)
res = {"pairs": pairs, "unpaired_source_rows": unpaired_src, "unpaired_package_rows": unpaired_pkg, "provenance_mismatch": prov_bad,
       "trees": tree, "sum_issued_quantity_package": str(qty), "differences": dict(diff), "accepted": dict(acc), "examples": dict(ex),
       "dropped_populated": dict(dropped), "derived_mismatch": dict(derived_bad), "derived_examples": dex, "continuation_fragments": frag}
json.dump(res, open(OUT, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
print(json.dumps({k: v for k, v in res.items() if k not in ("examples", "continuation_fragments")}, indent=1, ensure_ascii=False))
