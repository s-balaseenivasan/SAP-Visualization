"""Draft English names for ME2M's EKKO / EKPO / EKET table extracts, for OWNER REVIEW (Q17).

Read-only. Nothing here is an approval; the output is a proposal file. For every package column
that carries a SAP table field it records, in order of authority:

1. APPROVED_REUSE - the name the owner already approved for the SAME SAP field in a purchasing
   dataset (ME2K_6400 `column_map`, ME2N `ME2N_POSITION_NAMES`), so one field keeps one name.
2. APPROVED_OTHER - the name approved for the same field in another module (KSB1 / MB51 / COOIS
   migrations). Lower authority: a field name shared across SAP tables is not proof of one
   business meaning, so these are flagged for a look.
3. PACKAGE_LIST - the package's own English name for one of the 68 ME2M list columns.
4. PROPOSED - no approved name exists; `sap_label` (SAP's own heading, harvested from every
   `column_names.csv` / `Columns.xlsx` in the archive) is the evidence, when the archive has one.

It also measures, over the FULL population, how many rows populate each column, because a
column empty in every row needs a name but no business ruling.

Usage: python scripts/me2m_name_proposal.py <out.csv>
"""
from __future__ import annotations

import csv
import re
import sys
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

import openpyxl

csv.field_size_limit(1 << 30)
REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "Data"
PKG = DATA / "ME2M"
sys.path.insert(0, str(REPO / "backend"))


def bare(tech: str) -> str:
    return tech.split("-", 1)[1] if re.match(r"^(EKKO|EKPO|EKET)-", tech) else tech


def harvest_labels() -> dict[str, Counter[str]]:
    labels: dict[str, Counter[str]] = defaultdict(Counter)
    for f in DATA.glob("*/**/column_names.csv"):
        for r in csv.DictReader(open(f, encoding="utf-8-sig", newline="")):
            t = bare(r.get("Technical name") or "")
            for k in ("Long text", "Heading"):
                v = (r.get(k) or "").strip()
                if t and v and not re.match(r"^(EKKO|EKPO|EKET)-", v) and v != t:
                    labels[t][v] += 1
    for f in DATA.glob("*/Columns.xlsx"):
        try:
            ws = openpyxl.load_workbook(f, read_only=True).worksheets[0]
        except Exception as exc:  # noqa: BLE001 - reported, never silently skipped
            print(f"label harvest: cannot read {f}: {exc!r}", file=sys.stderr)
            continue
        rows = ws.iter_rows(values_only=True)
        head = [str(h or "") for h in next(rows)]
        if "Heading" not in head or "SAP field" not in head:
            continue
        hi, ti = head.index("Heading"), head.index("SAP field")
        for r in rows:
            if r[ti] and r[hi]:
                labels[bare(str(r[ti]))][str(r[hi]).strip()] += 1
    return labels


def harvest_approved() -> tuple[dict[str, str], dict[str, set[str]]]:
    from app.datasets.me2n_sources import POSITION_MAP
    from app.datasets.purchasing_sources import ME2K_6400

    purch: dict[str, str] = {}
    src = (REPO / "backend/app/datasets/me2n_sources.py").read_text(encoding="utf-8")
    for pos, name, tech in re.findall(r'^\s+(\d+): "(\w+)",\s*#\s*([A-Z][A-Z0-9_]+)', src, re.M):
        assert POSITION_MAP[int(pos)] == name
        purch.setdefault(tech, name)
    ws = openpyxl.load_workbook(DATA / "ME2K_6400/Columns.xlsx", read_only=True).worksheets[0]
    heading_tech = {str(r[1]).strip(): str(r[2]) for r in ws.iter_rows(min_row=2, values_only=True)
                    if r[1] and r[2]}
    for heading, name in ME2K_6400.column_map.items():
        m = re.search(r"\(([A-Z][A-Z0-9_]+)\)$", heading)
        tech = m.group(1) if m else heading_tech.get(heading)
        if tech:
            purch.setdefault(bare(tech), name)
    other: dict[str, set[str]] = defaultdict(set)
    for mig in ("0050_ksb1_controlling_fact_table.py", "0052_mb51_material_document_fact_table.py",
                "0055_coois_production_order_fact_table.py"):
        text = (REPO / "backend/alembic/versions" / mig).read_text(encoding="utf-8")
        for name, tech in re.findall(r"^\s{4}(\w+)\s+[^\n]*?--\s*([A-Z][A-Z0-9_]+)\s*$", text, re.M):
            other[tech].add(name)
    return purch, other


def populate(path: str) -> tuple[str, int, Counter[str]]:
    filled: Counter[str] = Counter()
    rows = 0
    with open(path, encoding="utf-8", newline="") as fh:
        rd = csv.reader(fh)
        hdr = next(rd)
        for row in rd:
            rows += 1
            for n, v in zip(hdr, row):
                if v.strip():
                    filled[n] += 1
    return path, rows, filled


def main() -> None:
    mapping = list(csv.DictReader(open(PKG / "metadata/me2m_column_mapping.csv",
                                       encoding="utf-8-sig", newline="")))
    labels = harvest_labels()
    purch, other = harvest_approved()
    files = sorted(str(p) for p in (PKG / "data").rglob("*.csv"))
    pop: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)  # (kind, company) -> filled
    rows: Counter[tuple[str, str]] = Counter()
    with Pool(12) as pool:
        for path, n, filled in pool.imap_unordered(populate, files):
            p = Path(path)
            kind = "eket" if "schedule_lines" in p.name else "item"
            company = p.parent.name
            rows[(kind, company)] += n
            pop[(kind, company)].update(filled)

    out = []
    for r in mapping:
        origin = r["source_origin"]
        sap_table = ("EKKO" if origin.startswith("EKKO") else "EKPO" if origin.startswith("EKPO")
                     else "EKET" if origin.startswith("EKET") else "ME2M_LIST"
                     if origin.startswith("ME2M") else "LINEAGE")
        tech = bare(r["sap_technical_name"]) if r["sap_technical_name"] not in ("", "-") else ""
        kind = "eket" if r["table_name"].endswith("schedule_line") else "item"
        name = r["english_column_name"]
        if sap_table == "LINEAGE":
            basis, proposed = "LINEAGE", name
        elif sap_table == "ME2M_LIST":
            basis, proposed = ("APPROVED_REUSE", purch[tech]) if tech in purch else (
                "PACKAGE_LIST", name)
        elif tech in purch:
            basis, proposed = "APPROVED_REUSE", purch[tech]
        elif tech in other and len(other[tech]) == 1:
            basis, proposed = "APPROVED_OTHER", next(iter(other[tech]))
        else:
            basis, proposed = "PROPOSED", ""
        label = "; ".join(v for v, _ in labels.get(tech, Counter()).most_common(2))
        out.append({
            "package_table": r["table_name"], "sap_table": sap_table, "sap_field": tech,
            "package_name": name, "proposed_name": proposed, "basis": basis, "sap_label": label,
            "postgres_type": r["postgres_type"],
            "filled_6400": pop[(kind, "6400")][name], "rows_6400": rows[(kind, "6400")],
            "filled_1885": pop[(kind, "1885")][name], "rows_1885": rows[(kind, "1885")],
        })
    with open(sys.argv[1], "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)
    print(Counter((o["sap_table"], o["basis"]) for o in out))
    print("rows", dict(rows))


if __name__ == "__main__":
    main()
