# FBL1N — Column Evidence Record

**Created:** 2026-12-05 · **Process:** `docs/architecture/standards.md`
§ *Column verification — MANDATORY before any naming question is escalated*

Produced by investigating the project's own files **before** escalating.
Covers the six Q20 columns of FBL1N_6400 and the corroborating columns of
FBL1N_1885. No source file was modified; all files opened read-only.

**Evidence classes used:** `verified` (measured over the complete
population, corroborated independently) · `inferred` (measured, single line
of evidence) · `proposed` (naming suggestion, not approved).

---

## 0. Files consulted

| File | Rows | Cols | Convention | Contribution |
|---|---|---|---|---|
| `Data/FBL1N_6400/FBL1N_6400_2009-07-01_2024-03-31.csv` | 1,392,252 | 177 | `LABEL_ONLY` | the population under question |
| `Data/FBL1N_6400/Columns.xlsx` | — | — | map | `Lines filled` per position |
| `Data/FBL1N_1885/.../deliverables/csv/FBL1N_final_dataset.csv` | 11,688 | **182** | `LABEL_AND_TECH` | **supplies the technical names 6400 omits** |
| `Data/FBL1N_1885/.../work/columns.tsv` | 177 | — | map | **rejected** as positional authority: describes a 177-col raw export, not the 182-col deliverable |
| `Data/FBL1N_1885/.../summary.txt` | — | — | report | `Result INCOMPLETE`; 81 all-empty columns; selection `layout 1SAP + every hidden column` |

**Layout verdict between the two extracts: `INCOMPATIBLE.`**
Positional label agreement **1 / 177**. Fingerprints `1485468144abecb7`
(6400) vs `79068a24acef3dee` (1885). **No position was transferred.**
Pairs were resolved by *shared label*, which is layout-independent.

---

## 1. `Cleared/open items symbol` — position 29 (FBL1N_6400)

| # | Field | Value |
|---|---|---|
| 1 | T-Code / company | FBL1N / 6400 |
| 2 | Source file / run | `FBL1N_6400_2009-07-01_2024-03-31.csv`, single run |
| 3 | Delivered position | **29** |
| 4 | Delivered header | `Cleared/open items symbol` |
| 5 | SAP field, and how established | **`ICO_AUGP`** — from `Columns.xlsx` position 29, **corroborated** by FBL1N_1885 where the identical label resolves to `ICO_AUGP` inline |
| 6 | Header convention | `LABEL_ONLY` (no technical names in the file) |
| 7 | Layout verdict | 6400 map agrees at position 29; cross-company layout `INCOMPATIBLE` (semantic use only) |
| 8 | Evidence consulted | `Columns.xlsx` (position, `Lines filled = 0`); FBL1N_1885 deliverable (technical name + populated values) |
| 9 | Population | **0 / 1,392,252** populated; 1 distinct value (empty string) |
| 10 | Value domain | Always `empty_string` — **not** whitespace, zero, sentinel or an absent column. In FBL1N_1885: `@5B\QCleared@` ×11,216, `@5C\Qopen@` ×472 — SAP ALV icon syntax `@<icon-id>\Q<tooltip>@` |
| 11 | Corroborating column | In FBL1N_1885, 1:1 with `SYM_AUGP` (2 combinations, 0 exceptions) and with `AUGBL` (clearing document) populated/empty, 0 exceptions |
| 12 | Cross-company result | **Empty in 6400, populated in 1885.** 1885 proves it is a distinct field carrying a *rendered icon* |
| 13 | Proposed name | **none** — presentation artefact. Retain as provenance only |
| 14 | Evidence class | **verified** (distinct from `SYM_AUGP`); naming decision `proposed` |
| 15 | Approval status | Q20 pair **RESOLVED INTERNALLY**. `clearing_status` sourced from `SYM_AUGP` is a **proposal** awaiting owner approval |

## 2. `Cleared/open items symbol` — position 100 (FBL1N_6400)

| # | Field | Value |
|---|---|---|
| 1 | T-Code / company | FBL1N / 6400 |
| 2 | Source file / run | as above |
| 3 | Delivered position | **100** |
| 4 | Delivered header | `Cleared/open items symbol` (identical to position 29) |
| 5 | SAP field, and how established | **`SYM_AUGP`** — `Columns.xlsx` position 100, corroborated by the FBL1N_1885 inline name |
| 6 | Header convention | `LABEL_ONLY` |
| 7 | Layout verdict | as above |
| 8 | Evidence consulted | as above |
| 9 | Population | **0 / 1,392,252** populated |
| 10 | Value domain | Always `empty_string` in 6400. In FBL1N_1885: **`E` ×11,216, `U` ×472** — single-character status code. `U` consistent with SAP's *unausgeglichen* (not cleared) |
| 11 | Corroborating column | **`AUGBL` (Clearing Document): `E` ⟺ populated (11,216), `U` ⟺ empty (472), zero exceptions.** A cleared item has a clearing document; an open item does not |
| 12 | Cross-company result | Empty in 6400; in 1885 **differs from `ICO_AUGP` in every one of 11,688 rows** |
| 13 | Proposed name | **`clearing_status`** — domain `E` = cleared, `U` = open |
| 14 | Evidence class | **verified** (meaning corroborated against `AUGBL`); name **proposed** |
| 15 | Approval status | **Not activated.** Needs owner approval. Column stays blocked meanwhile |

**Pair conclusion:** `ICO_AUGP` and `SYM_AUGP` are **two distinct fields
encoding one concept in two representations** (icon / code), **not**
duplicate columns. Expose the concept once, from the code.

## 3. `Vendor` — position 28 (FBL1N_6400)

| # | Field | Value |
|---|---|---|
| 1 | T-Code / company | FBL1N / 6400 |
| 2 | Source file / run | as above |
| 3 | Delivered position | **28** |
| 4 | Delivered header | `Vendor` |
| 5 | SAP field, and how established | **`LIFNR`** — `Columns.xlsx` position 28; FBL1N_1885 confirms the label `Vendor` resolves to `LIFNR` and `U_LIFNR` there too |
| 6 | Header convention | `LABEL_ONLY` |
| 7 | Layout verdict | cross-company `INCOMPATIBLE`; resolved by label, not position |
| 8 | Evidence consulted | `Columns.xlsx`; FBL1N_1885 deliverable; MKVZ vendor master (`LFA1`) |
| 9 | Population | **1,378,667 / 1,392,252** populated (13,585 empty); **11,209** distinct incl. empty |
| 10 | Value domain | 100% numeric. Lengths: 6 ×1,336,155 · 7 ×42,512. **Zero** values with a leading zero — stored **unpadded** |
| 11 | Corroborating column | MKVZ `LFA1` master: 15,375 vendors; **100.0%** of FBL1N vendor values present, 0 missing |
| 12 | Cross-company result | 1885: `LIFNR` == `U_LIFNR` in **11,688 / 11,688** rows |
| 13 | Proposed name | `vendor_code` (owner-prescribed for `LIFNR`) — **withheld**, see 15 |
| 14 | Evidence class | **inferred** — the field identity rests on the map plus label corroboration; the *pair relationship* is unresolved |
| 15 | Approval status | **PENDING (Q20).** Excluded from approval batch 1. **No production fact table may expose it.** |

## 4. `Vendor` — position 84 (FBL1N_6400)

| # | Field | Value |
|---|---|---|
| 1–8 | as position 28, except: | |
| 3 | Delivered position | **84** |
| 5 | SAP field | **`U_LIFNR`** |
| 9 | Population | **1,378,667 / 1,392,252**; **11,209** distinct |
| 10 | Value domain | **Byte-identical distribution to position 28**: 100% numeric, lengths 6 ×1,336,155 / 7 ×42,512, 0 leading zeros |
| 11 | Corroborating column | identical to position 28 across the full population |
| 12 | Cross-company result | 1885: equal to `LIFNR` in **11,688 / 11,688** rows |
| 13 | Proposed name | **none assigned** |
| 14 | Evidence class | **inferred** |
| 15 | Approval status | **PENDING (Q20) — the one question that genuinely needs the Extraction Team** |

**Pair conclusion:** equality reproduced across two independent extractions
(**1,390,355** populated rows agreeing, **0** differences). **This is not
equivalence.** A field may duplicate another at extraction and still differ
in meaning (partner vs invoicing vendor). **Stays PENDING.**

## 5. `User Name` — position 24 (FBL1N_6400)

| # | Field | Value |
|---|---|---|
| 3 | Delivered position | **24** |
| 4 | Delivered header | `User Name` |
| 5 | SAP field, and how established | **`U_USNAM`** — `Columns.xlsx` position 24; FBL1N_1885 confirms `User Name` resolves to `U_USNAM` / `U_SNAME` |
| 9 | Population | **1,392,252 / 1,392,252** — populated in **every** row; **180** distinct |
| 10 | Value domain | Mixed alphanumeric uppercase; lengths **5–12** (12 ×442,374; 11 ×421,933; 8 ×307,076); 23,766 purely numeric values; 0 leading zeros |
| 11 | Corroborating column | position 37 is empty in every row — the two cannot be the same field |
| 12 | Cross-company result | 1885: `U_USNAM` (pos 162) populated in all 11,688 rows, 37 distinct; `U_SNAME` (pos 158) empty in all |
| 13 | Proposed name | **`entered_by_user_id`** — *proposal*. Holds user **IDs**, not names, despite the label |
| 14 | Evidence class | **verified** (not a duplicate pair); name **proposed** |
| 15 | Approval status | Pair **RESOLVED INTERNALLY**; the name needs owner approval |

## 6. `User Name` — position 37 (FBL1N_6400)

| # | Field | Value |
|---|---|---|
| 3 | Delivered position | **37** |
| 5 | SAP field | **`U_SNAME`** |
| 9 | Population | **0 / 1,392,252** |
| 10 | Value domain | Always `empty_string`; matches `Columns.xlsx` `Lines filled = 0` |
| 11 | Corroborating column | position 24 populated in every row |
| 12 | Cross-company result | 1885: also **empty in all 11,688 rows** — reproduced independently |
| 13 | Proposed name | **none** — no observed values in either company |
| 14 | Evidence class | **verified** (empty in both companies) |
| 15 | Approval status | Pair **RESOLVED INTERNALLY** — not a duplicate. Field carries no data; **mandatory-class if ever populated**, so not eligible for permanent exclusion |

---

## 7. Position ordering carries no meaning — measured

| Pair | Populated member in 6400 | Populated member in 1885 |
|---|---|---|
| `U_USNAM` / `U_SNAME` | position **24** (the lower) | position **162** (the higher) |

The populated member sits at the lower position in one extract and the
higher in the other. **Positional or ordinal reasoning about pair members
is invalid.** This is independent of the 1/177 layout result and confirms
it.

## 8. Additional finding — a second icon pair (not Q20)

`ICO_DUE` (pos 8, `Net due date symbol`) and `ICO_DUE1` (pos 126,
`Discount 1 due date symbol`) in FBL1N_1885 are **identical in all 11,688
rows** (`@AG\QOverdue@` ×471, empty ×11,217).

**Different labels, so not a Q20 pair.** But cross-tabulated against
`SYM_AUGP`: **471 of 472** open items are overdue and **one open item is
not yet past its due date** — proving the due-date status is genuinely
independent of the clearing status despite 99.8% correlation. Their
complete value equality is exactly the pattern that must not be mistaken
for equivalence. **Recorded as a watch item**; no name assigned.

## 9. Net effect on Q20

| Pair | Status |
|---|---|
| `ICO_AUGP` / `SYM_AUGP` | **RESOLVED INTERNALLY** |
| `U_USNAM` / `U_SNAME` | **RESOLVED INTERNALLY** |
| `LIFNR` / `U_LIFNR` | **PENDING** — Extraction Team |

Four questions reduced to one. No source file changed, no mapping
activated, no business meaning invented.
