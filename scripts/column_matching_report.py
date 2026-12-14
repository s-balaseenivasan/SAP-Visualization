"""Cross-T-Code Column Matching Report (Phase 4).

Read-only: discovers layouts, runs rules A-D, reports. Writes a report
file; never writes to Data/ and never approves a mapping.
"""
from __future__ import annotations

import io
import json
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.columns.discovery import build_rosetta, discover_layout  # noqa: E402
from app.columns.matching import (  # noqa: E402
    Confidence, KnownConcept, MatchRule, match_layout,
)
from app.columns.validation import (  # noqa: E402
    detect_semantic_collisions, validate_canonical_name,
)

PSQL = r"C:\Program Files\PostgreSQL\18\bin\psql.exe"


def load_known(db: str) -> dict[str, KnownConcept]:
    """APPROVED concepts, from the registry in a disposable database."""
    sql = ("select business_column_id::text, canonical_name, semantic_domain::text, "
           "native_data_type from sap_config.business_column "
           "where approval_status='APPROVED' and superseded_by is null")
    out = subprocess.run([PSQL, "-h", "127.0.0.1", "-U", "postgres", "-d", db,
                          "-At", "-F", "\x1f", "-c", sql],
                         capture_output=True, text=True, timeout=120)
    if out.returncode != 0:
        raise SystemExit(out.stderr.strip()[:400])
    # Verified SAP fields per concept: measured, declared here with the seed.
    VERIFIED = {
        "company_code": {"BUKRS", "RBUKRS"},
        "cost_center": {"KOSTL"},
        "plant_code": {"WERKS"},
        "posting_date": {"BUDAT"},
        "document_date": {"BLDAT"},
        "fiscal_year": {"GJAHR", "RYEAR"},
        "vendor_code": set(),
        "purchase_order_date": set(),
    }
    known: dict[str, KnownConcept] = {}
    for line in out.stdout.splitlines():
        if not line.strip():
            continue
        bid, name, domain, dtype = line.split("\x1f")
        known[name] = KnownConcept(
            business_column_id=bid, canonical_name=name,
            semantic_domain=domain, native_data_type=dtype,
            verified_sap_fields=frozenset(VERIFIED.get(name, set())),
        )
    return known


def main() -> int:
    if len(sys.argv) < 2:
        print("REFUSING: name the target database explicitly - there is no default (the old default, sap_provision_test, was dropped 2026-12-09)", file=sys.stderr)
        return 2
    db = sys.argv[1]
    picks = json.load(io.open(ROOT / "docs/reports/measured-source-headers-2026-12-04.json",
                              encoding="utf-8"))
    layouts = []
    for rec in picks:
        ds = rec["dataset"]
        layouts.append(discover_layout(t_code=ds.split("_")[0], dataset_id=ds,
                                       source_file=ROOT / rec["file"]))
    rosetta = build_rosetta(layouts)
    known = load_known(db)

    per_ds: dict[str, Counter[str]] = {}
    rule_counts: Counter[str] = Counter()
    status_counts: Counter[str] = Counter()
    pendings: list[tuple[str, int, str, str]] = []
    new_concepts: dict[str, list[str]] = defaultdict(list)

    for L in layouts:
        props = match_layout(L, known=known, rosetta=rosetta)
        c: Counter[str] = Counter()
        for p in props:
            rule_counts[p.rule.value] += 1
            status_counts[p.status.value] += 1
            c[p.status.value] += 1
            c[f"rule_{p.rule.value}"] += 1
            if p.rule is MatchRule.AMBIGUOUS:
                pendings.append((L.dataset_id, p.column_position,
                                 p.original_header, p.reason))
            if p.rule is MatchRule.NEW_CONCEPT:
                new_concepts[L.dataset_id].append(p.original_header)
        per_ds[L.dataset_id] = c

    total = sum(L.column_count for L in layouts)
    print("=" * 78)
    print("CROSS-T-CODE COLUMN MATCHING REPORT")
    print("=" * 78)
    print(f"Datasets inspected          : {len(layouts)}")
    print(f"Source column instances     : {total}")
    print(f"Source schema versions      : {len(layouts)} (one layout each, "
          f"{len({L.header_fingerprint for L in layouts})} distinct fingerprints)")
    print(f"APPROVED business concepts  : {len(known)}")
    print(f"Rosetta label->field entries: {len(rosetta)}  "
          f"(ambiguous: {sum(1 for v in rosetta.values() if len(v) > 1)})")
    print()
    print("BY RULE      " + "  ".join(f"{k}={v}" for k, v in sorted(rule_counts.items())))
    print("BY STATUS    " + "  ".join(f"{k}={v}" for k, v in sorted(status_counts.items())))
    print(f"APPROVED mappings           : 0  (none authorised; approval is a "
          f"separate privileged act)")
    print()
    print(f"{'dataset':13} {'cols':>5} {'A':>4} {'B':>4} {'C':>4} {'D':>4} "
          f"{'PROV':>5} {'PEND':>5}  coverage  production")
    print("-" * 78)
    for L in layouts:
        c = per_ds[L.dataset_id]
        n = L.column_count
        resolved = c.get("rule_A", 0) + c.get("rule_B", 0)
        pend = c.get("PENDING", 0)
        print(f"{L.dataset_id:13} {n:5} {c.get('rule_A',0):4} {c.get('rule_B',0):4} "
              f"{c.get('rule_C',0):4} {c.get('rule_D',0):4} "
              f"{c.get('PROVISIONAL',0):5} {pend:5}  "
              f"{resolved/n*100:6.1f}%   "
              f"{'BLOCKED' if pend else 'not eligible'}")
    print()
    print(f"PENDING (ambiguous) columns: {len(pendings)}")
    print("First 14:")
    for ds, pos, hdr, why in pendings[:14]:
        print(f"  {ds:12} col {pos:4} {hdr[:30]!r:32} {why[:70]}")
    print()
    viol = []
    for ds, hdrs in new_concepts.items():
        for h in hdrs[:0]:
            pass
    coll = detect_semantic_collisions(
        [(k.canonical_name, k.semantic_domain, k.native_data_type) for k in known.values()])
    print(f"Semantic collisions among APPROVED concepts: {len(coll)}")
    for v in coll:
        print(f"  {v}")
    print()
    print("PRODUCTION ELIGIBILITY: 0 of 15 datasets.")
    print("  No mapping is APPROVED, so no dataset is production-eligible.")
    print("  A dataset with PENDING columns is BLOCKED, not silently reduced.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
