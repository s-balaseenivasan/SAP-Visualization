# An all-caps business abbreviation read as a SAP technical field name

**Measured 2026-12-07** while profiling `ZFI111_6400` (owner: *"start zfi111
process"*). Found by executing `discover_layout` over the delivered header, not by
reading code. **Latent, not live** — see §5. Nothing published is affected.

## 1. What was observed

`ZFI111_6400`'s deliverable has **105 columns, `LABEL_ONLY`**. Eight of them came
back with `label=None`:

| Position | Raw header | Parsed label | Parsed `sap_field_name` |
|---|---|---|---|
| 43 | `UOM`  | `None` | `UOM` |
| 50 | `VAT`  | `None` | `VAT` |
| 53 | `CST`  | `None` | `CST` |
| 71 | `TCS`  | `None` | `TCS` |
| 74 | `SGST` | `None` | `SGST` |
| 77 | `CGST` | `None` | `CGST` |
| 80 | `IGST` | `None` | `IGST` |
| 83 | `UGST` | `None` | `UGST` |

My first script crashed on `c.label.strip()` with
`AttributeError: 'NoneType' object has no attribute 'strip'`, which is how this was
noticed at all. **The crash was the useful part**: had the script defaulted the label
to `""`, eight columns would have been profiled as blank-headed and the cause never
looked at.

These are not blank cells. They are **Indian indirect-tax headings and a unit of
measure** — VAT, Central Sales Tax, Tax Collected at Source, State/Central/Integrated/
Union-territory GST. `parse_header_cell` classified them as bare SAP technical names
because `_BARE_TECH = ^[A-Z][A-Z0-9_]{1,29}$` matches any all-caps token, and in doing
so **discarded the only business name the source provides**.

## 2. Corroborated against columns whose meaning is already known

Not inferred from the label. Each of the eight sits at the head of an
**amount / code / rate triplet** that the file itself names:

```
  49 'Revenue G/L Account'     42 'Billed Quantity'
  50 'VAT'        <<<          43 'UOM'      <<<
  51 'VAT Tax Code'            44 'Amt in Doc Curr'
  52 'VAT %'
```

and the *labelled* taxes in the same file use the identical shape with a spelled-out
first member:

| Amount | Code | Rate |
|---|---|---|
| `56 Service tax` | `57 ST Tax code` | `58 ST %` |
| `59 Education Cess on ST` | `60 ECess Tax code` | `61 ECess %` |
| `65 Swatch Barath` | `66 SB Tax code` | `67 SB %` |
| `68 Krishi Kalyan Cess` | `69 KK Tax code` | `70 KK %` |

So position 50 is the **VAT amount**, exactly as `56 Service tax` is the service-tax
amount. That is corroboration from a known column (CLAUDE.md § column verification
step 7), not a reading of the ambiguous cell itself.

## 3. Scope: 43 column instances across 8 T-Codes

Measured over the largest delimited deliverable in each of the 37 `Data/`
directories (34 readable):

| T-Code | Columns | Bare cells misread |
|---|---|---|
| `FBL3N_1885` | 178 | 11 — `BP DD FA IK1 NP DD PM PS SG ID UUID` |
| `ME2J_1885` | 124 | 11 — `OPU POH RU SKU RU SAA RI BE SCK SU BP` |
| `ZFI111_6400` | 105 | 8 — `UOM VAT CST TCS SGST CGST IGST UGST` |
| `CJ20N_6400` | 121 | 6 — `CA PE BA JV RI ET` |
| `ME2N_1885` | 69 | 4 — `POH SKU OPU RU` |
| `ME2M_1885` | 615 | 1 — `SKU` |
| `ME2M_6400` | 615 | 1 — `SKU` |
| `ZFI114_6400` | 56 | 1 — `UOM` |

**43 instances.** `FBL3N_1885` is a **published production dataset**. `DD` occurs
twice in it and `RU` twice in `ME2J_1885` — under the current classification those are
duplicate *technical names*, a far stronger and more misleading claim than duplicate
labels.

## 4. Two candidate discriminators, both REFUTED by measurement

**Capitalisation** is what the pattern uses, and the existing test says so explicitly:
*"`BUDAT` is technical; `budat` is not — the regex is anchored on uppercase"*. These 43
headers are capitalised business abbreviations, so capitalisation cannot separate them.

**Length** was my own hypothesis — that a real field name is 4+ characters. Measured
over all 816 distinct technical names recovered from the *unambiguous* `Label (FIELD)`
form, it is **false**:

| Length | Genuine names (from `Label (FIELD)`) |
|---|---|
| 2 | **14** — `LV RG SI SP IP ID PS CS` |
| 3 | 16 |
| 4 | 11 |
| 5 | 788 |

`ID` and `PS` appear in **both** populations: the same two-letter string is a genuine
SAP field in one extract and a business abbreviation in another. A length rule would
have discarded 41 real field names to recover 43 real labels. **Hypothesis refuted by
the measurement it was built on** — recorded rather than quietly dropped.

## 5. Why this is LATENT and not live

`EXPECTED_SAP_FIELDS` holds 22 entries / 26 distinct field names. Overlap with the 43
misread names: **NONE**. So no misread name has reached the registry, no proposed
mapping carries one, and no published dataset is wrong.

It was, however, about to fire. `app/columns/matching.py` treats a non-`None`
`sap_field_name` as the *strong* signal: line 196 matches a column **by technical
name**, and line 155 **skips a disambiguation step** when `sap_field_name is not None`.
The first ZFI111 mapping proposal — the task in hand — would have offered `VAT` as a
verified SAP field name with no business label, which Q17 forbids application-facing
and which no SAP data dictionary would corroborate.

## 6. The discriminator that the measurement DOES support

Not the cell. **The surrounding header.** Per-file shares of prose vs bare cells:

| T-Code | Columns | Prose | Bare | Verdict |
|---|---|---|---|---|
| `VA05_6400` | 320 | **1** | **319** | genuinely `BARE_TECH` |
| `ME2M_6400` | 615 | 610 | 1 | prose file |
| `FBL3N_1885` | 178 | 167 | 11 | prose file |
| `ZFI111_6400` | 105 | 97 | 8 | prose file |
| `ME2N_1885` | 69 | 65 | 4 | prose file |
| `ZFI114_6400` | 56 | 55 | 1 | prose file |

**No file sits in between.** A file is either overwhelmingly prose or overwhelmingly
codes. In a 105-cell prose header an all-caps cell is an abbreviation; in `VA05_6400`'s
320-cell code header it is a field name.

`classify_convention` already computes exactly this share — but it runs **after**
`parse_header_cell` has irreversibly thrown the label away, per cell, with no sight of
the layout. **The defect is the ordering, not the regex.** Any fix must leave
`VA05_6400`'s 319 bare cells classified as technical; a fix that "resolves" all 43 by
weakening `_BARE_TECH` would silently discard 267 genuine five-letter field names,
which is the larger loss and the opposite of the intent.

## 7. Status

**Measured and recorded. NOT fixed.** No code changed by this report. ZFI111's profile
continues against the 105-column header with all 105 labels preserved from
`original_header`, which is lossless regardless of how the classification is resolved.
