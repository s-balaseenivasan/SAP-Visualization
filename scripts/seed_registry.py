"""Seed APPROVED business concepts from owner-prescribed names + dictionary.

Writes ONLY to a disposable database. Refuses a protected target.
Concepts seeded as APPROVED are those with an explicit owner approval
reference (ADR-048 / ADR-049); everything else is left for the matcher.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.db.migration_safety import PROTECTED_DATABASES  # noqa: E402

PSQL = r"C:\Program Files\PostgreSQL\18\bin\psql.exe"
HOST, SUPER = "127.0.0.1", "postgres"

# (canonical_name, display_label, definition, domain, type, aggregation,
#  verified SAP fields, approval_ref)
# Only concepts whose naming the owner approved explicitly, or whose SAP
# field identity is measured beyond doubt (single unambiguous field).
CONCEPTS = [
    ("company_code", "Company code",
     "The SAP company code; the authorisation boundary. Never the plant.",
     "code", "char(4)", "never_aggregate", ["BUKRS", "RBUKRS"], "ADR-049"),
    ("vendor_code", "Vendor",
     "The vendor (supplier) account number. Stored unpadded at source.",
     "identifier", "varchar", "never_aggregate", [], "ADR-049"),
    ("cost_center", "Cost center",
     "The CO cost centre to which the posting is assigned.",
     "code", "varchar", "never_aggregate", ["KOSTL"], "ADR-049"),
    ("plant_code", "Plant",
     "The plant. A selection filter only - NOT the authorisation boundary.",
     "code", "char(4)", "never_aggregate", ["WERKS"], "ADR-049"),
    ("posting_date", "Posting date",
     "Date the document posts to the ledger; drives fiscal period and "
     "partitioning. Timezone-independent business date.",
     "business_date", "date", "never_aggregate", ["BUDAT"], "ADR-049"),
    ("document_date", "Document date",
     "The date appearing on the source document itself.",
     "business_date", "date", "never_aggregate", ["BLDAT"], "ADR-048"),
    ("purchase_order_date", "Purchase order date",
     "Date the purchase order was raised. A DISTINCT concept from "
     "posting_date and document_date; never merged with them.",
     "business_date", "date", "never_aggregate", [], "ADR-049-Q27"),
    ("fiscal_year", "Fiscal year",
     "SAP fiscal year. Variant-aware: calendar through FY2016, FY2017 is a "
     "9-month stub, Oct-Sep from FY2018 for company 6400.",
     "fiscal_year", "smallint", "never_aggregate", ["GJAHR", "RYEAR"], "ADR-048"),
]

DDL = """
INSERT INTO sap_config.business_column
  (canonical_name, display_label, business_definition, semantic_domain,
   native_data_type, aggregation_policy, approval_status, approval_reference,
   updated_by)
VALUES ({name}, {label}, {defn}, {domain}::sap_config.semantic_domain,
        {dtype}, {agg}::sap_config.aggregation_policy,
        'APPROVED', {ref}, 'seed_registry.py')
ON CONFLICT DO NOTHING;
"""


def q(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def main() -> int:
    if len(sys.argv) < 2:
        print("REFUSING: name the target database explicitly - there is no default (the old default, sap_provision_test, was dropped 2026-12-09)", file=sys.stderr)
        return 2
    db = sys.argv[1]
    if db in PROTECTED_DATABASES:
        print(f"REFUSING: {db} is protected", file=sys.stderr)
        return 2
    stmts = []
    for name, label, defn, domain, dtype, agg, fields, ref in CONCEPTS:
        stmts.append(DDL.format(name=q(name), label=q(label), defn=q(defn),
                                domain=q(domain), dtype=q(dtype), agg=q(agg),
                                ref=q(ref)))
    sql = "BEGIN;\n" + "\n".join(stmts) + "\nCOMMIT;"
    out = subprocess.run([PSQL, "-h", HOST, "-U", SUPER, "-d", db,
                          "-v", "ON_ERROR_STOP=1", "-c", sql],
                         capture_output=True, text=True, timeout=180)
    if out.returncode != 0:
        print(out.stderr.strip()[:1200], file=sys.stderr)
        return 1
    print(f"seeded {len(CONCEPTS)} APPROVED business concepts into {db}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
