# Next-T-Code tier: ZMM173, ZMM198, ME2K — measured evidence

**Written 2026-12-07.** Every figure below was produced by executing something
against the delivered files. Nothing is inferred from a file name or a count.

## 1. Summary of what was found

| Dataset | Rows | Cols | Convention | Kind | Importable today? |
|---|---|---|---|---|---|
| ZMM173_1885 | **5** | 19 | `LABEL_ONLY` | **organisational master** | **No** — no fact table for master data |
| ZMM173_6400 | **91** | 19 | `LABEL_ONLY` | **organisational master** | **No** — same |
| ZMM198_6400 | **31** | 21 | `LABEL_ONLY` | **storage-location master** | **No** — same |
| **ME2K_6400** | **626,621** | **122** | `LABEL_ONLY` | **transactional purchasing** | **Yes, with a decision** |

The planned "trivial tier" turned out not to be a tier of easy imports. Three of
its four members are **master data**, which the archive currently has nowhere to
put. The fourth is 257 MB of real transaction data.

## 2. ZMM173 and ZMM198 are MASTER DATA, not transactions

SAP's own list header in `ZMM173_6400_sap_list.txt` names the report:

> `Plant - Company Code - Organizations (Purchasing & Sales)`
> `Dynamic List Display`

Measured contents (ZMM173_6400, first row): `Plnt=6411`,
`Plant='Service Plant Rep No G'`, `CoCd=6400`,
`Company Code='SGRE Pvt. Ltd.'`, `PurchOrg=9004`, `City='Chennai'`,
`Región='Tamil Nadu'`, `Ctr='IN'`.

ZMM198 is the storage-location equivalent: `WERKS`, `LGORT`,
`LGOBE='Raw Material'`, `BERID (MRP Área)`, `EMAIL`.

**There is no document number, no posting date, no quantity and no amount in
any of the three.** Measured against the live schema, the archive has exactly
two fact tables and both are transactional:

```
financial_accounting.line_item      (FI line items)
logistics.stock_transfer            (goods movements)
```

Neither ZMM173 nor ZMM198 is in `app/contract/catalogue.py` (10 entries, none
of them a ZMM dataset).

⚠ **Importing a plant master into either fact table would require fabricating a
document identity for an organisational record.** That is the same refusal that
produced `logistics.stock_transfer`, one level further out: the issue is not a
missing column, it is that a plant is not an event.

## 3. Measured defects and duplicates in the ZMM files

**The two ZMM198 CSVs are BYTE-IDENTICAL.** sha256
`f957e6dbd19584518cb0f7b296483606…` for both
`ZMM198_6400/all_columns/ZMM198_plant6400_all_columns.csv` and
`ZMM198_6400/ZMM198_plant6400.csv`. The `all_columns/` directory name
suggests a wider extract; it is a duplicate copy. **Only one is a deliverable**,
and a selection routine keying on the directory would double-count 31 rows.

**ZMM173_1885 and ZMM173_6400 share one header fingerprint**
(`7dacff3875a755b9…`, 19 columns) — one layout, two companies. That is the
normal shape, recorded so a future importer treats them as one spec with two
company codes rather than two specs.

**No encoding defect — checked from the raw bytes and refuted.** `Región` and
`MRP Área` render as `Regi?n`/`MRP ?rea` in a console, which looks like
mojibake. The bytes say otherwise: ZMM173 holds `69 c3 b3 6e` = valid UTF-8
`ión`; ZMM198 holds `c3 81` = `Á`, and **cp1252 decoding FAILS** on it at byte
285 while UTF-8 succeeds. Both files are UTF-8 with a BOM (`ef bb bf`). The
display was wrong, not the data.

**ZMM173 attachments are 2 GOS NOTEs, both NOT downloaded.**
`attachment_audit.csv` lists `KNA1/0000101561` (customer) and
`LFA1/0000501740` (vendor), each `Already downloaded = no`, and
`gos_objects_missing.json` repeats them as `expected: {NOTE: 1}`. Two `.txt`
NOTE files exist under `attachments_related_objects/`. ZMM173_1885's audit is
**empty** (header only). There is no `Attachments/ZMM173*` directory — groups
with **Q5**.

## 4. ME2K_6400 is genuinely importable, and well evidenced

**`POSITION_VERIFIED` 122/122** against `Columns.xlsx` — only the **third**
dataset in the archive to earn this, after ME2N_6400 (83/83) and ZFI114_6400
(53/53). So positional transfer is licensed here (R-67).

- **626,621 rows, every row exactly 122 fields** (`widths={122: 626621}`) — no
  `LONG_ROW`, no `SHORT_ROW`.
- **0 duplicate heading groups.** The `DUPLICATE_HEADERS` issue reported by
  `validate_layout` refers to repeated *headings in the delivered CSV*, which
  the map resolves by technical name: `Item (EBELP)` vs `Item (VBELP)`,
  `Counter (APLZL)` vs `Counter (APLZL_ORD)`,
  `Routing number for operations` twice (`AUFPL` / `AUFPL_ORD`),
  `Deletion Indicator (LOEKZ)` vs `(LOEKZ_K)`, `Item Category (PSTYP)` vs
  `(EPSTP)`, `WBS Element` (`PS_PSP_PNR`) vs `WBS element` (`PSP_PNR`). The
  headings already carry the disambiguating technical name in parentheses, so
  **0 groups remain ambiguous**.
- **Dates are `MM/DD/YYYY`, PROVEN by field maxima** over all populated date
  cells: field 1 reaches **12**, field 2 reaches **31**. Years 2009..2024, and
  **0** non-slash values. ⚠ This is FBL1N's form, **not** ZFI114's
  `DD.MM.YYYY` — a per-dataset fact, never inherited.
- **10 document currencies**, and **`RMB` is present (342 rows)**, so **Q19
  applies**: `CNY` is the reporting code, `source_currency_code` preserved, **no
  conversion**.

| Currency | Rows | `sum(NETWR)` |
|---|---|---|
| INR | 609,229 | 10,630,800,935.46 |
| EUR | 14,425 | 1,066,340.20 |
| USD | 2,574 | 9,459,739.98 |
| RMB | 342 | 0.00 |
| JPY | 22 | 0 |
| GBP | 11 | 0.00 |
| LKR / DKK | 7 / 7 | 0.00 / 0.00 |
| CHF | 3 | 0.00 |
| SGD | 1 | 0.00 |

⚠ **These sums are a PROFILE, not a reconciliation.** They were computed by
this profiling pass from the delivered CSV and have **not** been checked against
`Validation_Reconciliation.xlsx`. No control total is claimed here.

**ME2K carries BOTH money and quantity.** Amounts: `NETPR` (Net price),
`NETWR` (Net Order Value), `WTLIEF`, `WTINV`, `KTWRT`. Quantities: `MENGE`
(Order Quantity), `MGLIEF`, `MGINV`, `KTMNG`, with `MEINS` (Order Unit, 80
distinct) and `BPRME` (Order Price Unit, 79 distinct). It also carries FI
account assignment: `KOSTL` (Cost Center), `PRCTR` (Profit Center), `SAKTO`
(G/L Account, 100% populated), `AUFNR`, `PS_PSP_PNR` (WBS, 50.9%), `ANLN1`
(Asset, 9.3%).

⚠ **So ME2K fits NEITHER existing fact table.** `line_item` is an FI *document*
line (it has `accounting_document_number`, `fiscal_year`, `posting_key` — ME2K
has none of these); `stock_transfer` is a goods movement with **no monetary
column at all** — ME2K has five. A purchasing document line is a third business
object.

**41 of 122 columns are populated in ZERO rows** (`SMIVE`, `LSTAR`,
`BUDGET_PD`, `SGENR`, `SWENR`, `PRZNR`, `SRV_UPDKZ`, `FIPOS`, `EXLIN`,
`RECNNR`, `SBERI`, `TCNO`, `LOEKZ_K`, `KBLNR`, `EHTYP`, `FKBER`, `GEBER`,
`FISTL`, `GRANT_NBR`, `SGRNR`, `SVWNR`, `NPLNR`, `VORNR`, `VPTNR`,
`ICON_PO_HIST`, `AGDAT`, `IMKEY`, `RECID`, `DABRZ`, `SMENR`, `SGT_RCAT`,
`STATU`, `SNKSL`, `SEMPSL`, `LONGNUM`, `SGT_SCAT`, `ABLAD`, `KDATB`, `KDATE`,
`SMIVE`, …). They must still be created if ME2K is imported: an empty column's
type is an absence of evidence, and omitting a source field is silent loss.

`ICON_PO_HIST` is an **ALV icon column** (presentation markup, not data) and is
empty in all 626,621 rows.

## 5. What this tier actually needs

1. **ME2K_6400 needs a third fact table** — a purchasing document line, with
   money *and* quantity *and* account assignment. Or an owner decision to widen
   an existing one.
2. **ZMM173 / ZMM198 need a master-data decision** that is not an import: a
   master schema, a reference-data area, or a ruling that organisational master
   data is out of scope for this archive.
3. **The ZMM198 duplicate must be recorded** before any selection routine runs
   over that directory.

## 6. Status

**Nothing was imported.** ME2K was profiled and its layout verified; no row was
written to any table. The three ZMM datasets were profiled and classified. No
reconciliation is claimed for any of the four.
