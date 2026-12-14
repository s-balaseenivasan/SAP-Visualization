# Selection criteria, 9 T-Codes — measured feasibility, 2026-12-06

**Source of the requirement:** owner specification, 2026-12-06, listing
selection criteria per T-Code for ME2K, CJI3, KE5Z, KSB1, MB51, ME2J,
ME2M, ME2N and QM03.

**What this document is.** A measurement of whether each requested
criterion is **carried by a column in that T-Code's own delivered
data** — nothing more. No screen, API or query has been built, and no
column has been bound to a business concept. It exists so the gaps are
known before anything is designed, because a filter over a column the
archive does not hold would state something false about the archive.

**Method.** Each T-Code's own column inventory or delivered header,
matched by **SAP technical name** (evidence). Where no technical name is
available the heading is reported as a **candidate only**. Headers were
read through `app/columns/discovery.py::discover_layout`, never by a
hand-rolled scanner.

---

## 1. Result per T-Code

Legend: ✅ present by technical name · ⚠ candidate (heading only) ·
❌ absent from the delivered columns.

### ME2K — `ME2K_1885` 733 cols · `ME2K_6400` 122 cols

| criterion | 1885 | 6400 | evidence |
|---|---|---|---|
| Company code | ✅ | ❌ | `BUKRS` in 1885 only |
| Supplier code | ✅ | ❌ | `LIFNR` in 1885 only |
| PO date (from/to) | ✅ | ✅ | `BEDAT`, `AEDAT` |
| PO status (multi) | ✅ | ✅ | `STATU`, `PROCSTAT`, `BSTYP`, `LOEKZ` |
| Material code (optional) | ✅ | ❌ | `MATNR` in 1885 only |
| Plant code (multi) | ✅ | ✅ | `WERKS` |
| PO group (multi) | ✅ | ✅ | `EKGRP` |

### CJI3 — `CJI3_6400` 114 cols, **`BARE_TECH`** header

| criterion | | evidence |
|---|---|---|
| Company code | ✅ | `BUKRS` (p56); also `REFBK` (p32) and `PBUKRS` |
| G/L account (multi) | ✅ | `KSTAR` (p7) — a **cost element**, not `HKONT`; see §3 |
| Fiscal year (multi) | ✅ | `GJAHR` (p16); also `REFGJ` (p33) |
| Posting date (from/to) | ✅ | `BUDAT` (p24) |
| Document date (from/to) | ✅ | `BLDAT` (p4) |
| Plant code | ✅ | `WERKS` (p102) |
| **Profit center (multi)** | ❌ | **no `PRCTR` in 114 columns** |
| WBS element | ✅ | `POSID` (p65), `PSPID`, `OBJID`, `POBID` |
| PO/WO/SO | ✅ | `EBELN` (p48), `AUFNR` (p64), `REFBN` (p31) |
| **Cost center** | ❌ | **no `KOSTL` in 114 columns** |

The two absences are consistent with what CLAUDE.md already records:
CJI3 selects by **project** and only tallies `BUKRS`.

### KE5Z — `KE5Z_6400`, 94 cols, **both extraction runs identical**

| criterion | | evidence |
|---|---|---|
| Company code | ✅ | `RBUKRS` — heading *"Receiver CoCde"* |
| G/L account (multi) | ✅ | `RACCT` — heading *"Account Number"* |
| Fiscal year (multi) | ✅ | `RYEAR` |
| Posting date (from/to) | ✅ | `BUDAT` |
| Document date (from/to) | ✅ | `BLDAT` |

**All five present, and present identically in BOTH runs**
(`KE5Z_6400_20090701_20190331` and `..._20190401_20240331`), which
matters because CLAUDE.md records that both halves are required and
FY2019 appears in both without being a duplicate. Authorising on
`RBUKRS` is correct per the project's company-code rule.

⚠ KE5Z's `columns.csv` carries a **UTF-8 BOM**, so the first column
reads as `﻿No.` unless stripped — already handled by
`normalise_header`, noted here because it is what makes company
identity fail to resolve if ignored.

### KSB1 — `KSB1_1885` 130 cols · `KSB1_6400` 139 cols

| criterion | 1885 | 6400 | evidence |
|---|---|---|---|
| Company code | ✅ | ✅ | `BUKRS` (p4 in both); also `REFBK` |
| G/L account (multi) | ⚠ | ⚠ | no `HKONT`/`SAKNR`; `GKONT` = *offsetting* account. See §3 |
| Fiscal year (multi) | ✅ | ✅ | `GJAHR` |
| Posting date (from/to) | ✅ | ✅ | `BUDAT` |
| Document date (from/to) | ✅ | ✅ | `BLDAT` |
| Plant code | ✅ | ✅ | `WERKS` |
| Cost center (multi) | ✅ | ✅ | `KOSTL` |
| **WBS element (optional)** | ❌ | ❌ | **no `PSPNR`/`POSID`/`PROJK`** |

### MB51 — `MB51_1885` 1,246 cols (5 lists)

| criterion | | evidence |
|---|---|---|
| Plant | ✅ | `WERKS` |
| Storage location | ✅ | `LGORT` |
| Posting date | ✅ | `BUDAT` |
| Movement type | ✅ | `BWART` |
| Material doc. year | ✅ | `MJAHR` |
| Document date | ✅ | `BLDAT` |

**All six present.** ⚠ `MB51_1885` has **222 repeated heading groups**
across its 5 column lists, so a criterion must be bound to a specific
list and position, not to a bare heading. `MB51_6400` has no column-name
inventory in `docs/reports/column-names/`; its criteria need measuring
from the delivered header before this row can be claimed for 6400.

### ME2J — `ME2J_1885` 123 cols

| criterion | | evidence |
|---|---|---|
| **Company code** | ❌ | **no `BUKRS`**; carries `EKORG` (POrg, p24) instead |
| Supplier code | ⚠ | heading *"Name of vendor"*, *"Vendor/supplying plant"* — no `LIFNR` |
| PO date (from/to) | ✅ | `BEDAT`, `AEDAT` |
| PO status (multi) | ✅ | `STATU`, `BSTYP`, `LOEKZ` |
| Material code (optional) | ⚠ | heading *"Material"* — no `MATNR` |
| Plant code (multi) | ✅ | `WERKS` |
| WBS element (multi, optional) | ✅ | **twice**: `PS_PSP_PNR` (p23) and `PSP_PNR` (p121) |
| PO group (multi) | ✅ | `EKGRP` |

⚠ ME2J is the one map list still unresolved (123 vs 124 gap), so these
readings are from the inventory, not from a `POSITION_VERIFIED` layout.

### ME2M — `ME2M_1885` 695 cols · `ME2M_6400` 695 cols

| criterion | 1885 | 6400 | evidence |
|---|---|---|---|
| Company code | ✅ | ❌ | `BUKRS` in 1885 only |
| Supplier code | ✅ | ❌ | `LIFNR` in 1885 only |
| PO date (from/to) | ✅ | ✅ | `BEDAT` |
| PO status (multi) | ✅ | ✅ | present |
| Material code (optional) | ✅ | ❌ | `MATNR` in 1885 only |
| Plant code (multi) | ✅ | ✅ | `WERKS` |
| PO group (multi) | ✅ | ✅ | `EKGRP` |

Both have 695 columns but **different technical-name coverage**, so they
are not interchangeable despite the matching width.

### ME2N — `ME2N_6400` 83 cols, `POSITION_VERIFIED` 83/83

| criterion | | evidence |
|---|---|---|
| **Company code** | ❌ | **no `BUKRS` in 83 columns**; carries `EKORG` *"Purch. Organization"* (p11) |
| Supplier code | ⚠ | headings *"Name of vendor"*, *"Supplier/supplying plant"* — no `LIFNR` |
| PO date (from/to) | ✅ | `BEDAT` and `BLDAT` — **the Q27 pair**, see §3 |
| PO status (multi) | ✅ | `STATU`, `BSTYP`, `LOEKZ` |
| Material code (optional) | ⚠ | headings *"Material"*, *"Material group"* — no `MATNR` |
| Plant code (multi) | ✅ | `WERKS` |
| PO group (multi) | ✅ | `EKGRP` |

### QM03 — `QM03_DR509` 294 cols

| criterion | | evidence |
|---|---|---|
| NC Number | ✅ | `QMNUM` |

Matches the existing selection registry, which already records QM03 as
*"selection is NC Number only"*.

---

## 2. Summary of gaps — what cannot be built as specified

| T-Code | criterion | status |
|---|---|---|
| **CJI3** | Profit center | **absent** from 114 delivered columns |
| **CJI3** | Cost center | **absent** from 114 delivered columns |
| **KSB1** | WBS element (optional) | **absent** from both 1885 and 6400 |
| **ME2J** | Company code | **absent**; only `EKORG` present |
| **ME2N** | Company code | **absent**; only `EKORG` present |
| ME2K / ME2M | Company code, supplier, material | present in **1885 only**, not 6400 |
| ME2J / ME2N | Supplier, material | **heading candidates only**, no technical name |
| MB51@6400 | all six | **not measured** — no inventory; read the header first |

**The company-code gap is the serious one.** CLAUDE.md requires
authorisation on `RBUKRS`/`BUKRS` and explicitly forbids filtering or
authorising on `WERKS`. ME2J and ME2N carry **neither** — only `EKORG`.
A purchasing organisation is not a company code, and substituting one
would be inventing an authorisation basis. Three options, all needing
your decision:

1. Derive company code from a verified `EKORG` → `BUKRS` mapping, which
   the archive does not currently contain.
2. Scope ME2J/ME2N by the **dataset's own** company (ME2N_6400 is
   catalogued as company 6400), i.e. the criterion becomes implicit
   rather than a user filter.
3. Ask the Extraction Team whether `BUKRS` can be added.

Option 2 is the only one available without new data, and it changes the
screen: company code would be shown as fixed, not selectable.

---

## 3. Three criteria that need a naming/semantic decision, not just a column

* **CJI3 "G/L account" is `KSTAR`, a COST ELEMENT.** CJI3 is a CO line
  item report. `KSTAR` is not `HKONT`, and binding both to one
  `gl_account` filter would assert an equivalence nobody has verified —
  the same error class as the `BELNR`/`DOCNR` split CLAUDE.md records,
  where one `document_number` concept *"would imply they are
  joinable"*.
* **KSB1 has no G/L account column.** It carries `GKONT` — the
  **offsetting** account (headings *"Name of offsetting account"*). An
  offsetting account is a different fact from the posting's own account.
  Needs confirmation of which you want filtered.
* **ME2N "PO date" is the Q27 pair.** `BEDAT` (p30) and `BLDAT` (p9)
  both carry the label *Document Date*, are populated in all 1,198,981
  rows and are **EQUAL in every row** — and CLAUDE.md is explicit that
  equality is not equivalence. Q27 approved the **name**
  `purchase_order_date`; the **source mapping semantics remain
  PENDING**, so which field a PO-date filter reads is still open.

---

## 4. What exists already, and is not duplicated by this

`app/selection/registry.py` already holds a `TCodeSelectionConfig` for
FBL1N, FBL3N, FBL5N, KE5Z, KSB1, CJI3, MB51 and ME2N. It models the
**date / fiscal-period dimension only** — which modes are supported,
which business date column, coverage window, and whether fiscal fields
are hidden. It has **no representation for business-field criteria** at
all (supplier, PO status, plant, cost center, WBS, movement type, NC
number).

So this specification is an **extension** of that registry, not a new
mechanism, and R-48 still applies: fiscal period filtering is gated OFF
for 6 of 8 datasets and is test-enforced. Any new criterion must inherit
the standards rather than re-declare them (CLAUDE.md governing rule).

---

## 5. Not done

* No screen, API, query or migration has been built for these criteria.
* No column has been bound to a business concept or approved for display.
* `MB51@6400` is unmeasured.
* The ME2J 123-vs-124 map gap is unresolved, so its rows are inventory
  readings, not layout-verified.
