# Per-T-Code tables — state, equivalence measurement, and cutover plan

**Written 2026-12-07.** Owner instruction, restated this session: *"i ask one thing each
tcode is seperated table"*. Owner then chose **"Complete the per-T-Code tables, then cut
over"** from three options.

Every figure below was produced by querying production (`historical_data`). Nothing is
inferred.

---

## 1. The instruction was already implemented — and I nearly missed it

Migration **`0036`** (2026-12-06) created `financial_accounting.fbl1n`, `fbl3n` and
`fbl5n` on the owner's earlier instruction: *"each tcode seperate like FBL1N,FBL3N,FBL5N
like each one seperate table for that"*. They exist **and are populated**:

| Table | Rows | Columns |
|---|---|---|
| `financial_accounting.fbl1n` | **1,403,940** | 191 |
| `financial_accounting.fbl3n` | 126,874 | 187 |
| `financial_accounting.fbl5n` | 830 | 186 |
| `financial_accounting.line_item` (shared) | 1,531,644 | 53 |

⚠ **Check what already exists before building it.** My first instinct was to design a
split from the single table. The split was already there, done properly. This is the
project's own recorded lesson — *look for the existing mechanism* — recurring.

### They were NOT created with `CREATE TABLE AS`

The decisive risk in `single-vs-separate-table-comparison-2026-12-06.md` was that
`CREATE TABLE AS` copies **no RLS, no FORCE, no policies, no triggers and no CHECK
constraints** — the condition that once served a company-1885 record and its **777.00
INR** to a 6400-only user. Measured on all three tables today:

| Table | RLS | FORCE | Policies | Fencing triggers |
|---|---|---|---|---|
| `fbl1n` | **true** | **true** | 2 | 1 |
| `fbl3n` | **true** | **true** | 2 | 1 |
| `fbl5n` | **true** | **true** | 2 | 1 |

`0036` wrote the security surface out explicitly and shares one helper across the three
tables, so a change applies to all three or to none. The objection was answered when the
tables were built, not left implicit.

---

## 2. The data reconciles cent-exact in BOTH layouts

| Dataset | Per-T-Code table | Shared `line_item` | Match |
|---|---|---|---|
| FBL1N@6400 | 1,392,252 / **−1,091,062,891.25** | 1,392,252 / −1,091,062,891.25 | ✅ |
| FBL1N@1885 | 11,688 / −350,865,194.55 | 11,688 / −350,865,194.55 | ✅ |
| FBL3N@1885 | 126,874 / 180,459,457.08 | 126,874 / 180,459,457.08 | ✅ |
| FBL5N@1885 | 830 / 170,405,737.45 | 830 / 170,405,737.45 | ✅ |

FBL1N@6400 reproduces **the protected reference** to the cent from the per-T-Code table.
The split data is trustworthy.

---

## 3. What is actually missing — a NAMING gap, not a data gap

`line_item` has 53 columns; `fbl1n` has 191. 28 of `line_item`'s columns are absent from
`fbl1n` **by name**, including `fiscal_period`, `amount_company_currency` and all four
`document_date` inference columns. 166 of `fbl1n`'s columns are absent from `line_item`.

But `fbl1n` carries most of those 28 under its **source-layout name**. A matching name is
**not** evidence — `LIFNR`/`U_LIFNR` agree in 1,390,355 rows and are still not proven
equivalent — so every pair was measured against the real rows.

### A reliable 1:1 join exists

`(company_code, document_number, fiscal_year, line_item)` →
**1,403,940 rows on both sides, no fan-out.** Established *before* comparing any values,
because a comparison over a bad join measures nothing.

### 13 pairs compared over all 1,403,940 rows

| `line_item` | `fbl1n` | Differing rows | Verdict |
|---|---|---|---|
| `fiscal_period` | `posting_period` | **0** | identical |
| `amount_company_currency` | `amount_in_local_currency` | **0** | identical |
| `amount_document_currency` | `amount_in_doc_curr` | **0** | identical |
| `amount_local_currency_2` | `amount_in_loc_curr_2` | **0** | identical |
| `company_currency_code` | `local_currency` | **0** | identical |
| `local_currency_2_code` | `local_currency_2` | **0** | identical |
| `gl_account_code` | `g_l_account` | **0** | identical |
| `account_code` | `account` | **0** | identical |
| `assignment_reference` | `assignment` | **0** | identical |
| `clearing_document_number` | `clearing_document` | **0** | identical |
| `document_currency_code` | `document_currency` | 479 | **explained** |
| `general_ledger_currency_code` | `general_ledger_currency` | 496 | **explained** |
| `line_item_text` | `text` | 1,029 | **explained** |

### All three differences are fully explained

**Currency — `CNY` vs `RMB`, 975 rows.** `line_item` stores the Q19 reporting code `CNY`;
`fbl1n` stores the raw source `RMB`. Measured: **differences other than `CNY`←`RMB` = 0**
for both columns. **Both are correct for their purpose**, and Q19 requires the source value
be preserved, so `fbl1n` holding `RMB` is the standard being obeyed, not a defect.

**Text — 1,029 rows, whitespace only.** `line_item` preserves a leading or trailing
`\xa0` (NO-BREAK SPACE); `fbl1n` strips it. After trimming `' '`, `\xa0`, tab, CR and LF
from **both** sides: **0 differences.**

⚠ **My first trim test reported 39 "unexplained" differences and was WRONG** — it trimmed
only *trailing* whitespace, and those 39 have a **leading** `\xa0`. The figure is recorded
rather than quietly replaced: an unexplained-difference count is exactly the kind of number
that gets rounded away, and 39 rows of unexplained divergence in a financial archive would
have been a genuine finding had it been real.

**Conclusion: the two layouts agree on 100% of business values across all 13 columns.**

---

## 4. The real gaps that must be closed before cutover

### 4a. 7 of 8 integrity constraints are absent from the per-T-Code tables

| | `line_item` | `fbl1n` |
|---|---|---|
| CHECK constraints | **8** | **1** (`fbl1n_t_code_fixed`) |

Absent from `fbl1n`: `line_item_fiscal_period_range`,
`line_item_company_currency_iso`, `line_item_source_currency_iso`,
`line_item_document_date_quarantine_consistent`, `line_item_inference_only_when_quarantined`,
`line_item_inference_rule_known`, `line_item_inferred_date_not_after_posting`,
`line_item_inferred_date_pair`.

The last of those encodes **the reason the date repair was refused** — that a substituted
document date must not land after its own posting date. That rule exists in the database so
no future writer can reintroduce a defect the owner already ruled on. It must not be lost
in a cutover.

⚠ **I tried to prove the gap by inserting a bad row and my probe was INVALID.** Both tables
refused, but with **no constraint name**: `line_item` raised
`value too long for type character varying(3)` (my own oversized test value) and `fbl1n`
raised `column "fiscal_period" does not exist`. Neither refusal came from the CHECK under
test. *A refusal not attributable to the control is not evidence for the control* — recorded
because the probe looked like a pass.

### 4b. The data is duplicated — 1.18 GB

| Table | Size |
|---|---|
| `fbl1n` | 1,095 MB |
| `fbl3n` | 83 MB |
| `fbl5n` | 1,264 kB |
| **per-T-Code total** | **≈1,179 MB** |
| `line_item` | **699 MB** |

Both copies are live. `D:` is a USB stick and currently unplugged, so space is not free.

### 4c. The application still reads the shared table

`sap_config.dataset.business_table` for all four FI datasets →
**`financial_accounting.line_item`**. So the archive is currently served from the
*constrained* copy, which is the safe side to be on while the split is incomplete — but it
means the per-T-Code tables are carrying 1.18 GB and serving nothing.

---

## 5. The cutover plan (owner-approved option)

Each step verified before the next. **Nothing is deleted until its replacement is proven
serving.**

1. **Add the missing business columns** to `fbl1n`/`fbl3n`/`fbl5n` in a migration. Several
   are `NOT NULL` in `line_item` (`accounting_document_number`, `amount_company_currency`,
   `company_currency_code`, `fiscal_period`, `source_currency_code`,
   `document_date_quarantined`), so each is added nullable, backfilled, then set
   `NOT NULL` — adding a `NOT NULL` column to a populated table otherwise fails outright.
2. **Backfill from `line_item`** over the proven 1:1 join. For the three explained columns
   the per-T-Code table keeps the **source** value (`RMB`, whitespace preserved per the
   archive's read-only rule) and the normalised `CNY` goes in the reporting column, so Q19
   is satisfied in both directions.
3. **Add all 8 CHECK constraints** via the shared helper `0036` already uses, so the three
   tables cannot drift apart.
4. **Re-verify every count and every per-currency sum cent-exact**, through the RLS request
   path as `sap_app`, never as a superuser.
5. **Repoint `sap_config.dataset.business_table`** and prove retrieval, totals, export and
   the attachment filter all work against the new tables.
6. **Only then** remove the duplicated rows from `line_item`.

⚠ **Step 6 needs separate owner approval.** `line_item` holds the published archive and the
protected reconciliation reference; a published dataset must not be emptied on my judgement.

⚠ **Onboarding becomes a migration, not an INSERT.** CLAUDE.md records that T-Code
onboarding is additive and *"must need no schema change"*; per-T-Code tables make each new
T-Code a DDL change. That is the owner's accepted trade, recorded here so it is not
rediscovered as a surprise — and it is already how `logistics.stock_transfer` (`0043`) and
`purchasing.document_item` (`0044`) were delivered.

---

## 6. Status

**Measured, not built.** No schema change has been made to `fbl1n`/`fbl3n`/`fbl5n` by this
work, no row has been backfilled, and `business_table` still points at `line_item`. The
equivalence evidence in §3 is what the cutover rests on, so it is recorded before anything
is changed.
