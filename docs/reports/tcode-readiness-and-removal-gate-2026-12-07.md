# Per-T-Code readiness and the removal gate — 2026-12-07

**Status: MEASUREMENT. Nothing was deleted, moved or written under `Data/`.
No database was written. All database access was `default_transaction_read_only=on`.**

## 1. The owner's instruction, and the gate it defines

> *"each tcode file clean then data ready for import"*
> *"once confirm 100% data is ready import and attachment also 100% confident then remove
> unwanted data like raw data and not used data each tcode"*
> *"no record is missing only data remove … attachment is 100% confident only remove data,
> also give write and delete permission"*

Write and delete permission is granted **conditionally**. A file under `Data/` may be removed
only when **all three** of these hold for it, each **measured**:

| # | Condition | How it is proven |
|---|---|---|
| G1 | **No record and no field is lost.** Every row **and every populated column** of the file is held somewhere that is kept: either in the database (imported, reconciled, every populated source column stored), or in another kept file proven cell-equal to it. | full-population scan of the source vs `count(col) > 0` in the table, scoped to the published version; or a cell-exact file-to-file comparison |
| G2 | **Attachments for the T-Code are 100% established.** Every document has a known state (available / not delivered / none found); no document "not checked", "read error" or `UNKNOWN`. | the T-Code's own attachment mapping and run logs, imported as `document_attachment_state` |
| G3 | **A byte-identical copy exists off this disk.** | SHA-256 of the file on `C:` equals SHA-256 of its copy on `E:\SAP\Data` |

"Rows reconcile" is **not** G1. A correct total over an incomplete column set looks exactly
like success (see `advertised-equals-returned-proves-nothing`).

## 2. Result: no file meets the gate today

### 2.1 G1 fails for every imported dataset — measured

Only **four** of the 37 T-Code directories are imported anywhere in production, all into
`financial_accounting.line_item`. Their source files were streamed in full through the
importer's own reader (`app/importer/parsers.py::iter_delimited`):

| Dataset | Rows | Short / long / empty rows | Populated source columns | Stored | **Populated, NOT stored** |
|---|---:|---|---:|---:|---:|
| FBL1N@6400 | 1,392,252 | 0 / 0 / 0 | 128 | 39 | **89** |
| FBL1N@1885 | 11,688 | 0 / 0 / 0 | 101 | 40 | **61** |
| FBL3N@1885 | 126,874 | 0 / 0 / 0 | 101 | 29 | **72** |
| FBL5N@1885 | 830 | 0 / 0 / 0 | 102 | 37 | **65** |

"Stored" counts the columns bound by the **owner-approved** `label_map`
(`app/datasets/real_fi.py`). The fact table has 43 business columns by design, so it **cannot**
hold a 177-column report. Of FBL1N@6400's 89 unstored columns, **44 carry a value in every one
of 1,392,252 rows**: `User Name`, `Invoice Reference`, `Reference Key`, `Credit Control Area`,
`Days net`, `Amt in payment currency`, `Offsetting acct no.`, and so on.

**So the four FI files are structurally clean, but deleting any of them would destroy 61 to 89
columns of real data.** They stay.

The other **33 T-Codes have no target table in any production schema.** `historical_data`
holds only `financial_accounting`, `sap_auth`, `sap_config` and `sap_synthetic`. For them
"import" first needs a table design and an owner-approved mapping, so G1 cannot hold yet.

### 2.2 G2: attachment status, where it is already stated

| T-Code | Attachment status (from its own files or production) | G2 |
|---|---|---|
| FBL3N@1885 | imported: 215 available, 2,023 not delivered by SAP, 38,459 none found, **1 UNKNOWN** | **fails** (1 unknown) |
| FBL5N@1885 | imported: 753 none found (link audit, GOS+ArchiveLink+DMS) | holds |
| FBL1N@1885 | 2,241 fetches FAILED over 2,239 documents (D2); **not imported** | fails |
| FBL1N@6400 | **no attachment evidence delivered at all** | fails (unknowable) |
| ZFI111_6400 | README: **10,620 invoices "not checked yet"** (check paused 23.11.2026), **111 read errors**, 1 to check separately | **fails** |
| KE5Z_1885 | README: all documents checked; 120 archived attachments SAP cannot deliver (Basis request prepared) | state known, files incomplete |
| MB51_6400 | README: 5 files downloaded; all other 5,838,806 documents none | holds (per README) |
| QM03_NCR | README: 1 of 642 NCRs has attachments, all downloaded | holds (per README) |
| ZFI114_6400 | README: 2,032 documents checked, none has an attachment, out of 752,792 behind the lines | **scope must be read before ruling** |
| ZQM36_6400 | **2 production orders' records were never obtainable** (D3, SAP "Memory low") | G1 fails permanently for those records |
| all others | not yet read | open |

### 2.3 G3: the off-disk copy is in progress, not complete

> ⚠ **Update, later on 2026-12-07 (measured):** `E:` is **no longer mounted**. Only `C:` (125.9
> GiB free) and `D:` (98.3 GiB free) are present. So **`Data/` currently has no off-disk copy**
> to check, and G3 cannot hold for any file. `Data/` now has **34** directories:
> `KE5Z_6400`, `ME80FN_6400` and `ZQM36_6400` are absent. Another session reports the owner
> removed them. The text below describes the state at 01:01.

`E:\SAP\Data` holds **14 of 37** T-Code directories. The copier from another session
(`copy_to_e.py`, *COPY + VERIFY*, started 2026-12-06 19:18) had reached **~191,000 of 232,172
files and 130 of 291 GiB** at 01:01, and is still running. `E:` has **224 GiB free**. The
remaining ~161 GiB plus the separate 45 GiB ZQM36/ME80FN copy leaves under 20 GiB of margin,
which holds only if those two folders are not copied twice. **No hash comparison has been made
by this work.** G3 is unproven for every file.

## 3. What "clean" means here, and what was measured

`Data/` is read-only by rule, and `C:` has ~19 GiB free against a 291 GiB archive, so cleaned
copies cannot be written. Cleaning happens **inside** the import pipeline:
- strip the BOM;
- convert dates by each column's proven form;
- normalise `RMB` to `CNY` with the source code preserved;
- quarantine, never drop.

What was measured on 2026-12-07:

- **Inventory of all 37 directories** through `app/inventory/classification.py::classify`:
  **232,172 files** (matching the 2026-12-05 audit exactly). Class counts: 179,790 attachment
  mapping, 22,350 extraction report, 15,293 unknown, 11,236 physical attachment, 2,886
  superseded, 385 error log, 134 transaction data. Only 134 files earn
  `transaction_data` from their name. Most real deliverables are `unknown` **by design**:
  a file stays unknown until its content is verified.
- **Header layout of every non-attachment text file** through `discover_layout`, grouped into
  layout families per T-Code. Header errors: 178 in ZQM36_6400, 2 each in FBL1N_1885 and
  KE5Z_6400, 1 in ZFI114_6400. The main data family of each T-Code is identified in the
  working data (`phase1b_families.json`, not committed).
- **The structure of the four imported FI files**, every row: 0 malformed rows (§2.1).

**Not yet measured:**
- the full-population row-structure scan of the other 33 T-Codes' deliverables (≈ 291 GiB,
  hours of I/O; deferred so as not to compete with the running E: copy and FBL1N import);
- the raw-to-deliverable equivalence proofs (§4).

### Layout findings worth recording

- Several T-Codes ship three tiers: `4_SAP_original_exports` (raw SAP export),
  `1_Data` (the extraction team's consolidated deliverable = raw columns + `Source run`,
  `Source file`, `Row in file`) and `3_Attachment_mapping`. Examples: ZFI111 (102 → 105 columns),
  ZFI114 (53 → 56), KE5Z_1885 (94 → 97), MB51_6400 (68 → 70).
- ZFI111's `1_Data` is built from each job's **`.XLSX`** member (`Source file =
  job45_ZFI111_004.XLSX`). Every job also has a `.txt` twin, so the raw tier is itself two
  formats of the same export.
- Raw `.txt` captures in COOIS, FBL1N_1885 and ME2J_6400 are **UTF-16** (`ÿþ`).
  `discover_layout` reads UTF-8 and returns plausible but wrong headers for them (COOIS raw:
  239 columns against the deliverable's 240). Any proof involving those files must decode
  UTF-16 first.

## 4. The path to removal, per kind of file

| Kind | Removable when | Expected yield |
|---|---|---|
| **Raw tier** (`4_SAP_original_exports`, `raw/`, `_sap_raw/`) | the consolidated deliverable is proven to hold **every raw row, cell-exact**, keyed by `(Source file, Row in file)`, AND G2, AND G3. A raw file with any unmatched row or cell stays. The MB51_6400 TAB-overflow rows (162 in `job1021_MB51.txt`) are expected to keep some raw files. | MB51_6400 ~6.5 GiB; ZFI111/ZFI114/KE5Z_1885 under 0.6 GiB each |
| **Format twins** (`Excel by fiscal year/`, `.txt` beside `.XLSX`) | proven record- and cell-equal to the kept member (Excel's 1,048,576-row ceiling checked), AND G3 | small |
| **Work copies** (`work/`, `probe/`) | proven equal to the deliverable, or proven to be scratch, AND G3 | ZMM67 `work/` 1.8 GiB; COOIS `work/` 0.7 GiB |
| **Superseded** (`attachments_quarantine_swapped`, `_superseded_*`) | the superseding file is proven complete, AND G3 | KSB1_6400: 2,886 files |
| **The deliverable itself** | **every populated column** is stored in the database (§2.1), AND G2, AND G3 | needs a wider table first |
| **Attachments** | **never** removed: the archive holds the only copy, and `Data/` paths are referenced from `document_attachment.archive_relative_path` | — |

⚠ *(Update: `Data/KE5Z_6400` is no longer present as of later on 2026-12-07. Another session
reports the owner removed it. The paragraph below records why this work did not treat it as a
candidate.)* **KE5Z_6400 (89 GiB) is not a removal candidate in any tier.** It has two extraction runs whose
FY2019 halves are both required, plus a `deliverables_corrected/` overlay that replaces six
primary files that are byte-identical in length. Earlier work refused this deletion for that
reason (`never-delete-ke5z-to-free-space`).

## 5. Observed during this work (not caused by it)

At 00:57 the overnight monitor raised **"FBL1N@6400 reconciliation CHANGED:
−13,049,206,038.68"**. Measured at 01:01, this is **not** data corruption:
- a concurrent re-import is loading FBL1N@6400 as a **new version**
  (`dsv-fbl1n_6400-rfif0c0748e6c`, `real-fi-owner-approved-v1`, state `IMPORTING`, 1,080,000
  of 1,392,252 committed, heartbeat current);
- FBL3N and FBL5N were re-published as new versions that reconcile to the cent with the
  versions they superseded (180,459,457.08 / 170,405,737.45 LKR);
- the published FBL1N@6400 version still sums to **−1,091,062,891.25**.

The monitor's sum was not scoped to a version, so it added the published version and the
in-flight one together. It is a false alarm from an unscoped reader
(`a-reimport-doubles-every-unscoped-reader`).

## 6. Decisions for the owner

1. **Widen storage so a deliverable can ever be removed.** As built, the fact table holds 43
   columns. Removing an FI source file needs every populated column stored. The options are a
   per-record JSONB "remaining source columns" payload with provenance, or wider typed tables.
   Until then, deliverables stay.
2. **Order of work.** Recommended: (a) let the E: copy finish, then hash-verify it (G3);
   (b) run the raw-to-deliverable proofs for ZFI111, ZFI114, KE5Z_1885 and MB51_6400; (c)
   present each passing T-Code's exact removal list, with sizes, before the first deletion.
3. **ZFI111 attachments.** 10,620 invoices were never checked. SAP is decommissioned, so G2 can
   never hold for ZFI111 unless the owner accepts "not checked" as a final recorded state.
