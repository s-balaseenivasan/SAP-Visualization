# FBL1N@6400 — Mapping Readiness Report

**Date:** 2026-12-04 · **Dataset:** `FBL1N_6400` · **Company code:** 6400
**Records:** 1,392,252 · **Source columns:** 177

Per Decision 8, this identifies the **minimum verified mapping set** needed
for a correct first retrieval implementation, so independent development
does not wait on all 15 datasets.

---

## 1. Layout verification

| Check | Result |
|---|---|
| Delivered extract present | yes, 933 MB CSV |
| Delimiter | `,` (measured; an earlier pipe-delimiter assumption was wrong) |
| Column count — extract vs authoritative map | 177 vs 177 |
| Heading agreement at same position | **172 / 177 (97.2%)** |
| Verdict | **LABEL_RESOLVABLE**, not POSITION_VERIFIED |

Because 5 positions disagree, **positional transfer is not licensed** for
this dataset. Field names come from unique-heading resolution (166 columns)
and the delivered header itself. This is enforced by
`app/columns/layout_validation.py`, not left to convention.

## 2. Required mappings for a correct first retrieval

| Requirement | SAP field | Position | Rows populated | Classification | Status |
|---|---|---|---|---|---|
| Company-code authorization | `BUKRS` | 1 | 1,392,252 | MANDATORY | available |
| Accounting document identity | `BELNR` | 2 | 1,392,252 | MANDATORY | available |
| Accounting document identity | `GJAHR` | 15 | 1,392,252 | MANDATORY | available |
| Line-item identity | `BUZEI` | 122 | 1,392,252 | MANDATORY | available |
| Posting date | `BUDAT` | 11 | 1,392,252 | MANDATORY | available |
| Fiscal year | `GJAHR` | 15 | 1,392,252 | MANDATORY | available |
| Fiscal period | `MONAT` | 14 | 1,392,252 | MANDATORY | available |
| Financial amount (document currency) | `WRSHB` | 17 | 1,392,252 | MANDATORY | available |
| Financial amount (local currency) | `DMSHB` | 19 | 1,392,252 | MANDATORY | available |
| Currency code (document) | `WAERS` | 18 | 1,392,252 | MANDATORY | available |
| Currency code (local) | `HWAER` | 20 | 1,392,252 | MANDATORY | available |
| Financial reconciliation | `DMSHB` | 19 | 1,392,252 | MANDATORY | available |
| G/L account | `HKONT` | 3 | 1,392,252 | OPTIONAL (report column) | available |
| Document type | `BLART` | 6 | 1,392,252 | OPTIONAL (report column) | available |
| Document date | `BLDAT` | 9 | 1,392,252 | OPTIONAL (report column) | available |
| Vendor identity | `LIFNR` | 28 | 1,378,667 | MANDATORY — Q20 BLOCKED | **Q20 BLOCKED** |
| Source-system isolation | *provenance column* | n/a | n/a | MANDATORY | available (not a source column) |

### 2.1 Verdict

**16 of 17 requirements have fully populated columns** (1,392,252 of
1,392,252 rows). The single blocker is vendor identity.

Every mandatory mapping for company-code authorization, accounting document
identity, line-item identity, posting date, fiscal year, fiscal period,
amounts, currency codes and reconciliation is **available**. A correct first
retrieval is therefore implementable **without** Q20 — provided no vendor
column is exposed.

## 3. Minimum verified mapping set

The smallest set that supports a correct, authorised, reconcilable first
retrieval with keyset pagination:

| # | SAP field | Position | Role |
|---|---|---|---|
| 1 | `BUKRS` | 1 | Authorization boundary; also part of record identity |
| 2 | `BELNR` | 2 | Document identity |
| 3 | `GJAHR` | 15 | Document identity + fiscal year |
| 4 | `BUZEI` | 122 | Line-item identity |
| 5 | `BUDAT` | 11 | Posting date; date-range selection |
| 6 | `MONAT` | 14 | Posting period; fiscal selection |
| 7 | `DMSHB` | 19 | Reconciliation amount (local currency) |
| 8 | `HWAER` | 20 | Currency basis for `DMSHB` |
| 9 | `WRSHB` | 17 | Document-currency amount |
| 10 | `WAERS` | 18 | Currency basis for `WRSHB` |

Keyset sort key: `(BUKRS, BELNR, GJAHR, BUZEI)` — a composite key, so the
cursor must carry all four values. A partial cursor skips or repeats rows,
which is test-enforced.

## 4. Measured reconciliation evidence

Verified independently from the **source file**, not from the database:

| Measure | Value |
|---|---|
| Rows | **1,392,252** |
| Company codes present | `6400` only (1,392,252 rows) |
| Unparseable `DMSHB` values | **0** |
| Local currency codes (`HWAER`) | **`INR` only** |
| `sum(DMSHB)` | **−1,091,062,891.25** |
| Document currency codes (`WAERS`) | **15 distinct** |

The source-file total matches the protected `sap_bench` figure exactly.

**Why the currency basis matters here:** `DMSHB` has a *single* local
currency (`INR`), so one aggregate is legitimate. `WRSHB` spans **15**
document currencies — including both `RMB` (479 rows) and `CNY` (460) —
so a single `WRSHB` aggregate would be meaningless without a per-currency
breakdown. This is exactly the distinction that made the earlier
`wrshb`/`dmshb` comparison wrong.

## 5. What a first retrieval may NOT claim

- It **cannot** be described as a complete SAP FBL1N report: vendor
  identity is blocked by Q20, and 49 of 177 columns are always empty.
- It **cannot** use fiscal period selection until FBL1N's fiscal semantics
  are profiled (R-48 gates 6 of 8 datasets; period filtering stays off).
- It **cannot** expose the **vendor pair** (`LIFNR` p028 / `U_LIFNR` p084),
  the only Q20 pair still unresolved.
- The other four former Q20 columns are **resolved as to identity**
  (2026-12-05, `docs/reports/fbl1n-column-evidence.md`) but still **cannot**
  be exposed, because their proposed names (`clearing_status`,
  `entered_by_user_id`) are **not yet owner-approved**. `U_SNAME` and both
  `*_AUGP` columns are in any case empty in all 1,392,252 rows.
- It **cannot** import real historical records without separate
  authorization.

## 6. Gating summary

| Gate | State |
|---|---|
| Mandatory mappings available | 15 of 16 (vendor blocked) |
| Q20 pairs outstanding | **1 of 3** — `LIFNR`/`U_LIFNR` only (was 3; see §7) |
| Approval batch 1 | **awaiting owner approval** |
| Source mappings activated | **none** |
| Real data imported | **none** |
| Fiscal period selection | **gated off** |
| Production fact table | **not created** |

## 7. Q20 narrowed (2026-12-05)

Investigating the T-Code's own files — required before escalation by
`docs/architecture/standards.md` § Column verification — resolved two of the
three pairs from `Data/FBL1N_1885/`, whose headers carry the technical names
FBL1N_6400 omits:

| Pair | Outcome |
|---|---|
| `ICO_AUGP` / `SYM_AUGP` | **RESOLVED** — ALV icon vs status code. Distinct fields, one concept. `SYM_AUGP` corroborated against `AUGBL` with 0 exceptions |
| `U_USNAM` / `U_SNAME` | **RESOLVED** — not a duplicate pair; reproduced in both companies |
| `LIFNR` / `U_LIFNR` | **PENDING** — the only question needing the Extraction Team |

**The vendor blocker is unchanged**, so §2.1's verdict still stands: a
correct first retrieval is implementable without Q20, provided no vendor
column is exposed. What changed is that the escalation has narrowed from
four questions to one.
