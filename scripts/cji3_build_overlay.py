"""Build the CJI3_6400 repair overlay from the raw rebuild (holds CJI3-5, owner remedy (a)).

Read-only over `Data/`. Inputs: `<work>/rebuilt_detail.jsonl` and `<work>/different_keys.json`
from `scripts/cji3_raw_rebuild.py`; the original deliverable. Output: an overlay CSV
(`source_file, source_row_no, column, value, reason`) in the PACKAGE's value format, so the
import chain applies it before the same validation every delivered value meets.

Rows get entries when their rebuilt values DIFFER from the deliverable, and EVERY row the rebuild
could not prove (AMBIGUOUS/REFUSED) does, even one equal to the deliverable. Per status:
* REPAIRED   - the rebuilt (raw, per-layout) values, for every differing column.
* AMBIGUOUS / REFUSED - remedy (b): every column the competing readings disagree on, and every
  column differing from the deliverable, is cleared (empty = NULL), because neither the
  deliverable nor any single reading is proven. A column all readings agree on keeps its value. The sidecar
  `<out>_evidence.csv` names the cleared columns and the raw lines for every overlaid row.
A CLEAN row that differs from the deliverable is NOT repaired here; it is reported, because it
means the parser and the extractor disagree on a row neither calls shifted.

Value format = the package's, as proven by `scripts/cji3_verify_cells.py` over every row:
dates DD.MM.YYYY -> ISO; numbers Decimal (commas removed, trailing minus moved); TWAER RMB ->
CNY with the raw code in `source_transaction_currency_code`; text trimmed of spaces only.

Usage: python scripts/cji3_build_overlay.py <work> <out.csv>
"""
from __future__ import annotations

import collections
import csv
import json
import re
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cji3_raw_rebuild as rb  # noqa: E402

csv.field_size_limit(1 << 30)
REPO = Path(__file__).resolve().parent.parent
DELIV = (REPO / "Data/CJI3_6400/CJI3_6400/CJI3_6400_20090701_20240331"
         / "deliverables/csv/CJI3_final_dataset.csv")
with open(REPO / "Data/CJI3/metadata/cji3_column_mapping.csv", encoding="utf-8-sig") as _fh:
    MAP = list(csv.DictReader(_fh))
#: `row_repair_reason` is varchar(48): the column carries a CODE; the per-row evidence (raw
#: lines, how each half was read, which columns were cleared) goes to the sidecar evidence file.
REPAIRED = "CJI3_TAB_SHIFT_REPAIRED_FROM_RAW"
UNRESOLVED = "CJI3_TAB_SHIFT_UNRESOLVED_CLEARED"
TECH_TO_PKG = {m["sap_technical_name"]: m for m in MAP if m["sap_technical_name"] not in ("", "-")}
DATE = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")


def pkg_value(tech: str, raw: str) -> str | None:
    """Package-format value of a raw cell, or None when the raw cell is not convertible."""
    m = TECH_TO_PKG[tech]
    t = m["postgres_type"]
    v = raw.strip(" ")
    if v == "":
        return ""
    if t == "date":
        d = DATE.match(v)
        return f"{d.group(3)}-{d.group(2)}-{d.group(1)}" if d else None
    if t.startswith(("numeric", "integer", "bigint", "smallint")):
        s = v.replace(",", "")
        if s.endswith("-"):
            s = "-" + s[:-1]
        try:
            return str(Decimal(s))
        except InvalidOperation:
            return None
    if tech == "TWAER":
        return "CNY" if v == "RMB" else v
    return v


def contested(requests: dict[tuple[str, str], set[int]], dom: Path) -> dict[tuple[str, str, int], set[str]]:
    """For each ambiguous half line: the columns on which the competing readings DISAGREE.

    Competitors = the value the rebuild stored (the in-place reading, or the in-place cut when the
    line is wider) plus every reading tied at the best misfit count. Remedy (b) clears exactly
    these columns: a column all competitors agree on is not in doubt and keeps its value.
    """
    rb._init(str(dom))
    out: dict[tuple[str, str, int], set[str]] = {}
    for (unit, h), lines in sorted(requests.items()):
        half = rb.RAW / f"CJI3_{unit}_{h}.txt"
        cols = rb.columns(half)
        n = len(cols)
        for cells, no, _c, raw in rb.data_lines(half):
            if no not in lines:
                continue
            stored = rb.resolve_half(cols, cells, raw)[2]
            scored = [(rb.misfits(cols, v), v) for _how, v in rb.readings(cols, raw)]
            best = min((m for m, _ in scored), default=None)
            comps = [stored] + [v for m, v in scored if m == best]
            if len(cells) <= n:
                comps.append(rb.finish(cols, raw + [""] * (n - len(raw))))
            out[(unit, h, no)] = {c for i, c in enumerate(cols)
                                  if c != rb.SPACER and len({v[i] for v in comps}) > 1}
    return out


def main(work: Path, out: Path) -> None:
    different = json.loads((work / "different_keys.json").read_text())
    detail = {}
    with open(work / "rebuilt_detail.jsonl", encoding="utf-8") as fh:
        for ln in fh:
            d = json.loads(ln)
            k = f"{d['unit']}|{d['line_key']}"
            unresolved = any(h["status"] in ("AMBIGUOUS", "REFUSED") for h in d["halves"])
            # EVERY ambiguous row is overlaid, also one that happens to equal the deliverable:
            # equal to an unproven reading is not proven (159 such rows in run 1).
            if k in different or unresolved:
                detail[k] = d
    missing = sorted(set(different) - set(detail))
    requests: dict[tuple[str, str], set[int]] = collections.defaultdict(set)
    for d in detail.values():
        for h in d["halves"]:
            if h["status"] in ("AMBIGUOUS", "REFUSED"):
                requests[(d["unit"], h["half"])].add(h["line"])
    doubt = contested(requests, work / "domains.json")
    stats = collections.Counter()
    rows_out = []
    evidence = []
    unconvertible = []
    with open(DELIV, encoding="utf-8-sig", newline="") as fh:
        rd = csv.reader(fh)
        header = next(rd)
        for n, r in enumerate(rd, 1):
            k = f"{r[0]}|{r[1]}"
            d = detail.get(k)
            if d is None:
                continue
            delivered = dict(zip(header[3:], r[3:], strict=True))
            rebuilt = d["values"]
            diff = [c for c in header[3:] if delivered[c] != rebuilt[c]]
            halves = "; ".join(
                f"half {h['half']} raw line {h['line']} {h['status']}"
                + (f" {h['how']}" if h["how"] else "") for h in d["halves"])
            status = max((h["status"] for h in d["halves"]),
                         key=["CLEAN", "CLEAN_RARE", "REPAIRED", "AMBIGUOUS", "REFUSED"].index)
            stats[f"ROWS:{status}:{'DIFFERENT' if k in different else 'SAME'}"] += 1
            if status == "REPAIRED":
                reason = REPAIRED
                evidence.append((str(n), d["line_key"], status, halves, ",".join(diff)))
                for c in diff:
                    if c not in TECH_TO_PKG:
                        stats[f"UNMAPPED:{c}"] += 1
                        continue
                    v = pkg_value(c, rebuilt[c])
                    if v is None:
                        unconvertible.append((n, c, rebuilt[c]))
                        continue
                    rows_out.append(("CJI3_final_dataset.csv", str(n),
                                     TECH_TO_PKG[c]["english_column_name"], v, reason))
                    stats[f"CELLS_REPAIRED:{c}"] += 1
                    if c == "TWAER":
                        rows_out.append(("CJI3_final_dataset.csv", str(n),
                                         "source_transaction_currency_code",
                                         rebuilt[c].strip(" "), reason))
            elif status in ("AMBIGUOUS", "REFUSED"):
                doubtful = set(diff)
                for h in d["halves"]:
                    doubtful |= doubt.get((d["unit"], h["half"], h["line"]), set())
                cleared = [c for c in header[3:] if c in doubtful and c in TECH_TO_PKG]
                reason = UNRESOLVED
                evidence.append((str(n), d["line_key"], status, halves, ",".join(cleared)))
                for c in cleared:
                    rows_out.append(("CJI3_final_dataset.csv", str(n),
                                     TECH_TO_PKG[c]["english_column_name"], "", reason))
                    stats[f"CELLS_CLEARED:{c}"] += 1
                    if c == "TWAER":
                        # The raw code goes with the reporting code: clearing one keeps neither.
                        rows_out.append(("CJI3_final_dataset.csv", str(n),
                                         "source_transaction_currency_code", "", reason))
                if not cleared:
                    stats["AMBIGUOUS_WITH_NOTHING_CONTESTED"] += 1
            else:
                stats[f"CLEAN_BUT_DIFFERENT:{status}"] += 1
    with open(out, "w", encoding="utf-8", newline="") as fo:
        w = csv.writer(fo, lineterminator="\n")
        w.writerow(("source_file", "source_row_no", "column", "value", "reason"))
        w.writerows(rows_out)
    with open(out.with_name(out.stem + "_evidence.csv"), "w", encoding="utf-8", newline="") as fo:
        w = csv.writer(fo, lineterminator="\n")
        w.writerow(("source_row_no", "belnr_buzei", "status", "raw_halves", "columns"))
        w.writerows(evidence)
    print(json.dumps({"different_keys": len(different), "detail_missing": len(missing),
                      "detail_missing_examples": missing[:10],
                      "unconvertible": unconvertible[:20], "unconvertible_count": len(unconvertible),
                      "overlay_cells": len(rows_out), **dict(sorted(stats.items()))}, indent=1))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
