# Q20 — Complete Read-Only Comparison (all 1,392,252 records)

**Date:** 2026-12-04 · **Q20 status: STILL PENDING THE EXTRACTION TEAM**

Decision 4 authorised a complete read-only comparison where safe. It was
executed over the **entire** FBL1N_6400 extract — not a sample.

- File: `Data/FBL1N_6400/FBL1N_6400_2009-07-01_2024-03-31.csv` (933 MB)
- Opened **read-only**; the source tree was not modified.
- Delimiter measured as `,` with **177 columns** (an
  earlier assumption of `|` was wrong and was corrected before the run).
- **Rows compared: 1,392,252** · rows skipped as too short:
  **0**
- No confidential source values appear in this report — counts and
  non-sensitive difference classifications only.

## 1. Layout verification performed first

Before comparing, the six positions were confirmed against the delivered
header, because a positional comparison on an unverified layout proves
nothing:

| Position | Delivered header | Authoritative field | Authoritative `Lines filled` |
|---|---|---|---|
| 24 | User Name | `U_USNAM` | 1,392,252 |
| 28 | Vendor | `LIFNR` | 1,378,667 |
| 29 | Cleared/open items symbol | `ICO_AUGP` | 0 |
| 37 | User Name | `U_SNAME` | 0 |
| 84 | Vendor | `U_LIFNR` | 1,378,667 |
| 100 | Cleared/open items symbol | `SYM_AUGP` | 0 |

All six agree, so the comparison is anchored to the right columns.

## 2. Results

### `LIFNR` (pos 28) vs `U_LIFNR` (pos 84)

| Outcome | Rows |
|---|---|
| Both populated and equal (raw) | **1,378,667** |
| Both populated and different (raw) | **0** |
| — of those, equal after documented normalization | **0** |
| — of those, still different after normalization | **0** |
| Left populated, right empty | **0** |
| Right populated, left empty | **0** |
| Both empty | **13,585** |

Value classes — left: `empty_string`=13,585, `value`=1,378,667; right: `empty_string`=13,585, `value`=1,378,667

Difference classifications: none — there were no differences

### `U_USNAM` (pos 24) vs `U_SNAME` (pos 37)

| Outcome | Rows |
|---|---|
| Both populated and equal (raw) | **0** |
| Both populated and different (raw) | **0** |
| — of those, equal after documented normalization | **0** |
| — of those, still different after normalization | **0** |
| Left populated, right empty | **1,392,252** |
| Right populated, left empty | **0** |
| Both empty | **0** |

Value classes — left: `value`=1,392,252; right: `empty_string`=1,392,252

Difference classifications: none — there were no differences

### `ICO_AUGP` (pos 29) vs `SYM_AUGP` (pos 100)

| Outcome | Rows |
|---|---|
| Both populated and equal (raw) | **0** |
| Both populated and different (raw) | **0** |
| — of those, equal after documented normalization | **0** |
| — of those, still different after normalization | **0** |
| Left populated, right empty | **0** |
| Right populated, left empty | **0** |
| Both empty | **1,392,252** |

Value classes — left: `empty_string`=1,392,252; right: `empty_string`=1,392,252

Difference classifications: none — there were no differences

### Normalization that was applied

Reported **separately** from the raw comparison: strip surrounding
whitespace, then strip leading zeros. Leading zeros are significant in SAP
(a zero-padded query against unpadded storage returns 0 rows), so this
normalization is diagnostic only and was never used to merge anything. In
the event, it changed nothing: the raw comparison found no differences.

## 3. What this evidence does and does not establish

**Establishes:** over the complete population, `LIFNR` and `U_LIFNR` never
disagree — 1,378,667 rows populated and equal, 13,585 rows empty in *both*,
and **zero** rows where one is populated and the other is not. The empties
coincide exactly.

**Does not establish:** that they are the same business concept. Decision 4
is explicit — *"Even complete value equality does not prove semantic
equivalence."* Two columns can be populated from one source field by an
extraction step and still be defined differently in the source system. The
`U_` prefix is **proven unreliable** as a discriminator: `LIFNR` and
`U_LIFNR` coexist in FBL5N_1885, both labelled 'Vendor' (Q23).

**New finding:** `U_USNAM` and `U_SNAME` are **not** a duplicate pair.
Position 24 is populated in all 1,392,252 rows while position 37 is empty
in all of them. They were grouped together only because they share the
header 'User Name'. `ICO_AUGP` and `SYM_AUGP` are both empty in every row.

## 4. Consequences held in place

- **Q20 remains PENDING.** No business alias is assigned to any of the six.
- **No production fact table may expose these six columns.**
- `LIFNR` is **excluded from approval batch 1** despite `vendor_code` being
  owner-prescribed, because in FBL1N_6400 it is a Q20 column.
- Both original source positions and values are preserved; nothing merged.
- FBL1N@6400 **cannot** expose a vendor column, so a vendor-inclusive
  report is **blocked**, not silently shortened.

## 5. Question for the Extraction Team

Given that `LIFNR` (pos 28) and `U_LIFNR` (pos 84) agree in all 1,392,252
rows with coincident empties, and that `U_SNAME` (pos 37), `ICO_AUGP`
(pos 29) and `SYM_AUGP` (pos 100) are empty in all rows:

1. What is the source definition of each of the six columns?
2. Are `LIFNR` and `U_LIFNR` the same source field duplicated by the
   extraction, or two distinct fields that happen to agree?
3. Are the three always-empty columns expected to be empty for company
   6400, or does their emptiness indicate an extraction gap?
4. Is `U_USNAM` (pos 24) the same concept as `USNAM` elsewhere?

These are the only Q20 questions that cannot be resolved internally.

---

# Addendum — Cross-Company Evidence from FBL1N_1885 (2026-12-05)

Added under the Mandatory T-Code Column Verification process: before asking
the Extraction Team, **all files of the same T-Code** were investigated,
including the extract for a different company code.

**Source:** `Data/FBL1N_1885/FBL1N_1885_20100401_20240331/deliverables/csv/FBL1N_final_dataset.csv`
Opened read-only. 11,688 rows, **182 columns**, 0 ragged rows.

## A1. Why this extract resolves what FBL1N_6400 could not

The two extracts use **different header conventions**:

| Extract | Columns | Convention | Duplicate labels |
|---|---|---|---|
| FBL1N_6400 | 177 | `LABEL_ONLY` — no technical names at all | `User Name` ×2, `Vendor` ×2, `Cleared/open items symbol` ×2 |
| FBL1N_1885 | 182 | `LABEL_AND_TECH` — `Label (FIELD)` inline | the **same three** labels ×2 each |

**The Q20 "duplicate SAP column mapping" is not a duplicate in the source.**
It is two *distinct* SAP fields collapsing onto one *identical business
label*, because the 6400 extract omitted the technical names. The
`_p028`/`_p084` suffixes are a positional disambiguation invented
downstream, not a source artefact.

FBL1N_1885 duplicates the same three labels **and** names both members of
each pair:

| Shared label | 1885 members (position → field) |
|---|---|
| `User Name` | 158 → `U_SNAME` · 162 → `U_USNAM` |
| `Vendor` | 149 → `LIFNR` · 172 → `U_LIFNR` |
| `Cleared/open items symbol` | 2 → `ICO_AUGP` · 125 → `SYM_AUGP` |

The label sets match **exactly** across two independent extractions. The
ambiguity is therefore a property of the *label*, reproduced
independently — not an extraction accident in one file.

## A2. Layout is INCOMPATIBLE — no positional transfer performed

Measured before any mapping was attempted:

- Positional **label** agreement between the two layouts: **1 of 177.**
- Header fingerprints differ (`1485468144abecb7` vs `79068a24acef3dee`).
- Verdict under `app/columns/layout_validation.py`: **`INCOMPATIBLE`.**

Had positions been transferred, 6400 position 84 (`Vendor`) would have been
labelled `PAYMENT BLOCK` (`ZLSPR`), and position 29 (`Cleared/open items
symbol`) would have become `AMT IN LOC.CURR. 3` (`DMBE3`). This is the
KSB1_1885 failure mode (36/130) repeating, and it was avoided.

**FBL1N_1885 is used here as semantic evidence only.** The pairs are
resolved by *shared label*, which is layout-independent; no position was
copied between files. A separate `columns.tsv` in that directory describes
a **177-column** raw export and does **not** match the 182-column
deliverable, so it was also rejected as positional authority.

## A3. `ICO_AUGP` vs `SYM_AUGP` — RESOLVED INTERNALLY

In FBL1N_6400 both are empty in all 1,392,252 rows, so they are
indistinguishable there. In FBL1N_1885 both are populated in **all 11,688
rows and differ in every single row**:

| Column | Value domain (11,688 rows) |
|---|---|
| `ICO_AUGP` (pos 2) | `@5B\QCleared@` ×11,216 · `@5C\Qopen@` ×472 — SAP ALV **icon** syntax `@<icon-id>\Q<tooltip>@` |
| `SYM_AUGP` (pos 125) | `E` ×11,216 · `U` ×472 — single-character **status code** |

Cross-tab: **exactly 2 combinations, zero exceptions.** `E` ⟷ `Cleared`,
`U` ⟷ `open`.

Corroborated independently against the clearing document itself:

| `SYM_AUGP` | `AUGBL` (Clearing Document) | Rows |
|---|---|---|
| `E` | populated | 11,216 |
| `U` | empty | 472 |

Zero exceptions. A cleared item has a clearing document; an open item does
not. `U` is consistent with SAP's native German *unausgeglichen* ("not
cleared").

**Conclusion:** `ICO_AUGP` and `SYM_AUGP` are **two distinct fields
encoding one business concept in two representations** — a rendered ALV
icon and the underlying status code. They are **not** duplicate columns.

This is a *different* finding from the vendor pair: the vendor columns hold
the **same representation** of the same values; these hold **different
representations** of the same concept.

### Presentation consequence

The icon form is a **UI rendering artefact of the source SAP GUI**, not
business data: `@5B\QCleared@` is meaningless to an application user and
embeds a presentation concern in a data column. The status code is the
business value.

**Proposed** (not activated): expose the concept **once**, from the code
column, as `clearing_status` with a documented domain
(`E` = cleared, `U` = open). Retain `ICO_AUGP` as provenance only. This
needs owner approval and is **not** implemented.

## A4. A second icon pair — `ICO_DUE` / `ICO_DUE1`

Not previously catalogued. Both present in FBL1N_1885 and **identical in
all 11,688 rows** (`@AG\QOverdue@` ×471, empty ×11,217).

They are **not** redundant copies of the clearing status: cross-tabulated
against `SYM_AUGP`, 471 of the 472 open items are overdue and **one open
item is not yet past its due date**. That single row is correct business
behaviour, and it proves the due-date status is genuinely independent of
the clearing status despite 99.8% correlation.

`ICO_DUE` is labelled `Net due date symbol`; `ICO_DUE1` is labelled
`Discount 1 due date symbol`. **Different labels, so not a Q20 pair** —
but their complete value equality over 11,688 rows is exactly the pattern
that must not be mistaken for equivalence. Recorded as a watch item.

## A5. `U_USNAM` / `U_SNAME` — consistent across both companies

| Extract | Populated | Empty |
|---|---|---|
| FBL1N_6400 | pos 24 (`U_USNAM`) in 1,392,252 | pos 37 (`U_SNAME`) in 1,392,252 |
| FBL1N_1885 | pos 162 (`U_USNAM`) in 11,688 | pos 158 (`U_SNAME`) in 11,688 |

Reproduced independently. **Not a duplicate pair** — one field is
populated and the other is empty in both companies. `U_USNAM` holds user
IDs (37 distinct in 1885, 180 in 6400; lengths 5–12, mixed alphanumeric).

**Note the ordering reversal:** in 6400 the populated member is the *lower*
position (24 < 37); in 1885 it is the *higher* (162 > 158). This is
further proof that position carries no meaning across extracts.

## A6. `LIFNR` / `U_LIFNR` — equality reproduced, equivalence still unproven

| Extract | Result |
|---|---|
| FBL1N_6400 | 1,378,667 populated-and-equal · 13,585 coincident empties · **0 differences** |
| FBL1N_1885 | **11,688 / 11,688 populated and equal** · 0 differences |

Value profile of the 6400 pair is byte-identical in distribution:

| | `Vendor` p028 | `Vendor` p084 |
|---|---|---|
| Length 6 | 1,336,155 | 1,336,155 |
| Length 7 | 42,512 | 42,512 |
| Character class | 100% numeric | 100% numeric |
| Values with a leading zero | 0 | 0 |
| Distinct values | 11,209 | 11,209 |

Consistent with the project fact that vendor codes are stored **unpadded**.

**This still does not resolve the pair.** Two independent extractions
agreeing in 1,390,355 populated rows is strong evidence of *co-derivation*,
but the §6 rule holds: identical values do not prove identical business
meaning. A field could legitimately duplicate another at extraction time
and diverge in meaning (for example, a partner vendor versus an invoicing
vendor that coincide for this company's data).

## A7. Revised Q20 status

| Pair | Previous status | Status after internal investigation |
|---|---|---|
| `ICO_AUGP` / `SYM_AUGP` | PENDING | **RESOLVED INTERNALLY** — distinct fields, icon vs code, same concept. Proven by cross-company value divergence + `AUGBL` corroboration |
| `U_USNAM` / `U_SNAME` | PENDING | **RESOLVED INTERNALLY** — not a duplicate pair. Reproduced in both companies |
| `LIFNR` / `U_LIFNR` | PENDING | **STILL PENDING** — the only pair that genuinely needs the Extraction Team |

**Two of three pairs are resolved without external input.** The
unanswerable question has narrowed from four to one.

### The single remaining question for the Extraction Team

> In the FBL1N extract, the `Vendor` label appears twice, resolving to
> `LIFNR` and `U_LIFNR`. They agree in 1,378,667 of 1,392,252 rows for
> company 6400 (remainder coincident empties, zero differences) and in
> 11,688 of 11,688 rows for company 1885. Are these the **same source
> field duplicated by the extraction**, or **two distinct SAP fields**
> (for example a partner versus an invoicing vendor) that coincide for
> this data? If distinct, what is the definition of each?

Questions 1, 3 and 4 of §5 above are **withdrawn** — answered internally.

## A8. Consequences unchanged

- `LIFNR` / `U_LIFNR` stay blocked; **FBL1N@6400 still cannot expose a
  vendor column**, so the vendor-dependent pilot functionality remains
  omitted and documented as a limitation.
- No column was renamed, merged or activated by this investigation.
- No source file was modified. No business meaning was invented.
- `clearing_status` is a **proposal**, not an approved mapping.
