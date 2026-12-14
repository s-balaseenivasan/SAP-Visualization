# Delivered Data Completeness Audit — 37 T-Code Directories

**Date:** 2026-12-05 · **Method:** read-only inspection of `Data/`.
No source file was modified, moved or deleted.

Executed in response to the owner's question: *are all 37 T-Codes complete,
or is more data still coming?*

---

## 1. Inventory — measured, not assumed

| Measure | Value |
|---|---|
| Top-level T-Code directories | **37** |
| Total files | **232,172** |
| **Total size** | **312.75 GB** |
| Directories containing zero files | **none** |

### Correction to a previously recorded figure

`CLAUDE.md` has stated `Data/` is **144 GB**. Measured today it is
**312.75 GB** — the estate has roughly doubled since that figure was
written, consistent with `KSB1_6400` (95.06 GB) and others arriving since.
`CLAUDE.md` corrected.

Two earlier readings of mine were also wrong and are corrected here:

* A depth-limited count suggested `ZFI111_6400` and `ZFI114_6400` were
  **empty**. They are not — each holds a single subdirectory, and the real
  contents are 310 and 383 files (0.89 GB / 1.08 GB). The directories are
  named `ZFI111_6400` and `ZFI114_6400`; the longer
  `..._Jul2009-Mar2024` strings are their *subdirectories*.
* There is **no** nested `Data/Data` directory. That was a misreading of
  `find -maxdepth 1` output, which lists subdirectory names.

### Size by T-Code

| T-Code | Files | GB | | T-Code | Files | GB |
|---|---|---|---|---|---|---|
| KE5Z_6400 | 3,694 | **95.65** | | ZQM36_6400 | 7,827 | 13.55 |
| KSB1_6400 | 17,563 | **95.06** | | ME2M_6400 | 3,032 | 7.15 |
| ME80FN_6400 | 3,808 | 35.15 | | VA05_6400 | 460 | 6.65 |
| MB51_6400 | 996 | 27.98 | | ZMM67_6400 | 1,137 | 2.94 |
| CJI3_6400 | 4,328 | 15.80 | | FBL1N_6400 | 5 | 1.84 |

The remaining 27 directories are each below 1.7 GB.
`COOIS_6400` holds the most files (**152,148**) at only 1.65 GB — an
attachment-heavy extract.

---

## 2. Completeness verdicts from the extraction team's own reports

Reporting convention is **not uniform** — a reminder that each T-Code must
be inspected on its own terms:

| Convention | T-Codes |
|---|---|
| `summary.txt` | 9 runs across 6 T-Codes |
| `*_validation_report.xlsx` | 10 |
| `*_reconciliation_and_duplicates.xlsx` | 7 |
| `Validation_Reconciliation.xlsx` | 6 |
| No formal report located | several small master/reference extracts |

### Declared states

| T-Code | Declared state | Records |
|---|---|---|
| CJI3_6400 | **COMPLETE** | 8,823,036 |
| COOIS_6400 | **COMPLETE** | — |
| KE5Z_6400 (run 1) | **COMPLETE** | 38,720,556 |
| KE5Z_6400 (run 2) | **COMPLETE** | 49,331,220 |
| KE5Z_1885 | **COMPLETE** | 64,526 |
| ME2J_6400 | **COMPLETE** | 372,099 |
| ZMM67_6400 (×2 runs) | **COMPLETE** | 1,264,414 / 2,913,543 |
| MB51_6400 | **COMPLETE** | 25,395,898 |
| ZFI114_6400 | **COMPLETE** | 860,426 |
| FBL1N_1885 (run 1) | **COMPLETE** | **0** — see §3.1 |
| FBL1N_1885 (run 2) | **INCOMPLETE** | 11,688 — see §3.2 |
| **ZFI111_6400** | **NOT COMPLETE** | 458,867 — see §3.3 |

KE5Z_6400's two runs sum to **88,051,776**, matching the project's
recorded figure exactly.

---

## 3. The four genuine findings

### 3.1 FBL1N_1885 run 1 returned zero records — explained, not a gap

`FBL1N_1885_20090701_20100331` declares `Result COMPLETE` with **0
records**, 0 grid rows and `Columns = -1`.

This is **not** missing data:

* `SAP authorization: no authorization message from SAP` — nothing was
  withheld.
* The two runs are **contiguous and non-overlapping**: Jul 2009–Mar 2010,
  then Apr 2010–Mar 2024.
* KE5Z_1885's per-period ledger independently shows `no export file
  (SAP: no data found)` for every 2009 period.

**Conclusion:** company 1885 had no vendor line items before Apr 2010. Two
independent extracts agree. Nothing to re-request.

### 3.2 FBL1N_1885 run 2 — RESOLVED 2026-12-05: attachments only, no missing line items

`Result INCOMPLETE - see Issues`, with 11,688 records and reconciliation
`3783 match, 0 difference(s)`.

**The `Issues` sheet has now been read** (8 rows, in
`deliverables/FBL1N_1885_20100401_20240331.xlsx`). **Every issue is an
attachment-retrieval failure. Not one concerns line-item data.**

#### Line-item data is complete — verified independently

`Period_Check` lists all **17 periods** with `Status = OK` and
`Result = OK`, and in every period:

* `SAP grid rows` == `Rows in file`, and
* `SAP items displayed` == `Line items in file`.

Summing the per-period item counts (3 + 94 + 433 + 489 + 428 + 801 +
1,013 + 2,257 + 1,045 + 1,097 + 1,035 + 968 + 1,042 + 181 + 246 + 329 +
227) gives **11,688** — matching the delivered record count exactly. The
17 periods also confirm the §4 reading that the failed annual pull for
FY2023-24 was re-run as four quarters; all four are present and `OK`.

#### What actually failed: 2,241 of 12,292 attachments

`Attachment_Mapping` status tally:

| Result | Rows |
|---|---|
| `DONE` | 9,522 |
| **`FAILED`** | **2,241** |
| `EXPORTED` | 518 |
| `NONE` | 11 |

Characterised:

* **All 2,241 failures are document type `FI`.** Every `INV` attachment
  succeeded (3,131). `FI` itself is mostly fine: 6,909 succeeded.
* They span **2,239 distinct documents** of 12,287 total (**18.2%**).
* **2,239 share one message**: `SAP did not save the file: SAP did not
  deliver the file (Errors occurred when the function was executed)`. Two
  more say simply `SAP did not save the file`.

The `Issues` sheet states the cause and the remedy directly:

> 2237 document(s) have archived attachments (ArchiveLink scans) that the
> SAP archive did not deliver … **SAP Basis must check the archive
> (content repository) for these documents, then rerun with
> `-RetryArchive`**

So this is a **content-repository availability failure on the SAP side**,
not an extraction defect and not lost line items. It is also *recoverable*
— a documented rerun switch exists.

#### The `WARN` row, read carefully

> 632 logged error(s) without a resolution (sheet Extraction_Log) -
> periods that failed were fetched again or in parts; see Period_Check

"Without a resolution" refers to the **log entries** not being marked
resolved, not to the periods being unresolved: `Period_Check` shows all 17
periods `OK` with matching counts. This is a logging-hygiene artefact.

#### Status

**D2 is resolved as to line-item completeness.** It is **re-scoped**, not
closed: the 2,239 undelivered FI attachments are a real gap in attachment
coverage and belong with **Q5** (the 24,944 "linked, not fetched"
attachments). Both need SAP Basis, not the Extraction Team's parser.

**Consequence for the application:** this is direct evidence for the
owner's §17 instruction that *"attachment availability must be based on
verified file existence, relationship and integrity rather than a
potentially stale download flag."* Here the mapping table is honest
(`FAILED` is recorded), but **18.2% of documents would show an attachment
link that cannot be opened**. The attachment viewer must resolve
availability from verified file existence, never from the presence of a
link row.

### 3.3 ZFI111_6400 — NOT COMPLETE traced to a 2-line discrepancy

`State: NOT COMPLETE - see Coverage / Run check`. Traced:

| Check | Result |
|---|---|
| **Coverage** | **`OK, 2009-07-01 → 2024-03-31, fully covered`** |
| Runs | 103 (2 `done`, 101 `partial`) |
| Runs with `Check = OK` | **102 of 103** |
| Runs with `Check = DIFFERENT` | **1** |
| Export rows vs app lines | 459,013 vs 459,011 — **2 lines** |
| SAP total-line check | **146 of 146 exports OK** |

The single failure is **run 120, Sep 2021**: 6,415 rows in the export file
vs 6,413 lines in the app.

**So the date range is fully covered and 102 of 103 runs reconcile; the
`NOT COMPLETE` flag rests on 2 lines in one month.** `partial` is a
run-mechanics label (a period split across exports), not missing data —
101 runs carry it and 100 of those reconcile exactly.

**This is a real defect and must not be dismissed as cosmetic**: 2
unexplained lines in a billing and sales-tax register are a reconciliation
difference. **Open item**, needs the Extraction Team or the run's own log.

#### D1 RESOLVED 2026-12-05 — a counter defect, not a data gap

Investigated against the delivered files and **independently re-verified**:

| Check | Measured |
|---|---|
| `job120_ZFI111.XLSX` rows | **6,416** = 1 header + **6,414 business lines** + 1 SAP total line (blank `Invoice No.`) |
| Rows in the archive for `Source run 120` | **6,414** |
| `Row in file` values | **2..6415, contiguous — 0 gaps, 0 duplicates** |
| SAP total line (row 6416) in the archive | correctly **absent** |
| Total CSV data rows | **458,867** — exactly the Summary's own figure |

Amount columns re-summed from the export and compared to SAP's own control
total on row 6416:

| Column | Re-summed from 6,414 lines | SAP control total | Match |
|---|---|---|---|
| Basic Revenue | 10,889,306,260.46 | 10,889,306,260.46 | **to the cent** |
| Total Tax | 772,113,875.99 | 772,113,875.99 | **to the cent** |
| Gross Revenue | 11,661,420,136.45 | 11,661,420,136.45 | **to the cent** |

**No business record is missing and no financial value is affected.** Had 2
lines with any non-zero value been absent, these totals could not balance.

The "2 lines" are an **off-by-two defect in the workbook's own `Lines in
app` counter** for run 120. Across the other 102 runs that counter equals
`Rows in files` (it deliberately includes the total line); run 120 alone
reports 6,415 − 2.

**The workbook contradicts itself**: its `Reconciliation by month` sheet
records **6,414 lines and 1,860 distinct invoices for 2021-09** with
amounts identical to the above, while its `Run check` sheet says 6,413.
Its `SAP totals check` marks run 120 **`OK`** on all four value checks.

⚠ **Consequence for how these reports are read:** the `State` cell says
`NOT COMPLETE` on the strength of a reporting artefact, while `Coverage`
says `fully covered` and 146 of 146 SAP total checks pass. **A one-word
verdict in a delivered report is not evidence** — this is the second time
that lesson has appeared today (the first being four false "FAILED"
matches in §6).

Also eliminated by inspection: no overlapping run covers Sep 2021
(`Invoices in >1 run` is empty); `Exact duplicate lines` and
`Invoice+Item repeats` are empty; the 346 Sep-2021 cancellation lines are
**counted inside** the 6,414, not excluded; `Column order differed` names
runs 106/107/108/111, not 120; no error or retry log exists in the extract.

**Status: closed.** Transaction records and reconciliation are both
`VERIFIED_COMPLETE` in `app/datasets/registry.py`.

### 3.4 ZQM36_6400 — 2 production orders not downloaded

`Orders not downloaded` lists exactly **2** of 239,954 orders in scope:

| Order | Created | Plant | Type |
|---|---|---|---|
| 300039682 | 08.06.2012 | 9992 | ZM02 |
| 300087018 | 28.02.2017 | 3700 | ZM02 |

A known, enumerated, two-row shortfall. **Open item** — small, but it is
*named* missing data, so it is reportable rather than silently accepted.

#### D3 investigated 2026-12-05 — permanent source limitation, partial substitutes exist

**The extraction team's own stated reason** (verbatim from
`Orders not downloaded`, corroborated in `_report/orders_not_producible.txt`):

> ZQM36 Downwards stops with **'Memory low. Leave the transaction before
> taking a break!'** in a batch, alone on screen (3x), alone without
> 'Display replacements', and as a background job (cancelled after
> 403 s / 414 s) on 22.11.2026. The serial number is not in any other
> downloaded tree.

**This is a hard limit in the source transaction, not an extraction
oversight.** The distinction matters: an extraction gap invites a retry, a
source limit does not — and the SAP system is decommissioned, so the data
was **never obtainable**, not merely missed. The `Validation` sheet records
`Status: EXCEPTION` with *"of these, SAP cannot produce the report: 2"*.

**Independently verified absent** (2026-12-05):

| Order | `OF_EM` matches | `SERNR_FINAL`+`MAT_FINAL` matches | Rows scanned |
|---|---|---|---|
| 300039682 (serial 225) | **0** | **0** | 294,630 (2012) |
| 300087018 (serial 70287) | **0** | **0** | 1,632,464 (2017) |

**Partial substitutes found in other delivered extracts** — verified, and
they must never be presented as ZQM36 tree data:

| Source | What it supplies | Verified |
|---|---|---|
| **COOIS_6400** | the **full 239-column order header** for both orders | **Yes** — 1 row each at the `Order [AUFNR]` column; all 7 cross-checked fields (plant, order type, material, serial, company code, finish date) match the ZQM36 workbook exactly |
| **ZMM67_6400** | **level-1 only** serial parent/child links | reported: 300039682 → components 30/31/32; 300087018 → 70858/70859/70867 |
| **MB51_6400** | goods receipt (101, +1) and goods issue (261, −3) movements | reported: 2 rows each |
| KSB1_6400 | a single −0.01 INR cost posting, order number in **free text** only | not a traceability record |

**None supplies the multi-level tree** — ZQM36's deliverable is a
`NIVEL`-indexed tree averaging ~97 lines, with replacement history,
external manufacturer, vendor and windfarm chain. **First-level
traceability is recoverable by joining ZMM67 to COOIS; the full tree is
not.**

**Scale:** 2 of 239,954 = **0.00083%**; tree coverage **99.999167%**. Both
are order type **ZM02 blade assemblies**, so the gap is concentrated in one
product family — relevant if blade serial traceability ever becomes a
reporting requirement.

**Status: recorded as a permanent, quantified archive limitation.** Not an
open action item, and **no synthetic or reconstructed tree rows may be
created** (owner §5). The other 239,952 orders remain retrievable.

A coincidental-match trap worth recording: a search for `300039682` in
ME80FN matched `INFNR = 5300039682` — a 10-digit purchasing info record
merely *containing* the 9-digit order number, on a different company code
and unrelated material. **A bare numeric match is not a reference**; it was
correctly excluded.

---

## 4. Items that look like problems but are not

| Item | Finding |
|---|---|
| `FBL1N_20230401_20240331.txt.part` (1.06 MB) | An abandoned annual pull, **superseded** by four quarterly files (Apr–Jun, Jul–Sep, Oct–Dec, Jan–Mar) totalling 1.38 MB. All fiscal years 2010-11 → 2023-24 present. **Not a gap**; the `.part` is a leftover. |
| 70 zero-byte files | Almost all `*.err` / `*.log.err` — **empty error logs mean no errors**. |
| `MB51_6400` / `ZFI114_6400` `Coverage gaps` sheets | **Empty** — nothing to report. |
| `KE5Z_1885` `Coverage` (240 rows) | A per-period **ledger**, not a gap list. All 240 periods accounted for. |
| 5 × `Problems` sheets with "1 row" | The row literally reads **`none`**. My initial count included the header. |
| `ME2M_6400` `Missing or extra` (4 rows) | 4 ME2M lines belong to company code **T834**, not 6400 — correctly identified as out-of-scope, not lost. |
| `CJ20N_6400` RPC warnings (12) | `The RPC server is unavailable` — each followed by **`trying again`**; the run completed. |
| `CJ20N_6400` `Problems`: `CJI3: no run given` | CJ20N's bundle expected a CJI3 run that was not supplied. CJI3 **is** delivered separately (`CJI3_6400`, `CJI3_1885`). Cross-reference note, not missing data. |

---

## 5. Answer to the question

**The 37 directories are present, none is empty, and the great majority are
declared COMPLETE by the extraction team's own reconciliation reports.**

**Open items after reading the `Issues` sheet (2026-12-05):**

1. **ZFI111_6400** — 2 unexplained lines in Sep 2021 (date coverage is
   complete). **Still open.**
2. **FBL1N_1885 run 2** — **RESOLVED as to line items**: all 17 periods
   `OK`, per-period counts sum to exactly 11,688. **Re-scoped** to an
   attachment gap: **2,239 documents (18.2%) whose archived attachments
   the SAP content repository did not deliver.** Needs SAP Basis + a
   `-RetryArchive` rerun; belongs with Q5.
3. **ZQM36_6400** — 2 named production orders not downloaded. **Still
   open.**

### Corrected conclusion (owner instruction §6, 2026-12-05)

An earlier version of this report stated *"No line-item data is missing in
any of the three."* **That claim was not supported and is withdrawn.** It
generalised from the one dataset where completeness was actually verified
to two where it was not.

The supported conclusions are, separately:

| Dataset | Transaction records | Attachments |
|---|---|---|
| **FBL1N_1885** | **Verified complete** — 17/17 periods `OK`, counts sum to 11,688 | **Partial** — 2,239 documents undelivered |
| **ZFI111_6400** | **Verified complete** (D1 resolved 2026-12-05 — see §3.3) | not assessed here |
| **ZQM36_6400** | **Known missing records** — 2 production orders | not assessed here |

**Transaction completeness and attachment completeness are separate
states and are not merged anywhere in this report.** No claim of full
completeness is made for all delivered datasets.

**Whether more data is still coming cannot be determined from the files.**
The delivered reports describe what *was* extracted; they do not state
whether the extraction programme is finished. Three things remain
genuinely unresolved and only the Extraction Team can answer them:

* the three open items above;
* **Q5** — the 24,944 attachments recorded as "linked, not fetched";
* whether any T-Code beyond these 37 is planned.

**No claim is made here that the archive is final.** What is measured is
that the 37 delivered directories are populated and self-reconciling,
with three enumerated exceptions.

---

## 6. Method limitations

* Verdicts in §2 are the **extraction team's own declarations**, read from
  their reports. Independent re-derivation was performed only for
  FBL1N@6400 (1,392,252 rows, `sum(dmshb) = -1,091,062,891.25`).
* Report discovery was by filename pattern. A T-Code reporting
  completeness under a filename matching none of the four conventions
  would have been missed.
* An initial keyword scan for "FAILED" produced **4 false positives** —
  it matched explanatory text such as `failed 0`. Verdicts were re-read
  from the explicit `Result` / `State` rows instead. Recorded because the
  same mistake is easy to repeat.
