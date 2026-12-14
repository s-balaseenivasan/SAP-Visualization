# New Datasets — Inspection Report

**Date:** 2026-12-04 · **Status:** inspection only. No mapping activated, no
data imported, no source file modified.

Six new dataset directories appeared in `Data/`. All were opened read-only.
`KSB1_6400` is still downloading and is **not** covered here.

---

## 1. What arrived

| Dataset | Shape | Files | Columns | Data rows | Delimiter | Header convention |
|---|---|---|---|---|---|---|
| `J1IGSUBCON_6400` | transactional (subcontracting challans) | 1 CSV | 29 | **58,703** | `,` | LABEL_ONLY |
| `MKVZ_6400` | **vendor master** | 4 CSV | 25 / 187 / 83 / 65 | **15,375 / 15,046 / 11,712 / 11,712** | **`;`** | LABEL_AND_TECH |
| `VCUST_6400` | **customer master** | 5 CSV | 42 / 252 / 79 / 83 / 15 | **2,781 / 2,535 / 2,287 / 5,452 / 1,434** | **`;`** | LABEL_AND_TECH |
| `ZLO04_9004_9009_Export` | purchasing info records | 14 CSV | 9–81 | **1,141,067** | **`;`** | LABEL_AND_TECH |
| `ZMM173_6400` | **plant → company-code master** | 1 CSV | 19 | **91** | `,` | LABEL_ONLY |
| `ZMM173_1885` | **plant → company-code master** | 1 CSV | 19 | **5** | `,` | LABEL_ONLY |

Three are custom `Z*` transactions, which bear on **R-46** (seven custom
`Z*` transactions, structure unknown). Two of the seven are now profiled.

### 1.1 A new delimiter convention

`MKVZ`, `VCUST` and `ZLO04` are **semicolon-delimited**. The 15 previously
profiled datasets were all comma-delimited. Any ingestion path that assumes
`,` will read these as a single column. `sniff_delimiter` already picks the
delimiter by field count, so discovery handles it — but no code may hardcode
a comma.

### 1.2 Header quality is markedly better

`MKVZ`/`VCUST`/`ZLO04` carry the SAP field name in the header itself
(`Vendor (LIFNR)`), so field-name recovery is near-total **without** needing
a column map. Compare: the 15 older datasets recover 86.2% overall, and five
of them recover 0%.

---

## 2. Layout validation (R-67 procedure applied)

Each authoritative map was checked against its delivered extract before any
mapping was considered.

| File | Extract cols | Map entries | Position agreement | Verdict |
|---|---|---|---|---|
| `J1IGSUBCON_6400` | 29 | 29 | **29/29 (100%)** | **POSITION_VERIFIED** |
| `MKVZ list` | 25 | 25 | **25/25 (100%)** | **POSITION_VERIFIED** |
| `MKVZ LFB1` | 83 | 83 | **83/83 (100%)** | **POSITION_VERIFIED** |
| `MKVZ LFM1` | 65 | 65 | **65/65 (100%)** | **POSITION_VERIFIED** |
| `MKVZ LFA1` | 187 | 187 | 187/187 (100%) | **POSITION_VERIFIED** (see §2.1) |
| `VCUST list` | 42 | 42 | **42/42 (100%)** | **POSITION_VERIFIED** |
| `VCUST KNB1` | 79 | 79 | **79/79 (100%)** | **POSITION_VERIFIED** |
| `VCUST ADR6` | 15 | 15 | **15/15 (100%)** | **POSITION_VERIFIED** |
| `VCUST KNA1` | 252 | 252 | 252/252 (100%) | **POSITION_VERIFIED** (see §2.1) |
| `VCUST KNVV` | 83 | 83 | 83/83 (100%) | **POSITION_VERIFIED** (see §2.1) |

**All 10 files are POSITION_VERIFIED** (measured). That is a far better
result than the older datasets, where only 3 of 15 were byte-exact and
`KSB1_1885` agreed at just 27.7%.

### 2.1 Two of my own comparison bugs, and what they hid

My first comparison reported 16 mismatches. None were data problems.

**Bug 1 — namespaced fields.** 14 of the 16 came from a genuine gap in
`parse_header_cell`, fixed in §3.

**Bug 2 — I ran the header parser on the map heading.** The remaining 8
(`SCAC (SCACD)`, `URL (LFURL)`, `CNAE (CNAE)`, `TNEF (TNEF)`, …) came from
my comparison script applying `parse_header_cell` to the *column map's*
heading. A map heading like `SCAC` is a bare uppercase word, so the parser
correctly classified it as a technical name and returned no label — which my
script then compared against the extract's label and called a mismatch.

The parser was right; the comparison was wrong. A map heading is plain text
and must be normalised as text, not parsed as a header cell. Re-measured
correctly: **9 of 9 MKVZ+VCUST files agree at every position**, and the
technical names matched in all 8 cases from the start.

The lesson is the same one R-67 taught: a comparison that reports a
mismatch has to be checked before the *data* is blamed.

`J1IGSUBCON`'s map adds a **`Source of text`** column naming the SAP source
table (`J_1IG_SUBCON`) — provenance evidence not present in earlier maps.

---

## 3. Defect found in my own discovery code

The 16 apparent mismatches above were **not** data problems. They exposed a
real gap in `parse_header_cell`.

**SAP add-on fields carry a slash-delimited namespace** —
`/VSO/R_PALHGT`, `/BEV1/EMLGPFAND`, `/SAPCEM/DBER`. The pattern
`[A-Z][A-Z0-9_]{1,29}` rejected the leading slash, so the parser returned
`None` and **20 recoverable SAP field names across 4 files were being
dropped**. Silently discarding a source field is forbidden.

| Namespace | Occurrences | Files |
|---|---|---|
| `/VSO/` | 10 | `VCUST KNA1`, `VCUST KNVV` |
| `/BEV1/` | 8 | `VCUST KNVV`, `ZLO04 KONP` (×2) |
| `/SAPCEM/` | 2 | `VCUST KNA1` |

**Fixed** in `app/columns/discovery.py`; the pattern now admits
`/NAMESPACE/FIELD`. Also verified: a label that itself contains parentheses
survives intact — `Expiration date (MA) (ZZFECHASISTMA)` yields label
`Expiration date (MA)` and field `ZZFECHASISTMA`, because the field is taken
from the **last** parenthesised group.

Guarded against over-matching: `Some Label (not a field)`, `Total (sum)` and
`Amount (in INR)` still return no technical name. 7 new tests;
969 → 976 passing, no regressions.

---

## 4. `ZMM173` is the authoritative plant → company-code mapping

This is the most directly useful finding. The company-code ≠ plant-code rule
previously rested on an inference from KE5Z (51 plants observed in company
6400). `ZMM173` is the **actual mapping table**:

| Company code | Company name | Distinct plants |
|---|---|---|
| `6400` | SGRE Pvt. Ltd. | **61** |
| `1885` | — | **5** (`1885`, `1886`, `1887`, `1888`, `9956`) |

- **61 plants**, not 51 — plant-based filtering would drop even more data
  than previously measured.
- **Every plant maps to exactly one company code** (0 ambiguous), so the
  table is safe to use as a lookup.

### 4.1 A silent-wrong-answer hazard, now proven

**`6400` and `1885` are each simultaneously a plant ID *and* a company
code.** Plant `6400` → company `6400`; plant `1885` → company `1885`.

So a filter on the literal value `6400` applied to the **plant** column
instead of the company-code column returns **one plant's rows** rather than
the whole company's 61 plants — and returns data, not an error. This is the
quiet version of the rule, and it is now demonstrated with master data
rather than inferred.

### 4.2 Embedded-comma quoting hazard

`ZMM173_6400` contains the address value `",Redhills No.489 G.N.T. Road,"` —
a quoted field containing commas, in a comma-delimited file. Naive splitting
corrupts every subsequent column on that row. This is the R-08 class, which
quote-aware parsing already handles; noted so no shortcut reintroduces it.

---

## 5. Evidence bearing on Q20 (still PENDING)

`MKVZ` is the **vendor master**, so it speaks to what `LIFNR` means.

| Finding | Measured |
|---|---|
| `LIFNR` occurrences per MKVZ file | **exactly 1**, in all 4 files |
| `U_LIFNR` occurrences in MKVZ | **0**, in all 4 files |
| Duplicate SAP fields within any MKVZ file | **0** |
| Any other Q20 column present | **none** |

So in vendor master data there is **one** vendor field and **no** `U_LIFNR`.
This is consistent with `U_LIFNR` being an artifact of the FBL1N extract
rather than a distinct business concept — which aligns with the complete
1,392,252-row comparison showing `LIFNR` and `U_LIFNR` never disagree.

**This is still not a resolution.** It does not establish what the
extraction intended, and master-data structure does not define a line-item
extract's columns. **Q20 stays PENDING**; no business alias is assigned, and
no production fact table may expose the six columns.

### 5.1 Vendor master fully covers FBL1N — a usable result

| Measure | Value |
|---|---|
| MKVZ `LFA1` master vendor codes | **15,375** (all distinct) |
| Distinct `LIFNR` values in FBL1N_6400 (pos 28) | **11,208** |
| FBL1N vendors **absent** from the master | **0** |
| Coverage | **100.0%** |

Vendor codes are stored **unpadded** (lengths 4–7, no leading zeros),
consistent with R-12. A zero-padded lookup would return 0 rows.

**Why this matters for the pilot:** a vendor *name* can be sourced from the
master by joining on the vendor code, with complete coverage. It does **not**
unblock Q20 — the FBL1N vendor *column* stays blocked — but it means vendor
naming is not gated on Q20 if the master is treated as the source.

---

## 6. Evidence bearing on Q5 (attachments)

Every dataset now ships an `attachment_audit.csv`. Totals across all 11 that
have one:

| Measure | Value |
|---|---|
| Attachment audit rows | **4,321** |
| `Already downloaded = no` | **4,321** |
| `Already downloaded = yes` | **0** |
| `gos_objects_missing.json` expected-but-missing documents | **59** (20 objects, 3 datasets) |

**No attachment in any audit file is marked as downloaded.** Files do exist
on disk (`MKVZ_6400/attachments/` 93, `attachments_reused/` 689,
`VCUST_6400/attachments/` 18), so either the flag is not maintained or those
files came from a different path. This needs confirmation before any
attachment count is reported.

### 6.1 Zero-padding mismatch inside the audit files

| Measure | Value |
|---|---|
| Rows where `Object key` ≠ `SAP object id` | **4,281 of 4,321 (99.1%)** |
| Rows with a zero-padded `SAP object id` | **4,163** |

`Object key (in the export)` is unpadded (`110973`) while `SAP object id` is
10-character zero-padded (`0000110973`), and the vendor master stores the
code unpadded. Joining attachments to business records therefore requires
explicit padding normalisation — the exact R-12 failure mode, and it would
fail silently by returning 0 matches.

---

## 7. Open questions raised by this data

1. **Attachment download flag** — is `Already downloaded = no` accurate, or
   stale? 800 files exist on disk against 0 rows marked downloaded.
2. **Are the 59 missing GOS documents part of the Q5 24,944 backlog**, or a
   separate gap?
3. **`ZLO04_9004` vs `ZLO04_9009`** — two purchasing organisations
   (`9004` Gamesa India, `9009` Gamesa India Serv., per `ZMM173`). Are both
   in scope, and must they stay separate? Default per Q4: never combine.
4. **`J1IGSUBCON` date format** is `DD.MM.YYYY` throughout (sampled 4,000
   values, single format) — needs a full-file pass before that is asserted.
5. **`MKVZ`/`VCUST` are master data, not facts.** The archive's fact-oriented
   standards (partitioning, fiscal period, amounts) do not apply unchanged.
   A master-data handling standard is not yet defined.
6. **`VCUST_6400` is customer master under company 6400** — Q3 asks whether
   CJI3_6400's other-company rows should be visible to 6400 users; customer
   master scoping needs the same ruling.

---

## 8. What was NOT done

- No mapping activated; no `source_column_mapping` row approved.
- No data imported; no fact table created.
- No source file modified — all reads read-only.
- `sap_bench` untouched.
- These 6 datasets are **not** added to the 15-dataset coverage figures;
  86.2% / 1,105 / 2,312 still refer to the original 15.
- `KSB1_6400` not yet inspected — still downloading.
