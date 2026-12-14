"""Independent full-population check: COOIS_6400's COOIS_final_dataset.csv vs Data/COOIS.

Read-only. Each package column resolves to its source column by the delivered heading
(`Label [TECH]`, 240 unique cells), checked to carry the mapped technical name. Per cell:
dates DD.MM.YYYY -> ISO; times as delivered; numbers as Decimal (commas, trailing minus);
text exact after trimming SPACES, with every other difference CLASSIFIED (TAB/CR/LF -> space,
other whitespace, or OTHER) so the package's announced "control character sanitisation" is
measured rather than accepted. Prints JSON.
"""
from __future__ import annotations

import csv
import json
import re
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

csv.field_size_limit(1 << 30)
DATA = Path(__file__).resolve().parent.parent / "Data"
SRC = DATA / "COOIS_6400/deliverables/csv/COOIS_final_dataset.csv"
PKG = DATA / "COOIS/data/6400/coois_6400_2009-07_to_2024-03.csv"
MAP = list(csv.DictReader(open(DATA / "COOIS/metadata/coois_column_mapping.csv", encoding="utf-8-sig")))
DATE = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")
TECH = re.compile(r"\[([^\[\]]+)\]\s*$")
CTRL = str.maketrans({"\t": " ", "\r": " ", "\n": " "})


def dec(s: str) -> Decimal | None:
    t = s.strip().replace(",", "")
    if t.endswith("-"):
        t = "-" + t[:-1]
    try:
        return Decimal(t) if t else None
    except InvalidOperation:
        return None


def main() -> None:
    fs = csv.reader(open(SRC, encoding="utf-8-sig", newline=""))
    fp = csv.reader(open(PKG, encoding="utf-8-sig", newline=""))
    hs, hp = next(fs), next(fp)
    sx = {h: i for i, h in enumerate(hs)}
    px = {h: i for i, h in enumerate(hp)}
    plan, problems = [], []
    for m in MAP:
        head = m["source_header"]
        if head not in sx:
            plan.append((m["english_column_name"], None, None))
            continue
        tm = TECH.search(head)
        if tm and tm.group(1) != m["sap_technical_name"]:
            problems.append([m["english_column_name"], head, m["sap_technical_name"]])
        t = m["postgres_type"]
        k = ("date" if t == "date" else "num" if t.startswith(("numeric", "integer")) else
             "time" if t == "time" else "text")
        plan.append((m["english_column_name"], k, sx[head]))
    res: dict = {"src_width": len(hs), "pkg_width": len(hp), "heading_tech_disagreements": problems,
                 "unresolved": [p[0] for p in plan if p[2] is None]}
    mism: Counter = Counter()
    text_class: Counter = Counter()
    samples: dict = {}
    n = 0
    for s in fs:
        p = next(fp, None)
        n += 1
        if p is None:
            res["pkg_short"] = n
            break
        if len(s) != len(hs) or len(p) != len(hp):
            mism["_width"] += 1
            continue
        for name, k, si in plan:
            if si is None:
                continue
            raw, got = s[si], p[px[name]]
            if raw == got:
                continue
            if k == "date":
                mm = DATE.match(raw.strip())
                ok = (raw.strip() == "" and got == "") or bool(
                    mm and f"{mm.group(3)}-{mm.group(2)}-{mm.group(1)}" == got)
            elif k == "num":
                v = dec(raw)
                ok = (v is None and got == "") or (v is not None and got != "" and v == Decimal(got))
            elif k == "time":
                ok = raw.strip() == got
            else:
                ok = raw.strip(" ") == got
                if not ok:
                    if raw.translate(CTRL).strip() == got:
                        text_class["CR/LF/TAB -> space, ends trimmed"] += 1
                        continue
                    if " ".join(raw.split()) == " ".join(got.split()):
                        text_class["other whitespace only"] += 1
                        continue
            if not ok:
                mism[name] += 1
                sm = samples.setdefault(name, [])
                if len(sm) < 3:
                    sm.append([n, raw, got])
        if p[px["source_row_no"]] != str(n):
            mism["_source_row_no"] += 1
    res.update({"rows": n, "pkg_extra": sum(1 for _ in fp), "mismatches": dict(mism),
                "whitespace_rewrites": dict(text_class), "samples": samples})
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
