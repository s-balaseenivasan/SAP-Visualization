# SAP Data Inventory

**Phase 0 / Wave 2**
Snapshot taken: **2026-12-04, 12:47–13:04 local**
Method: recursive filesystem enumeration + quote-aware byte-level record counting
Source files: **read-only throughout; nothing modified, moved or deleted**

---

## 0. Two headline findings, before the numbers

### 0.1 The dataset is ~100× larger than the brief states

The brief describes 4 datasets, 1,531,644 records, ~969 MB of CSV and ~449 MB of attachments.
Measured reality at snapshot time:

| Metric | Brief | Measured | Factor |
|---|---:|---:|---:|
| Dataset folders | 4 | **20** | 5× |
| T-Codes | 3 (FBL1N/FBL3N/FBL5N) | **13** | 4.3× |
| Total size | ~1.4 GB | **143.62 GB** | 103× |
| Total files | not stated | **46,258** | — |
| Transaction records | 1,531,644 | **~122,000,000** (authoritative) | ~80× |

The four datasets named in the brief are real and their record counts are **exactly** correct
(verified below). They are simply a small fraction of what is present. The brief's own warning —
"Do not design the application based only on the currently available four datasets" — is
therefore more urgent than it appears: the additional data is not hypothetical, most of it is
already on disk.

### 0.2 The data was actively being written during this audit

| Time | Folders | Total size |
|---|---:|---:|
| 12:47 | 18 | 29.2 GB |
| 13:04 | 20 | 143.6 GB |

Two large dataset folders (`KE5Z_6400` at 89.08 GB, `MB51_6400` at 26.06 GB) appeared between the
two enumerations, carrying source-preserved timestamps. **All figures in this document are a
snapshot of a moving target** and must be re-measured before Phase 3 sizing is fixed.

This has a direct design consequence: the ETL engine cannot assume a file is complete merely
because it exists. File-stability detection (size + mtime stable across two probes, plus
checksum confirmation) is a hard requirement, recorded as `ETL-R-01` in `etl-design.md`.

---

## 1. Dataset folder inventory

Measured 2026-12-04 13:03:56.

| # | Folder | T-Code | Co. code / scope | Files | Size (GB) | Layout generation |
|--:|---|---|---|---:|---:|---|
| 1 | `KE5Z_6400` | KE5Z | 6400 | 3,694 | **89.08** | Pipeline (G2) |
| 2 | `MB51_6400` | MB51 | 6400 | 996 | **26.06** | Numbered archive (G5) |
| 3 | `CJI3_6400` | CJI3 | 6400 | 4,328 | **14.71** | Pipeline (G2) |
| 4 | `ME2M_6400` | ME2M | 6400 | 3,032 | 6.66 | SAP-raw/report (G3) |
| 5 | `FBL1N_6400` | FBL1N | 6400 | 5 | 1.71 | Flat deliverable (G1) |
| 6 | `ME2J_6400` | ME2J | 6400 | 3,588 | 1.23 | Pipeline (G2) |
| 7 | `QM03_DR509` | QM03 | DR509 scope | 1,299 | 0.95 | SAP-raw/report (G3) |
| 8 | `ME2N_6400` | ME2N | 6400 | 6 | 0.82 | Flat deliverable (G1) |
| 9 | `ME2K_6400` | ME2K | 6400 | 5 | 0.51 | Flat deliverable (G1) |
| 10 | `ME2K_1885` | ME2K | 1885 | 1,979 | 0.49 | SAP-raw/report (G3) |
| 11 | `FBL1N_1885` | FBL1N | 1885 | 25,971 | 0.39 | Pipeline (G2) |
| 12 | `FBL3N_1885` | FBL3N | 1885 | 221 | 0.25 | Flat deliverable (G1) |
| 13 | `KSB1_1885` | KSB1 | 1885 | 424 | 0.23 | SAP-raw/report (G3) |
| 14 | `QM03_NCR` | QM03 | NCR scope | 232 | 0.17 | Numbered archive (G5) |
| 15 | `MB51_1885` | MB51 | 1885 | 229 | 0.16 | SAP-raw/report (G3) |
| 16 | `ME2M_1885` | ME2M | 1885 | 149 | 0.11 | SAP-raw/report (G3) |
| 17 | `CJI3_1885` | CJI3 | 1885 | 49 | 0.04 | Flat deliverable (G1) |
| 18 | `ME2N_1885` | ME2N | 1885 | 17 | 0.03 | Flat-ish (G4) |
| 19 | `ME2J_1885` | ME2J | 1885 | 12 | 0.02 | Flat deliverable (G1) |
| 20 | `FBL5N_1885` | FBL5N | 1885 | 22 | <0.01 | SAP-raw/report (G3) |
| | **Total** | **13 T-Codes** | **2 company codes + 2 QM scopes** | **46,258** | **143.62** | **5 generations** |

Layout generations are defined in `data-profiling.md` §2.

### 1.1 T-Code → SAP module coverage

| T-Code | SAP report | Module | Grain | Present for |
|---|---|---|---|---|
| FBL1N | Vendor line items | FI-AP | FI document line item | 6400, 1885 |
| FBL3N | G/L account line items | FI-GL | FI document line item | 1885 |
| FBL5N | Customer line items | FI-AR | FI document line item | 1885 |
| KE5Z | Profit centre actual line items | EC-PCA | PCA line item | 6400 |
| KSB1 | Cost centre actual line items | CO-OM | CO line item | 1885 |
| CJI3 | Project actual cost line items | PS / CO | CO line item (project) | 6400, 1885 |
| MB51 | Material document list | MM-IM | Material document line | 6400, 1885 |
| ME2N | Purchase orders by PO number | MM-PUR | PO item | 6400, 1885 |
| ME2M | Purchase orders by material | MM-PUR | PO item (+ EKET schedule lines) | 6400, 1885 |
| ME2K | Purchase orders by account assignment | MM-PUR | PO item | 6400, 1885 |
| ME2J | Purchase orders by project | MM-PUR / PS | PO item | 6400, 1885 |
| QM03 | Quality notification display | QM | Notification | DR509, NCR scopes |

Six SAP modules (FI, CO, EC-PCA, PS, MM, QM) are already represented. The brief's assumption of
an FI-centric platform is too narrow: **by record volume the platform is dominated by
EC-PCA (KE5Z, 67%) and MM-IM (MB51, 21%)**, not FI.

---

## 2. Authoritative dataset register

"Authoritative" = the file(s) a user query should read. Superseded, intermediate, raw and
mirror files are excluded. Record counts are **exact measured counts** using a quote-aware
scanner that correctly handles newlines embedded inside quoted fields.

| T-Code / Co. | Authoritative file(s) | Size | **Records** | Cols | Verified against |
|---|---|---:|---:|---:|---|
| FBL1N / 6400 | `FBL1N_6400_2009-07-01_2024-03-31.csv` | 890 MB | **1,392,252** | 177 | ✅ brief states 1,392,252 |
| FBL3N / 1885 | `FBL3N_1885_2010-04-01_2024-03-31.csv` | 66.8 MB | **126,874** | 178 | ✅ brief states 126,874 |
| FBL1N / 1885 | `…/deliverables/csv/FBL1N_final_dataset.csv` | 11.5 MB | **11,688** | 182 | ✅ brief states 11,688 |
| FBL5N / 1885 | `FBL5N_1885_all_177_columns.csv` | 0.5 MB | **830** | 177 | ✅ brief states 830 |
| KE5Z / 6400 | 11 FY files, corrected variant preferred | ~46 GB | **~81,723,427** | tbd | ⚠ see §3 |
| MB51 / 6400 | 176 monthly files under `1_Data/FY*/` | 7.33 GB | **25,395,582** | 70 | — |
| CJI3 / 6400 | `…/deliverables/csv/CJI3_final_dataset.csv` | 7.25 GB | **8,823,036** | 114 (111+3) | ✅ its own `summary.csv` |
| ME2M / 6400 | 16 yearly files | 2.54 GB | **1,920,539** | 615 | — |
| ME2M / 6400 (EKET) | 13 `schedule_lines_EKET_*.csv` | 0.48 GB | **2,617,951** | tbd | — |
| ME2N / 6400 | `ME2N_6400_2009-07-01_2024-03-31.csv` | 471 MB | **1,198,981** | 83 | — |
| ME2K / 6400 | `ME2K_6400_2009-07-01_2024-03-31.csv` | 256 MB | **626,621** | 122 | — |
| ME2J / 6400 | `…/deliverables/csv/ME2J_final_dataset.csv` | 249 MB | **372,099** | 126 | — |
| MB51 / 1885 | `MB51_1885_…_flat_list_all_fields.csv` | 12.2 MB | **20,776** | 217 | — |
| CJI3 / 1885 | `1_Actual_cost_line_items_1885.csv` | 7.2 MB | **13,037** | 89 | — |
| ME2N / 1885 | `…_items_all_columns.csv` | 3.8 MB | **8,719** | 69 | — |
| ME2J / 1885 | `1_Purchasing_documents_per_project_1885.csv` | 0.8 MB | **2,066** | 124 | — |
| KSB1 / 1885 | `_report/*.json` + deliverables | 21.9 MB | ~37,535 | tbd | ⚠ superseded runs present |
| ME2K / 1885 | `_report` + `_sap_raw` | 10.5 MB | ~8,719 | tbd | ⚠ |
| ME2M / 1885 | `_report` + `_sap_raw` | 12.8 MB | ~19,028 | tbd | ⚠ |
| QM03 / DR509 | `_sap_raw/GEI_tables/_reads` | 1.4 MB | ~2,036 | tbd | ⚠ |
| QM03 / NCR | `1_Data/CSV` | 0.5 MB | ~1,273 | tbd | ⚠ |
| | **Authoritative transaction total** | | **~122,000,000** | | |

**All four record counts stated in the brief reproduce exactly**, which validates the counting
method before it is applied to the datasets the brief does not mention.

### 2.1 Attachment-link tables (not transaction records)

| File | Records | Size | Purpose |
|---|---:|---:|---|
| `CJI3_6400/…/attachment_links_colleague_GEI.tsv` | **5,872,497** | 622 MB | SRGBTBREL/TOA01 link dump |
| `MB51_6400/…/attachment_mapping_by_document.csv` | **5,838,814** | 542 MB | doc → attachment mapping |
| `CJI3_6400/…/attachment_documents.csv` | **718,771** | 77 MB | per-document attachment status |
| **Total link rows** | **~12,430,000** | 1.21 GB | |

---

## 3. Superseded and duplicate deliverables — the largest correctness risk found

`KE5Z_6400` contains two extraction runs, and the first run contains **two parallel deliverable
sets**: `deliverables/` and `deliverables_corrected/`.

| Variant | Fiscal years | Files | Records | Size |
|---|---|---:|---:|---:|
| Run 1 `deliverables/` | FY2009–FY2019 | 11 | 49,331,220 | 25.65 GB |
| Run 1 `deliverables_corrected/` | FY2012, 13, 14, 15, 17, 19 | 6 | 26,554,281 | 13.78 GB |
| Run 2 `deliverables/` | FY2019–FY2024 | 6 | 38,720,556 | 20.52 GB |

Two independent overlaps exist:

1. **corrected vs original.** Six fiscal years exist in both variants with byte-identical sizes
   and identical record counts. Nothing in the filesystem marks which is authoritative beyond the
   folder name.
2. **FY2019 across runs.** FY2019 appears in run 1 (5,972,236 records) *and* run 2
   (6,328,349 records) with **different counts** — these are different extractions of an
   overlapping period, not copies. The fiscal-year label in the filename cannot resolve this;
   only posting dates in the data can.

**Impact if loaded naively:**

| | Records |
|---|---:|
| Load every KE5Z file | 114,606,057 |
| Authoritative (corrected preferred, one FY2019) | 81,723,427 |
| **Phantom records** | **32,882,630 (+40.2%)** |

A 40% record overcount would corrupt every profit-centre total in the platform. This is the
concrete instance of the brief's requirement to "prevent financial double counting", and it is
not an edge case — it is 33 million rows in the largest dataset.

Other superseded markers found across the estate, all of which need the same treatment:

| Marker | Location |
|---|---|
| `deliverables_corrected/` | `KE5Z_6400` run 1 |
| `_superseded_20261129/` | `FBL5N_1885` |
| `_yearly_runs_superseded/` | `KSB1_1885/_report` |
| `recheck_20261130/` | `MB51_1885/_sap_raw` |
| `attachment_audit_old_20261122.csv` | `FBL5N_1885/_report` |
| `_bg_test/`, `_xlsx_test/` | `KE5Z_6400` run 2 |
| `_test/`, `probe_*` | `ME2M_1885`, `CJI3_6400` |
| CSV + XLSX mirrors of the same data | G1 datasets (FBL1N_6400, ME2N_6400, ME2K_6400, …) |

**Mitigation (mandatory, Phase 2):** dataset publication must be an explicit, human-confirmed
registry decision — never filesystem inference. Every candidate file is registered with its
SHA-256, and exactly one version per (source system, T-Code, company code, period) may hold
`status = published`. Recorded as decision `ADR-009` in `decision-register.md`.

### 3.1 CSV/XLSX mirrors

G1 datasets ship the same data twice. Example: `FBL1N_6400` is 890 MB CSV + 860 MB XLSX of
identical content — **1.71 GB on disk for 890 MB of data**. The XLSX mirrors are convenience
exports; the CSV is authoritative (XLSX cannot hold 1.39 M rows in one sheet — see §5.3).
Ingesting both would double every FI vendor total.

---

## 4. Misfiled and mislabelled content

| Finding | Evidence | Consequence |
|---|---|---|
| A ME2J run nested inside the CJI3 folder | `CJI3_6400/CJI3_6400/ME2J_6400_20090701_20240331/` | Folder name is not a reliable T-Code source |
| CJI3_6400 holds other companies' rows | `summary.csv`: "Line items of other company codes: **5,218**" | **Company-code security must filter on the `BUKRS` column value, never on folder name** |
| MB51_6400 rows carry plant 6130, not 6400 | sample row: `Plant = 6130` | Plant ≠ company code; needs explicit mapping |
| Same T-Code, different widths | MB51: 70 cols (6400) vs 217 cols (1885) | Schema must be per-dataset, not per-T-Code |
| FBL1N widths differ by company | 177 cols (6400) vs 182 cols (1885) | Same |
| Empty-but-valid periods | `FBL1N_1885_20090701_20100331` deliverables all 0 bytes; `FBL5N_1885_Jul2009-Mar2010_no_data_proof.txt` | "No data in period" is a *documented state*, not a failure — model it as coverage metadata |

The third row is a security finding, not a data-quality nit. A naive implementation that grants
"company 6400" users access to the `CJI3_6400` dataset would leak 5,218 rows belonging to other
company codes. Row-level enforcement on the actual column value is required
(`permissions.md`, `security.md`).

---

## 5. File-type inventory

Measured over the 29.2 GB visible at 12:47 (the pre-`KE5Z`/`MB51_6400` snapshot; proportions
are indicative, absolute values are now larger).

| Extension | Count | Size (MB) | Role |
|---|---:|---:|---|
| `.csv` | 149 | 12,523 | **Authoritative data** + mappings + reconciliation |
| `.txt` | 2,817 | 7,335 | Raw SAP list exports (pipeline `raw/`) |
| `.msg` | 2,806 | 3,007 | Outlook attachments |
| `.xlsx` | 175 | 2,484 | Mirrors, `Columns.xlsx`, reconciliation workbooks |
| `.json` | 2,403 | 1,886 | SAP table reads (`_sap_raw`), run reports |
| `.tsv` | 31,237 | 808 | Per-unit intermediates + attachment link dumps |
| `.pdf` | 1,042 | 693 | Invoice/voucher attachments |
| `.pptx` | 193 | 251 | Documentation/handover decks |
| `.zip`, `.rar` | 6 | 74 | Superseded archives |
| `.mp4` | 8 | 41 | Screen recordings (process evidence) |
| images (`.jpg/.jpeg/.PNG/.bmp/.tif/.gif`) | 141 | 30 | Attachments + screenshots |
| `.doc/.docx` | 5 | 19 | Documentation |
| `.log`, `.err` | 98 | 2 | Extraction logs |
| **`.exe`** | **3** | 3 | ⚠ Extraction automation — **never serve** |
| **`.vbs`** | **13** | <1 | ⚠ SAP GUI scripting — **never serve** |
| `.unit`, `.part`, `.split`, `.md` | 472 | <1 | Pipeline state markers |

### 5.1 Attachments

| Metric | Value |
|---|---:|
| Attachment-like files on disk | ~31,000 |
| Attachment bytes | ~3.9 GB (and rising with `MB51_6400`) |
| Formats | PDF, MSG, JPG/JPEG/PNG/BMP/TIF, XLSX |
| Deduplication signal | SHA-256 **already computed** in `Attachment_Mapping.csv` |

Two distinct linking conventions are in use:

```
# Convention A — FI document keyed
attachments/{BUKRS}_{BELNR}_{GJAHR}/{seq}_{BUKRS}_{BELNR}_{GJAHR}__{original_name}

# Convention B — SAP business-object keyed (ArchiveLink / GOS)
attachments_related_objects/{OBJTYPE}_{OBJKEY}/{files}
```

Observed `OBJTYPE` values map to the SAP Business Object Repository:

| OBJTYPE | SAP object | Example key |
|---|---|---|
| `BKPF` | Accounting document | `188519000009272023` = BUKRS+BELNR+GJAHR |
| `BUS2012` | Purchase order | `42158567` |
| `BUS2081` | Incoming invoice | `51030921082022` |
| `BUS1001006` | Material | `GP084039` |
| `LFA1` / `LFB1` / `LFM1` | Vendor (general / company / purch. org) | `1160007`, `2054906400` |

**Design consequence:** attachments attach to *SAP business objects*, not to rows of one report.
The attachment model must therefore be `(object_type, object_key) → attachment`, with documents
resolving to object keys — not a foreign key from a T-Code table. This is the correct generic
model and it also explains how one attachment legitimately serves many line items.

### 5.2 Attachment availability is mostly *absent*, and that is a modelled state

From `CJI3_6400/.../summary.csv` (the extraction's own report):

| Status | Documents |
|---|---:|
| Attachment documents identified | **718,771** |
| → no link in SRGBTBREL/TOA01 | **692,864** (96.4%) |
| → linked but file not yet fetched | **24,944** (3.5%) |
| → checked | 963 |
| → of which with attachments | 455 |
| Attachment **files actually delivered** | **365** |

Additional status vocabulary observed in `Attachment_Mapping.csv`:

- `exists in SAP - NOT delivered by SAP`, with SAP message
  *"Errors occurred when the function was executed"*
- `NO_LINK` — "no link in SRGBTBREL/TOA01 BUS2012 (random ME23N check confirmed)"

So the UI must distinguish at least five attachment states — *delivered*, *linked but not
fetched*, *exists in SAP but not delivered*, *no link in SAP*, *not checked* — and must never
render "no attachment" when the truth is "not delivered". This directly implements the brief's
"archive-not-delivered status" requirement.

### 5.3 Excel limit is already breached

Excel's worksheet maximum is 1,048,576 rows including the header. Already exceeding it:

| Dataset | Records | Sheets needed |
|---|---:|---:|
| KE5Z / 6400 | 81,723,427 | 78 |
| MB51 / 6400 | 25,395,582 | 25 |
| CJI3 / 6400 | 8,823,036 | 9 |
| ME2M / 6400 (+EKET) | 4,538,490 | 5 |
| FBL1N / 6400 | 1,392,252 | 2 |
| ME2N / 6400 | 1,198,981 | 2 |

Six authoritative datasets cannot be exported to a single worksheet today. XLSX export must
chunk across sheets/files, with CSV or Parquet as the default for full-history exports
(`export` requirements, `prd.md`).

---

## 6. Reconciliation and metadata artefacts already provided

The extraction process produced machine-readable reconciliation and column metadata. **These are
first-class ETL inputs, not documentation** — they let the platform prove its loads are correct
instead of asserting it.

| Artefact | Content | Platform use |
|---|---|---|
| `columns.csv` / `Columns.xlsx` | `No.`, `Technical name`, `Heading` | Authoritative position → SAP field mapping; resolves duplicate headers |
| `reconciliation_sap_totals.csv` | SAP total vs sum of line items per (file, level, account, open/cleared, **amount column**, **currency**) | Post-load financial assertion |
| `duplicate_report.csv` / `Duplicate_Analysis.xlsx` | Identical vs same-key-different-values | Duplicate policy input |
| `summary.csv` | Selection text, row counts, column count, repairs, attachment census | Dataset registry seed + coverage metadata |
| `extraction_log.csv` | Per-run execution record | Lineage |
| `column_profile_missing_data.csv` | Columns empty in all rows | Sparse-column metadata (layout reconstruction) |
| `period_check.csv` | Postings outside selection | Coverage validation |
| `unit_check.csv` | Per-unit saved/empty/not-OK | Completeness validation |
| `attachment_mapping.csv` | Doc → attachment + SHA-256 + status + SAP message | Attachment registry seed |
| `records_by_company_code.csv` | Cross-company leakage census | Security validation |

### 6.1 Reconciliation is already currency- and amount-column-partitioned

Sample from `FBL1N_1885/.../reconciliation_sap_totals.csv`:

| Level | Account | Open/cleared | Amount col | Currency | SAP total | Line-item sum | Result |
|---|---|---|---|---|---:|---:|---|
| Account + open/cleared | 109178 | `@5B\QCleared@` | DMSHB | LKR | −57,699.00 | −57,699.00 | MATCH |
| Account + open/cleared | 109875 | `@5B\QCleared@` | WRSHB | **INR** | 5,206.00 | 5,206.00 | MATCH |
| Account + open/cleared | 109875 | `@5B\QCleared@` | WRSHB | **LKR** | −20,427.00 | −20,427.00 | MATCH |

Two things follow:

1. **One account carries totals in multiple document currencies.** Aggregation keyed by
   `(amount column, currency)` is not a nicety — the source reconciliation is already structured
   that way, and any total not so partitioned is unverifiable.
2. **The "cleared/open" value is an SAP ALV icon code**, `@5B\QCleared@`, not a clean status.
   Parsing the `@<id>\Q<quickinfo>@` form is required to derive status. Confirmed present in
   **11,688 of 11,688 rows** of `FBL1N_1885` (100%), and in no other dataset.

`CJI3_6400` reconciles on value columns `WKGBTR`/`WTGBTR` across EUR, INR and USD — 787 matches,
0 differences, per its own `summary.csv`.

### 6.2 Currency landscape (measured)

| Company code | Country | Local currency | 2nd local | Other doc currencies seen |
|---|---|---|---|---|
| 6400 | India | **INR** | **EUR** | USD |
| 1885 | Sri Lanka | **LKR** | — | INR |

FBL1N carries up to seven distinct amount/currency pairs per line (document, local, local 2,
local 3, payment, euro, G/L). Mixing them is forbidden; see `data-profiling.md` §5.

---

## 7. Measured I/O performance (real, this machine)

Sequential quote-aware scan throughput, measured during record counting. Useful as a floor for
ETL planning; **not** a database benchmark.

| File | Size | Time | Throughput |
|---|---:|---:|---:|
| `FBL1N_6400…csv` | 890 MB | 1.1 s | **840 MB/s** |
| `FBL3N_1885…csv` | 66.8 MB | 0.1 s | 815 MB/s |
| `attachment_documents.csv` | 77.1 MB | 0.1 s | 616 MB/s |
| `CJI3_final_dataset.csv` | 7,247 MB | 12.3 s | **589 MB/s** |
| `ME2M_6400…2017.csv` | 306 MB | 0.6 s | 529 MB/s |
| `attachment_links…GEI.tsv` | 622 MB | 1.3 s | 484 MB/s |
| `ME2J_final_dataset.csv` | 249 MB | 0.6 s | 427 MB/s |
| `ME2N_6400…csv` | 471 MB | 1.5 s | 319 MB/s |

Reading all 80.6 GB of CSV/TSV took ~4 minutes wall clock. **Raw read speed is not the ETL
bottleneck**; parsing, transformation and `COPY` will be. Recorded in `benchmark-results.md`.

---

## 8. Storage estimate for the current snapshot

Estimates, clearly labelled as such — they assume typed-column storage with the index set in
`database-design.md` and must be replaced by measured values in Phase 3 Wave 4.

| Component | Estimate | Basis |
|---|---:|---|
| Raw source archive (immutable) | 144 GB + growth | Measured snapshot |
| Normalised tables | 90–150 GB | Typed columns are usually smaller than CSV; wide sparse tables may not be |
| Indexes | 35–70 GB | ~40% of table size for the planned index set |
| Materialised views / summaries | 10–25 GB | Aggregates over 122 M rows |
| Attachments (object storage) | ~4 GB + growth | Measured; SHA-256 dedup may reduce |
| ETL staging (transient) | 50–100 GB | Largest single file is 7.25 GB |
| WAL + backups | 150–300 GB | Depends on retention/PITR window |
| **Subtotal, current data** | **~500–800 GB** | |
| **With the stated +200 GB source** | **~1.0–1.5 TB** | |

The brief's "200 GB initial capacity" target is already exceeded by the data on disk once
indexes, WAL and backups are included. Sizing must be built for **1.5 TB**, not 200 GB.
See `infrastructure-sizing.md`.

---

## 9. Open questions requiring business input

These materially affect correctness and are listed as decisions in `decision-register.md`.

| # | Question | Why it blocks |
|--:|---|---|
| Q1 | For KE5Z, is `deliverables_corrected` authoritative over `deliverables`? | 33 M phantom records otherwise |
| Q2 | For KE5Z FY2019, which run wins — or should both be kept and deduplicated on posting date? | Differing counts; affects FY2019 totals |
| Q3 | Should CJI3_6400's 5,218 other-company rows be visible to company-6400 users? | Cross-company leakage vs completeness |
| Q4 | Is cross-T-Code overlap (e.g. an FI document in both FBL1N and KE5Z) to be deduplicated or kept per T-Code? | Double counting vs T-Code fidelity |
| Q5 | Are the ~31,000 attachments the complete set, or is delivery still pending for the 24,944 "linked, not fetched"? | Attachment status semantics |
| Q6 | Confirm fiscal-year convention is April–March for both 6400 and 1885 | Period arithmetic, partition boundaries |
| Q7 | Is the 200+ GB of additional data the same 13 T-Codes, or new ones? | Schema registry sizing |

---

## 10. Reproducibility

Scripts used (read-only, in the session scratchpad):

| Script | Purpose |
|---|---|
| `profile_headers.ps1` | Header extraction, delimiter/encoding detection, duplicate & blank header analysis |
| `count_rows.ps1` | Quote-aware exact record counting (compiled .NET scanner) |
| `count_all.ps1` | Estate-wide record counting over all CSV/TSV > 100 KB |
| `profile_formats.ps1` | Date-format, sign-convention and ALV-icon detection |

Raw outputs: `header_report.csv`, `row_counts.csv`, `all_counts.csv`, `format_scan.csv`,
and per-file `hdr_*.txt` header dumps.

**No source file was modified, moved, renamed or deleted.** All reads used
`FileShare.ReadWrite` so as not to interfere with the copy operation in progress.
