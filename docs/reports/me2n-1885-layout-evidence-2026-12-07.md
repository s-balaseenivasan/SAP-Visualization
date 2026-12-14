# ME2N_1885 — layout and source-quality evidence

**Dataset** `ME2N_1885` · **T-Code** ME2N (program `RM06EN00`) · **measured 2026-12-07**
**Deliverable** `Data/ME2N_1885/ME2N_plant1885_201004_202403_items_all_columns.csv`
**Status** INVESTIGATED — not imported, not approved, no business names assigned.

Every figure below was produced by executing against the delivered bytes. Nothing is
inherited from ME2N_6400, and nothing is taken from the README without re-measuring it.

---

## 1. What was enumerated

The T-Code directory was enumerated recursively before anything was read
(`standards.md` § Column verification, step 1).

**17 files, 11 directories.** 7 files at the top level, 10 attachment payloads under
`attachments/<PO>/`. Measured size **27 MB**.

```
ME2N_plant1885_201004_202403_README_data_quality.md          5,766 B
ME2N_plant1885_201004_202403_attachment_check_per_PO.csv   277,549 B
ME2N_plant1885_201004_202403_attachment_mapping.csv          4,029 B
ME2N_plant1885_201004_202403_items_all_columns.csv       3,968,194 B
ME2N_plant1885_201004_202403_items_all_columns.xlsx      1,630,564 B
ME2N_plant1885_201004_202403_reconciliation.csv                603 B
ME2N_plant1885_201004_202403_subtotal_rows.csv             442,629 B
attachments/{42158567,42159512,42309590,42351299,42351300,
             42352848,42352850,42359908,42360493,42381826}/*.msg
```

### 1a. `raw/` IS PROMISED AND NOT DELIVERED

The README's own file table lists `raw\` — *"SAP's own export, the run result and the
attachment check logs"*. **It does not exist**, in either copy:

| copy | `raw/` present |
|---|---|
| `Data/ME2N_1885` (C:) | **no** |
| `D:\SAP\Data\ME2N_1885` | **no** |

Both copies hold the same 7 files plus `attachments/`. Consequence: **no technical SAP
field names ship with this extract.** There is no `Columns.xlsx`, no `column_names.csv`
and no raw export — so the delivered header is the *sole* authority on the layout, and
no map exists to validate against it.

---

## 2. Column count — the README is right about SAP, and the file has one more

| source | count |
|---|---|
| README check table, "Columns SAP showed (all 68 displayed, 0 hidden)" | 68 |
| `reconciliation.csv`, same check | 68 / 68 MATCH |
| **delivered CSV header, measured by `discover_layout`** | **69** |

Not a contradiction: position 1 is **`Source_Line`**, the extractor's own line-number
column, documented in the README (*"`Source_Line` = the line in SAP's export"*).
**69 = 68 SAP columns + 1 added by the extractor.**

- delimiter `,` · encoding **UTF-8 with BOM** (`ef bb bf`) — consistent with every other
  `.csv` deliverable in this archive and unlike the `.txt` ones
- header convention **`LABEL_ONLY`** — no technical field names anywhere
- header fingerprint `1a87c45bbcd1f940590785a5303a209218c2a12b67abc62dd306ab730e05a7eb`
- **0 duplicate header strings** (§3)

⚠ `discover_layout` classified four headers — `POH`, `SKU`, `OPU`, `RU` — as SAP field
names rather than labels, because they are short and all-caps. They are **ALV labels**.
This is the recorded *"an all-caps label is not a field name"* trap, and it must not
become a mapping claim.

---

## 3. POSITIONAL AND LABEL TRANSFER FROM ME2N_6400 ARE BOTH REFUSED

Measured head to head with `discover_layout` on both deliverables:

| | ME2N_6400 | ME2N_1885 |
|---|---|---|
| columns | 83 | **69** |
| convention | `LABEL_ONLY` | `LABEL_ONLY` |
| duplicate header strings | **14 groups** (`Item Category` ×3) | **0** |
| **positional header agreement** | — | **0 of 69** |
| shared header strings | — | **6** |

**0 of 69 positions agree, and only 6 header strings are even shared.** The two extracts
of the same T-Code use entirely different ALV header texts: 1885 carries SAP's short
technical headings (`Purch.Doc.`, `Doc. Date`, `Plnt`, `Crcy`, `OUn`), 6400 the long
descriptive ones (`Purchasing Document`, `Document Date`, `Currency`, `Order Quantity`).
Same T-Code, different displayed labels — the same per-extracting-user ALV variation
already recorded in this project for date formats and for the BOM.

So **R-67 refuses positional transfer** (0/69, not merely unproven), and label transfer
is refused too: of the 6 shared strings, `Item` and `Material` are among the labels 6400
*duplicates*, so even those carry no unambiguous meaning across the two files.

A map is scoped to its run, never to its T-Code — confirmed again, in the strongest form
yet measured (FBL1N 6400↔1885 was 1 of 177; this is 0 of 69).

ME2N_1885's columns must be named from their own headers and their own measured value
domains. **This report assigns no names.**

---

## 4. Row counts, measured with a real CSV reader

| measurement | value |
|---|---|
| header columns | 69 |
| **data rows (`csv.reader`)** | **8,719** |
| rows whose width ≠ 69 | **0** |
| physical lines (`splitlines`, header excluded) | 8,719 |
| subtotal file: data rows | **1,737** |
| subtotal file: `Total_Level` = `*` (one per PO) | **1,733** |
| subtotal file: `**` / `** (continued)` | 1 / 3 |

Physical lines equal CSV rows here, so this file has no embedded newlines — but the count
was still taken from a real reader, not from `splitlines()`.

Agrees with the README and with `reconciliation.csv` on all four counts: 8,719 item
lines, 1,733 purchase orders, 10,456 grid rows (8,719 + 1,737).

---

## 5. RECONCILIATION BASIS — identified and exact, 8 of 8

`subtotal_rows.csv` carries SAP's own ALV grand total, **one row per currency**. Its
header has 70 columns (`Total_Level` prepended), so its 0-based columns 13/14 are the
item file's `To be del. (2)` and `To be inv. (2)`. The totals are **not** in `Net Value`,
and that had to be established by summing candidates rather than assumed from position.

| currency | item rows | `To be del. (2)` | SAP | `To be inv. (2)` | SAP |
|---|---:|---:|---|---:|---|
| EUR | 3,940 | 96,202.66 | 96,202.66 **MATCH** | 85,985.91 | 85,985.91 **MATCH** |
| INR | 1,087 | 0.00 | 0.00 **MATCH** | 23,134.00 | 23,134.00 **MATCH** |
| LKR | 3,482 | 11,281,095.77 | 11,281,095.77 **MATCH** | 13,931,870.36 | 13,931,870.36 **MATCH** |
| USD | 204 | 24,090.16 | 24,090.16 **MATCH** | 24,690.16 | 24,690.16 **MATCH** |

**8 of 8 exact, to the cent, all four currencies, both columns.** SAP's grand-total row
also carries the item count **8,719** in its `Number` column — an independent count from
inside SAP, matching the reader's 8,719.

⚠ **`Net Value` has NO SAP control total.** The ALV grand total covers only the two
still-to-deliver / still-to-invoice *value* columns. `sum(Net Value)` per currency is
EUR 2,922,030.34 · INR 19,225,296.59 · LKR 1,051,674,036.19 · USD 1,454,142.94 — all
**unreconciled**, because SAP supplied nothing to compare them against. Those figures are
stated as measurements of the file, **not** as reconciled totals.

⚠ **Four currencies, so no single aggregate is valid** (R-68). `LKR` is new to this
archive's purchasing data.

---

## 6. ⚠ SOURCE DEFECT — 6 ROWS ARE COLUMN-SHIFTED, AND THE README'S EXPLANATION IS WRONG

Found by a value-domain check on `Crcy`. No structural check can see it (§6c).

### 6a. What was measured

`Crcy` holds **9** distinct values where it should hold 4 ISO codes. The five extras are
**amounts**: `750.00` (×2), `6,000.00`, `20,000.00`, `472,500.00`, `0.00`.

In those rows every value from position 11 (`To be del.`) onward is **shifted right by
one** relative to the header. Reading a clean row beside a shifted one at the same header
positions:

| header pos | clean row 7949 | shifted row 5845 |
|---|---|---|
| 10 `Quantity` | `1.000` | `''` |
| 11 `To be del.` | `0.000` | `1,500.000` ← the real quantity |
| 15 `Net Value` | `1,615.29` | `0.00` |
| 16 `Crcy` | `EUR` | `472,500.00` ← an amount |
| 17 `Net price` | `1,615.29` | `LKR` ← the currency |
| 18 `Type` | `ZI` | `315.00` |
| 19 `Cat` | `F` | `ZG` |
| 20 `POrg` | `9009` | `F` |
| 21 `PGr` | `G04` | `9009` |

Row **1831** is shifted by **two**, not one: position 10 holds `Paw` — a unit of measure,
which belongs in `OUn`.

### 6b. The TAB and the shift are INDEPENDENT conditions

The README says: *"7 short texts contain a TAB character. SAP's export splits such a
value into an extra unnamed column; it was joined back into Short Text with the TAB."*
That is one explanation offered for two different populations:

| condition | count | `Source_Line` |
|---|---:|---|
| TAB present in `Short Text` | **7** | 1829, 1830, 1831, 6111, 6618, 7949, 8520 |
| `Crcy` not an ISO code (shifted) | **6** | 1829, 1830, 1831, **5845**, 6111, 6618 |
| TAB **and** shifted | 5 | 1829, 1830, 1831, 6111, 6618 |
| **TAB, NOT shifted** (rejoin worked) | **2** | 7949, 8520 |
| **shifted, NO TAB** | **1** | **5845** |

So the rejoin **did** fire and **is** correct where it fired — rows 7949 and 8520 keep
their TAB inside `Short Text` and are perfectly aligned. And row **5845 is shifted with a
clean `Short Text` containing no TAB at all**, a cause the README never mentions.

The README's claim is therefore true of 2 of the 7 TAB rows, and explains neither the
full shifted set nor its mechanism.

### 6c. The shift is UNDETECTABLE STRUCTURALLY

- all 6 rows are **exactly 69 fields wide** — no width check can see them, unlike MB51's
  202 rows wider than their header
- the trailing columns (`RU`, `ReqmtPrio.`, `Smart No.`) are empty in **clean** rows too,
  so the row's tail proves nothing
- **0** rows in the file differ in field count

Only a **value-domain** check on a column with a closed domain finds it. `Crcy` has one.
This is why the extractor's own 9 checks — all genuine, all re-verified here — passed:
not one of them is a value-domain check.

### 6d. Reach: ~50 columns, and 10 columns are ENTIRELY artefact

The stray values propagate as far as position 60 (`Tax Jur.`). Measured per column,
splitting the populated rows into clean and shifted:

| column | populated | of which in a shifted row | **real population** |
|---|---:|---:|---:|
| `POH` | 6 | 6 | **0** |
| `Stk Seg.` | 1 | 1 | **0** |
| `TrackingNo` | 1 | 1 | **0** |
| `Agmt` | 5 | 5 | **0** |
| `Item (2)` | 1 | 1 | **0** |
| `VP Start` | 6 | 6 | **0** |
| `VPer.End` | 1 | 1 | **0** |
| `Req. Seg.` | 5 | 5 | **0** |
| `ConfItemNo` | 1 | 1 | **0** |
| `Tax Jur.` | 2 | 2 | **0** |

**Ten columns appear populated and hold no real data whatsoever.** Added to the 13
columns empty in every row, **23 of 69 columns have a real population of zero**; 46 carry
data.

This matters for typing, not only for counting. `VP Start` and `VPer.End` look like the
validity-period dates that ME2N_6400 declares — and their entire content is `0.000` / `0`
from shifted rows. Had the shift not been isolated first, they would have been declared
date columns and given quarantine flags for columns that hold nothing. The recorded
*"an empty column's type is absence of evidence"* lesson arriving from the opposite
direction: **a column's apparent evidence can belong to another column.**

### 6e. The reconciliation is unaffected — verified, not assumed

All 6 shifted rows carry `0.000` / `0.00` in both reconciled columns. Excluding them and
re-summing: **all 8 totals still MATCH exactly** (8,713 rows counted, 6 excluded).

So the shift neither breaks nor props up the reconciliation — which is precisely why it
survived. The defect sits in `Net Value`, `Net price`, `Type`, `Cat`, `POrg`, `PGr` and
~44 more, **none of which SAP supplied a total for.** The one place a shift would have
been caught by arithmetic is the one place it does not land.

### 6f. NO REPAIR IS PROPOSED

At least two distinct shift widths (one and two), no in-row discriminator establishing
where the inserted field came from, and for row 5845 no identified cause at all. Sliding
values back would write a reconstructed `Net price`, `Type` and `Cat` into the archive as
sourced business facts. That is the *"two plausible repair rules and nothing in the row to
choose between them"* situation, whose recorded remedy is to refuse the repair rather than
pick a rule.

**Recommendation: quarantine the 6 rows whole**, with the defect recorded per row, and
import the other 8,713. No record is discarded and the evidence is preserved. Owner
decision — §11 item 2.

---

## 7. Dates — one real date column, `MM/DD/YYYY`, no mixture

| | |
|---|---|
| real date columns | **1** — `Doc. Date` |
| form | **`MM/DD/YYYY`** in 8,719 of 8,719 |
| ISO-form values | **0** |
| empty | **0** |
| other forms | **0** |

**Month-first proven from the field maxima**, not assumed: field 1 never exceeds **12**;
field 2 reaches **31**, and exceeds 12 in **5,580 rows**. A day-first reading would fail
loudly past day 12 and silently return the wrong date for the 1st–12th.

Years: 2012 (51), 2013 (63), 2014 (111), 2015 (1,032), 2016 (1,412), 2017 (1,121), 2018
(481), 2019 (756), 2020 (1,256), 2021 (891), 2022 (942), 2023 (450), 2024 (153).

**Nothing before 2012.** The README's *"No POs for plant 1885 before 2012"* is confirmed
against the whole population. The requested range starts 2010-04-01, so coverage must be
advertised as **2012**, not 2010 — overstated coverage dates were already measured once in
this project (FBL5N@1885 advertised 32 months of non-existent coverage); the same error is
not repeated here.

**0 implausible years, 0 SAP null dates (`0001`/`0000`), 0 year-9999 high dates** — unlike
ME2N_6400, which had 442 date rejections of which 437 were `12/31/9999`.

`VP Start`, `VPer.End` and `QuotDdln` are **not** date columns here: §6d.

---

## 8. Plant, company code, and authorization

> *"ME2N has no company code field; 1885 is a plant on this system."* — README § Selection

Measured: **`Plnt` holds `1885` in all 8,719 rows, 1 distinct value. There is no company
code column among the 69.**

This is the project's recorded **company code ≠ plant code** rule arriving as a
source-data fact, and it is an open authorization question rather than something to settle
here. Every published dataset in `historical_data` is scoped by `company_code`, and RLS
enforces `company_code` + `source_system`. ME2N_1885 supplies a **plant**.

Assigning `company_code = '1885'` would assert that plant 1885 belongs to company 1885 —
an SAP organisational fact this extract does not contain and that must not be invented.
ME2N_6400 took its company code from its dataset identity rather than from a column, so
the precedent exists; it does not settle 1885, because the archive's company 1885 is Sri
Lanka (FBL3N/FBL5N, LKR) and this extract's plant 1885 is *"Colombo"* per the README.
Consistent — and **consistent is not verified.** §11 item 1.

Other organisational columns measured: `POrg` = `9009` (8,664) / `9004` (49); `PGr` = 10
values, `640` (4,386) and `II2` (3,648) dominant.

---

## 9. ATTACHMENTS — a full census, verified by hash, with a 3-PO gap

Owner rule: after each T-Code, verify data **and** attachments.

### 9a. A census, not a sample

`attachment_check_per_PO.csv` holds **one row for every one of the 1,733 POs** — the first
true census in this archive (ZFI114's zero-attachment finding came from 0.27% of
documents).

| `Attachment_check` | POs |
|---|---:|
| `attachments` | **10** |
| `no attachments` | **1,723** |

### 9b. ⚠ THE 1,723 ARE NOT ALL VERIFIED EMPTY

Splitting by the `Detail` column:

| `Detail` | POs | meaning |
|---|---:|---|
| `0 file(s) saved, 0 other entr(y/ies), 0 in list` | **1,720** | list opened, genuinely empty |
| `1 file(s) saved, 0 other entr(y/ies), 1 in list` | 10 | saved |
| **`no attachments (Attachment list not available)`** | **3** | **list could not be opened** |

The README's headline — *"the other 1,723 POs have none"* — collapses 1,720
**verified-empty** POs with 3 whose attachment list was **unavailable**. Those 3 are *not
established*, not *none*:

| PO | item lines | doc date | vendor |
|---|---:|---|---|
| `41983200` | 4 | 05/24/2021 | 1885 SGRE LANKA (PRIVATE) LIMITED |
| `41591251` | 9 | 04/08/2019 | 501134 Siemens Gamesa Renewable Powe… |
| `40778453` | 2 | 06/20/2014 | 232390 TOMSON'S ELECTRIC WORKS LTD |

Never derive attachment availability from a link row (owner §17) — and never from an
unreadable list either. Groups with **Q5**.

### 9c. Payloads verified BY HASH

Every payload re-hashed against the mapping's recorded SHA-256 **and** its recorded byte
size:

| | |
|---|---|
| mapping rows | 10 |
| **verified OK (hash and size)** | **10** |
| mismatch | **0** |
| missing | **0** |
| `Status` values | `{'SAVED'}` — 10 of 10 |
| distinct payload hashes | **7** |

The sharing matches the README exactly: `42351299`+`42351300` share one hash, and
`42352848`+`42352850`+`42359908` share another — the same e-mail attached to several POs in
SAP, each PO keeping its own copy. **This is the first dataset in the archive whose every
attachment payload has been re-hashed against the extractor's own record and agreed.**

### 9d. Already in the production store

All **10** rows are present in `Attachments/_index.tsv` under `ME2N_1885`, with hashes
equal to both the source mapping and this re-hash. (ME2N_6400 has **0** rows there,
consistent with its *never attempted* verdict.)

### 9e. Mechanism — and what it cannot see

Extraction was done by opening **all 1,733 POs in ME23N** (Services for Object →
Attachment list), because *"user SMOORTHY has no access to SE16N, SE16 or SE17"* — so
SAP's link tables could not be read. The README states the consequence itself: the list
*"normally also shows ArchiveLink documents… Without table access (TOA01–TOA03) that could
not be confirmed separately."*

This is the recorded two-subsystem structure: GOS (`SRGBTBREL`) and ArchiveLink
(`TOA01–03`) are independent paths. So **ArchiveLink coverage for ME2N_1885 is
unestablished for all 1,733 POs**, not only the 3. Needs SAP Basis; SAP is decommissioned.
Groups with **Q5**.

---

## 10. Per-column measurement (all 69)

`populated` counts non-blank values over all 8,719 rows. `shift-artefact` is the subset
belonging to one of the 6 shifted rows (§6). **`REAL population` is the only column worth
naming on.**

| pos | delivered header | populated | shift-artefact | REAL population | distinct (clean) |
|---:|---|---:|---:|---:|---:|
| 1 | `Source_Line` | 8719 | 6 | **8713** | 8713 |
| 2 | `Plnt` | 8719 | 6 | **8713** | 1 |
| 3 | `Purch.Doc.` | 8719 | 6 | **8713** | 1732 |
| 4 | `Doc. Date` | 8719 | 6 | **8713** | 850 |
| 5 | `D` | 1659 | 3 | **1656** | 2 |
| 6 | `Vendor/supplying plant` | 8719 | 6 | **8713** | 157 |
| 7 | `Item` | 8719 | 6 | **8713** | 468 |
| 8 | `Material` | 5013 | 0 | **5013** | 1726 |
| 9 | `Short Text` | 8719 | 6 | **8713** | 4112 |
| 10 | `Quantity` | 8714 | 1 | **8713** | 450 |
| 11 | `To be del.` | 8718 | 5 | **8713** | 62 |
| 12 | `To be inv.` | 8719 | 6 | **8713** | 66 |
| 13 | `To be del. (2)` | 8719 | 6 | **8713** | 190 |
| 14 | `To be inv. (2)` | 8719 | 6 | **8713** | 201 |
| 15 | `Net Value` | 8719 | 6 | **8713** | 4991 |
| 16 | `Crcy` | 8719 | 6 | **8713** | 4 |
| 17 | `Net price` | 8719 | 6 | **8713** | 3695 |
| 18 | `Type` | 8719 | 6 | **8713** | 5 |
| 19 | `Cat` | 8719 | 6 | **8713** | 1 |
| 20 | `POrg` | 8719 | 6 | **8713** | 2 |
| 21 | `PGr` | 8719 | 6 | **8713** | 8 |
| 22 | `A` | 3705 | 6 | **3699** | 4 |
| 23 | `POH` | 6 | 6 | **0** | 0 |
| 24 | `Stk Seg.` | 1 | 1 | **0** | 0 |
| 25 | `Rel` | 0 | 0 | **0** | 0 |
| 26 | `Matl Group` | 8713 | 0 | **8713** | 187 |
| 27 | `I` | 8718 | 5 | **8713** | 2 |
| 28 | `I (2)` | 799 | 6 | **793** | 1 |
| 29 | `TrackingNo` | 1 | 1 | **0** | 0 |
| 30 | `SLoc` | 4981 | 0 | **4981** | 6 |
| 31 | `OUn` | 8713 | 0 | **8713** | 24 |
| 32 | `Quantity (2)` | 5018 | 5 | **5013** | 216 |
| 33 | `SKU` | 5014 | 1 | **5013** | 6 |
| 34 | `Per` | 8713 | 0 | **8713** | 30 |
| 35 | `Agmt` | 5 | 5 | **0** | 0 |
| 36 | `Item (2)` | 1 | 1 | **0** | 0 |
| 37 | `Targ. Val.` | 8713 | 0 | **8713** | 1 |
| 38 | `TotOpenVal` | 8718 | 5 | **8713** | 1 |
| 39 | `Open value` | 8719 | 6 | **8713** | 1 |
| 40 | `Rel. value` | 8719 | 6 | **8713** | 1 |
| 41 | `Quantity (3)` | 8719 | 6 | **8713** | 3 |
| 42 | `OpenTgtQty` | 8719 | 6 | **8713** | 3 |
| 43 | `Rel. Qty` | 8719 | 6 | **8713** | 3 |
| 44 | `VP Start` | 6 | 6 | **0** | 0 |
| 45 | `VPer.End` | 1 | 1 | **0** | 0 |
| 46 | `QuotDdln` | 0 | 0 | **0** | 0 |
| 47 | `S` | 0 | 0 | **0** | 0 |
| 48 | `Coll. No.` | 14 | 0 | **14** | 3 |
| 49 | `Number` | 8713 | 0 | **8713** | 1 |
| 50 | `Ctl` | 798 | 5 | **793** | 1 |
| 51 | `Info Rec.` | 3161 | 1 | **3160** | 1324 |
| 52 | `Number (2)` | 0 | 0 | **0** | 0 |
| 53 | `Grp` | 0 | 0 | **0** | 0 |
| 54 | `Strat` | 0 | 0 | **0** | 0 |
| 55 | `Rel.stat` | 0 | 0 | **0** | 0 |
| 56 | `IStLoc` | 4862 | 0 | **4862** | 9 |
| 57 | `Name of Vendor` | 8713 | 0 | **8713** | 157 |
| 58 | `OPU` | 8718 | 5 | **8713** | 24 |
| 59 | `Tx` | 1425 | 6 | **1419** | 14 |
| 60 | `Tax Jur.` | 2 | 2 | **0** | 0 |
| 61 | `I (3)` | 0 | 0 | **0** | 0 |
| 62 | `Notified` | 8713 | 0 | **8713** | 3 |
| 63 | `Req. Seg.` | 5 | 5 | **0** | 0 |
| 64 | `ConfItemNo` | 1 | 1 | **0** | 0 |
| 65 | `Sort No.` | 0 | 0 | **0** | 0 |
| 66 | `Ext.H Cat.` | 0 | 0 | **0** | 0 |
| 67 | `RU` | 0 | 0 | **0** | 0 |
| 68 | `ReqmtPrio.` | 0 | 0 | **0** | 0 |
| 69 | `Smart No.` | 0 | 0 | **0** | 0 |

---

## 11. Open questions for the owner — nothing was decided here

| # | question |
|---|---|
| **1** | **`company_code` for a plant-only extract.** The 69 columns contain no company code (§8). May `ME2N_1885` be published with `company_code='1885'` on the basis of its dataset identity, as `ME2N_6400` was with `'6400'`? This is an SAP organisational fact the extract does not carry, so it is an owner ruling, not a measurement. Until it is answered the dataset cannot be scoped by RLS. |
| **2** | **The 6 shifted rows** (§6). Quarantine the rows whole (recommended, §6f), or hold the dataset? No repair is offered: two shift widths, no discriminator, and reconstructing `Net price`/`Type`/`Cat` would fabricate business facts. The reconciliation matches either way. |
| **3** | **Business column names.** 46 columns carry real data and must be named from this extract's own `LABEL_ONLY` headers — ME2N_6400's approved names cannot be transferred (0/69 positional, 6 shared labels, §3). A naming proposal is a separate deliverable. |
| **4** | **`Vendor/supplying plant` is a composite** — `'242809     Britex Safety House'`, code and name in one cell, while `Name of Vendor` carries the name separately. Split into two columns, or store as delivered? |
| **5** | **`Net Value` is unreconciled** (§5). SAP supplied grand totals for the two still-to-deliver/invoice value columns only. Is an unreconciled monetary column publishable, flagged as such? |
| **6** | **The 3 POs with an unreadable attachment list** (§9b), plus **ArchiveLink coverage unestablished for all 1,733** (§9e). Q5. |
| **7** | **`raw/` is promised by the README and absent** (§1a). Request it from the Extraction Team — it is the only possible in-archive source of technical field names for this extract. |

---

## 12. Corrections this report makes to earlier statements

1. **`Data/ME2N_1885` is 27 MB, not 199 MB.** An earlier figure stated in this session was
   wrong; `du` on the directory and the sum of the 17 files both give 27 MB.
2. **ME2N_1885 has 69 delivered columns, not 68.** The README's 68 is correct about *SAP*;
   the file adds `Source_Line`.
3. **The README's TAB explanation does not account for the shifted rows** (§6b). Its 9 SAP
   checks are all genuine and all re-verified here; this one narrative claim is not.
4. **The README's *"the other 1,723 POs have none"* overstates verification** by 3 POs
   (§9b).

---

## 13. What is NOT claimed here

- **No business column names.** §11 item 3.
- **No source mapping.** The extract carries no technical field names and `raw/` is absent,
  so no SAP field can be bound to any column from this evidence.
- **No import, no table, no migration.** Nothing was written to any database.
- **No repair of the 6 shifted rows.** §6f.
- **No company-code assignment.** §8.
- **No claim that `Net Value` is reconciled.** §5.
- **No claim that 1,723 POs have no attachments** — 1,720 are verified empty and 3 are
  unestablished. §9b.
