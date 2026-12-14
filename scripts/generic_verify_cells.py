"""Generic full-population cell check: one original source table vs one processed package table. Read-only.

Columns are resolved by SAP TECHNICAL NAME, never by position:
  * the source heading's technical name is taken from `TECH (Label)` or `Label (TECH)` headers, or from an
    explicit `src_tech` map in the config (for label-only deliveries, built from the delivery's own map);
  * the package column's technical name comes from the package catalog (`sap_field`).
Rows are paired by business key (config `key`: list of technical names) when given, else by order; either
way every row is checked in both directions (unpaired source rows and unpaired package rows are counted).

Cell rules (expected value recomputed independently from the source cell):
  text     equal after trimming spaces; a whitespace-only difference (all non-whitespace characters equal,
           in order) is counted as WHITESPACE_NORMALISED, never hidden;
  bool     'X' -> true, '' -> false (config can override the true/false spellings);
  number   Decimal equality (thousands commas removed, trailing minus moved);
  date     the package ISO date must be reproduced by one of DD.MM.YYYY, MM/DD/YYYY, YYYYMMDD, YYYY-MM-DD
           (forms counted per column so a day/month ambiguity is visible); '00.00.0000'/'0000-00-00' -> NULL;
  currency RMB -> CNY accepted only when the configured raw column holds RMB.
Source columns not carried by the package must be EMPTY in every row (else reported as DROPPED_POPULATED).

Usage: python generic_verify_cells.py CONFIG.json OUT.json
"""
from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

csv.field_size_limit(1 << 30)
TECH_FIRST = re.compile(r"^\s*([A-Z0-9_/]+)\s*\((.*)\)\s*$")
TECH_LAST = re.compile(r"^(.*?)\s*\(([A-Z0-9_/]+)\)\s*$")
FORMS = {
    "DD.MM.YYYY": (re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$"), (3, 2, 1)),
    "MM/DD/YYYY": (re.compile(r"^(\d{2})/(\d{2})/(\d{4})$"), (3, 1, 2)),
    "DD/MM/YYYY": (re.compile(r"^(\d{2})/(\d{2})/(\d{4})$"), (3, 2, 1)),
    "YYYYMMDD": (re.compile(r"^(\d{4})(\d{2})(\d{2})$"), (1, 2, 3)),
    "YYYY-MM-DD": (re.compile(r"^(\d{4})-(\d{2})-(\d{2})$"), (1, 2, 3)),
}
NULL_DATES = {"00.00.0000", "0000-00-00", "00000000", "00/00/0000"}


def dec(s: str) -> Decimal | None:
    t = s.strip().replace(",", "")
    if t == "":
        return None
    if t.endswith("-"):
        t = "-" + t[:-1]
    try:
        return Decimal(t)
    except InvalidOperation:
        return None


def date_forms(raw: str, got: str) -> list[str]:
    out = []
    for name, (rx, (a, b, c)) in FORMS.items():
        m = rx.match(raw.strip())
        if m and f"{m.group(a)}-{m.group(b)}-{m.group(c)}" == got[:10]:
            out.append(name)
    return out


def read(path: str, enc: str, delim: str) -> tuple[list[str], list[list[str]]]:
    with open(path, encoding=enc, newline="") as fh:
        rows = list(csv.reader(fh, delimiter=delim))
    return rows[0], rows[1:]


def tech_of(h: str, style: str = "auto") -> str | None:
    if style == "bare":
        return h.strip() or None
    if style == "tech_first":
        m = TECH_FIRST.match(h)
        return m.group(1) if m else None
    if style == "tech_last":
        m = TECH_LAST.match(h)
        return m.group(2) if m else None
    m = TECH_LAST.match(h)  # "Label (TECH)" first: "URL (KNURL)" must give KNURL, not URL
    if m:
        return m.group(2)
    m = TECH_FIRST.match(h)
    return m.group(1) if m else None


def main(cfg_path: str, out: str) -> None:
    cfg = json.load(open(cfg_path, encoding="utf-8"))
    hs, src = read(cfg["source"], cfg.get("source_encoding", "utf-8-sig"), cfg.get("source_delimiter", ","))
    hp, pkg = read(cfg["package"], "utf-8-sig", cfg.get("package_delimiter", ","))
    if cfg.get("package_filter"):
        fc, fv = cfg["package_filter"]
        pkg = [r for r in pkg if r[hp.index(fc)] == fv]
    stech: dict[str, int] = {}
    if cfg.get("src_columns_xlsx"):
        # label-only delivery: technical name per POSITION from the delivery's own Columns.xlsx, accepted only
        # if every heading there equals the delivered header at that position
        import openpyxl
        xl = [r for r in openpyxl.load_workbook(cfg["src_columns_xlsx"], read_only=True).worksheets[0]
              .iter_rows(values_only=True) if r[1] == cfg["src_columns_list"]]
        extra = hs[len(xl):]
        assert all(h.startswith("Check:") for h in extra), extra  # only the extractor's own trailing checks
        check_cols = {h: Counter(r[len(xl) + i] for r in src) for i, h in enumerate(extra)}
        for r in xl:
            assert (r[3] or "") == hs[r[2] - 1], (r, hs[r[2] - 1])
            if r[4]:
                assert r[4] not in stech, f"technical name {r[4]} twice"
                stech[r[4]] = r[2] - 1
            else:  # a position without a field name is still checked for population below
                stech[f"_NOFIELD_{r[2]}"] = r[2] - 1
        res_xl = len(xl)
    for i, h in enumerate(hs):
        if cfg.get("src_columns_xlsx"):
            break
        t = cfg.get("src_tech", {}).get(h) or tech_of(h, cfg.get("header_style", "auto"))
        if t:
            assert t not in stech, f"technical name {t} twice in source header"
            stech[t] = i
    cat = [r for r in csv.DictReader(open(cfg["catalog"], encoding="utf-8-sig"))
           if r.get(cfg.get("catalog_table_field", "table_name"), cfg.get("table")) == cfg.get("table")]
    types = cfg.get("types", {})
    cols = []  # (package col, package idx, tech, kind)
    for r in cat:
        col, tech = r[cfg.get("catalog_column_field", "column_name")], r[cfg.get("catalog_tech_field", "sap_field")]
        if col not in hp:
            continue
        sqlt = r.get(cfg.get("catalog_type_field", "sql_type"), "").upper()
        kind = types.get(col) or ("bool" if "BOOL" in sqlt else "date" if sqlt.startswith("DATE") else
                                  "number" if sqlt.startswith(("NUMERIC", "INT", "BIGINT", "SMALLINT", "DECIMAL")) else "text")
        cols.append((col, hp.index(col), tech, kind))
    carried = {t for _, _, t, _ in cols if t in stech}
    unmapped_pkg = [c for c, _, t, _ in cols if t not in stech]
    res: dict = {"extractor_check_columns": {k: dict(v) for k, v in check_cols.items()} if cfg.get("src_columns_xlsx") else {},
                 "source": cfg["source"], "package": cfg["package"], "source_rows": len(src), "package_rows": len(pkg),
                 "package_columns_without_source_column": unmapped_pkg}
    # pairing
    key = cfg.get("key")
    pairs = []
    if key:
        pidx = {t: hp.index(c) for c, _, t, _ in cols if t in key}
        pk = defaultdict(list)
        norm = cfg.get("key_normalise", {})
        for r in pkg:
            pk[tuple((r[pidx[t]].strip().lstrip("0") if norm.get(t) == "lstrip0" else r[pidx[t]].strip()) for t in key)].append(r)
        norm = cfg.get("key_normalise", {})
        unpaired_src = 0
        used = Counter()
        for s in src:
            k = tuple((s[stech[t]].strip().lstrip("0") if norm.get(t) == "lstrip0" else s[stech[t]].strip()) for t in key)
            cand = pk.get(k, [])
            if used[k] < len(cand):
                pairs.append((s, cand[used[k]]))
                used[k] += 1
            else:
                unpaired_src += 1
        res["unpaired_source_rows"] = unpaired_src
        res["unpaired_package_rows"] = sum(len(v) for v in pk.values()) - sum(used.values())
    else:
        pairs = list(zip(src, pkg))
        res["unpaired_source_rows"] = max(0, len(src) - len(pkg))
        res["unpaired_package_rows"] = max(0, len(pkg) - len(src))
    tv = cfg.get("bool_true", ["X"])
    diff: Counter = Counter()
    acc: Counter = Counter()
    forms: dict = defaultdict(Counter)
    ex: dict = defaultdict(list)
    for s, p in pairs:
        for col, pi, tech, kind in cols:
            if tech not in stech:
                continue
            raw, got = s[stech[tech]], p[pi]
            if raw == got:
                continue
            ok, cls = False, None
            if kind == "bool":
                ok = got == ("true" if raw.strip() in tv else "false") or (raw.strip() == "" and got == "")
            elif kind == "number":
                v = dec(raw)
                ok = (v is None and got == "") or (v is not None and got != "" and dec(got) == v)
                if not ok and v == 0 and got == "" and cfg.get("zero_as_null", {}).get(col):
                    ok, cls = True, "ZERO_AS_NULL"
            elif kind == "date":
                if raw.strip() in NULL_DATES or raw.strip() == "":
                    ok = got == ""
                else:
                    f = date_forms(raw, got)
                    if f:
                        ok = True
                        forms[col]["|".join(f)] += 1
            else:
                ok = raw.strip(" ") == got
                if not ok and "".join(raw.split()) == "".join(got.split()):
                    ok, cls = True, "WHITESPACE_NORMALISED"
                if not ok and tech in cfg.get("currency_fields", []) and raw.strip().upper() == "RMB" and got == "CNY":
                    ok, cls = True, "RMB_TO_CNY"
            if cls:
                acc[f"{col}:{cls}"] += 1
            if not ok:
                diff[col] += 1
                if len(ex[col]) < 5:
                    ex[col].append([raw, got])
    dropped = {}
    for t, i in stech.items():
        if t not in carried:
            n = sum(1 for s in src if s[i].strip())
            dropped[hs[i]] = n
    res.update({"pairs": len(pairs), "columns_compared": len(carried),
                "differences": dict(diff), "accepted": dict(acc), "examples": dict(ex),
                "date_forms": {k: dict(v) for k, v in forms.items()},
                "source_columns_not_carried_populated_rows": dropped})
    Path(out).write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(res, indent=1, ensure_ascii=False)[:6000])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
