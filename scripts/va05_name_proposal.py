"""Draft English column names for the VA05 report list, for OWNER REVIEW (Q17).

Read-only. Nothing here is an approval; the output is a proposal file. Owner
2026-12-09: VA05 is imported "report list first" (`va05_schedule_line`, VA05's own
list; header / item / ZAGT tables and attachments are later steps), and names are
"propose, then approve". Same method as `mkvz_name_proposal.py`.

For every package column carrying a SAP field it records, in order of authority:

1. APPROVED_REGISTRY - the concept in `app.columns.registry_seed` whose expected
   SAP fields include this one (e.g. LIFNR -> vendor_code, owner-prescribed).
2. APPROVED_REUSE - the name already used for the SAME SAP field by a built
   T-Code table (`app/datasets/*.py`, `alembic/versions/*.py`), so one field
   keeps one name. Several different names are listed, never resolved silently:
   the same SAP field can mean different things in different T-Codes (WAERS is
   local currency in MB51, document currency in FBL).
3. PACKAGE - the package's own English name; no approved name exists.

Package bookkeeping columns (`id`, `source_file_name`, `source_row_number`,
`created_at`) and the Q19 column `source_currency_code` carry no SAP field and
are listed as PACKAGE_EVIDENCE.

Every count is measured over the FULL file, not taken from the package's
metadata, and compared with it.

Usage: python scripts/va05_name_proposal.py <out.csv>
"""
from __future__ import annotations

import ast
import csv
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PKG = REPO / "Data" / "VA05"
BACKEND = REPO / "backend"
sys.path.insert(0, str(BACKEND))

from app.columns import registry_seed  # noqa: E402

TABLES = ("va05_schedule_line",)
EVIDENCE = {"id", "created_at", "source_document_currency_code"}
SNAKE = re.compile(r"^[a-z][a-z0-9_]*$")
SAP = re.compile(r"^[A-Z][A-Z0-9_/]{1,29}$")


def registry_names() -> dict[str, list[str]]:
    """SAP field -> approved registry concept names."""
    by_id = {
        value: name.lower()
        for name, value in vars(registry_seed).items()
        if name.isupper() and isinstance(value, int) and not isinstance(value, bool)
    }
    out: dict[str, list[str]] = defaultdict(list)
    for concept, fields in registry_seed.EXPECTED_SAP_FIELDS.items():
        name = by_id.get(concept)
        if name:
            for field in fields:
                out[field].append(name)
    return out


def reuse_names() -> dict[str, Counter[str]]:
    """SAP field -> Counter of (name, file) from tuples of string literals
    whose first element is a snake_case column name."""
    out: dict[str, Counter[str]] = defaultdict(Counter)
    files = list((BACKEND / "app" / "datasets").glob("*.py")) + list(
        (BACKEND / "alembic" / "versions").glob("*.py")
    )
    for path in files:
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError as exc:
            print(f"cannot parse {path}: {exc}", file=sys.stderr)
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Tuple) or len(node.elts) < 3:
                continue
            strings = [e.value for e in node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
            if len(strings) < 2 or not SNAKE.match(strings[0]):
                continue
            for value in strings[1:]:
                if SAP.match(value):
                    out[value][f"{strings[0]} ({path.stem})"] += 1
    return out


def measure(table: str) -> tuple[int, Counter[str], Counter[str]]:
    filled: Counter[str] = Counter()
    longest: Counter[str] = Counter()
    rows = 0
    with open(PKG / "data" / f"{table}.csv", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            rows += 1
            for key, value in row.items():
                if value is not None and value.strip() != "":
                    filled[key] += 1
                    longest[key] = max(longest[key], len(value))
    return rows, filled, longest


def main(out_path: str) -> None:
    registry = registry_names()
    reuse = reuse_names()
    meta = [
        r
        for r in csv.DictReader(open(PKG / "schema" / "va05_column_catalog.csv", encoding="utf-8-sig", newline=""))
        if r["table_name"] in TABLES
    ]
    measured = {t: measure(t) for t in TABLES}
    fields = [
        "table", "ordinal", "package_name", "sap_field", "sap_heading", "postgres_type",
        "filled", "rows", "max_length", "proposed_name", "basis", "other_approved_names",
    ]
    with open(out_path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for ordinal, r in enumerate(meta, start=1):
            table, name = r["table_name"], r["column_name"]
            field = r["sap_field"].strip()
            if field in {"SURROGATE_ID", "AUDIT_TS", "SRC_WAERK"}:
                field = ""
            rows, filled, longest = measured[table]
            others: list[str] = []
            if name in EVIDENCE or not field:
                proposed, basis = name, "PACKAGE_EVIDENCE"
            elif registry.get(field):
                proposed, basis = registry[field][0], "APPROVED_REGISTRY"
                others = sorted(set(registry[field][1:]))
            elif reuse.get(field):
                names = Counter()
                for key, count in reuse[field].items():
                    names[key.split(" (", 1)[0]] += count
                proposed, basis = names.most_common(1)[0][0], "APPROVED_REUSE"
                others = sorted(k for k in reuse[field] if not k.startswith(f"{proposed} ("))
                if len(names) > 1:
                    basis = "APPROVED_REUSE_CONFLICT"
            else:
                proposed, basis = name, "PACKAGE"
            writer.writerow({
                "table": table, "ordinal": ordinal, "package_name": name,
                "sap_field": field, "sap_heading": r["description"], "postgres_type": r["sql_type"],
                "filled": filled[name], "rows": rows, "max_length": longest[name],
                "proposed_name": proposed, "basis": basis,
                "other_approved_names": "; ".join(others),
            })
    for table, (rows, _f, _l) in measured.items():
        print(f"{table}: {rows} rows measured")


if __name__ == "__main__":
    main(sys.argv[1])
