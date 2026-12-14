"""ME80FN full-population cell check: D:/SAP/Data/ME80FN_6400 originals vs Data/ME80FN package. Read-only.

Source CSVs carry two header rows (heading, SAP technical name). Package columns come from
metadata/me80fn_column_lineage.csv (sap_technical_name -> canonical_column); the technical name is matched against
the source's own row-2 header, never by position. Rows are paired by the package provenance
(source_file_name, source_row_number = 1-based data row) and checked in both directions.
Every source column not in the lineage must be empty in every row.

Usage: python me80fn_verify_cells.py SRC_DIR PKG_DIR OUT.json [table ...]
"""
import csv, json, re, sys, glob, os, collections
from decimal import Decimal, InvalidOperation

csv.field_size_limit(1 << 30)
SRC, PKG, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
ONLY = set(sys.argv[4:])
TABLES = {
    "me80fn_purchase_order": ([f"{SRC}/ME80FN_6400_Jul2009-Mar2024_headers_EKKO.csv"], [f"{PKG}/data/me80fn_purchase_order_6400.csv"]),
    "me80fn_purchase_order_item": (sorted(glob.glob(f"{SRC}/ME80FN_6400_Jul2009-Mar2024_items_EKPO_*.csv")), sorted(glob.glob(f"{PKG}/data/ekpo/*.csv"))),
    "me80fn_po_history": (sorted(glob.glob(f"{SRC}/ME80FN_6400_Jul2009-Mar2024_po_history_EKBE_*.csv")), sorted(glob.glob(f"{PKG}/data/ekbe/*.csv"))),
    "me80fn_other_company_code_po_history": ([f"{SRC}/ME80FN_6400_Jul2009-Mar2024_OTHER_COMPANY_CODE_items_po_history_EKBE.csv"],
                                             [f"{PKG}/data/me80fn_other_company_code_po_history.csv"]),
}
LIN = list(csv.DictReader(open(f"{PKG}/metadata/me80fn_column_lineage.csv", encoding="utf-8-sig")))
REM = {}
for r in csv.DictReader(open(f"{PKG}/metadata/me80fn_date_remediation.csv", encoding="utf-8-sig")):
    REM[(r["source_file_name"], r["source_row_number"], r["sap_field"])] = r
FX = {(r["source_file_name"], r["source_row_number"]): r for r in csv.DictReader(open(f"{PKG}/metadata/me80fn_exchange_rate_remediation.csv", encoding="utf-8-sig"))}
CUR = {"WAERS": "source_currency_code", "HSWAE": "source_local_currency_code"}


def dec(s):
    t = s.strip().replace(",", "")
    if t.endswith("-"): t = "-" + t[:-1]
    try: return Decimal(t) if t else None
    except InvalidOperation: return None


def iso(v):
    v = v.strip()
    m = re.fullmatch(r"(\d{2})\.(\d{2})\.(\d{4})", v)
    if m: return f"{m[3]}-{m[2]}-{m[1]}"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v): return v
    return None


res = {}
for table, (sfiles, pfiles) in TABLES.items():
    if ONLY and table not in ONLY: continue
    lin = [r for r in LIN if r["table_name"] == table and r["sap_technical_name"]]
    diff = collections.Counter(); acc = collections.Counter(); ex = collections.defaultdict(list)
    dropped = collections.Counter(); n_pairs = 0; unpaired_src = 0; unpaired_pkg = 0; key_bad = 0
    pkg_iters = {}
    for pf in pfiles:
        pkg_iters[pf] = pf
    # package rows grouped per source file, streamed in order
    by_src = {}
    for pf in pfiles:
        with open(pf, encoding="utf-8-sig", newline="") as fh:
            first = next(csv.DictReader(fh))
            by_src[first["source_file_name"]] = pf
    for sf in sfiles:
        name = os.path.basename(sf)
        pf = by_src.get(name)
        sfh = open(sf, encoding="utf-8-sig", newline="")
        sr = csv.reader(sfh); heads = next(sr); techs = next(sr)
        pos = {}
        for i, t in enumerate(techs):
            if t: pos.setdefault(t, i)
        cols = [(r["sap_technical_name"], r["canonical_column"], r["role"], pos.get(r["sap_technical_name"])) for r in lin]
        missing = [c for c in cols if c[3] is None]
        if missing: res.setdefault("lineage_tech_missing_in_source", {})[name] = [c[0] for c in missing]
        carried = {c[3] for c in cols if c[3] is not None}
        if pf is None:
            unpaired_src += sum(1 for _ in sr); sfh.close(); continue
        pfh = open(pf, encoding="utf-8-sig", newline=""); pr = csv.DictReader(pfh)
        for k, s in enumerate(sr, 1):
            p = next(pr, None)
            if p is None: unpaired_src += 1; continue
            if p["source_file_name"] != name or p["source_row_number"] != str(k): key_bad += 1; continue
            n_pairs += 1
            for i, v in enumerate(s):
                if i not in carried and v.strip(): dropped[f"{techs[i]}|{heads[i]}"] += 1
            for tech, col, role, i in cols:
                if i is None: continue
                raw = s[i] if i < len(s) else ""; got = p[col]
                if raw == got: continue
                ok, cls = False, None
                if role == "NUMERIC":
                    a = dec(raw); ok = (a is None and got == "") or (a is not None and got != "" and dec(got) == a)
                elif role == "RATE":
                    if raw.strip().startswith("/"):
                        fx = FX.get((name, str(k)))
                        ok = fx is not None and fx["old_value"] == raw.strip() and fx["new_value"] == got and p["source_exchange_rate_raw"] == raw.strip() \
                            and abs(Decimal(1) / Decimal(raw.strip()[1:]) - Decimal(got)) <= Decimal("0.000005")
                        cls = "INDIRECT_QUOTE_INVERTED"
                    else:
                        a = dec(raw); ok = (a is None and got == "") or (a is not None and got != "" and dec(got) == a)
                elif role == "DATE":
                    r = REM.get((name, str(k), tech))
                    if r:
                        ok = r["old_value"] == raw.strip() and r["new_value"] == got; cls = "DATE_" + r["action"]
                    elif raw.strip() in ("", "00.00.0000", "0000-00-00"):
                        ok = got == ""
                    else:
                        ok = iso(raw) == got
                elif role == "TIME":
                    t = raw.strip()
                    if re.fullmatch(r"\d{6}", t): t = f"{t[:2]}:{t[2:4]}:{t[4:]}"; cls = "TIME_HHMMSS"
                    ok = t == got or (t == "00:00:00" and got == "") or (t == "" and got == "")
                else:
                    ok = raw.strip(" ") == got
                    if not ok and tech in CUR and raw.strip() == "RMB" and got == "CNY" and p.get(CUR[tech]) == "RMB":
                        ok, cls = True, "RMB_TO_CNY"
                    if not ok and "".join(raw.split()) == "".join(got.split()):
                        ok, cls = True, "WHITESPACE_OR_CONTROL_NORMALISED"
                if ok and cls: acc[f"{col}:{cls}"] += 1
                if not ok:
                    diff[col] += 1
                    if len(ex[col]) < 5: ex[col].append([name, k, raw[:60], got[:60]])
        unpaired_pkg += sum(1 for _ in pr)
        sfh.close(); pfh.close()
        print(table, name, "pairs so far", n_pairs, "diff", sum(diff.values()), flush=True)
    res[table] = {"pairs": n_pairs, "unpaired_source_rows": unpaired_src, "unpaired_package_rows": unpaired_pkg,
                  "provenance_mismatch": key_bad, "differences": dict(diff), "accepted": dict(acc), "examples": dict(ex),
                  "source_columns_not_carried_populated_rows": dict(dropped)}
    json.dump(res, open(OUT, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
print(json.dumps({t: {k: v for k, v in r.items() if k != "examples"} for t, r in res.items() if isinstance(r, dict) and "pairs" in r}, indent=1, ensure_ascii=False)[:5000])
