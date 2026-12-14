# SAP field dictionary — technical name → short / medium / long text

**Built 2026-12-07** on owner instruction: *"create a dictionary for these technical
name, short name, medium name, long text its mapping first read all excel columns"*.

Read-only harvest over `Data/`. **Nothing was imported, no mapping was approved.**

| File | What it is |
|---|---|
| `sap_field_dictionary.csv` | **The dictionary.** 2,605 rows, one per SAP technical name, UTF-8 with BOM (opens correctly in Excel) |
| `_raw_harvest.json` | The unreduced harvest, kept so every row is traceable to its source file |

---

## 1. ⚠ READ THIS FIRST — SAP's three DDIC texts are NOT in the archive

You asked for **short / medium / long text**. In SAP those are three columns of
`DD04T`/`DD03T` (the data-element text tables), maintained per data element and per
language.

**`DD04T` and `DD03T` were never extracted, and SAP is decommissioned.** Searched the
whole archive: there is no DDIC *text* extract of any kind. What does exist:

- **19 `DD03L` extracts** (the field *catalogue*, not texts) covering `COBK`, `COEP`,
  `EKKO`, `EKPO`, `EKKN`, `VBAK`, `VBAP`, `J_1IG_SUBCON`, `J_1IG_SUB_INV`. Four carry
  the full 30-field row, giving **`DATATYPE`, `LENG`, `DECIMALS`, `DOMNAME`,
  `ROLLNAME`, `KEYFLAG`, `NOTNULL`, `CHECKTABLE`** — real DDIC metadata for **988**
  fields.
- **ALV column headings** from every column map and delivered header — these are what
  SAP *displayed*, which is the short-text family.

**So the three text columns in this dictionary are NOT SAP's DD04T texts.** They are
**observed ALV headings, assigned to a length band**:

| Column | Rule | Meaning |
|---|---|---|
| `short_text` | first observed heading ≤ 10 chars | SAP's own short-field convention |
| `medium_text` | first observed heading 11–20 chars | medium convention |
| `long_text` | first observed heading > 20 chars | long convention |

**A band is left EMPTY when no heading of that length was observed.** Nothing is padded,
stretched or invented — a fabricated medium text would be indistinguishable from a real
SAP one, which is exactly the failure this project forbids.

### How many bands are actually populated

| Bands observed | Technical names |
|---|---|
| 3 of 3 | **13** |
| 2 of 3 | 279 |
| 1 of 3 | **1,762** |
| 0 of 3 | 551 (DDIC metadata only, or no evidence) |

**The honest summary: 1,762 names have exactly one observed heading.** For those, one
band is filled and the other two are blank. Getting all three for every field needs
`DD04T`, which would need SAP — Q5's situation: a Basis task against a decommissioned
system.

## 2. What the dictionary contains

2,605 distinct technical names, harvested from six evidence classes:

| Class | Source | Contributions |
|---|---|---|
| A | `Columns.xlsx` with explicit `Heading` + `SAP field` columns | 1,301 |
| B | `.tsv`/`.csv` with a declared `Technical name` column | 11,464 |
| C | Column lists whose header uses the `Label (FIELD)` form | 435 |
| D | **`DD03L` JSON — real DDIC metadata** | 3,714 |
| E | **ZFI114's `POSITION_VERIFIED` column map** | 53 |
| F | Delivered headers in `LABEL_AND_TECH` form, archive-wide | 1,687 |

Coverage: **2,552** names carry at least one heading; **1,081** carry DDIC metadata;
**122** carry neither (see §5).

### Columns

`technical_name` · `short_text` · `medium_text` · `long_text` ·
`text_bands_observed` · `heading_consistency` · `all_observed_headings` ·
`heading_count` · `table_qualified_headings` · `data_element` · `sap_datatype` ·
`length` · `decimals` · `domain` · `check_table` · `key_field` · `sap_tables` ·
`datasets` · `dataset_count` · `evidence` · **`business_name_english`** ·
`approval_status` · `sources`

**`business_name_english` is deliberately EMPTY in every row.** That is the Q17
owner-approved name, and Q17 forbids auto-approval. This dictionary is the *input* to
that decision, not the decision.

## 3. ⚠ 129 names have DIVERGENT headings — these need your ruling

`heading_consistency` classifies every name with more than one observed heading:

| Value | Count | Meaning |
|---|---|---|
| `SINGLE` | 1,650 | one heading observed |
| `CONSISTENT` | 275 | all headings are abbreviations of the longest (`QuotDdln` / `Quotation Deadline`) — same concept |
| **`DIVERGENT`** | **129** | headings are **not** abbreviations of each other — possibly different concepts |
| `NONE` | 551 | no heading |

Consistency is tested by subsequence: `ClgI` is an abbreviation of `Clearing item`
(every character appears in order), so that group is `CONSISTENT`. `Order` is **not** an
abbreviation of `Network`, so `AUFNR` is `DIVERGENT`.

The divergent cases that matter most, by breadth:

| Field | Datasets | Observed headings |
|---|---|---|
| **`EBELN`** | 18 | `PO` · `P.O Number` · `Purch.Doc.` · `Purchase Order` · `Purchasing Doc.` · `Purchasing Document` |
| **`AUFNR`** | 15 | `Order` · **`Network`** · `Production Order` |
| `LIFNR` | 13 | `Vendor` · `Supplier` · `Vendor Number` |
| `MEINS` | 12 | `BUn` · **`OUn`** · `Base Unit` · **`Order Unit`** · `Base Unit of Measure` |
| `MENGE` | 11 | `Quantity` · `PO Quantity` · `Order Quantity` · `Reqmts quantity` |
| **`ERNAM`** | 10 | `Created by` · `Entered by` · `SAP Username` |
| **`SGTXT`** | 10 | **`Name`** · **`Text`** |
| **`VBELN`** | 10 | `SD Doc.` · `Bill.Doc.` · `Sales Document` · `Billing Document` · `Outbound Invoice Number` |
| **`BEZEI`** | 2 | **`Description`** · **`Consignor State`** |

⚠ **`EBELN` confirms a recorded project fact from a new direction.** The archive
labels it `Purchase Order` in some datasets and `Purchasing Document` in others — and
the measurement already recorded is that `BSTYP` carries `F` (purchase order,
1,173,726) **and** `L` (scheduling agreement, 25,255), so **25,255 rows are not POs**.
The datasets calling it `Purchase Order` are the ones that would mislead. Proposed
canonical name `purchasing_document_number` is still pending your ruling.

⚠ **`AUFNR` → `Order` vs `Network` and `BEZEI` → `Description` vs `Consignor State`
are the dangerous shape**: one technical field presented under two unrelated business
names. Picking either silently would invent a business meaning. Compare the recorded
`BELNR`/`DOCNR` decision, where a single `document_number` concept **would have implied
they were joinable** and the registry therefore holds two distinct names.

## 4. ZFI114 and ZFI111 coverage — and why they differ so much

| Dataset | Names in the dictionary | With a short text | Divergent |
|---|---|---|---|
| `ZFI114_6400` | **54** | 26 | 9 |
| `ZFI111_6400` | **8** | 0 | 0 |

**ZFI114 contributes 54 for a 53-column map.** The 54th is `UOM`, which comes from the
*delivered header* as a `_BARE_TECH` false positive, while the map supplies the real
field **`VRKME`**. Both are present and both are correct records of what their source
says.

**ZFI111 contributes only 8, and all 8 are false positives** (`VAT`, `CST`, `TCS`,
`SGST`, `CGST`, `IGST`, `UGST`, `UOM`). ZFI111 has **no column map at all** and its
deliverable is `LABEL_ONLY`, so the archive records **no technical name for any of its
105 columns**. That is a real gap, not a harvest failure: mapping ZFI111 cannot be
grounded in SAP field names the way ZFI114 can.

## 5. The 122 `NO_EVIDENCE` rows ARE the parser defect

122 names carry neither a heading nor DDIC metadata. Inspecting them rediscovered,
independently, the defect already recorded in
`docs/reports/bare-tech-false-positive-2026-12-07.md`: `VAT`, `CST`, `TCS`, `SGST`,
`CGST`, `IGST`, `UGST`, `UOM`, `BP`, `DD`, `UUID`, `SKU`, `POH`, `RU`, `SU`, `SG`,
`RI`, `PM`, `PE`, `NP`, `JV`, `IK1`, `FA`, `ET`, `CA`, `BE`, `BA`, `SCK` …

These are **business abbreviations that `parse_header_cell` misread as technical field
names** because `_BARE_TECH` matches any all-caps token. They appear in this dictionary
as technical names only because that is how the parser classified them. `approval_status
= NO_EVIDENCE` marks them; they must **not** be treated as SAP fields.

## 6. ⚠ Two measured traps in building this

**(1) My first harvest produced 4,977 names, and 3,076 were contamination.** A fallback
branch read "bare technical names, one per line" from any file without a declared
technical column — but `MB51_1885_…_flat_list_all_fields.csv` and
`DR509_QMEL_all_fields.csv` are **data extracts**, not column lists. The fallback read
their **data rows**, so usernames (`ACHAKRAVARTH`, `ACHANDRASEKA`) and values (`A`,
`A1`, `AB`, `ACC0149`) entered the dictionary as SAP fields.

Caught by comparing against the recorded 1,105 distinct SAP fields: 4,977 was
implausible. Rebuilt to require **declared evidence** — an explicit technical-name
column, the `Label (FIELD)` header form, or a DD03L row. Result 2,605, contamination
gone, verified by re-testing every known-bad name.

*A shape that matches is not evidence. `ACHAKRAVARTH` satisfies
`^[A-Z][A-Z0-9_]{1,29}$` perfectly.*

**(2) The first `long_text` column was the label plus its own technical name.**
`AUFPL` came out as `long='Plan no.f.oper. (AUFPL)'`. My cleaner stripped a trailing
`(2)` but not a trailing `(TECHNICAL_NAME)`, so the `LABEL_AND_TECH` form leaked into
the text. Fixed, and now **asserted**: the build fails if any text field still carries a
`(TECH)` suffix or a table-qualified form such as `EKPO-BUKRS`.

Table-qualified headings are kept, separately, in `table_qualified_headings` — they are
provenance, not business names.

**(3) My own hardened assertion still had a hole, and the CSV showed it.**
After fixing (2) I asserted that no text may be table-qualified, using
`^[A-Z][A-Z0-9_]{1,9}-[A-Z][A-Z0-9_]+$`. The first published row was
`/BEV1/NEDEPFREE` with `medium_text = 'EKPO-/BEV1/NEDEPFREE'` — the pattern requires
`[A-Z]` after the dash, so a **namespaced** field (`EKPO-/BEV1/…`) passed the filter
*and* the assertion. Found by reading the actual output rather than trusting the
exit code.

The regex now admits the namespace, and a third independent assertion rejects any text
containing `-/` at all. **An assertion that shares its author's blind spot is not a
check** — so the final build asserts three different ways on every one of the three
text columns.

## 7. What this does and does not unblock

**Does:** gives every `label_map` decision a grounded starting point — the technical
name, every heading SAP actually displayed, the DDIC type and length where known, which
datasets use it, and whether the archive is self-consistent about its meaning.

**Does not:** supply `business_name_english`. Every row is `AWAITING_OWNER` or
`NEEDS_ADJUDICATION`. Q17 requires owner approval and forbids auto-approval, and 129
names have divergent evidence that no measurement can settle.

**Nothing here is a mapping and nothing was imported.**
