"""Re-score every AMBIGUOUS/REFUSED CJI3_6400 half line from the raw SAP lists (read-only).

For each line it records the competing readings the overlay builder used:
  * `stored`  - the rebuild's fallback: the in-place reading, or for a line WIDER than its
                heading the in-place CUT (raw truncated to the heading width, dropping cells);
  * `tied`    - every reading tied at the best misfit count (`cji3_raw_rebuild.readings`);
  * `inplace` - the in-place reading, only for a line no wider than its heading.

Output (JSON lines): unit, half, line, wider, n_tied, and per column the set of values each
group gives, so the caller can see which columns are contested ONLY because of the cut.

Usage: python scripts/cji3_ambiguous_rescore.py <work_dir_with_rebuilt_detail> <out.jsonl>
"""
from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cji3_raw_rebuild as rb  # noqa: E402


def main(work: Path, out: Path) -> None:
    requests: dict[tuple[str, str], dict[int, str]] = collections.defaultdict(dict)
    with open(work / "rebuilt_detail.jsonl", encoding="utf-8") as fh:
        for ln in fh:
            d = json.loads(ln)
            for h in d["halves"]:
                if h["status"] in ("AMBIGUOUS", "REFUSED"):
                    requests[(d["unit"], h["half"])][h["line"]] = d["line_key"]
    rb._init(str(work / "domains.json"))
    with open(out, "w", encoding="utf-8") as fo:
        for (unit, h), lines in sorted(requests.items()):
            half = rb.RAW / f"CJI3_{unit}_{h}.txt"
            cols = rb.columns(half)
            n = len(cols)
            for cells, no, _c, raw in rb.data_lines(half):
                if no not in lines:
                    continue
                status, how, stored = rb.resolve_half(cols, cells, raw)
                scored = [(rb.misfits(cols, v), v) for _how, v in rb.readings(cols, raw)]
                best = min((m for m, _ in scored), default=None)
                tied = [v for m, v in scored if m == best]
                wider = len(cells) > n
                inplace = None if wider else rb.finish(cols, raw + [""] * (n - len(raw)))
                rec = {"unit": unit, "half": h, "line": no, "line_key": lines[no],
                       "status": status, "wider": wider, "n_tied": len(tied), "best": best,
                       "cols": {}}
                for i, c in enumerate(cols):
                    if c == rb.SPACER:
                        continue
                    rec["cols"][c] = {"stored": stored[i],
                                      "tied": sorted({v[i] for v in tied}),
                                      "inplace": None if inplace is None else inplace[i]}
                fo.write(json.dumps(rec, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
