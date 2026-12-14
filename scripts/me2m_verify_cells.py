"""Independent full-population check: original ME2M extracts vs processed Data/ME2M CSVs.

Read-only on both trees. Every package column is resolved to its source column by the
DELIVERED heading (`source_header` in the package map), and that heading is first checked to
exist exactly once in the delivered header and to carry the same technical name in the
original's own `column_names.csv`. Positions are never used.

Per cell, the expected value is recomputed by an independently written rule:
  * date     - the source value is parsed under each unambiguous form (DD.MM.YYYY, MM/DD/YYYY,
               DD/MM/YYYY, YYYYMMDD, YYYY-MM-DD); the forms that reproduce the package value are
               COUNTED per column, so a day-first/month-first ambiguity is visible, not hidden;
  * numeric/integer - Decimal, thousands commas removed, trailing minus moved;
  * currency (WAERS) - RMB -> CNY, raw value preserved in source_document_currency_code;
  * text     - the source value with SPACES trimmed (other whitespace kept), compared exactly.
Package columns the source file does not carry must be EMPTY. One JSON result per file pair.
Usage: me2m_verify_cells.py OUTDIR [WORKERS]
"""
from __future__ import annotations

import csv
import json
import re
import sys
import traceback
from collections import Counter
from decimal import Decimal, InvalidOperation
from multiprocessing import Pool
from pathlib import Path

csv.field_size_limit(1 << 30)
DATA = Path(__file__).resolve().parent.parent / "Data"
PKG = DATA / "ME2M"
MAP = list(csv.DictReader(open(PKG / "metadata/me2m_column_mapping.csv", encoding="utf-8-sig")))
GENERATED = {"source_document_currency_code", "company_code", "source_system", "t_code",
             "dataset_id", "extraction_run_id", "source_file", "source_row_no", "record_source"}
FORMS = {
    "DD.MM.YYYY": (re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$"), (3, 2, 1)),
    "MM/DD/YYYY": (re.compile(r"^(\d{2})/(\d{2})/(\d{4})$"), (3, 1, 2)),
    "DD/MM/YYYY": (re.compile(r"^(\d{2})/(\d{2})/(\d{4})$"), (3, 2, 1)),
    "YYYYMMDD": (re.compile(r"^(\d{4})(\d{2})(\d{2})$"), (1, 2, 3)),
    "YYYY-MM-DD": (re.compile(r"^(\d{4})-(\d{2})-(\d{2})$"), (1, 2, 3)),
}


def dec(s: str) -> Decimal | None:
    t = s.strip().replace(",", "")
    if t.endswith("-"):
        t = "-" + t[:-1]
    try:
        return Decimal(t) if t else None
    except InvalidOperation:
        return None


def date_forms(raw: str, got: str) -> list[str]:
    t = raw.strip()
    out = []
    for name, (rx, (y, m, d)) in FORMS.items():
        mm = rx.match(t)
        if mm and f"{mm.group(y)}-{mm.group(m)}-{mm.group(d)}" == got:
            out.append(name)
    return out


def check(job: tuple[str, str, str, str]) -> dict:
    table, company, src_rel, pkg_rel = job
    res: dict = {"table": table, "company": company, "source": src_rel, "package": pkg_rel}
    try:
        cols = [m for m in MAP if m["table_name"] == table]
        names = {
            r["Heading"]: r["Technical name"]
            for r in csv.DictReader(open(DATA / f"ME2M_{company}/column_names.csv", encoding="utf-8-sig"))
        }
        fs = open(DATA / src_rel, encoding="utf-8-sig", newline="")
        fp = open(PKG / pkg_rel, encoding="utf-8-sig", newline="")
        rs, rp = csv.reader(fs), csv.reader(fp)
        hs, hp = next(rs), next(rp)
        res["src_width"], res["pkg_width"] = len(hs), len(hp)
        res["pkg_header_ok"] = hp == [m["english_column_name"] for m in cols]
        sx = {h: i for i, h in enumerate(hs)}
        res["src_header_unique"] = len(sx) == len(hs)
        px = {h: i for i, h in enumerate(hp)}
        plan = []  # (name, kind, source index or None, tech)
        problems = []
        for m in cols:
            name, tech, head = m["english_column_name"], m["sap_technical_name"], m["source_header"]
            if name in GENERATED:
                continue
            typ = m["postgres_type"]
            kind = ("date" if typ == "date" else "num" if typ.startswith(("numeric", "integer", "bigint", "smallint"))
                    else "cur" if tech == "WAERS" and name == "document_currency_code" else "text")
            if head in sx:
                # The package writes `EKPO-EBELN`; column_names.csv writes `EBELN`.
                if names.get(head) not in (tech, tech.split("-", 1)[-1], None):
                    problems.append([name, head, tech, names.get(head)])
                plan.append((name, kind, sx[head], tech))
            else:
                plan.append((name, kind, None, tech))
        res["heading_tech_disagreements"] = problems
        res["package_columns_absent_from_source"] = [p[0] for p in plan if p[2] is None]
        res["source_columns_not_in_package"] = sorted(set(hs) - {m["source_header"] for m in cols})
        # ME2M_6400's files carry a SECOND header row of technical names (measured: its first
        # data line is `BEDAT,EBELN,...`). Skipped only when it equals the names exactly, and
        # counted, so a real record can never be skipped as a header.
        first = next(rs, None)
        res["second_header_row_skipped"] = first is not None and len(first) == len(hs) and all(
            c in (names.get(h), h.split("-", 1)[-1]) for c, h in zip(first, hs, strict=True))
        if first is not None and not res["second_header_row_skipped"]:
            import itertools
            rs = itertools.chain([first], rs)
        mism: Counter = Counter()
        accepted: Counter = Counter()
        nonempty_absent: Counter = Counter()
        derived_kind: Counter = Counter()
        by_field = {}
        for i, h in enumerate(hs):
            if h.startswith(("EKPO-", "EKKO-")):
                by_field.setdefault(h.split("-", 1)[1], i)
        derived_from = {name: by_field.get(tech.split("-", 1)[-1])
                        for name, _k, si, tech in plan if si is None}
        forms: dict = {}
        samples: dict = {}
        widths: Counter = Counter()
        n = 0
        for s in rs:
            p = next(rp, None)
            n += 1
            if p is None:
                res["pkg_short"] = n
                break
            widths[(len(s), len(p))] += 1
            if len(s) != len(hs) or len(p) != len(hp):
                mism["_width"] += 1
                continue
            for name, kind, si, tech in plan:
                got = p[px[name]]
                if si is None:
                    if got != "":
                        nonempty_absent[name] += 1
                        # Is the filled value a COPY of the same SAP field from the file's
                        # EKPO/EKKO columns? Measured, never assumed.
                        alt = derived_from.get(name)
                        if alt is None:
                            derived_kind[name + ":no_same_field_in_file"] += 1
                        else:
                            raw = s[alt]
                            same = raw == got or raw.strip(" ") == got or (
                                kind == "num" and dec(raw) is not None and got and dec(raw) == Decimal(got)) or (
                                kind == "date" and bool(date_forms(raw, got))) or (
                                kind == "cur" and ("CNY" if raw.strip() == "RMB" else raw.strip()) == got)
                            derived_kind[name + (":equals_" if same else ":DIFFERS_from_") + hs[alt]] += 1
                    continue
                raw = s[si]
                if raw == got:
                    continue
                ok = True
                if kind == "date":
                    f = date_forms(raw, got) if got else ([] if raw.strip() else ["empty"])
                    if not f:
                        ok = False
                    else:
                        c = forms.setdefault(name, Counter())
                        c["|".join(f)] += 1
                elif kind == "num":
                    v = dec(raw)
                    ok = (v is None and got == "") or (v is not None and got != "" and v == Decimal(got))
                elif kind == "cur":
                    r = raw.strip().upper()
                    ok = ("CNY" if r == "RMB" else r) == got and p[px["source_document_currency_code"]] == raw.strip()
                else:
                    ok = raw.strip(" ") == got
                    if not ok and "".join(raw.split()) == "".join(got.split()):
                        # owner 2026-12-09: whitespace-only differences accepted (every non-whitespace character equal, in order); counted, never hidden
                        accepted[name + ":WHITESPACE_NORMALISED"] += 1
                        ok = True
                    elif not ok and raw.strip().upper() == "RMB" and got == "CNY" \
                            and p[px["source_document_currency_code"]] == "RMB":
                        accepted[name + ":RMB_TO_CNY_raw_in_source_document_currency_code"] += 1
                        ok = True
                if not ok:
                    mism[name] += 1
                    sm = samples.setdefault(name, [])
                    if len(sm) < 3:
                        sm.append([n, raw, got])
            if p[px["source_row_no"]] != str(n) or p[px["company_code"]] != company:
                mism["_provenance"] += 1
        extra = sum(1 for _ in rp)
        res.update({"rows": n, "pkg_extra_rows": extra, "widths": {str(k): v for k, v in widths.items()},
                    "mismatches": dict(mism), "accepted_differences": dict(accepted), "samples": samples,
                    "nonempty_where_source_absent": dict(nonempty_absent),
                    "filled_absent_columns_vs_same_field": dict(derived_kind),
                    "date_forms_matched": {k: dict(v) for k, v in forms.items()}})
    except Exception:  # noqa: BLE001 - recorded in the result, never swallowed
        res["error"] = traceback.format_exc()
    return res


def jobs() -> list[tuple[str, str, str, str]]:
    item, eket = "purchasing.me2m_document_item", "purchasing.me2m_schedule_line"
    out = [(item, "1885", "ME2M_1885/ME2M_1885_Jul2009-Mar2024.csv", "data/1885/me2m_1885_2012-01_to_2024-03.csv"),
           (eket, "1885", "ME2M_1885/ME2M_1885_Jul2009-Mar2024_schedule_lines_EKET.csv",
            "data/1885/me2m_1885_schedule_lines_eket.csv"),
           (item, "6400", "ME2M_6400/ME2M_6400_Jul2009-Mar2024_contract_items_not_in_ME2M.csv",
            "data/6400/me2m_6400_contract_items_not_in_me2m.csv")]
    for y in range(2009, 2025):
        out.append((item, "6400", f"ME2M_6400/ME2M_6400_Jul2009-Mar2024_{y}.csv", f"data/6400/me2m_6400_{y}.csv"))
        out.append((eket, "6400", f"ME2M_6400/ME2M_6400_Jul2009-Mar2024_schedule_lines_EKET_{y}.csv",
                    f"data/6400/me2m_6400_schedule_lines_eket_{y}.csv"))
    return out


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    with Pool(int(sys.argv[2]) if len(sys.argv) > 2 else 2) as pool:
        for r in pool.imap_unordered(check, jobs()):
            stem = Path(r["package"]).stem
            (out / f"{stem}.json").write_text(json.dumps(r, indent=1))
            print(stem, r.get("rows"), "ERR" if "error" in r else sum(r["mismatches"].values()),
                  sum(r.get("nonempty_where_source_absent", {}).values()), flush=True)
