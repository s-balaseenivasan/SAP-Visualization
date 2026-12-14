"""CJI3_6400: rebuild every line item from the RAW SAP list halves, and repair the TAB shift (holds CJI3-5).

Owner decision 2026-12-08: remedy (a). Read-only over `Data/`; writes only to the output directory.

WHY: SAP's purchase-order text (EBTXT, and possibly other *TXT fields) contains literal TABs. In a
'Text with tabs' list export each such TAB opens a new cell, so every later cell of that half
moves right. The extractor merged 12,392 of them back (keeping the TAB inside the text) but left
11,239 shifted, e.g. company code `0` where SAP printed `6400` one cell further right.

HOW (per half, anchored on that file's OWN column list from its `.meta.tsv`):
* A data line is `\t\t` + one cell per column. SAP trims trailing EMPTY cells, so a line may be
  shorter than its column list; a line WIDER than it certainly carries TABs inside a text.
* Pass `learn`: per column, the value SHAPES (digits/letters/punctuation pattern) seen on lines of
  exactly the expected width. A shape is a valid domain member when it is common (threshold
  below), so the ~0.1% shifted lines cannot teach a fragment as a domain value.
* Pass `resolve`: a line is CLEAN if its positional reading puts a valid shape in every non-text
  column. Otherwise every reading "text column j absorbed e extra cells (joined by TAB, as the
  extractor did for the 12,392 it repaired)" is tried, and the line is REPAIRED only if exactly ONE
  reading is valid. Zero or several valid readings -> REFUSED (falls back to remedy (b)).
  No row is ever dropped; a refused row keeps its positional values and is listed.
* Pass `compare`: the rebuilt rows are hashed in the deliverable's column order and compared, row by
  row, with `deliverables/csv/CJI3_final_dataset.csv`, which keeps SAP's own formatting. CLEAN rows
  must be IDENTICAL; every difference is reported by status.

Usage:
  python scripts/cji3_raw_rebuild.py learn   <outdir>
  python scripts/cji3_raw_rebuild.py resolve <outdir>
  python scripts/cji3_raw_rebuild.py deliv   <outdir>
  python scripts/cji3_raw_rebuild.py compare <outdir>
"""
from __future__ import annotations

import collections
import csv
import hashlib
import json
import zlib

GNU_SORT = r"C:\Program Files\Git\usr\bin\sort.exe"
#: The raw lists are Windows-1252, NOT latin-1. Measured 2026-12-08: read as latin-1, `”` and `–`
#: became C1 control characters in 2,435 cells of 2,269 sampled rows. All 516 halves were scanned
#: for the five bytes cp1252 leaves undefined (0x81 0x8D 0x8F 0x90 0x9D): 0 occurrences, so a
#: STRICT cp1252 decode cannot fail. The extractor's `Read-SapText` falls back to 1252 too.
ENCODING = "cp1252"
import re
import subprocess
import sys
from multiprocessing import Pool
from pathlib import Path
from typing import Final

RUN = (Path(__file__).resolve().parent.parent
       / "Data/CJI3_6400/CJI3_6400/CJI3_6400_20090701_20240331")
RAW = RUN / "raw"
DELIV = RUN / "deliverables/csv/CJI3_final_dataset.csv"
DATE = re.compile(r"\d\d\.\d\d\.\d{4}")
MIN_SHAPE = 20          # a shape seen fewer times than this on full-width lines is not a domain value
MIN_SHARE = 0.0005      # ...nor one under 0.05% of the column. Measured 2026-12-08: an absolute count
                        # alone admitted 200+ EBTXT fragment shapes into BELTP ('a a a a' x1,480),
                        # because shifted lines that SAP also trimmed are EXACTLY the expected width.
WORKERS = 4             # memory on this host is tight (measured 1.5 GiB free)
MAX_EXTRA = 8

csv.field_size_limit(1 << 26)


def is_text(col: str) -> bool:
    return col.endswith("TXT")


def shape(v: str) -> str:
    # Digit runs keep their EXACT length: collapsing 4+ digits to one symbol let an 8-digit
    # purchase order number pass as a 5-digit item number (measured 2026-12-08).
    s = re.sub(r"[A-Za-z]+", "a", v)
    s = re.sub(r"\d", "9", s)
    return s[:24]


SPACER = "_SPACER"


def columns(half: Path) -> list[str]:
    """The half's columns ALIGNED TO ITS OWN HEADING LINE. The `.meta.tsv` lists the SAP fields;
    the delivered heading is the authority on positions. Measured 2026-12-08: some headings carry
    a BLANK-headed cell (e.g. after `Name` in g009 2012 A), so the meta list alone puts every later
    field one cell early. A blank heading becomes a SPACER column whose value must be empty and
    which is never output."""
    text = Path(str(half) + ".meta.tsv").read_bytes().decode("utf-16")
    meta = [ln.split("\t")[1] for ln in text.splitlines() if ln.startswith("col\t")]
    heading = None
    with open(half, encoding=ENCODING, newline="") as fh:
        for raw in fh:
            if raw.startswith("\t\t"):
                cells = [c.strip() for c in raw.rstrip("\r\n").split("\t")[2:]]
                if cells and cells[0] and not DATE.fullmatch(cells[0]):
                    heading = cells
                    break
    if heading is None:
        return meta
    while heading and not heading[-1]:
        heading.pop()
    named = [h for h in heading if h]
    if len(named) != len(meta):
        raise SystemExit(f"{half.name}: heading names {len(named)} columns, meta {len(meta)}")
    it = iter(meta)
    return [next(it) if h else SPACER for h in heading]


def units() -> list[str]:
    a = {p.name[:-6] for p in RAW.glob("CJI3_*_A.txt")}
    b = {p.name[:-6] for p in RAW.glob("CJI3_*_B.txt")}
    if a != b:
        raise SystemExit(f"halves do not pair: {sorted(a ^ b)}")
    return sorted(a)


def data_lines(half: Path):
    """Yield (cells, raw_line_no, continuation_count, raw_cells). `cells` are trimmed (for keys and
    shapes); `raw_cells` are untouched, because a text split by a TAB is rejoined from its RAW
    pieces: the deliverable keeps a space next to the TAB (`G145 \\tGP552894`, 1,197 rows
    measured 2026-12-08). Continuations are reported, never guessed."""
    pending = None   # [raw text, line no, continuation count]

    def emit(p):
        raw_cells = p[0].split("\t")[2:]
        return [c.strip() for c in raw_cells], p[1], p[2], raw_cells

    with open(half, encoding=ENCODING, newline="") as fh:
        for no, raw in enumerate(fh, 1):
            line = raw.rstrip("\r\n")
            if line.startswith("\t\t"):
                if pending:
                    yield emit(pending)
                    pending = None
                cells = line.split("\t")[2:]
                if (len(cells) > 8 and cells[8].strip()
                        and (cells[0].strip() == "" or DATE.fullmatch(cells[0].strip()))):
                    pending = [line, no, 0]
            elif pending and line.strip():
                # A line break inside a field: the REST of the row continues on this line, so it is
                # rejoined and re-split. The break is kept as "\n" and counted, never silently lost.
                pending[0] += "\n" + line
                pending[2] += 1
            elif pending:
                yield emit(pending)
                pending = None
    if pending:
        yield emit(pending)


# ---------------------------------------------------------------------------- learn
def learn_one(unit: str):
    out: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    widths = collections.Counter()
    for h in "AB":
        half = RAW / f"{unit}_{h}.txt"
        cols = columns(half)
        for cells, _no, _c, _raw in data_lines(half):
            d = len(cells) - len(cols)
            widths[(h, "wider" if d > 0 else "exact" if d == 0 else "shorter")] += 1
            if d == 0:
                for c, v in zip(cols, cells):
                    if not is_text(c) and c != SPACER:
                        out[c][shape(v)] += 1
    return out, widths


def learn(outdir: Path) -> None:
    total: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    widths = collections.Counter()
    with Pool(WORKERS) as pool:
        for o, w in pool.imap_unordered(learn_one, units()):
            for c, cnt in o.items():
                total[c].update(cnt)
            widths.update(w)
    domains = {c: {s: n for s, n in cnt.items() if n >= MIN_SHAPE} for c, cnt in total.items()}
    (outdir / "domains.json").write_text(json.dumps(
        {"min_shape": MIN_SHAPE, "domains": domains,
         "rare": {c: {s: n for s, n in cnt.items() if n < MIN_SHAPE} for c, cnt in total.items()}},
        indent=1, sort_keys=True))
    print("line widths vs column list:", dict(widths))


# ---------------------------------------------------------------------------- resolve
_DOM: dict[str, set[str]] = {}
_SPACE: Final = frozenset({""})   # a spacer cell holds nothing


def domains_from(dom_path: str) -> dict[str, set[str]]:
    d = json.loads(Path(dom_path).read_text())
    out = {}
    for c in set(d["domains"]) | set(d["rare"]):
        cnt = {**d["rare"].get(c, {}), **d["domains"].get(c, {})}
        total = sum(cnt.values())
        out[c] = {s for s, n in cnt.items() if n >= MIN_SHAPE and n / total >= MIN_SHARE}
    return out


def _init(dom_path: str) -> None:
    global _DOM
    _DOM = domains_from(dom_path)


def misfits(cols: list[str], vals: list[str]) -> int:
    """Number of non-text columns whose value shape is outside the column's domain."""
    return sum(1 for c, v in zip(cols, vals)
               if not is_text(c) and shape(v) not in (_SPACE if c == SPACER else _DOM.get(c, ())))


def finish(cols: list[str], raw_vals: list[str]) -> list[str]:
    """Turn one reading's RAW cells (one per column) into values.

    * A blank-headed column (SPACER) directly after a text column, or after a run of such spacers,
      holds that TEXT's overflow: SAP widens the heading with blank columns right after a field
      whose value contains a TAB (the extractor's own `rejoin_tab_overflow` docstring says so, and
      KE5Z showed the same padding). Its raw content is joined back into the text with a TAB.
      Measured 2026-12-08: `WindSim 9.0<TAB> Perpetual License`, whose overflow sat in such a
      spacer at EXACT line width, was read as a misfit and its text silently cut.
    * Every value is then trimmed at both ends (spaces and TABs), the deliverable's convention:
      `Needlenose 140<TAB>` is delivered `Needlenose 140` (953 rows measured).
    A spacer after a NON-text column keeps its content and must still be empty to fit.
    """
    out = list(raw_vals)
    anchor = None
    for i, c in enumerate(cols):
        if c == SPACER:
            if anchor is not None:
                out[anchor] = out[anchor] + "\t" + out[i]
                out[i] = ""
        else:
            anchor = i if is_text(c) else None
    return [v.strip() for v in out]


def readings(cols: list[str], raw: list[str]):
    """Every reading 'text column j absorbed e >= 1 extra RAW cells, rejoined with the TAB they
    were split on'. Trailing cells SAP trimmed are ''."""
    n = len(cols)
    for j, c in enumerate(cols):
        if not is_text(c) or j >= len(raw):
            continue
        for e in range(max(1, len(raw) - n), MAX_EXTRA + 1):
            if j + e >= len(raw):
                break
            vals = raw[:j] + ["\t".join(raw[j:j + e + 1])] + raw[j + e + 1:]
            if len(vals) > n:
                continue
            yield (c, e), finish(cols, vals + [""] * (n - len(vals)))


RANK = {"CLEAN": 0, "CLEAN_RARE": 1, "REPAIRED": 2, "AMBIGUOUS": 3, "REFUSED": 4}
MARGIN = 2   # a repair must beat the positional reading by at least this many misfit columns
MAX_FIT = 1  # ...and leave at most this many misfits (a legitimately rare value)


def resolve_half(cols: list[str], cells: list[str], raw: list[str]):
    """SCORE readings, never pass/fail: a legitimate row read in place has 0-1 misfits (a rare but
    real value); a shifted row read in place has many, because every later value has moved.
    `cells` (trimmed) only decides the line's width; every value comes from `raw` via `finish`."""
    n = len(cols)
    e0 = None
    if len(cells) <= n:
        vals0 = finish(cols, raw + [""] * (n - len(raw)))
        e0 = misfits(cols, vals0)
        if e0 == 0:
            return "CLEAN", None, vals0
    scored: dict[tuple, tuple[int, tuple]] = {}
    for how, vals in readings(cols, raw):
        k = tuple(vals)
        if k not in scored:
            scored[k] = (misfits(cols, vals), how)
    best = min((m for m, _ in scored.values()), default=None)
    # PARSIMONY: among the best-fitting readings keep those absorbing the FEWEST cells. A reading
    # that swallows codes into a text field can also fit, because later columns accept ''.
    least = min((h[1] for m, h in scored.values() if m == best), default=None)
    winners = [(k, h) for k, (m, h) in scored.items() if m == best and h[1] == least]
    if len(winners) == 1 and best <= MAX_FIT and (e0 is None or e0 - best >= MARGIN):
        k, how = winners[0]
        return "REPAIRED", {"how": how, "misfits": best, "positional_misfits": e0}, list(k)
    if e0 is not None and (best is None or best >= e0):
        # No shifted reading fits better than reading the line in place: its odd values are RARE
        # but real (measured: amounts over 99 million, WBS codes containing a space). Kept as
        # read, and proven by the cell-for-cell comparison with the deliverable.
        return "CLEAN_RARE", {"misfits": e0}, vals0
    fallback = vals0 if e0 is not None else finish(cols, raw[:n])
    return ("AMBIGUOUS" if len(winners) > 1 or e0 is not None else "REFUSED"), {
        "best": best, "positional_misfits": e0,
        "candidates": sorted(str(h) for _, h in winners)[:6]}, fallback


def resolve_one(args):
    """Resolve one unit. With `part = (k, n)` only the line keys whose crc32 % n == k are resolved,
    so one huge unit can be split across workers; every per-line and per-key statistic belongs to
    exactly one part, and `first` (half, line) restores the sequential row order when merged."""
    unit, dcols, *rest = args
    k_part, n_part = rest[0] if rest else (0, 1)
    rows: dict[tuple[str, str], dict] = {}
    stats = collections.Counter()
    for h in "AB":
        half = RAW / f"{unit}_{h}.txt"
        cols = columns(half)
        for cells, no, cont, raw in data_lines(half):
            key = (cells[8], cells[9])
            if n_part > 1 and zlib.crc32("\x1f".join(key).encode("utf-8")) % n_part != k_part:
                continue
            status, how, vals = resolve_half(cols, cells, raw)
            r = rows.setdefault(key, {"v": {}, "s": [], "lines": {}, "st": [],
                                      "first": ("AB".index(h), no)})
            r["st"].append(status)
            if h in r["lines"]:
                stats["DUPLICATE_KEY_IN_HALF"] += 1
            r["lines"][h] = no
            for c, v in zip(cols, vals):
                if c == SPACER:
                    continue
                if c in r["v"] and r["v"][c] != v:
                    stats["HALVES_DISAGREE"] += 1
                r["v"][c] = v
            stats[f"{h}:{status}"] += 1
            if cont:
                stats["LINE_BREAK_JOINED"] += 1
            if status not in ("CLEAN", "CLEAN_RARE") or cont:
                r["s"].append({"half": h, "status": status, "how": how, "line": no,
                               "width": len(cells), "columns": len(cols), "cont": cont})
    out = []
    for (belnr, buzei), r in rows.items():
        if set(r["lines"]) != {"A", "B"}:
            stats["UNPAIRED"] += 1
        vals = [r["v"].get(c, "") for c in dcols]
        hsh = hashlib.blake2b("\x1f".join(vals).encode("utf-8"), digest_size=10).hexdigest()
        worst = max(r["st"], key=RANK.__getitem__)
        lk = f"{belnr}/{buzei}"
        out.append((f"{unit[5:]}|{lk}", hsh, worst,
                    json.dumps({"unit": unit[5:], "line_key": lk, "halves": r["s"],
                                "values": dict(zip(dcols, vals))}, ensure_ascii=False)
                    if r["s"] else None, r["first"]))
    return unit, out, stats


def _write_unit(ud: Path, unit: str, out: list, st: collections.Counter) -> None:
    """Write one unit's files, each renamed into place only when complete (stats last)."""
    for ext in ("tsv", "jsonl"):
        tmp = ud / f"{unit}.{ext}.part"
        with open(tmp, "w", encoding="utf-8", newline="\n") as fo:
            for key, hsh, status, detail, _first in out:
                if ext == "tsv":
                    fo.write(f"{key}\t{hsh}\t{status}\n")
                elif detail:
                    fo.write(detail + "\n")
        tmp.replace(ud / f"{unit}.{ext}")
    st = collections.Counter(st)
    for _k, _h, status, _d, _f in out:
        st[f"ROW:{status}"] += 1
    tmp = ud / f"{unit}.stats.json.part"
    tmp.write_text(json.dumps(dict(st)), encoding="utf-8")
    tmp.replace(ud / f"{unit}.stats.json")


def resolve_unit(outdir: Path, unit: str, parts: int = WORKERS, check: bool = False) -> None:
    """One unit split across `parts` workers by key, merged back into the sequential order.
    With `check`, the merge is compared with the unit's existing (sequential) files instead of
    written: the proof that splitting changes nothing."""
    dcols = deliverable_columns()
    ud = outdir / "units"
    ud.mkdir(exist_ok=True)
    out: list = []
    st: collections.Counter = collections.Counter()
    with Pool(parts, _init, (str(outdir / "domains.json"),)) as pool:
        for _u, o, s in pool.imap_unordered(
                resolve_one, [(unit, dcols, (k, parts)) for k in range(parts)]):
            out.extend(o)
            st.update(s)
    out.sort(key=lambda x: x[4])
    if not check:
        _write_unit(ud, unit, out, st)
        print(f"done {unit} rows={len(out)} parts={parts}", flush=True)
        return
    tsv = "".join(f"{k}\t{h}\t{s}\n" for k, h, s, _d, _f in out)
    jsl = "".join(d + "\n" for _k, _h, _s, d, _f in out if d)
    full = collections.Counter(st)
    for _k, _h, s, _d, _f in out:
        full[f"ROW:{s}"] += 1
    stats = dict(full)
    print(json.dumps({
        "unit": unit, "rows": len(out),
        "tsv_identical": tsv == (ud / f"{unit}.tsv").read_text(encoding="utf-8"),
        "jsonl_identical": jsl == (ud / f"{unit}.jsonl").read_text(encoding="utf-8"),
        "stats_identical": stats == json.loads((ud / f"{unit}.stats.json").read_text(
            encoding="utf-8")),
    }))


def deliverable_columns() -> list[str]:
    with open(DELIV, encoding="utf-8-sig", newline="") as fh:
        return next(csv.reader(fh))[3:]


def resolve(outdir: Path) -> None:
    """Resumable: each unit goes to `units/<unit>.{tsv,jsonl,stats.json}`, renamed into place only
    when complete (stats last), so a killed run resumes at the first unfinished unit and every
    statistic (halves disagreeing, unpaired, duplicate keys) survives. Then concatenated."""
    dcols = deliverable_columns()
    ud = outdir / "units"
    ud.mkdir(exist_ok=True)
    todo = [u for u in units() if not (ud / f"{u}.stats.json").is_file()]
    print(f"units: {len(units())}, already complete: {len(units()) - len(todo)}", flush=True)
    with Pool(WORKERS, _init, (str(outdir / "domains.json"),)) as pool:
        for unit, out, st in pool.imap_unordered(resolve_one, [(u, dcols) for u in todo]):
            _write_unit(ud, unit, out, st)
            print(f"done {unit} rows={len(out)}", flush=True)
    stats = collections.Counter()
    with (open(outdir / "rebuilt.tsv", "w", encoding="utf-8", newline="\n") as fo,
          open(outdir / "rebuilt_detail.jsonl", "w", encoding="utf-8", newline="\n") as fd):
        for u in units():
            stats.update(json.loads((ud / f"{u}.stats.json").read_text(encoding="utf-8")))
            fo.write((ud / f"{u}.tsv").read_text(encoding="utf-8"))
            fd.write((ud / f"{u}.jsonl").read_text(encoding="utf-8"))
    print(json.dumps(dict(sorted(stats.items())), indent=1))


# ---------------------------------------------------------------------------- deliverable
def deliv(outdir: Path) -> None:
    n = 0
    with (open(DELIV, encoding="utf-8-sig", newline="") as fh,
          open(outdir / "deliverable.tsv", "w", encoding="utf-8", newline="\n") as fo):
        rd = csv.reader(fh)
        next(rd)
        for r in rd:
            hsh = hashlib.blake2b("\x1f".join(r[3:]).encode("utf-8"), digest_size=10).hexdigest()
            fo.write(f"{r[0]}|{r[1]}\t{hsh}\n")
            n += 1
    print("deliverable rows", n)


# ---------------------------------------------------------------------------- compare
def compare(outdir: Path) -> None:
    for name in ("rebuilt", "deliverable"):
        # GNU sort by full path: a process launched outside Git Bash resolves a bare `sort` to
        # Windows' own sort.exe, which rejects these options (measured 2026-12-08).
        subprocess.run([GNU_SORT, "-S", "300M", "-T", str(outdir), "-t", "\t", "-k1,1",
                        "-o", str(outdir / f"{name}.sorted"), str(outdir / f"{name}.tsv")],
                       check=True, env={"LC_ALL": "C", "PATH": "/usr/bin:/bin"})
    res = collections.Counter()
    diff_keys: dict[str, str] = {}
    with open(outdir / "rebuilt.sorted", encoding="utf-8") as a, \
         open(outdir / "deliverable.sorted", encoding="utf-8") as b:
        ra, rb = a.readline(), b.readline()
        while ra or rb:
            ka = ra.split("\t")[0] if ra else None
            kb = rb.split("\t")[0] if rb else None
            if ka is not None and (kb is None or ka < kb):
                res[f"ONLY_REBUILT:{ra.rstrip().split(chr(9))[2]}"] += 1
                ra = a.readline()
            elif kb is not None and (ka is None or kb < ka):
                res["ONLY_DELIVERABLE"] += 1
                rb = b.readline()
            else:
                _, ha, st = ra.rstrip("\n").split("\t")
                hb = rb.rstrip("\n").split("\t")[1]
                same = "SAME" if ha == hb else "DIFFERENT"
                res[f"{st}:{same}"] += 1
                if same == "DIFFERENT":
                    diff_keys[ka] = st
                ra, rb = a.readline(), b.readline()
    (outdir / "different_keys.json").write_text(json.dumps(diff_keys))
    print(json.dumps(dict(sorted(res.items())), indent=1))


if __name__ == "__main__":
    cmd, out = sys.argv[1], Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    if cmd in ("resolve_unit", "check_unit"):
        # python scripts/cji3_raw_rebuild.py resolve_unit <outdir> <unit> [parts]
        resolve_unit(out, sys.argv[3], int(sys.argv[4]) if len(sys.argv) > 4 else WORKERS,
                     check=cmd == "check_unit")
    else:
        {"learn": learn, "resolve": resolve, "deliv": deliv, "compare": compare}[cmd](out)
