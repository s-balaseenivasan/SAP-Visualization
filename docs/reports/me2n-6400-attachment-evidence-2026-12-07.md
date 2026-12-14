# ME2N_6400 — attachment evidence

**Date:** 2026-12-07
**Verdict:** **NEVER ATTEMPTED.** Not attempted-and-failed, and not
"no attachments exist". The extraction run checked **0 of 202,574**
purchasing documents.
**Owner rule applied:** *after each T-Code, verify data AND attachments.*

---

## The decisive figures, from the extraction tool's own workbook

`Data/ME2N_6400/Validation_Reconciliation.xlsx` → `Summary`:

| Check | Result |
|---|---|
| Run | 212 (done) |
| PO item lines | 1,198,981 |
| Purchasing documents | 202,574 |
| **Purchasing documents checked for attachments** | **0 of 202574** |
| **Attachment rows in the mapping** | **0** |
| Problems sheet | `none` |
| Warnings sheet | empty (header only) |

The run reports itself as `done` with `Problems: none`. It is complete
**as a line-item extraction** and records, in its own words, that it
performed no attachment check at all.

## Corroboration from the delivered files

`Data/ME2N_6400/Attachment_Mapping.csv` is **header-only**: 150 bytes,
11 header cells, **0 data rows**, counted with a real `csv.reader`
rather than a line count (a quoted field may contain a newline, so
`splitlines()` over-counts and an unbalanced quote makes a reader
under-count — both are recorded defects in this project).

Its header is the full attachment schema — `Purchasing document`,
`Items (EBELP) of this document`, `Attachment title`, `Type`,
`Created on (SAP)`, `Created by`, `Size (bytes)`, `SHA-256`, `File`,
`Status`, `SAP message` — so the capability existed in the tool and was
not exercised for this extract. There is **no** `attachments/`
directory under `Data/ME2N_6400/`; the directory is flat with 6 files.

## The production attachment store holds nothing for ME2N_6400

`Attachments/_index.tsv`: **10 rows mention ME2N, and all 10 are
`ME2N_1885`** — a different company's extract. Zero rows are
`ME2N_6400`.

```
ME2N_1885 | 42158567/42158567__01_FW__Insurance_Cover_for_Large_Corrective_-_SRILANK.msg
ME2N_1885 | 42159512/42159512__01_FW__po.msg
...8 more, all ME2N_1885
```

## ME2N_1885 proves the capability works — which is why 6400's zero is meaningful

`Data/ME2N_1885/` carries a **real** harvest:

* `ME2N_plant1885_201004_202403_attachment_mapping.csv` — **10 data
  rows**, 16 columns
* `Status`: **all 10 `SAVED`** (0 failed, 0 pending)
* `Data/ME2N_1885/attachments/` — **10 payloads** on disk

So the extraction tool can and does harvest ME2N attachments. The 6400
run did not ask it to. An absence that the tool reports as `0 of
202574` is a **scope decision in the extraction run**, not evidence
about what SAP holds.

⚠ **Minor discrepancy recorded, not resolved, and not mine:** the
production store's `_index.tsv` lists **10** `ME2N_1885` rows while
`find` over `Attachments/ME2N_1885` returns 11 paths. The 11th is a
directory entry, not a payload, so the counts agree once the unit is
stated — *state the unit before comparing counts* applied.

## Why this is a THIRD kind of attachment gap

Q5 already distinguishes two failure modes:

1. **never fetched** — 24,944 "linked, not fetched" attachments;
2. **fetch attempted and refused by the archive** — FBL1N_1885's 2,239
   documents where ArchiveLink returned *"Errors occurred when the
   function was executed"*, recorded `FAILED`, remedy `-RetryArchive`.

ME2N_6400 is neither. **Nothing was linked, nothing was attempted, and
nothing failed.** There is no link row to retry and no error to
diagnose. The remedy is not `-RetryArchive`; it is an attachment
extraction run that was never performed — and **SAP is decommissioned**,
so that run cannot now happen.

This matters for the design rule in owner §17: *never derive attachment
availability from a link row.* Here there is not even a link row, and
the correct statement to a user is **"attachment state unknown for this
dataset"**, never "this document has no attachments".

## Consequence for the removal gate

`Data/ME2N_6400/` **cannot** be removed. The recorded gate requires all
three of:

* **G1** no record and no populated column lost — ME2N stores **69 of
  83** delivered columns; 12 dropped positions are byte-identical twins
  of stored columns and 2 are always-empty presentation columns, so no
  *populated* column is lost. **G1 is arguably satisfied**, and that is
  recorded here rather than asserted.
* **G2** attachment state fully established — **FAILS.** `0 of 202,574`
  documents checked is the definition of *not established*. A sample is
  not a census, and zero is not even a sample.
* **G3** SHA-256-identical copy on `E:\SAP\Data` — **FAILS**, E: is
  unmounted.

**Two of three gates fail. Nothing is removable.** Attachments are never
removed in any case.

## Open item

Logged alongside **Q5** and **D2**: ME2N_6400 needs an attachment
extraction that was never run. Unlike D2's FBL1N_1885 case (where 2,241
of 12,292 attachments failed and the cause was the SAP content
repository), there is no evidence here about what exists in SAP for
these 202,574 documents — only that nobody looked.

Only the Extraction Team can say whether an ME2N_6400 attachment run was
deliberately skipped or simply missed.
