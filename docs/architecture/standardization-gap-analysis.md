# Standardization Gap Analysis

**Date** 2026-12-04
**Mandate** ONE APPLICATION = ONE STANDARD
**Status** **Inspection complete. Proposal only — nothing migrated, nothing destructive run.**

---

## 0. How to read this

Your instruction was *inspect, document, propose — do not implement destructively*. This
document does that. Every gap below was found by querying the live database, reading the
migrations, or grepping the source — not by assuming.

Severity reflects consequence, not effort:

| | Meaning |
|---|---|
| **S1** | Would produce **wrong financial figures** that look plausible |
| **S2** | Would produce visibly wrong or unusable output |
| **S3** | Inconsistency that costs maintenance but not correctness |

**Good news first:** the Phase 1 foundation is largely already compliant. Migrations use
`DATE` and `timestamptz` correctly, there are no scattered date-format strings in
application code, the error contract is centralised, and SQL identifiers pass a whitelist.
The gaps are concentrated in **(a)** the benchmark table built during Phase 0 discovery,
**(b)** things that do not exist yet and must be built to standard rather than retrofitted.

---

## 1. Findings — dates and time

| # | Gap | Where | Sev | Evidence |
|---|---|---|---|---|
| D1 | **Three date formats in the source data**, varying **per column**, not per dataset | SAP CSVs | **S1** | `DD.MM.YYYY` (KE5Z), `MM/DD/YYYY`, and an SAP-internal ISO form found *inside* FBL1N_6400. 2,183 values quarantined. Risk R-02 — "worse than first assessed". |
| D2 | No single parse-and-normalise boundary | ETL (not built) | **S1** | Phase 0 used ad-hoc parsers per dataset. The production ETL does not exist yet, so this is a build-to-standard item, not a migration. |
| D3 | Fiscal year is **not** uniform | verified | — | Company 6400: Jan–Dec to 2017-09-30, FY2017 = Jan–Sep 2017, **Oct–Sep from FY2018**. Verified against 1,392,252 rows with zero violations (ADR-024). **Already handled** by effective-dated `FiscalYearVariant`. |
| D4 | Company 1885 and other modules' fiscal variants **unverified** | 6 of 8 datasets | **S1** | R-48. SAP period filtering is gated **off** for those six, enforced by a test. Cannot be closed without profiling. |
| D5 | Frontend display format undefined in code | frontend (not built) | S3 | You have now set it: **`DD-MM-YYYY`**. No frontend exists, so this is a build-to-standard item. |
| D6 | No application timezone policy | app-wide | S2 | `timestamptz` is used in migrations, but no documented policy for *which* zone is authoritative for display or for "today". **Needs your decision — see §6.** |

**Already compliant:** DB `DATE` for dates, `timestamptz` for timestamps, no hardcoded
format strings in `app/`.

---

## 2. Findings — currency

| # | Gap | Where | Sev | Evidence |
|---|---|---|---|---|
| C1 | **15 currencies in one dataset**, with `RMB` and `CNY` both present for the same currency | FBL1N_6400 | **S1** | R-39. Summing across them, or treating the two codes as different currencies, both produce wrong totals. `RMB` is **not** an ISO 4217 code; `CNY` is. |
| C2 | **Three different amount/currency naming patterns** in one table | `sap_bench.fi_line_item_flat` | **S2** | `wrshb`/`waers`, `dmshb`/`hwaer`, `amt_lc2`/`curr_lc2`. Nothing in the names says which is transaction currency and which is company currency. |
| C3 | No centralised currency formatting | app-wide | S3 | Nothing exists yet to be inconsistent, but also nothing enforces consistency. |
| C4 | Transaction vs company/local currency not explicit | schema | **S1** | A report that labels a column "Amount" without saying *which* currency basis is the defect your standard is written to prevent. |
| C5 | No currency conversion anywhere | — | — | **Correct as-is.** No conversion is performed, so no unapproved rate can be applied. Keep it that way. |

**Measured amount precision:** `numeric(23,2)` consistently across all amount columns — already
compliant.

---

## 3. Findings — database naming

All from the live `sap_bench.fi_line_item_flat` (the Phase 0 benchmark table).

| # | Gap | Sev | Evidence |
|---|---|---|---|
| N1 | **Column-position suffixes in column names** | **S2** | `usnam_p024`, `usnam_p037`, `lifnr_p028`, `lifnr_p084`, `clr_status_p029`, `clr_status_p100`. These encode the *source CSV column number* into the name. They are exactly the "duplicate or ambiguous column names" your standard forbids, and they would surface verbatim in API responses and Excel headers. Root cause: R-11, duplicate header labels in the source. |
| N2 | **Mixed naming vocabularies** | S3 | Raw SAP names (`bukrs`, `belnr`, `budat`) alongside English (`account_no`, `source_system`). Either is defensible; mixing them is not. **Needs your decision — see §6.** |
| N3 | **No `created_at` / `updated_at`** | S3 | Absent from the fact table. Your standard requires them consistently. |
| N4 | No `deleted_at` convention | S3 | Archive data is append-only (you confirmed old T-Codes are never updated), so soft deletion may be **unnecessary** for facts. Needs a documented decision, not blanket adoption. |
| N5 | Singular vs plural not decided | S3 | `fi_line_item_flat` is singular; config tables vary. **Needs your decision — see §6.** |
| N6 | No central data dictionary | **S2** | Does not exist. Your mandate requires one with 12 specified fields per column. This is the single largest documentation deliverable. |

**Already compliant:** snake_case throughout (no camelCase or PascalCase found), consistent
`numeric(23,2)` precision, 14 schemas with a documented responsibility matrix.

---

## 4. Findings — SAP ingestion framework

| # | Gap | Sev | Evidence |
|---|---|---|---|
| I1 | **No common ingestion framework exists** | **S1** | Phase 0 loads were per-dataset scripts. The production ETL is Phase 4, not built. Building it *with* the framework is far cheaper than retrofitting eight datasets. |
| I2 | KE5Z variant selection was ambiguous | — | **NOW RESOLVED.** See §5. |
| I3 | Extraction-run provenance not retained in the schema | **S1** | `source_system` exists, but there is no column recording *which extraction run* a row came from. KE5Z has two runs; without this, the FY2019 split is untraceable after load. |
| I4 | No ingestion audit table | S2 | No record of what was loaded, when, from which file, with what row count and checksum. Required to prove a load was complete. |
| I5 | Duplicate-handling rules undocumented per dataset | **S1** | KE5Z is now documented (zero duplicates; FY2019 is a split, not a dupe). The other seven datasets have no stated rule. |
| I6 | Cross-T-Code combination rule absent | **S1** | Open question Q4. Your standard forbids combining T-Codes without an approved business rule — so the safe default is **never combine**, enforced in code. |
| I7 | Seven custom `Z*` transactions unknown | S2 | R-46. Cannot be standardised until profiled. |

---

## 5. Resolved during this inspection

### KE5Z source selection — closes Q1 and Q2

Your item 1 described the problem exactly. The measured answer:

**There are no duplicates.** `KE5Z_final_FY2019.csv` exists in both extraction runs because
FY2019 is **one fiscal year split in half** by the 31.03.2019 extraction boundary, under the
Oct–Sep fiscal variant:

| | Posting months | Rows |
|---|---|---|
| run 1 FY2019 (periods 1–6) | Oct 2018 – Mar 2019 | 5,972,236 |
| run 2 FY2019 (periods 7–12) | Apr 2019 – Sep 2019 | 6,328,349 |
| **Shared months** | **none** | — |

Measured directly from both files. The extraction team's own checks report
`Duplicate keys: 0` and "no document in both". **Both halves must be loaded** — taking only
one loses ~6 M rows, which in an 88 M-row dataset yields totals that look plausible and are
wrong.

**Second trap, also now handled:** run 1 ships a `deliverables_corrected/` overlay of
**exactly six files** (FY2012, 2013, 2014, 2015, 2017, 2019) where 88 `SGTXT` values had a TAB
restored — a TAB in that field caused the value to be DROPPED (verified 2026-12-05 over all 26,554,281 rows: 88 rows differ, **0** differ in field count — the columns are NOT shifted; column 59 is empty in the primary and populated in the corrected file). These **replace** the
same-named primary files. Run 1's own `summary.txt` predates the correction and lists the
*uncorrected* names, so following that list reintroduces the defect.

So FY2019 exists in **three** places and exactly **two** are wanted.

**Implemented:** `backend/app/etl/ke5z_sources.py` resolves all 17 files deterministically and
**raises rather than substituting** when something is missing. 16 tests in
`backend/tests/unit/test_ke5z_sources.py`. Expected total pinned at **88,051,776** — the
figure the extraction team reconciled against SAP, to be asserted at load time.

### Company code vs plant code — your item 3

Measured in run 1's FY2019 file (5,972,236 rows):

- `RBUKRS` (company code) = `6400` for **100%** of rows
- `WERKS` (plant) = **51 distinct values**, including 3700 (916,828 rows), 3710 (896,579), 6220,
  5600 — and **blank for 2,830,152 rows**
- only **600,409** rows have `WERKS` = 6400

**So filtering company 6400 by plant would wrongly exclude ~90% of legitimate data.** The rule,
to be enforced centrally: **company-code filtering and authorisation always use the
company-code field (`RBUKRS`/`BUKRS`), never `WERKS`.** Plant is a separate, user-facing
selection filter. Both must be independently selectable.

The extraction team reports `Lines of another company code: 0` for KE5Z 6400, so it is genuinely
single-company at source. (CJI3_6400 differs — 5,218 foreign-company rows, R-03, policy
question Q3 still open.)

### SAP branding — your item 5, closes R-45

Confirmed: **no SAP logo, no "SAP Logon 900" label. Vayona logo and neutral branding.** T-Code
conventions and the SAP-Logon-*style* interaction model are retained, since that is what gives
users familiarity without the trademark exposure.

### Authentication — your item 4, partially unblocks Q9

Confirmed: **local username/password now; build the Entra ID path, configure the tenant later.**
Phase 5 can begin. The tenant ID, app registration and group→role mapping are still needed
before Entra can be switched on, but no longer block starting. R-47 (local credentials outside
central identity controls) remains open with the ADR-018 mitigation set.

### New T-Codes — your item 2

Confirmed: **new T-Codes arrive; existing T-Codes are never updated.** Onboarding is therefore
**purely additive**, and the registry must absorb a new (T-Code, dataset) pair with **no schema
change**. Consequences: no upsert/merge machinery for existing facts; dedup rules apply *within*
a delivery, not *across* re-deliveries; archived T-Code data is immutable.

---

## 6. Decisions needed from you

I will not guess these — each changes schema or user-visible output.

### 6.0 Resolution status (updated 2026-12-04)

**Four of these are now APPROVED by the project owner** and recorded in **ADR-048**. In every
case the owner approved the option I recommended.

| # | Was | Now | Recorded as |
|---|---|---|---|
| **A** — column naming | recommended **(iii)** SAP name in storage + documented alias layer | ✅ **APPROVED as (iii)** | **Q17** |
| **C** — timezone | recommended **(i)** UTC storage + single display zone; asked *which* zone | ✅ **APPROVED as (i), zone = IST `Asia/Kolkata`** | **Q18** |
| **D** — `RMB`/`CNY` | recommended **(i)** normalise to `CNY`, keep `source_currency_code` | ✅ **APPROVED as (i)**, with *no monetary conversion* and auditability mandatory | **Q19** |
| **G** — export threshold | suggested Excel below ~1 M, partitioned CSV above, user told which | ✅ **APPROVED**, with Excel's real 1,048,576-row limit respected absolutely | **Q21** |
| **E** — `_pNNN` suffixes | recommended **(i)** rename in production using the dictionary's business meaning | ⚠ **BLOCKED** — the rename cannot proceed because the business meaning of the duplicate labels is unknown | **Q20, pending the Extraction Team** |
| **B** — singular tables | recommended singular | *no explicit ruling; singular already in force as standards §3.2* | — |
| **F** — soft deletion | recommended **(i)** no `deleted_at` on append-only facts | *no explicit ruling; (i) already in force via ADR-047 immutability* | — |

**E is the one that moved backwards.** I recommended renaming the `_pNNN` columns using the data
dictionary's business meaning — but the dictionary does not *have* that meaning for the three
duplicate pairs, and only the Extraction Team can supply it. The rename is therefore gated on
**Q20**, and until it is answered **no production fact table can carry those six columns at all**,
because standards §3.8 forbids `_pNNN` in production. That is a sequencing dependency on Phase C,
not a cosmetic gap.

**B and F were not separately ruled on**, and neither is blocking: singular table naming and
append-only facts are already the standard and already enforced. They are recorded here as
*in force by default*, not as approved decisions. If the owner wants either changed, it is a
change to an existing standard, not an open question.

### 6.1 The original decision table

Retained unchanged for provenance — the recommendations are what was put to the owner.

| # | Decision | Options | My recommendation |
|---|---|---|---|
| **A** | **Column naming vocabulary** | (i) Keep raw SAP field names (`bukrs`, `budat`); (ii) English business names (`company_code`, `posting_date`); (iii) **SAP name + a documented alias layer** | **(iii).** Keep SAP names in storage for traceability — your standard requires preserving SAP source field lineage — and expose business names at the API/report layer via the data dictionary. Renaming storage columns breaks provenance; raw names in an Excel header are unusable for finance users. |
| **B** | **Table naming: singular or plural** | `fi_line_item` vs `fi_line_items` | **Singular.** Already the dominant pattern; fewer changes. |
| **C** | **Application timezone** | (i) UTC storage + IST display; (ii) IST throughout; (iii) user preference | **(i).** `timestamptz` stores UTC; display in a single configured zone. Needs your confirmation of *which* zone — IST? |
| **D** | **`RMB` vs `CNY`** | (i) Normalise `RMB`→`CNY`, keep original in a `source_currency_code` column; (ii) leave both | **(i).** ISO 4217 is your stated standard and `RMB` is not an ISO code. Keeping the original preserves traceability. **This changes reported groupings, so it needs your explicit approval.** |
| **E** | **The `_pNNN` column suffixes** | (i) Rename using the data dictionary's business meaning; (ii) keep | **(i)**, but only in the production schema — `sap_bench` must stay untouched as benchmark evidence. |
| **F** | **Soft deletion for facts** | (i) No `deleted_at` on append-only archive facts; (ii) add everywhere | **(i).** Archive facts are immutable by your own rule. Add `deleted_at` only to config/admin tables where records are genuinely retired. |
| **G** | **Excel vs CSV threshold** | Row count at which export switches to CSV/partitioned | Excel's limit is 1,048,576 rows; **6 datasets exceed it.** Suggest Excel below ~1 M, partitioned CSV above, with the user told which they are getting. |

---

## 7. Proposed migration strategy — non-breaking

**Nothing in this section has been executed.**

**Phase A — Documentation and central config (no schema change, no risk)**
1. `docs/architecture/standards.md` — the single normative standard
2. `docs/database/data_dictionary.md` — the 12-field dictionary, built per dataset as each is profiled
3. `docs/api/api_standards.md`, `docs/frontend/design_standards.md`, `docs/data/sap_data_standards.md`
4. `CLAUDE.md` — so the standard is loaded into every future session
5. A central `app/standards/` module: date/currency/number formatting, pagination defaults,
   naming validators — importable, never re-declared per module

**Phase B — Enforcement tests (no schema change)**
Automated tests that *fail* on violation: DB naming validator over `information_schema`; a
check that no new column matches `_p[0-9]+$`; API response-shape conformance; export
formatting (leading zeros, no scientific notation); date and currency serialisation. These make
the standard self-policing for future T-Codes, which is your stated requirement.

**Phase C — Production schema built to standard (new tables only)**
The production fact schema does not exist yet. Build it correct: dictionary-driven names,
`created_at`/`updated_at`, explicit `*_transaction_currency` / `*_company_currency` pairing,
retained `extraction_run_id`, and an ingestion audit table. **No migration of existing data is
required, because no production data exists.**

**Phase D — `sap_bench` is frozen, not migrated**
It stays exactly as it is. It is benchmark and reconciliation evidence
(1,392,252 rows, sum −1,091,062,891.25); changing it invalidates every measured figure in
`benchmark-results.md`. It is in `PROTECTED_DATABASES` and will remain so. Its naming defects
are documented here as *known, deliberately unmigrated*.

**Why this ordering carries almost no risk:** the inconsistencies live in a frozen benchmark
table and in components that have not been built. There is no production data to migrate and no
users to disrupt. Standardising now is cheap; standardising after eight datasets and a frontend
exist would not be.

---

## 8. What I have not done

- No destructive migration, no `DROP`, no data modification.
- `sap_bench` untouched — re-verified today at 1,392,252 rows, sum −1,069… (exact:
  **−1,091,062,891.25**), 0 `alembic_version` tables.
- No original SAP source file modified.
- No currency conversion, no `RMB`→`CNY` normalisation applied — awaiting decision **D**.
- No column renamed anywhere.
- No existing ADR, risk entry, or phase status altered or removed.
- Nothing marked complete that is not.
