"""Why do CLEAN rows of the raw rebuild differ from the deliverable? Field-level diagnosis.

Reads `<work>/different_keys.json` from `cji3_raw_rebuild.py compare`, takes the rows whose
status is CLEAN or CLEAN_RARE, rebuilds their values from the raw halves exactly as `resolve`
does, and diffs them cell by cell against the deliverable. Read-only over `Data/`.

Usage: python scripts/cji3_diff_clean.py <work> [max_units]
"""
from __future__ import annotations

import collections
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cji3_raw_rebuild as rb  # noqa: E402

csv.field_size_limit(1 << 30)


def classify(a: str, b: str) -> str:
    """How the rebuilt value `a` differs from the delivered `b`."""
    if a.strip() == b.strip():
        return "WHITESPACE_ONLY"
    try:
        if a.encode("latin-1").decode("cp1252") == b:
            return "CP1252_VS_LATIN1"
    except (UnicodeDecodeError, UnicodeEncodeError):
        pass
    if a.replace("\n", " ") == b or a.replace("\n", "") == b:
        return "LINE_BREAK"
    if "\t" in b or "\t" in a:
        return "TAB_INVOLVED"
    return "OTHER"


def main() -> None:
    work = Path(sys.argv[1])
    max_units = int(sys.argv[2]) if len(sys.argv) > 2 else 12
    diff = json.loads((work / "different_keys.json").read_text())
    clean = {k: s for k, s in diff.items() if s in ("CLEAN", "CLEAN_RARE")}
    per_unit = collections.Counter(k.split("|", 1)[0] for k in clean)
    sizes = {u: (rb.RAW / f"CJI3_{u}_A.txt").stat().st_size for u in per_unit}
    # Smallest units first, so a sample covers many layouts cheaply; plus the biggest offenders.
    chosen = sorted(per_unit, key=sizes.get)[:max_units]
    chosen += [u for u, _ in per_unit.most_common(3) if u not in chosen]
    rb._init(str(work / "domains.json"))
    dcols = rb.deliverable_columns()
    want = {k for k in clean if k.split("|", 1)[0] in chosen}
    rebuilt: dict[str, dict[str, str]] = {}
    for u in chosen:
        unit = f"CJI3_{u}"
        for h in "AB":
            half = rb.RAW / f"{unit}_{h}.txt"
            cols = rb.columns(half)
            for cells, _no, _c, raw in rb.data_lines(half):
                k = f"{u}|{cells[8]}/{cells[9]}"
                if k not in want:
                    continue
                _s, _how, vals = rb.resolve_half(cols, cells, raw)
                d = rebuilt.setdefault(k, {})
                for c, v in zip(cols, vals, strict=False):
                    if c != rb.SPACER:
                        d[c] = v
    kinds = collections.Counter()
    by_col = collections.Counter()
    examples: dict[str, list] = collections.defaultdict(list)
    rows_by_kindset = collections.Counter()
    with open(rb.DELIV, encoding="utf-8-sig", newline="") as fh:
        rd = csv.reader(fh)
        header = next(rd)
        for r in rd:
            k = f"{r[0]}|{r[1]}"
            if k not in rebuilt:
                continue
            delivered = dict(zip(header[3:], r[3:], strict=True))
            got = rebuilt[k]
            ks = set()
            for c in dcols:
                a, b = got.get(c, ""), delivered[c]
                if a != b:
                    kind = classify(a, b)
                    kinds[kind] += 1
                    by_col[(c, kind)] += 1
                    ks.add(kind)
                    if len(examples[kind]) < 6:
                        examples[kind].append({"key": k, "status": clean[k], "column": c,
                                               "rebuilt": a[:80], "delivered": b[:80]})
            rows_by_kindset["+".join(sorted(ks)) or "NO_DIFF_FOUND"] += 1
    print(json.dumps({
        "clean_different_total": len(clean),
        "units_with_clean_differences": len(per_unit),
        "sampled_units": chosen, "sampled_rows": len(rebuilt),
        "rows_by_kind_set": dict(rows_by_kindset.most_common()),
        "cells_by_kind": dict(kinds.most_common()),
        "top_columns": [[c, k, n] for (c, k), n in by_col.most_common(15)],
        "examples": examples,
    }, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
