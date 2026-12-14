# T-Code Requirements

**Phase 0 / Wave 3 — SAP business requirements**
Source: `UI Refer/SAP Visualization Report.xlsx`, sheet "SAP Visualization Report" (34 rows)
Received date in source: 04.12.2026 · Reviewed 2026-12-04
**This document completes Phase 0 Wave 0.3**, previously the only partial wave.

---

## 1. What the spreadsheet is

A business requirements tracker, one row per (company code × T-Code), with columns:

`Company Code │ Business Function │ User Response (owner) │ T-CODES │ Input Screen Data │ Status │ Received Date │ Remarks │ INPUTS`

The **INPUTS** column is the valuable part: it specifies the **selection-screen fields** each
T-Code must offer. Every row's Status is "Not Started" — this is the work-tracking baseline.

---

## 2. Scope confirmed: 24 T-Codes across 3 business functions

| | T-Codes | Status |
|---|---|---|
| **Specified** (inputs received) | FBL1N, FBL3N, FBL5N, KE5Z, KSB1, CJI3, MB51, ME2N, ME2M, ME2K, ME2J, QM03 | **12** |
| **Awaited** (inputs not received) | ZQM36, VCUST, COOIS, MKVZ, ZMM67, ZMM173, ME80FN, ZMM198, VA05, ZFI111, ZFI114, ZLO04 | **12** |
| **Total** | | **24** |

### 2.1 This answers Q7 concretely

The earlier answer to Q7 was "new T-Codes and new modules expected". Here is the actual list:

| New T-Code | Likely function | Business function |
|---|---|---|
| `VCUST` | Customer master list | Production / Warehouse |
| `COOIS` | Production order information system | Production / Warehouse |
| `MKVZ` | Vendor list (purchasing) | Production / Warehouse |
| `ME80FN` | Purchasing general analyses | Production / Warehouse |
| `VA05` | List of sales orders | Production / Warehouse |
| **`ZQM36`** | **Custom** — quality | Quality |
| **`ZMM67`, `ZMM173`, `ZMM198`** | **Custom** — materials management | Production / Warehouse |
| **`ZFI111`, `ZFI114`** | **Custom** — financial accounting | Production / Warehouse |
| **`ZLO04`** | **Custom** — logistics | *(row incomplete)* |

**Seven custom `Z*` transactions.** These matter disproportionately:

- No standard SAP documentation, no predictable field catalogue, no known grain.
- Output layout is unknowable until data arrives.
- They may not map to any existing business grain, which could mean **new grain tables**, not
  just new registry rows.

This is the strongest possible validation of ADR-003 (grain-based tables) and of the
metadata-driven registry: **onboarding `ZMM173` must be configuration, not a code change.**
It is also why Phase 2's exit criterion was tightened to "onboard a previously-unseen T-Code with
a new grain, zero code changes".

### 2.2 New business function: Production / Warehouse

Previously the data showed Finance (FI/CO/PCA/PS/MM) and Quality (QM). The spreadsheet adds
**Production / Warehouse** as a distinct function with 12 T-Codes and its own owners
(Vignesh Babu / Dinesh). This is a new **user population** with different access needs — relevant
to RBAC design (Phase 5) and to the `sap_pp` schema reserved in the brief.

---

## 3. Selection-screen specifications

Transcribed verbatim from the INPUTS column, then normalised. Source typos are preserved in the
quotes and corrected in the normalised view.

### 3.1 Pattern A — FI / CO line items
**T-Codes:** FBL1N (1885, 6400) · FBL3N (1885) · FBL5N (1885) · KE5Z (1885, 6400)

> *"Company code, G/L account (multiple data), Fiscal Year(multiple data), Posting Date(from & to), Document Date(from & to)"*

| Field | Type | Cardinality | Mandatory |
|---|---|---|---|
| Company code | key | single/multi | Yes |
| G/L account | key + F4 | **multiple** | No |
| Fiscal year | integer | **multiple** | No |
| Posting date | date | **from & to** | No |
| Document date | date | **from & to** | No |

### 3.2 Pattern B — Purchasing documents
**T-Codes:** ME2N (1885) · ME2M (1885, 6400) · ME2K (1885, 6400) · ME2J (1885, 6400)

> *"Company code, Supiler code, PO date(From & to ), Po status(multi select list), Matrial code( optinal), plant code(multi list), PO Group(multi list)"*
> ME2J adds: *"WBS element( multi list, optional)"*

| Field | Type | Cardinality | Mandatory |
|---|---|---|---|
| Company code | key | single/multi | Yes |
| Supplier code *(src: "Supiler")* | key + F4 | multi | No |
| PO date | date | **from & to** | No |
| PO status | enum | **multi-select list** | No |
| Material code *(src: "Matrial")* | key + F4 | multi | **Optional** (explicit) |
| Plant code | key + F4 | **multi-list** | No |
| PO group | key + F4 | **multi-list** | No |
| **WBS element** | key + F4 | multi-list | Optional — **ME2J only** |

### 3.3 Pattern C — Cost centre line items
**T-Code:** KSB1 (1885, 6400)

> Pattern A plus: *"Plant Code, Cost center(Multi Input), WBS Element(optional)"*

### 3.4 Pattern D — Project actual costs
**T-Code:** CJI3 (1885, 6400)

> 1885: Pattern A plus *"Plant Code, Profit center(Multi Input), WBS Element(optional), PO/WO/SO, Cost Center"*
> 6400: same, but *"PO, SO, WO"* listed as **three separate fields**

| Extra field | Notes |
|---|---|
| Plant code | |
| **Profit centre** | multi-input |
| WBS element | optional |
| **PO / WO / SO** | 1885 treats as one combined field; **6400 as three separate fields** — reconcile (Q18) |
| Cost centre | |

### 3.5 Pattern E — Material documents
**T-Code:** MB51 (1885)

> *"Plant, Storage Location, Posting Date, Movement Type, Material Doc. Year, Posting date, Doc Date"*

| Field | Notes |
|---|---|
| Plant | **No company code** — plant-scoped, consistent with measured `Plant = 6130` in MB51_6400 |
| Storage location | |
| Posting date | **listed twice in the source** — transcription duplicate |
| Movement type | multi-select expected (e.g. 101 GR, observed in data) |
| Material doc. year | |
| Document date | |

**Security note:** MB51 selection has no company code, but authorisation must still be enforced
on company code. This requires the **plant → company code mapping** already flagged as R-14, and
reinforces invariant I3 (filter on the data, not the selection screen).

### 3.6 Pattern F — Quality notification
**T-Code:** QM03 (1885, 6400)

> *"NC Number"*

Single field (non-conformance number). The simplest T-Code in scope — a good first vertical slice
for the generic engine, since it exercises the full pipeline with minimal selection complexity.

---

## 4. Conflicts with measured data

### 4.1 KE5Z's spec looks wrong for the report

The spreadsheet gives KE5Z Pattern A (company code, G/L account, fiscal year, posting/document
date). But KE5Z is the **profit-centre** actual line-item report, and the measured data
(`benchmark-results.md` §6B) carries `RPRCTR` (profit centre), `KOSTL` (cost centre), `WERKS`
(plant) and `LIFNR` (vendor) as first-class fields.

Notably, **CJI3 and KSB1 both got profit-centre / cost-centre selections but KE5Z did not** —
which looks like an omission rather than a decision, given KE5Z is the one report where profit
centre is the organising dimension.

**Recommendation:** add profit centre (multi), cost centre (multi) and plant to KE5Z. Flagged as
**Q19**.

### 4.2 Tracker says "Not Received" for data that already exists

| Row | T-Code | Company | Tracker | **Measured on disk** |
|---|---|---|---|---|
| 26 | MB51 | 6400 | **Not Received** | **26.06 GB, 25,395,582 records** |
| 29 | ME2N | 6400 | **Not Received** | **0.82 GB, 1,198,981 records** |

The data has been extracted but the *input requirements* have not been supplied. Reading the
tracker as a data-availability inventory would be wrong — it tracks **requirements**, not data.
Worth confirming (Q20) so these two are not mistakenly treated as out of scope.

### 4.3 Fiscal year selection is consistent with the measured convention

"Fiscal Year (multiple data)" works cleanly with the measured fiscal year
(R-41) — a multi-select year list maps 1:1 onto calendar years. No conflict.

### 4.4 Attachments are absent from the requirements

No row mentions attachments. Yet the data contains **718,771 attachment documents**, dedicated
`Attachment_Mapping.csv` files with pre-computed SHA-256, and `attachments_related_objects/`
trees keyed by SAP business object. The brief devotes Stage 8 to attachments.

Attachment display is therefore in scope from the brief and the data, but **absent from the
business requirements** — so the *selection* and *output* behaviour for attachments is
unspecified. Flagged as **Q21**.

### 4.5 Output columns — **RESOLVED: the Templates workbook supplies them**

The requirements spreadsheet covers inputs only. The **default output layouts live in a separate
file**: `Templates/VEPL_Bubka_VRP_SRP_GEP_Migration Templates.xlsx`. See §10 — **Q22 is answered.**

---

## 5. Consolidated selection-field catalogue

Every distinct field across all 12 specified T-Codes — the input metadata the registry must
support (Phase 6 Wave 2) and the search helps required (Wave 4).

| Field | Used by | Cardinality | F4 search help |
|---|---|---|---|
| Company code | all except MB51 | single / multi | ✅ |
| G/L account | FBL1N, FBL3N, FBL5N, KE5Z, KSB1, CJI3 | multi | ✅ |
| Fiscal year | FBL1N, FBL3N, FBL5N, KE5Z, KSB1, CJI3 | multi | — |
| Posting date | FBL1N, FBL3N, FBL5N, KE5Z, KSB1, CJI3, MB51 | **range** | date picker |
| Document date | FBL1N, FBL3N, FBL5N, KE5Z, KSB1, CJI3, MB51 | **range** | date picker |
| Supplier / vendor | ME2N/M/K/J | multi | ✅ |
| PO date | ME2N/M/K/J | **range** | date picker |
| PO status | ME2N/M/K/J | multi-select enum | dropdown |
| Material code | ME2N/M/K/J | multi, optional | ✅ |
| Plant | ME2N/M/K/J, KSB1, CJI3, MB51 | multi | ✅ |
| PO group | ME2N/M/K/J | multi | ✅ |
| WBS element | ME2J, KSB1, CJI3 | multi, optional | ✅ |
| Cost centre | KSB1, CJI3 | multi | ✅ |
| Profit centre | CJI3 *(KE5Z — see Q19)* | multi | ✅ |
| PO / WO / SO | CJI3 | single or three fields (Q18) | ✅ |
| Storage location | MB51 | single/multi | ✅ |
| Movement type | MB51 | multi | ✅ |
| Material doc. year | MB51 | single/multi | — |
| NC number | QM03 | single | ✅ |

**19 distinct fields; 11 need F4 search help.** All are expressible in the metadata-driven
registry — no T-Code here requires a custom query handler.

### 5.1 Reconciliation with the brief's §17

| Brief §17 capability | Required by these specs? |
|---|---|
| Single value | ✅ |
| Multiple values | ✅ — "multiple data", "multi list", "Multi Input" |
| From / To ranges | ✅ — all date fields |
| Wildcard matching | Implied (mockup shows `WTG-*`) |
| Date ranges | ✅ |
| Fiscal year selection | ✅ |
| Company code selection | ✅ |
| Vendor selection | ✅ |
| G/L account selection | ✅ |
| Search help (F4) | ✅ — 11 fields |
| Saved variants | ✅ — mockup "Variant" dropdown |
| **Include / exclude values** | ❌ **not requested** by the business |
| **Include / exclude ranges** | ❌ not requested |
| **Not equal / greater than / less than** | ❌ not requested |
| **Customer selection** | ❌ not requested (FBL5N spec says "G/L account", not customer) |

The brief asks for the full SAP select-options grammar; the business asked for a subset. Build the
full grammar in the engine (it is cheap once the metadata model exists) but **default the UI to
the requested subset**, with advanced operators behind a disclosure. Avoids presenting users with
a complex SAP range dialog they did not ask for.

Note the FBL5N anomaly: it is the **customer** line-item report, yet its spec says "G/L account".
Probably copy-paste from the FBL1N/FBL3N row. Folded into Q19.

---

## 6. Ownership and governance

| Business function | Owners | T-Codes |
|---|---|---|
| Finance | Kalyan GBS / Arul / Srikanth | FBL1N, ME2K, ME2J, ME2M, KE5Z, KSB1, CJI3 (both companies) |
| Finance | Balaji / Roshana | FBL3N, FBL5N, ME2N (1885) |
| Finance | Kalyan GBS / Prashad / Vignesh Babu | MB51 (1885) |
| Quality | Arun Prakash *(spelled "Praskash" in one row)* | QM03, ZQM36 |
| Production / Warehouse | Vignesh Babu / Dinesh | 12 T-Codes, all awaiting inputs |

These are the people to route Q18–Q22 to, and the UAT participants for Phase 11 Wave 5.

---

## 7. Data-quality notes on the spreadsheet itself

Minor, but they affect automated ingestion of this tracker into the registry:

| # | Issue |
|---|---|
| 1 | Typos: "Supiler" (Supplier), "Matrial" (Material), "optinal" (optional), "Praskash"/"Prakash" |
| 2 | MB51 lists "Posting Date" **twice** |
| 3 | Row 35 (`ZLO04`) has no company code, business function or owner |
| 4 | QM03 rows have a blank Received Date while all others show 04.12.2026 |
| 5 | CJI3 combines PO/WO/SO for 1885 but separates them for 6400 |
| 6 | Sheet2 is empty |
| 7 | INPUTS is free text, not structured — must be transcribed into the registry by hand, with business sign-off |

---

## 8. Impact on the implementation plan

| Area | Change |
|---|---|
| **Wave 0.3** | ✅ **Now complete** — selection-screen semantics documented |
| **Q7** | ✅ Answered concretely — 12 further T-Codes, 7 custom `Z*` |
| **Phase 2** | Scope confirmed: registry must absorb custom `Z*` transactions with unknown grains |
| **Phase 6 Wave 2** | Input metadata model must cover the 19 fields in §5 |
| **Phase 6 Wave 4** | Search help required for 11 fields |
| **Phase 8** | QM03 (one input field) is the ideal first vertical slice |
| **Phase 5** | New user population — Production / Warehouse — affects RBAC |
| **Open gap** | **Output column layouts unspecified for every T-Code** (Q22) |

### 8.1 Suggested change to Phase 8 ordering

The plan currently starts with FBL1N_6400 (1.39 M rows, 177 columns, 5 blank headers, 3 duplicate
labels). **QM03 is a better first slice**: a single input field, ~3,300 records, and it exercises
the complete path — registry → selection screen → query builder → grid → export — without
fighting data-quality issues simultaneously. Then FBL1N_6400 for scale and column complexity,
then FBL1N_1885 for the format outliers.

---

## 10. Default output layouts — `Templates/` workbook

**Source** `Templates/VEPL_Bubka_VRP_SRP_GEP_Migration Templates.xlsx`
**Structure** One sheet per T-Code. Row 1 = `T-Code │ <code>`. Row 3 = the ordered default
output column list.

### 10.1 Templates supplied

| Sheet | T-Code | Default columns |
|---|---|---:|
| Sales register | `/n/SGRE/SR_SD_SALE_REP` | **92** |
| FAGLL03H | `FAGLL03H` | **86** |
| FBL3N | `FBL3N` | 52 |
| Purchase register | `/n/SGRE/SR_MM_PUR_REG` | 52 |
| ZFI99 | `ZFI99` | 40 |
| FAGLL03 | `FAGLL03` | 33 |
| ME2N | `ME2N` | 29 |
| FBL1N | `FBL1N` | **27** |
| FB03 | `FB03` | 23 |
| S_P00_07000134 | `S_P00_07000134` | 18 |
| FBL5N | `FBL5N` | **15** |

### 10.2 Verified against the extracted data — the templates are a *positional prefix*

| T-Code | Template cols | Data cols | Positional prefix match | All present? |
|---|---:|---:|---|---|
| **FBL1N** | 27 | 177 | **27 of 27** ✅ | ✅ |
| **FBL3N** | 52 | 178 | **52 of 52** ✅ | ✅ |
| **ME2N** | 29 | 83 | **29 of 29** ✅ | ✅ |
| FBL5N | 15 | 177 | 0 — *dialect mismatch, see below* | via its own file ✅ |

> **The template is exactly the first N columns of the extract, in order.**

The extraction was deliberately designed this way: **template columns first, then the remaining
"all columns" appended.** That is a significant and welcome finding — the default layout needs no
guessing and no business workshop, because it is already encoded in the column order of the data.

**FBL5N is not an exception, just a different dialect.** Its `_all_177_columns.csv` uses
dialect D (`Heading (TECHNICAL)` — e.g. `Assignment (ZUONR)`, `Document Number (BELNR)`), so
plain-label matching fails. But the extraction also shipped
`FBL5N_1885_template_15_fields.csv`, whose header is **byte-identical to the workbook's FBL5N
template**. Confirmed by direct comparison.

**Matching rule for the registry:** normalise dialect D by stripping the trailing ` (TECHNICAL)`
before comparing, then match positionally first and by name as a fallback.

### 10.3 What this means for the platform

| Implication | Detail |
|---|---|
| **Q22 answered** | Default layouts are supplied, not to be invented |
| **Massive column reduction** | FBL1N users see **27 of 177** columns by default — not 177 |
| **Derivable, not hand-curated** | For prefix-matching datasets the default is "first N columns" |
| **Registry seed** | `tcode_output_layout` rows load straight from this workbook |
| **"All columns" stays available** | Full set behind the column chooser, per the brief's layout-fidelity requirement |
| **ME2M's 615 columns** | No template supplied — but the same prefix convention should apply. Verify when its template arrives |

### 10.4 Seven further T-Codes appear here for the first time

| T-Code | Report | Note |
|---|---|---|
| `FAGLL03` | G/L line items (new G/L) | Overlaps FBL3N functionally |
| `FAGLL03H` | G/L line item browser (HANA) | 86 default columns |
| `FB03` | Display document | Natural **document-detail drill-down target** |
| `S_P00_07000134` | Withholding tax report | |
| `ZFI99` | **Custom** FI report | |
| `/n/SGRE/SR_SD_SALE_REP` | **Custom** sales register | `/SGRE/` namespace |
| `/n/SGRE/SR_MM_PUR_REG` | **Custom** purchase register | `/SGRE/` namespace |

Two use a **customer namespace** (`/n/SGRE/…`), a form the T-Code registry must accept —
slashes and all — not just 4–8 character codes.

`FB03` is worth noting separately: it is the standard SAP document display transaction and maps
naturally onto the brief's **Document Detail Screen**, rather than being a list report.

### 10.5 Running T-Code total

| Source | Count |
|---|---:|
| Present in extracted data | 13 |
| Added by the requirements spreadsheet | +12 |
| Added by the Templates workbook | +7 |
| **Distinct T-Codes now in scope** | **~31** |

Up from the 3 the brief described. The registry must scale to this without code changes.

### 10.6 Duplicate labels appear in the templates too

The duplicate-header problem (R-11) is not confined to the raw extracts:

| Template | Duplicated labels |
|---|---|
| FAGLL03 | `G/L Account` ×2, `Item` ×2 |
| **FAGLL03H** | `Tax Code` ×4, `Item` ×4, `Name` ×2, `Name 2` ×2, `Fiscal Year` ×2, `G/L Account` ×2, `WBS Element` ×2, `User Name` ×2, `Trading Partner No.` ×2 |
| Purchase register | `Document Date` ×2, `Supplier` ×2 |
| S_P00_07000134 | `Supplier` ×3 |

So **output layouts must also be stored positionally with an occurrence index**, exactly as the
ingestion mapping does. Label-based column identity fails on both sides of the pipeline.

### 10.7 `VRP` / `SRP` / `GEP` / `GEI` — resolved: ignore

**Q24 answered:** *"only tcode and field to check, ignore vrp/srp/gep"*.

The workbook is to be read as **T-Code → field list only**. The `VRP`/`SRP`/`GEP`/`GEI` tokens in
the filename and in the data folders carry no modelling meaning. They are **not** source SAP
system identifiers and do **not** enter business keys, partitioning or RLS.

Consequence: no additional source-system axis is introduced. The source-system dimension remains
a single value per dataset until a genuine second SAP system appears. The tokens are retained as
free-text lineage only.

### 10.8 Deriving the 8 missing layouts (Q25 answered: apply the first-N convention)

**Q25 answered:** apply the same first-N-columns convention to the T-Codes without a template.

I applied it — and it works only where the extract contains a **detectable boundary** between the
template block and the appended "all columns" block. Two signals exist: a **dialect change**
(human labels → `TABLE-FIELD` technical names) and the **first duplicate label** (duplicates only
start once the full field catalogue is appended).

| T-Code | Cols | Boundary signal | Derived default | Confidence |
|---|---:|---|---:|---|
| **ME2M** | 615 | **Dialect change** — labels cols 1–68, then `EKKO-*`/`EKPO-*` from col 69 | **68** | **High** |
| **ME2K** | 122 | First duplicate label `WBS element` at col 33 | **32** | Moderate |
| **MB51** (6400) | 70 | First duplicate label `Sales Order` at col 25 | **24** | Moderate |
| ME2J | 126 | None — uniform dialect D throughout | — | ❌ |
| KE5Z | 98 | None — uniform dialect D throughout | — | ❌ |
| CJI3 | 114 | None — uniform dialect B throughout | — | ❌ |
| MB51 (1885) | 217 | None — mixed dialects, no duplicates | — | ❌ |
| KSB1 | — | No flat deliverable (`_report`/JSON style) | — | ❌ |

**ME2M is the clearest case and the most valuable**: columns 1–68 are the genuine ME2M ALV display
columns (Document Date, Purchasing Doc., Item, Material, Short Text, PO Quantity, …), and column
69 onward switches to the appended `EKKO-*` / `EKPO-*` field catalogue. That is unambiguously the
template boundary — **68 of 615 columns**, a 9× reduction.

**For the five with no signal**, the convention cannot be applied honestly — there is no boundary
to find, because those extracts were produced as a single uniform block. Proposed defaults below
are **business-sensible selections, not derivations**, and are marked as requiring confirmation.

#### Proposed default layout — KE5Z (26 of 98)

Includes profit centre per the confirmed scope change, and all three amount/currency pairs:

`Receiver CoCde (RBUKRS)` · `Fiscal Year (RYEAR)` · `Posting period (POPER)` ·
`Posting Date (BUDAT)` · `Document Date (BLDAT)` · `Document Number (DOCNR)` ·
`Document line (DOCLN)` · `Account Number (RACCT)` · `Acc.Text (RACCT_KTEXT)` ·
**`Profit Center (RPRCTR)`** · `Cost Center (KOSTL)` · `Functional Area (RFAREA)` ·
`Plant (WERKS)` · `Material (MATNR)` · `Quantity (MSL)` · `Base Unit of Measure (RUNIT)` ·
`In company code currency (HSL)` · `Curr. Key of CoCd Curr. (HSL_CURR)` ·
`In profit center local currency (KSL)` · `Curr. Key of PrCtr LC (KSL_CURR)` ·
`In transaction currency (TSL)` · `Debit/Credit Ind. (DRCRK)` · `Vendor (LIFNR)` ·
`Purchasing Document (EBELN)` · `Text (SGTXT)` · `User name (USNAM)`

#### Proposed default layout — CJI3 (22 of 114)

`BUDAT` · `BLDAT` · `GJAHR` · `BELNR` · `BUZEI` · `KSTAR` (cost element) · `OBJID` ·
`POBID` (WBS) · `PSPID` (project) · `WKGBTR` + `KWAER` · `WTGBTR` + `TWAER` ·
`MBGBTR` + `MEINH` (quantity) · `WERKS` · `MATNR` · `GKONT` (offsetting account) ·
`GKONT_LTXT` · `CEL_LTXT` (cost element text) · `AWTYP` · `USNAM` · `BLTXT`

Note CJI3 uses **pure technical names**, so the grid must resolve display labels from the field
mapping — otherwise users see `WKGBTR` instead of "Value in controlling-area currency".

#### Still required
ME2J, MB51 (1885) and KSB1 need either supplied templates or business confirmation. KSB1 has no
flat deliverable at all and needs its `_report`/JSON structure profiled first (R-22).

### 10.10 Nine further templates: `GEP - <TCODE>.XLSX`

The `Templates/` folder holds **nine more files** beyond the migration workbook, one per T-Code,
each containing a header row **and real sample data**:

| File | Columns | Size | Duplicate labels |
|---|---:|---:|---|
| `GEP - ZFI111.XLSX` | **102** | 36 KB | `Name` ×2 |
| `GEP - VA05.XLSX` | **81** | 33 KB | `Description` ×3, `Order Quantity` ×2, `Net value` ×2, `Status` ×2, `Translation Date` ×2, `Action` ×2 |
| `GEP - MB51.XLSX` | 68 | 11.2 MB | `Sales Order` ×2, `Sales order item` ×2 |
| `GEP - ME80FN.XLSX` | 56 | 63 KB | `Material` ×2, `Quantity` ×2 |
| `GEP - ZFI114.XLSX` | 53 | 137 KB | — |
| `GEP - ZMM67.XLSX` | 42 | 1.8 MB | `S` ×2, `WBS Element` ×2 |
| `GEP - MKVZ.XLSX` | 25 | 1.1 MB | — |
| `GEP - ZMM198.XLSX` | 21 | 116 KB | `Description` ×2 |
| `GEP - ZMM173.XLSX` | 19 | 12 KB | — |

These cover **9 of the 12 T-Codes previously marked "Not Received"**. Missing still: `VCUST`,
`COOIS`, `ZQM36`, `ZLO04`.

**MB51 is now resolved.** Its template is 68 columns, and its **first 24 match the MB51_6400
extract exactly, in order** — the same prefix convention, confirming the §10.8 derivation of 24
columns was along the right lines while the authoritative answer is the supplied 68.

Note: sample rows carry Excel date serials (e.g. `45382` ≈ April 2024), i.e. these are **recent
layout-defining extracts**, not archive data. They define structure, not content.

### 10.11 **Architecturally significant: two of these are master data, not transactions**

`ZMM173` and `ZMM198` are not line-item reports at all.

**`ZMM173` — plant directory (19 columns)**

`Plnt` · `Plant` · `CoCd` · `Company Code` · `PurchOrg` · `Purchasing Organization` ·
`Standard Purch. Org.` · `SOrg` · `Sales Organization` · address fields · `VendNoPlnt` ·
`CustNoPlnt` · `Cal` · `Val Group`

Sample row:
`6411 │ Service Plant Rep No G │ 6400 │ SGRE Pvt. Ltd. │ 9004 │ Gamesa India │ │ 6400 │ MADE India │ ,Redhills No.489 G.N.T. Road, │ │ 600052`

> **This is the plant → company code mapping, as data.** It directly supplies the mapping that
> risk **R-14** flagged as required (MB51 rows carry plant `6130`, not company `6400`, and MB51's
> selection screen has no company-code field — yet authorisation must still be enforced on
> company code). Plant `6411` → company `6400`. **R-14's missing input now exists.**

It also confirms company **6400 = "SGRE Pvt. Ltd."**, with purchasing org 9004 "Gamesa India" and
sales org 6400 "MADE India" — which explains the `/n/SGRE/…` customer namespace on the Sales and
Purchase register transactions.

**`ZMM198` — storage location directory (21 columns)**
`Plant` · `Description` · `Store Location` · `Description` · address · MRP area/scope fields ·
`Tax Jurisdiction` · `Language` · e-mail. Reference data for MB51's "Storage Location" selection.

**`MKVZ`** (vendor list) and **`VCUST`** (customer list) are likewise master-data reports.

#### Why this matters

ADR-003 assumed **transaction grains**. At least four T-Codes produce **master / reference data**
with entirely different characteristics:

| | Transaction grain | Master-data grain |
|---|---|---|
| Volume | 10⁵–10⁸ rows | 10²–10⁴ rows |
| Change rate | Immutable history | Slowly changing |
| Partitioning | By fiscal year | **None needed** |
| Primary use | Reporting | **Dimensions + F4 search helps** |
| Keys | Document + line | Entity key (plant, vendor, customer) |

**This is a welcome synergy rather than extra work.** The brief requires F4 search help for
vendor, customer, G/L account and cost centre (11 fields per §5), and these master-data T-Codes
are precisely the lookup sources. They should be loaded **early** — Phase 2 or 3 — because the
selection screens depend on them, not treated as just another report to onboard in Phase 8.

**Action:** `database-design.md` gains a master/reference-data schema (`sap_master`) alongside the
transaction grains. Recorded as **ADR-021**.

### 10.12 `ZFI114` — Indian statutory logistics register (53 columns)

`DC Date` · `Supplying Plant` · `Receiving Plant` · `Form JJ No.` · `Way Bill No` · `LR No` ·
`Vehicle No.` · `Consignor/Consignee GSTIN Number` · `Form 403` · `Form 49` · `ESUGAM NO` ·
`Nature of Transaction` · MIGO/PGI references

A delivery-challan and inter-state goods-movement register with Indian GST and state-permit
fields. A distinct grain again — logistics/tax documentation, not FI or MM line items — and it
carries **GSTIN and TIN numbers**, which are regulated identifiers. Flag for the data-protection
review in Phase 5.

### 10.13 Revised T-Code and grain inventory

| Source | T-Codes |
|---|---:|
| Present in extracted data | 13 |
| Added by the requirements spreadsheet | +12 |
| Added by the migration workbook | +7 |
| **Distinct T-Codes in scope** | **~31** |
| **With a default layout now defined** | **20** (11 workbook + 9 GEP) |
| **Still without a layout** | ME2J, MB51-1885, KSB1, CJI3, KE5Z, ME2K, ME2M, QM03, VCUST, COOIS, ZQM36, ZLO04 |

Known grains now include: FI line item · CO line item · PCA line item · material document line ·
PO item · PO schedule line · QM notification · **plant master** · **storage-location master** ·
**vendor master** · **customer master** · **logistics/GST register** · serial-number movement.

### 10.9 Confirmed scope additions

| Item | Decision | Consequence |
|---|---|---|
| **Profit-centre selection on KE5Z** | ✅ **In scope** | Add profit centre (multi), and by extension cost centre and plant, to KE5Z's selection screen. Corrects the omission noted in §4.1 — `RPRCTR` is a first-class field in the measured data |
| **Attachment indicators in the results grid** | ✅ **In scope** | Five-state indicator column (delivered / linked-not-fetched / exists-but-not-delivered / no-link / not-checked), per ADR-008. Never render "not delivered" as blank |
| **MB51-6400 and ME2N-6400** | ✅ **In scope** | Data already extracted (25.4 M and 1.2 M records). Only their input specs are outstanding — the tracker's "Not Received" refers to requirements, not data |
| **Language selector / i18n** | ❌ **Out of scope** | Single language (English). Remove the language selector from the login screen rather than ship a non-functional control. Closes Q15 |

---

## 9. Decisions required

| # | Question | Owner |
|---|---|---|
| **Q18** | CJI3: is PO/WO/SO one combined field (1885) or three (6400)? | Kalyan GBS / Arul / Srikanth |
| **Q19** | Should KE5Z gain profit-centre / cost-centre / plant selection? And is FBL5N's "G/L account" meant to be **customer**? | Finance owners |
| **Q20** | MB51-6400 and ME2N-6400 are "Not Received" in the tracker but their data is already extracted — in scope? | Vignesh Babu / Dinesh |
| **Q21** | Attachment display: which T-Codes show attachment indicators, and what should users be able to do with them? | All owners |
| ~~Q22~~ | ~~Default output columns per T-Code~~ | ✅ **ANSWERED** — supplied in `Templates/` workbook; verified as a positional prefix of the extracts (§10) |
| **Q23** | When are inputs expected for the 12 awaited T-Codes, especially the 7 custom `Z*`? | Vignesh Babu / Dinesh, Arun Prakash |
| ~~Q24~~ | ~~Are `VRP`/`SRP`/`GEP`/`GEI` source system IDs?~~ | ✅ **ANSWERED — ignore them.** T-Code and field list only (§10.7) |
| ~~Q25~~ | ~~Templates missing for 8 T-Codes~~ | ✅ **ANSWERED — apply first-N convention.** Derived for ME2M (68), ME2K (32), MB51-6400 (24); 5 have no detectable boundary (§10.8) |
| **Q26** | **ME2J, MB51-1885, KSB1 have no derivable default layout** — supply templates, or confirm the proposed selections? | All owners |
| **Q27** | Confirm the proposed KE5Z (26 cols) and CJI3 (22 cols) default layouts in §10.8 | Finance owners |
