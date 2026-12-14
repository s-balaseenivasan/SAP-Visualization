# ME2K_1885 — source columns vs the ME2K package (2026-12-09)

Owner asked: *"cross check columns in source file first"*, before deciding how ME2K is imported.
The peer verification session had BLOCKED ME2K because the package omits company 1885's extra
SAP-table columns. Read-only over `Data/`; full population, no sampling.

## Method

- Sources: both runs of `ME2K_1885` (Jul2009-Mar2021, Apr2021-Mar2024), the account-assigned file
  (733 columns) and the items-without-account-assignment file (544 columns).
- Both runs carry **identical headers**; **0 rows** of wrong width; `column_names.csv` agrees with
  the delivered header at **all 733 positions**.
- Every source row paired 1:1 with its package row by `source_file_name` + 1-based
  `source_row_number`: **3,705** assigned rows and **5,014** unassigned rows, none unpaired.
- Values compared after normalising dates (DD.MM.YYYY / MM/DD/YYYY to ISO), numbers (thousands
  separators, trailing minus) and RMB to CNY. A package column is "carried" when it equals a
  source column in every row.
- Company **6400 is not affected**: its source has the same 122 columns as the package.

## Result

| | Account-assigned (733) | Without account assignment (544) |
|---|---|---|
| Carried by the package | 131 | 24 |
| Empty in every row | 544 | 333 |
| Populated, not carried | **58** | **187** |
| … of which a single value in every populated row (flags `X`, zeros, `SAP`, `LK`) | 25 | 97 |
| … of which a near-copy or redundant copy of a stored column | 3 | 2 |
| … of which genuinely distinct data | **30** | **88** |

The peer's 187 is reproduced exactly; the peer's 89-93 for the assigned file counts the
single-value and near-copy columns as well (58 here, all populated).

### Not a loss

- `Vendor/suppl. plant`, `Short Text`, `EKPO-TXZ01`: differ from the package in 2-3 rows only, where
  the source holds a TAB inside the text and the package a space (the README's documented
  control-character cleaning).
- `EKKO-LIFNR` (vendor number) equals the leading code of the stored vendor cell in **3,705/3,705**
  rows. `EKKO-LIFRE` equals the stored vendor number wherever populated (96/96, unassigned).

### Genuinely distinct data the package drops (examples)

- Header (EKKO): created by `ERNAM`, payment terms `ZTERM`/`ZBD1T`, exchange rate `WKURS`,
  language `SPRAS`, pricing procedure `KALSM`, condition record `KNUMV`, your reference `IHREZ`,
  salesperson/telephone `VERKF`/`TELF1`, last item `LPONR`, supplying plant `RESWK`.
- Item (EKPO): changed on `AEDAT`, price date `PRDAT`, item net/gross value `NETWR`/`BRTWR`,
  requisitioner `AFNAM`, address `ADRNR`, overdelivery tolerance `UEBTO`, incoterms `INCO1`/`INCO2`,
  weights/volume `NTGEW`/`BRGEW`/`VOLUM`, info record `INFNR`, requisition `BANFN`, material type
  `MTART`, plus GEP custom fields (`ZZMAIL`, `ZZNORMT`, drawing/specification `PLANO*`/`ESPECIFICA*`).
- Account assignment (EKKN): `KOSTL` holds a cost center in **2 rows where the stored ME2K cost
  center is blank**.

Full per-column table: `me2k-1885-source-columns-2026-12-09.tsv`; the uncarried columns with
their class and evidence: `me2k-1885-uncarried-columns-2026-12-09.txt`.
