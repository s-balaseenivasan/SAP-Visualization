# The extraction tool: provenance findings from `SAP-ECC-Integration/`

**Date:** 2026-12-05
**Source:** `SAP-ECC-Integration/` — a separate, earlier project in this workspace,
reviewed at the project owner's request.
**Status:** findings recorded. **No code or data in this project was changed as a
result**, beyond correcting documentation claims that this evidence proves wrong.

---

## 0. What this folder is, and why it matters

`SAP-ECC-Integration/` is the **SAP Attachment Hub** — the tool that *produced* the
archive this project reads. 360 files, 137 MB. It is not part of the archival
platform and is not referenced in `CLAUDE.md`.

It is the **upstream** of everything in `Data/`. Until now every fact about the
archive in this project was derived by measuring the *output*. This folder documents
the *producer*, which means several things previously inferred can now be sourced,
and one documented claim is now provably wrong.

Stack: React 19 + Vite + Tailwind 4, Python FastAPI, **SAP GUI scripting (pywin32)**,
PostgreSQL 18, driven by **Power Automate Desktop (PAD)**. Read-only against SAP.

⚠ **Treat this as evidence about provenance, not as authority over this project.**
It is a different codebase with its own conventions, and its database schema,
naming and audit columns are **not** this project's standards.

---

## 1. The KE5Z TAB defect — root cause found, and my correction confirmed

This is the most valuable finding.

In Wave B4 I measured that the KE5Z `deliverables_corrected/` overlay differs from
its primary in exactly 88 rows across 26,554,281, with **0 rows differing in field
count**, and corrected the project's documented claim that a TAB *"shifts every
column after it"*.

`backend/app/sap/export_parser.py::rejoin_tab_overflow` states the mechanism in its
own docstring:

> *"A text value with TAB characters (e.g. a PO number typed with tabs) splits into
> several cells in SAP's tab-separated export; **SAP then widens the header by
> blank-heading columns right after that field**. When the file has more columns than
> the SAP grid (`ncols`), each blank-heading block is joined back (with the tabs) into
> the column before it, so every row has the grid's columns again and **no value is
> lost or shifted**."*

So the field count stays consistent because **SAP itself pads the header with
blank-headed columns**. That is exactly the 98-vs-98 I measured. The columns were
never shifted.

**Conclusion:** the uncorrected KE5Z files are output from a run *before*
`rejoin_tab_overflow` was applied; the corrected overlay is output from a run *after*
it. The documentation correction made in Wave B4 is confirmed from the producer side,
and its reason is now **sourced rather than inferred**.

This also means the defect class is **understood and already remediated upstream** —
it is not an open hazard for future extracts from this tool.

---

## 2. Why dates vary per column, not per dataset

CLAUDE.md records as a verified fact that dates appear as `DD.MM.YYYY`,
`MM/DD/YYYY` and an SAP-internal ISO form, with 2,183 values quarantined in
FBL1N_6400.

`backend/app/config.py:71` gives the cause:

```python
# Date format of the SAP user (SU01 > Defaults). Seen on this server: DD.MM.YYYY
sap_date_format: Literal["DD.MM.YYYY", "MM/DD/YYYY", "MM-DD-YYYY",
                         "YYYY.MM.DD", "YYYY/MM/DD", "YYYY-MM-DD"] = "DD.MM.YYYY"
```

The export date format is a **property of the extracting SAP user's SU01 profile**,
not of the data. Six formats are supported, and it is stored per laptop
(`LOCAL_FIELDS` in `app_settings.py`).

**Consequence for this project:** mixed date formats within one archive are expected
and benign in origin — different runs used different user profiles or machines. It
is **not** evidence of data corruption. The existing per-column date parsing and
quarantine approach is the right design, and the quarantine count is not a defect
signal.

---

## 3. The `job<id>_<TABLE>` file naming — and a correction to my own first reading

I initially read `job100_ZFI111.txt`, `job101_ZFI111.txt` … as monthly parts of one
run. **That was wrong**, and the producer code distinguishes the two forms:

| form | meaning | source |
|---|---|---|
| `job{id}_{TABLE}.txt` | one **whole job** | `worker.py:1090` |
| `job{id}_{TABLE}_{n:03d}.txt` | **monthly part** `n` of one job | `worker.py:1106` |

Measured in the archive: ZFI111's `4_SAP_original_exports/` holds **146** `.txt`
files, all of the first form — so they are **146 separate extraction jobs**, each
complete in itself. This is consistent with blocker D1 referring to "run 120".

`_export_in_parts` chunks any range longer than `CHUNK_DAYS` into monthly parts and
**combines them in memory** before writing, with `_merge_part` reconciling columns
across parts. So monthly parts are an internal mechanism that usually does not reach
the archive as separate files.

**Consequence for Wave B4:** these files are **not rival versions of one another**,
and must never be deduplicated against each other. The implemented `format_twin`
rule is correct: it pairs each `.txt` only with the `.XLSX` of the **same job id**.

---

## 4. Incompleteness is recorded by the producer, and is trustworthy

`worker.py` marks a run `partial` and sets `job.incomplete` when SAP returns its row
ceiling:

```
"SAP returned the maximum of {max_rows:,} rows, so later documents are missing.
 Fetch a shorter date range."
```

Per-month variant at `worker.py:1109`. And critically (`worker.py:412`, `:473`):

> *"'partial' (also after a restart) and **never replaces an older complete copy**"*
> *"A refresh of the same fetch never replaces an older copy that has more records."*

**Consequence:** where a run reports `partial`/`incomplete`, that is a **producer-side
truncation against a SAP row limit**, not a transfer failure — and the producer
guaranteed it did not overwrite a better copy. This supports the Wave B4 decision to
treat `superseded_extract` files as retained-not-deleted, and it means a
`deliverables_corrected/`-style overlay never destroyed a more complete predecessor.

⚠ It does **not** tell us whether extraction is finished overall. The **Data finality**
blocker stands: only the Extraction Team can confirm the 37 T-Codes are the final set.

---

## 5. Attachments: two independent link paths — directly relevant to Q5 and D2

Confirms and sharpens the two-kinds-of-gap finding already recorded for Q5/D2.

| path | table(s) | what it covers |
|---|---|---|
| **GOS** | `SRGBTBREL` | documents attached through Services for Object |
| **ArchiveLink** | `TOA01`, `TOA02`, `TOA03` | scanned invoices etc. — **not in `SRGBTBREL`** |

From `worker.py:636`: *"ArchiveLink documents (scanned invoices etc.) are **not** in
SRGBTBREL: their links are in TOA01-03."*
From the README: *"Attachments that are not GOS documents (e.g. ArchiveLink) are
listed as 'not readable over RFC'."*
And `worker.py:1300`: if the ArchiveLink link tables cannot be read, documents whose
attachments exist **only** in ArchiveLink are never opened.

Two further facts from the handoff notes:

* **GOS attachments belong to the whole document header, not to line items.** *"Two
  lines of one document share the same attachments."*
* **`BKPF` key = company code (4) + document (10) + fiscal year (4)** — e.g.
  `300001000307382012` = company `3000`, document `0100030738`, year `2012`.

**Consequence:** this independently vindicates the owner's §17 rule *"never derive
attachment availability from a link row"* — a link row may be absent because the
attachment lives in the *other* subsystem, or because a link table was unreadable.
It also means attachment counts must be **per document**, never per line item, or
every multi-line document inflates the count.

---

## 6. Fiscal year: GJAHR is preferred, derived only as a fallback

`archive.py:154` uses SAP's own `GJAHR` when present and only derives a fiscal year
from a date (`_fiscal_year_of`, default start month April) when it is absent.

This is consistent with — and does not contradict — the verified company-6400 fiscal
calendar (calendar year to FY2016, FY2017 = Jan–Sep stub, Oct–Sep from FY2018). Note
the producer's **default** start month is April, which is company 1885's pattern, and
is a **configurable setting**, not a fact about 6400.

⚠ **Do not read the producer's default as a business rule.** R-48 (fiscal semantics
unprofiled for 6 of 8 datasets) is **not** resolved by this, and period filtering
must stay gated off.

---

## 7. What this folder does NOT resolve

Checked explicitly, so these are not mistaken for closed:

| Blocker | Why it stays open |
|---|---|
| **Q20** (`LIFNR`/`U_LIFNR`) | No `RMB`/`CNY` or `U_`-prefix logic exists anywhere in this codebase. The `U_` prefix remains unexplained; still needs the Extraction Team. |
| **Q19** (`RMB`→`CNY`) | **Zero** occurrences of `RMB` or `CNY` in the producer. It performs no currency normalisation, so the archive's mixed codes come straight from SAP. |
| **Q5 / D2** | Explains the *mechanism* of the two gap kinds; still requires SAP Basis and a rerun. The SAP system is decommissioned. |
| **R-48** | Producer's fiscal start month is a setting with an April default, not evidence about any dataset. |
| **R-46** (`Z*` transactions) | `custom_tcodes` table and a "Read from SAP" feature exist, but no structural definition of the seven `Z*` transactions. |
| **Data finality** | Nothing here states whether extraction is complete. |

---

## 7A. ADDENDUM — `SAP-ECC-Integration-3/` and the per-T-Code extractors

**Added 2026-12-05 12:44**, found on a later check. The workspace holds **four**
copies of the extraction tool, not one:

| folder | files | note |
|---|---:|---|
| `SAP-ECC-Integration` | 360 | the copy reviewed in §1–§7; includes `data/`, `Template/`, `backend/.env` |
| `SAP-ECC-Integration-main-2` | 8,692 | inflated by **`node_modules`** (3,072 `.map`, 2,410 `.mjs`, 1,697 `.js`); also has `backup/` and `migration/`. **No extractor scripts.** |
| `SAP-ECC-Integration-4` | 4,187 | inflated by an installed **Python venv** (2,842 `.py`, 78 `.pyd`, 43 `dist-info/`). **No extractor scripts.** |
| **`SAP-ECC-Integration-3`** | **119** | **newest**; a clean source checkout — **no** `data/`, `Template/` or `.env` |

Diffed against the original: `-3` omits the data, templates and the `backend/tools/*.py`
helpers, and **adds 17 scripts** the original does not have:

```
tools/me2k_export/   me2k_extract.vbs (2,447 lines)
                     me2k_lib.ps1 (954)   me2k_run.ps1   me2k_parallel.ps1   me2k_selftest.ps1
                     coois_lib.ps1 (472)  coois_run.ps1  coois_parallel.ps1  coois_attach.ps1
                     cji3_lib.ps1  (452)  cji3_run.ps1   cji3_parallel.ps1
                     fbl1n_lib.ps1 (439)  fbl1n_run.ps1  fbl1n_parallel.ps1
                     keep_awake.ps1
```

These are the **per-T-Code extractors for ME2K, COOIS, CJI3 and FBL1N** — four datasets
central to this project, FBL1N being the Phase H subject. 6,183 lines total.

### 7A.1 The extractors reconcile their own output against the SAP tables

`me2k_lib.ps1:703` checks, field by field, the values the ME2K **report** shows against
the values in the underlying **tables**, and records every mismatch:

```powershell
$pairs = @(@('BSART','EKKO'), @('LIFNR','EKKO'), @('EKORG','EKKO'), @('EKGRP','EKKO'),
           @('BUKRS','EKKO'), @('MATNR','EKPO'), @('WERKS','EKPO'), @('MATKL','EKPO'),
           @('MEINS','EKPO'), @('KNTTP','EKPO'), @('LGORT','EKPO'), @('TXZ01','EKPO'))
```

It also reconciles row membership both ways, warning when items *"match the selection in
EKKO/EKPO/EKKN but are not in the ME2K list"* and when *"ME2K item(s) not confirmed by
the tables"*.

**Consequence:** the archive's `reconciliation_*.csv` files are **genuine
report-vs-table reconciliations**, not self-consistency checks. That raises their
evidential value for Phase D3 — but it is still the extractor's own verdict, and D1
already demonstrated a workbook can self-report `NOT COMPLETE` while its own
reconciliation sheet contradicts it. **Read the measured numbers, not the verdict cell.**

### 7A.2 Duplicate policy — the producer already enforces what Phase D2 requires

`cji3_lib.ps1:185-187` and `fbl1n_lib.ps1:190` classify duplicates in three tiers and
**delete none**:

| status | producer's action |
|---|---|
| `DUPLICATE_OVERLAP` — same key, every column identical | one copy kept (the same line read twice) |
| `SAME_KEY_OTHER_VALUES` — same key, values differ | **all kept**, reported |
| `POSSIBLE_DUPLICATE_POSTING` — different documents, same business content | **kept** — *"legitimate in SAP"*, flagged for review |

FBL1N goes further: *"the same document read as several lines (e.g. one invoice, two
identical lines) is **not** a duplicate posting"* — it requires **two distinct
document/year keys** before even flagging.

**Consequence:** this independently corroborates the owner's Wave D2 rule *"Do not use
a row hash alone as a universal business-record identity"* and *"Do not deduplicate
legitimate business records solely because their values are identical."* The producer
reached the same conclusion against the live system. Phase D2 should mirror these three
tiers rather than invent a scheme.

### 7A.3 Q3's origin explained — CJI3 counts company codes but does not filter them

`cji3_lib.ps1:164-180` checks each line for posting date in period and **project**
match, and merely **tallies** company codes (`$ccCount`), flagging only off-project
lines. Selection is by **project**, never by company.

**Consequence:** the 5,218 other-company rows in CJI3_6400 are present because the
extraction was project-scoped. This is **provenance, not a decision** — whether 6400
users may see them (**Q3**) remains the owner's call, and the rows are not an
extraction error.

Note the independent agreement with the verified fact **company code ≠ plant code**:
the producer's own field map puts `BUKRS` on `EKKO` (header) and `WERKS` on `EKPO`
(item) — different tables, different granularity.

### 7A.4 D3's "never obtainable" verdict corroborated

`me2k_lib.ps1:38` — *"A period that failed (TIME_OUT, memory) is fetched in smaller
parts: **year → quarters → months**."* The producer's standard remedy for SAP memory
failure is progressive subdivision.

**Consequence:** D3 recorded that ZQM36 Downwards aborted with *'Memory low'* even
retried alone and as a background job. Since the tool's normal escape hatch is finer
chunking and that still failed, **"the data was never obtainable" is sound** — not a
missed retry.

### 7A.5 Q27 — more evidence, still not resolution

`me2k_extract.vbs:817` maps the ME2x selection-screen label **"Document Date"** to
`S_BEDAT-LOW,SO_BEDAT-LOW,BEDAT-LOW`, and `me2k_lib.ps1:674` reads `BEDAT` from
**EKKO** (purchasing document header).

This is consistent with the measured ME2N finding that the label `Document Date`
appears twice (position 9 = `BLDAT`, position 30 = `BEDAT`, `POSITION_VERIFIED` 83/83).
It shows the *selection screen* means `BEDAT` by that label.

⚠ **It does not resolve Q27.** The question is the semantics of the two ME2N **output**
columns, which remain populated and equal in all 1,198,981 rows. A selection-screen
mapping is not an output-column mapping, and **equality is still not equivalence**.
`purchase_order_date` stays unbound.

### 7A.6 What `-3` does NOT contain

Checked explicitly: **no** `U_LIFNR`, `U_USNAM`, `U_SNAME` or `U_CPUDT` anywhere in the
17 new scripts, and **no** `RMB`/`CNY` handling. **Q20, Q19, Q22 and Q23 all stand.**

Destructive operations: the only deletions are `*.lock` files. The scripts write to
`deliverables/`, which independently validates the structural rules Wave B4 keys on.

**All four folders checked.** Searching every copy for `*_lib.ps1` and `*_extract.vbs`
returns matches in **`-3` only**, so `SAP-ECC-Integration-3/tools/me2k_export/` is the
sole copy of the per-T-Code extractors.

### 7A.7 THREE tool versions exist, and the KE5Z fix is in only ONE

⚠ **Correcting an overreach above:** I first wrote that the "several tool versions"
concern was *not supported*. That is true of the extractor scripts, but **false of the
application** — `backend/app/worker.py` differs in all three copies that have it:

| copy | `worker.py` | `export_parser.py` | `rejoin_tab_overflow` |
|---|---:|---:|:---:|
| `SAP-ECC-Integration` | 2,303 lines | 147 lines | **present** |
| `SAP-ECC-Integration-main-2` | 2,393 lines | 148 lines | absent |
| `SAP-ECC-Integration-4` | 2,282 lines | **104 lines** | absent |

All three `export_parser.py` have different checksums.

**This is the direct causal chain for the KE5Z 88-row defect.** The `-4` parser is the
*unfixed* logic and lacks **two** protections the fixed one has:

```python
# -4 (104 lines): splits on TAB and appends the row as-is
table.rows.append([c.strip() for c in ln.split("	")[1:]])

# fixed (147 lines): pads short rows, then rejoin_tab_overflow() re-joins
#                    the blank-headed columns SAP inserted
if len(cells) < len(labels):
    cells += [""] * (len(labels) - len(cells))
```

So the uncorrected KE5Z files were produced by a tool version **without** the rejoin,
and the `deliverables_corrected/` overlay by a version **with** it. The 88 rows are the
measurable footprint of that version change — confirmed from three independent
directions: the output files (88 rows, 0 shifted), the fixed code's own docstring, and
now the existence of the unfixed predecessor.

**Consequence for layout verification (Wave C2):** the archive was produced by **more
than one parser version**, so *"an extract's layout is whatever the tool produces"* is
not a safe assumption. Each delivered file's own header remains the authority on
itself — which is already the governing rule. It also means a dataset extracted early
may carry defects that a later re-extraction fixed, and only a
`deliverables_corrected/`-style overlay reveals it. **No other T-Code was checked for
an equivalent overlay**; KE5Z is simply the one where it is visible.

## 8. Governance note

Two items worth the owner's attention:

0. **There are FOUR copies of the extraction tool** (`SAP-ECC-Integration`,
   `-main-2`, `-3`, `-4`). All were checked. The per-T-Code extractors exist in **`-3`
   only**, but the **application differs in all three copies that have it**, and the
   KE5Z TAB fix is present in **one** (see §7A.7). The owner may wish to confirm which
   copy actually ran against SAP, and whether any T-Code other than KE5Z was
   re-extracted after the fix — the files alone cannot show either.
1. **`SAP-ECC-Integration/` is not in `CLAUDE.md`'s protected list.** It contains the
   provenance record for the entire archive and `backend/.env` holds secrets per its
   own README. It is covered by a `.gitignore` but is not named as read-only
   alongside `Data/`, `Templates/` and `UI Refer/`. **Recommend adding it as
   read-only**; it was treated as read-only here.
2. **No credentials were read.** `backend/.env` was not opened. The README confirms
   no SAP password is ever stored, and secrets are encrypted with a key derived from
   `API_KEY`.
