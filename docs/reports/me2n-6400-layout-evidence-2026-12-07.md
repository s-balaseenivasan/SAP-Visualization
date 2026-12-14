# ME2N_6400 — layout, duplicate-label resolution and pre-import census

**Written 2026-12-07.** Next T-Code after ME2K_6400. Everything below was measured by executing
against the delivered files; nothing is inferred, and no import has run.

---

## 1. The T-Code's own files (enumerated, nothing assumed)

`Data/ME2N_6400/` is **flat with 6 files**:

| File | Size |
|---|---|
| `ME2N_6400_2009-07-01_2024-03-31.csv` | **471 MiB** |
| `ME2N_6400_2009-07-01_2024-03-31.xlsx` | 367 MiB |
| `Validation_Reconciliation.xlsx` | 19,581 B |
| `Columns.xlsx` | 8,302 B |
| `Duplicate_Analysis.xlsx` | 6,463 B |
| `Attachment_Mapping.csv` | **150 B — header only, 0 data rows** |

**UTF-8 BOM present** in the CSV (`ef bb bf`), as recorded for `.csv` deliverables. Unhandled,
the first column resolves as `﻿Release indicator` and never matches.

---

## 2. Layout: 83 columns, `LABEL_ONLY`, and `POSITION_VERIFIED` re-proven

Read with `discover_layout` (never a hand-rolled scanner):

| | |
|---|---|
| Columns | **83** |
| Header convention | **`LABEL_ONLY`** — the deliverable carries **no** technical names |
| Duplicate header groups | **14** |
| `Columns.xlsx` entries | **83** (84 rows − 1 header) |
| `validate_layout` verdict | **`POSITION_VERIFIED`** |

So positional transfer **is** licensed here (R-67) — one of only two datasets in the archive where
it is, the other being ZFI114. Re-proven by execution rather than cited, because `LABEL_ONLY`
means the map is the *only* route to the technical names and a wrong map would be undetectable
from the deliverable alone.

Two `LayoutIssue`s were raised and both are understood: `DUPLICATE_HEADERS` (the 14 groups, §3)
and `MISSING_IDENTITY` — which concerns `dataset_id`/`t_code`/`source_system`, values the importer
stamps, **not** a missing source column.

⚠ Positions in `discover_layout` are **1-based**. The recorded trap (mixing 0- and 1-based made a
`POSITION_VERIFIED` map read as `INCOMPATIBLE` three times) was avoided by converting explicitly
at the one place the CSV is indexed.

---

## 3. All 14 duplicate-label groups resolve — by TECHNICAL NAME, never by position

`Columns.xlsx` gives every member a distinct SAP field, so **0 groups are unresolvable**:

| Label | × | Members (1-based position → SAP field) |
|---|---|---|
| `Currency` | 2 | 25 → *(label repeated)*, 40 → **`WAERS`** |
| `Document Date` | 2 | 9 → **`BLDAT`**, 30 → **`BEDAT`** |
| `Item` | 2 | 4 → *(label)*, 32 → **`EBELP`** |
| `Item Category` | **3** | 16 → *(label)*, 44 → **`PSTYP`**, 45 → **`EPSTP`** |
| `Material` | 2 | 12 → *(label)*, 33 → **`EMATN`** |
| `Order Quantity` | 2 | 20 → *(label)*, 34 → **`MENGE`** |
| `PO history/release documentation` | 2 | 8 → *(label)*, 41 → **`ICON_PO_HIST`** |
| `Quantity in SKU` | 2 | 22 → *(label)*, 47 → **`LAGMG`** |
| `Release indicator` | 2 | 1 → **`FRGKZ`**, 43 → **`FRGKE`** |
| `Still to be delivered (qty)` | 2 | 28 → *(label)*, 35 → **`MGLIEF`** |
| `Still to be delivered (value)` | 2 | 29 → *(label)*, 37 → **`WTLIEF`** |
| `Still to be invoiced (qty)` | 2 | 26 → *(label)*, 36 → **`MGINV`** |
| `Still to be invoiced (val.)` | 2 | 27 → *(label)*, 38 → **`WTINV`** |
| `Stockkeeping unit` | 2 | 23 → *(label)*, 48 → **`LMEIN`** |

⚠ In 12 of the 14 groups one member's "SAP field" cell is **the heading repeated**, not a
technical name — the recorded *"an all-caps label is not a field name"* shape, here in its
inverse. Those cells are **not** evidence of a field identity and must not become column names.

### Measured: 13 pairs are byte-identical in all 1,198,981 rows

Every pair compared value-by-value over the whole population: **0 differences in all 13**
(`PSTYP`/`EPSTP` excluded, §3a). The ALV layout emits each field twice — once under a label-only
entry, once under its technical name.

⚠ **This is evidence, NOT resolution.** The `LIFNR`/`U_LIFNR` precedent is explicit that complete
value equality does **not** prove semantic equivalence (1,390,355 agreeing rows, still PENDING).
In particular **`Document Date` = `BLDAT`/`BEDAT` is the pending Q27 pair and is in this list** —
identical here as recorded, and still not proven equivalent. They must never collapse into one
column, and no ME2N column may bind to `purchase_order_date` until the semantics are ruled on.

### 3a. `PSTYP` / `EPSTP` — two encodings of one concept, corroborated

The one group whose members differ. Cross-tabulated over all 1,198,981 rows, the mapping is
**1:1 with 0 exceptions**:

| `PSTYP` (pos 44) | `EPSTP` (pos 45) | Rows |
|---|---|---|
| `0` | *(blank)* | 690,642 |
| `7` | `U` | 485,566 |
| `3` | `L` | 16,306 |
| `9` | `D` | 6,467 |

The same shape as `ICO_AUGP`/`SYM_AUGP`: internal code beside external code. **Distinct fields,
one concept, two representations** — established by corroborating the two against each other, not
from their shared label.

⚠ `PSTYP = 0` ↔ **blank** `EPSTP`, so blank is **meaningful** in `EPSTP` (standard item), not
absent. A null-handling rule that treats it as missing would lose 690,642 real values.

---

## 4. Pre-import census — the CSV measured directly, and it matches the workbook exactly

Counted with a real `csv.reader` (never `splitlines()`, which over-counts on quoted newlines, and
cross-checked structurally against the workbook, since an unbalanced quote makes a reader
*under*-count):

| Measure | Workbook | Measured CSV | |
|---|---|---|---|
| PO item lines | 1,198,981 | **1,198,981** | ✅ |
| Unique PO + item | 1,198,981 | — | — |
| Purchasing documents | 202,574 | **202,574** | ✅ |
| Columns | 83 | **83 in every row** | ✅ |
| Malformed rows | — | **0** (no `LONG_ROW`, no `SHORT_ROW`) | ✅ |
| Exact duplicates | 0 | — | — |
| Same key, other values | 0 | — | — |
| Lines without key | 0 | — | — |
| Lines with document date outside the period | 0 | — | — |
| Months of the period with no line | 0 | — | — |
| Columns empty in every line | **9** | — | — |

⚠ Unlike KE5Z and MB51_6400, **ME2N has no TAB-overflow rows at all** — 0 of 1,198,981 are wider
than the header. The defect *class* recurs across T-Codes while its *incidence* does not, so no
KE5Z-style correction rule may be applied here.

### The ALV subtotal arithmetic closes exactly

`Per SAP part` records 43 parts:

```
1,198,981 PO item lines kept  +  202,746 subtotal/total rows  =  1,401,727 rows SAP listed  ✅
```

ME2N **documents** its subtotal removal per part, rather than leaving the silent gap ME2K_6400 did
(where 24 ALV total lines surfaced only as a `Rows without PO number = 1` column). 202,746
subtotals against 202,574 documents leaves 172, consistent with per-part grand totals.

---

## 5. `BSTYP` — 25,255 rows are NOT purchase orders

Measured in the CSV and matching the workbook's `Categories` sheet:

| `BSTYP` | Meaning | Rows |
|---|---|---|
| `F` | purchase order | **1,173,726** |
| `L` | **scheduling agreement** | **25,255** |

This is the direct contrast with ME2K_6400, where a peer session's census found `BSTYP = 'F'` in
**every** row. **ME2N genuinely contains scheduling agreements**, which is exactly why
`purchasing_document_number` is the correct name and `purchase_order_number` is not — `EBELN` is a
purchasing document, not a purchase order. The name is right *because* of these 25,255 rows.

---

## 6. ⚠ `BUKRS` IS ABSENT — company identity is a dataset-level fact, not a column

Measured: **no column of the 83 carries `BUKRS`**, and neither does ME2K_6400's map. The company
code comes from the extraction's own selection criterion, recorded in the workbook as
*"ME2N, company code 6400 (dynamic selection)"*, and is stamped by the importer as a dataset-level
constant — the same provenance ME2K_6400 already uses in production.

⚠ **`WERKS` is present and must never be used for authorization.** Measured over all
1,198,981 rows and reconciled against the workbook's `Categories` sheet with **0 differences**:
**41 distinct plant values — 40 plants plus a blank** — under this one company code, the largest
being `6404` (279,174 rows), with `6400` only the **second** largest at 247,405. Filtering or
authorising on plant would be wrong in both directions. This reproduces the recorded KE5Z
measurement (100% company 6400, 51 distinct plants).

⚠ An earlier draft of this report said **47**, taken by eye from a truncated sheet print rather
than counted. Corrected by measurement: the CSV and the workbook agree on all 41 values, every
per-plant count, and the 1,198,981 total. *A plant count is exactly the kind of figure that gets
cited downstream, so it is measured, not glanced at.*

### `EKORG` is not the company code either — 3 purchasing organizations

Measured: **`9009` (622,759), `9004` (556,969), `9014` (19,253)**. So one company code spans
3 purchasing organizations and 40 plants. Neither column is a substitute for company identity, and
authorization resolves on the dataset-level company code (`6400`) alone.

⚠ **The CJI3 caveat applies and is NOT yet discharged.** CJI3_6400 was selected by *project* and
turned out to hold 5,218 other-company rows, so a dataset-level company stamp is an assumption
about the extraction, not a measurement of the data. ME2N's selection **is** by company code, and
the workbook says so — but with no `BUKRS` column in the deliverable, **the stamp cannot be
verified from the file**. Recorded as a known limitation rather than asserted away.

---

## 7. Currency: `RMB` and `CNY` both present — Q19 applies in one column

Measured over all 1,198,981 rows (identical in both `Currency` columns):

| Code | Rows | |
|---|---|---|
| INR | 1,113,222 | |
| EUR | 66,638 | |
| USD | 18,643 | |
| **RMB** | **367** | **not ISO 4217** |
| JPY | 57 | |
| *(blank)* | **19** | |
| GBP | 13 | |
| BRL | 11 | |
| DKK | 5 | |
| CHF | 3 | |
| **CNY** | **2** | the approved reporting code |
| SGD | 1 | |

**12 distinct values, with `RMB` and `CNY` for the same currency in the same column** — the Q19
case. `CNY` is the reporting code; the **source** value must be preserved and **no conversion**
performed. 367 + 2 rows are affected.

### The 19 blank-currency rows — RESOLVED by cross-checking company and plant (owner request)

The owner asked for company code and plant code to be cross-checked rather than a currency rule
picked. That cross-check answered the question, and the answer is that **R-68's hazard does not
arise**:

**All eight monetary columns are `0.00` in all 19 rows** — `Net Price`, `Net Order Value`,
`Still to be invoiced (val.)`, `Still to be delivered (value)`, `Target Val. (Header)`,
`Total open value`, `Open value`, `Released value`. Measured, with `Decimal`, never `float`.
There is **no amount to attribute to a wrong currency**, so nothing can land in a total it does
not belong to.

Profile of the 19: only **2 purchasing documents** (`42387931` ×15, `41336493` ×4), all document
type **`ZUB`**, all `BSTYP = F`, **no supplier and no vendor name**, dated 2024-03-28 (15) and
2017-11-22 (4).

**Decision: the currency is recorded as ABSENT (`NULL`) and the rows load normally.** A blank
currency beside a zero amount is a real absence, not a corrupt value — quarantining it would
report a defect that is not there, and defaulting to INR would fabricate a business fact
(CLAUDE.md: *never assume INR*). The rows are excluded from every per-currency total because they
have nothing to contribute to one.

### The cross-check itself: `WERKS` and `EKORG` are both blank-capable, and independent

| | |
|---|---|
| Rows with a blank **plant** | **29** of 1,198,981 |
| Of those, blank currency too | **15** |
| Of those, currency present (EUR 9, INR 5) | **14** |

So the two blanks are **independent** — neither implies the other. All 29 blank-plant rows are
document type **`ZUB`** with `Net Order Value = 0.00`, and they carry **real material numbers and
descriptive short texts** (e.g. `PEGA. SEGURIDAD ALTO VOLTAJE`), so they are genuine line items,
not junk. `EKORG` is **present in every one of the 29**.

⚠ **This is the KE5Z lesson in miniature.** There, filtering by plant would have dropped ~90% of
valid data because 2.83 M rows had a blank plant. Here the exposure is only 29 rows — but the
principle is identical: a blank plant is a legitimate value for a stock-transfer document, and a
plant predicate silently drops those rows. Company identity is the dataset-level `6400`;
**authorization resolves on that, never on `WERKS` and never on `EKORG`.**

---

## 8. Attachments: a DECLARED NON-ATTEMPT — 0 of 202,574 checked

⚠ An earlier draft headed this section *"attempted-and-declared"*, which reads as though an
attempt was made. It was not: the workbook's own figure is **0 of 202,574**. The body below was
correct; the heading was not, and a heading is what gets skimmed.

The workbook states it explicitly:

```
Purchasing documents checked for attachments : 0 of 202574
Attachment rows in the mapping               : 0
```

and `Attachment_Mapping.csv` exists with a full 11-column header — `Purchasing document`,
`Items (EBELP) of this document`, `Attachment title`, `Type`, `Created on (SAP)`, `Created by`,
`Size (bytes)`, `SHA-256`, `File`, `Status`, `SAP message` — and **0 data rows**.

So ME2N **declares a non-attempt**: 0 of 202,574 documents were checked. That is materially better
evidence than ME2K_6400's total silence (no mapping file, no log, no audit), because the
extraction tool states the scope it did not cover.

⚠ **It is still a non-attempt, not a finding of "no attachments".** 0 of 202,574 checked means
availability is unknown, and owner §17 forbids deriving attachment availability from the extract
regardless. **No attachment affordance may be offered for ME2N@6400.** Groups with **Q5** as the
same third kind as ME2K: *never attempted*.

`Warnings` sheet: header only, **no warnings**. `Problems` sheet: **`none`**. Run 212, **done**.

---

## 9. Status — SPEC WRITTEN, TABLE CREATED, IMPORTED, RECONCILED

**Superseded by execution on 2026-12-07.** This section recorded what was blocking an import;
all of it was resolved or decided. Full evidence:
`docs/reports/me2n-6400-import-evidence-2026-12-07.md`.

| Item that was blocking | Outcome |
|---|---|
| English business names for 83 columns (Q17) | **APPROVED by the owner.** 69 stored names, **0** carrying a SAP field token. ⚠ My first draft proposed 13 names with SAP suffixes (`order_quantity_menge`, `document_currency_code_waers`) — a Q17 violation, caught against ME2K and surfaced as a decision rather than implemented. |
| Twin pairs | **OWNER DECISION: store one per pair.** 12 byte-identical pairs → 1 member each. |
| Target table | **OWNER DECISION: its own table**, `purchasing.me2n` (migration `0048`). |
| 19 blank currency codes | **OWNER-REQUESTED CROSS-CHECK DONE** (§7). All 8 monetary columns `0.00` in all 19 rows, so R-68's hazard does not arise. Recorded **ABSENT (NULL)** — not quarantined, not defaulted. |
| **Q27 semantics** | **STILL PENDING.** `BLDAT` and `BEDAT` remain byte-equal in all 1,198,981 rows — re-verified in production. Stored as **two separate columns**, `document_date` and `purchase_order_date`; neither is asserted to be the other. `purchase_order_date` is an approved **name** whose source semantics are unsettled. |

**Result:** 1,198,981 of 1,198,981 loaded into `historical_data`, 0 rejected, **RECONCILED**
cent-exact against the workbook's 177 per-month per-currency control totals (0 differences across
all 12 groups), verified through the RLS request path as a non-superuser. State `LOADED`;
**not published** — publication is a separate owner gate.

⚠ **The count in the decision was "71 columns"; the measured answer is 69.** Position 41
(`ICON_PO_HIST`) was double-counted in my own draft, and positions 8/41 proved **not** to be a
measured twin pair — both are empty in all 1,198,981 rows, which is *absence of evidence* that
they are one field rather than evidence that they are. Neither is stored.

⚠ **Correction to §2 of this report:** it said **47** distinct plants. That was eyeballed from a
truncated sheet print. The measured figure is **41** (40 plants + blank), reconciling exactly
against the workbook. A plant count gets cited downstream, so it is measured, not glanced at.

### Still open after the import

* **Q27** — above.
* **Attachments** — never attempted (§8); `Data/ME2N_6400/` is **not removable** (G2 and G3 fail).
  See `me2n-6400-attachment-evidence-2026-12-07.md`.
* **No `import_quarantine_event` rows** — the purchasing chain flags the row and counts in memory
  but writes no per-field evidence, so the 442 quarantined `validity_period_end_date` values
  cannot be inspected through §10's interface. Same open item as ME2K and the FI chain, Q-DUR (3).
* **Year 9999 has no ruling.** 437 of the 442 quarantined values are `12/31/9999`, SAP's **high
  date** ("valid indefinitely") — a different thing from the null date `{0000, 0001}` the chain
  already treats as an absence. Quarantined with the flag set so a later ruling can be applied
  without re-reading 470 MiB. Inventing the semantics was refused.
* **Publication** — needs owner approval of the mapping version and quarantine policy, then the
  real lifecycle walk with reconciliation re-measured at `VALIDATING`.
