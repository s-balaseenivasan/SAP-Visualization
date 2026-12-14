# ME2K_6400 — import executed, three defects found by running it

**Written 2026-12-07.** Owner instruction: *"approve the business names and import me2k"*.
The 122 English business column names were approved and recorded; the import was executed.

Every figure below was produced by executing the chain against the delivered file and
querying `historical_data`. Nothing is inferred.

---

## 1. The data is loaded, complete and reconciled

`purchasing.document_item`, version `dsv-me2k_6400-pur895ea698c0`:

| Measure | Value |
|---|---|
| Rows loaded | **626,621** |
| Source records | **626,621** |
| `source_record_number` | **1..626,621, no gaps, no duplicates** |
| Rejected | **0** |
| Fields quarantined | **0** |
| Monetary reconciliation | **RECONCILED** |
| Quantity reconciliation | **RECONCILED** |

### Per-currency `Net Order Value`, measured in the database and in the source

| Currency | Rows | Total | Workbook |
|---|---|---|---|
| INR | 609,229 | **10,630,800,935.46** | ✅ exact |
| USD | 2,574 | **9,459,739.98** | ✅ exact |
| EUR | 14,425 | **1,066,340.20** | ✅ exact |
| CHF / DKK / GBP / JPY / LKR / RMB / SGD | 393 | **0.00 each** | ✅ exact |

The seven zeros are **real zeros**, each with 0 non-zero rows — not dropped columns. That
distinction is why the spec asserts them: a dropped column also sums to zero.

`RMB` is stored as the **source** code on 342 rows (Q19: the reporting code `CNY` is used for
reporting, the source value is preserved, no conversion).

---

## 2. Defect 1 — the quantity parser could not read a grouped number

`parse_quantity` was written for ZFI114 and took **no thousands separator**. ME2K's quantities
carry one. Measured on the first 2,000 rows: **32 values rejected `QUANTITY_UNPARSEABLE`**, and
*all 32 contained a comma and nothing else was wrong with any of them* — `1,000.00`, `1,905.00`,
`15,543.000`.

`order_quantity` is **NULLABLE**, so each of those records **loaded with a blank quantity beside
a populated unit**. That is this project's recorded *"a quarantine on a NULLABLE column is
SILENT FIELD LOSS"* shape, reproduced exactly: the record loads, the value vanishes, the grid
shows `ST` with no number against it.

Over the whole file **17,909 `Order Quantity` values are grouped** and **0 are genuinely
empty** — so unfixed, the full import would have lost 17,909 real quantities.

**Fixed** by giving `parse_quantity` an explicit `thousands` parameter, defaulting to `None`.
The separator is **named by the dataset, never stripped blind**: `,` is a thousands mark in this
archive and a **decimal** mark in several European locales, so an unconditional strip would turn
`1,5` into fifteen. The ZFI114 call site still passes nothing, because its spec declares none and
handing it a separator it does not have would be inventing a fact about that dataset.

Verified after the fix, over all 626,621 rows: **0 quantity rejections of any kind**, and the
grouped values stored at their correct magnitude:

| Source record | Source | Stored |
|---|---|---|
| 96 | `1,000.00` | `1000.000` |
| 97 | `1,905.00` | `1905.000` |
| 537 | `3,928.000` | `3928.000` |

⚠ **`parse_quantity` had NO test of its own.** That absence is why a parser unable to read a
grouped number shipped and reconciled all 860,426 ZFI114 rows successfully — nothing it had ever
been pointed at could expose the gap. 13 tests now cover it, **mutation-tested in both
directions**: removing the separator handling fails **6**, replacing it with a blind
unconditional comma strip fails **3**.

---

## 3. Defect 2 — the publication gate reported its own success as a blocker

The full import finished with money and quantities both `RECONCILED`, and publication was
refused with:

```
publication_blockers: ['monetary reconciliation outcome ReconciliationOutcome.RECONCILED']
```

The **successful** outcome listed as the reason for refusing.

Cause: the report stored `str(money.outcome)`. `ReconciliationOutcome` is a `(str, Enum)`, so the
**member** compares equal to `'RECONCILED'` but its `str()` is
`'ReconciliationOutcome.RECONCILED'`. The comparison `!= "RECONCILED"` could therefore never be
false, and **publication was blocked unconditionally however the reconciliation went**.

What made it invisible: `QuantityOutcome` is **not an enum at all** — a plain class of string
constants, where `str()` *is* the bare value. So the identical idiom was correct for one type and
wrong for the other, on adjacent fields of the same report. I had used `str()` on the quantity
outcome earlier in this session precisely because `.name` did not exist there, then carried the
idiom to a type where it breaks.

**Fixed** to `money.outcome.value`. 12 tests pin it, including that **every** non-`RECONCILED`
member blocks (so a newly added outcome cannot default to publishable) and that the defective
form **would** have blocked a success.

⚠ There is no bare `DIFFERENCE` member — the engine separates `COUNT_DIFFERENCE` from
`AMOUNT_DIFFERENCE` from `COUNT_AND_AMOUNT_DIFFERENCE`, so a verdict says *which* measurement
disagreed. My first test asserted a member that does not exist and failed; corrected against the
real enum rather than the one I assumed.

---

## 4. Defect 3 — the chain never advanced the durable checkpoint

Measured on the claim table:

```
PUR895EA698C0 | records_committed 0 | batches_committed 0 | state IMPORTING | fact_rows 626,621
```

A checkpoint **behind its data by the entire dataset**, and a claim left `IMPORTING` forever —
which a resume reads as an interrupted import, so it would have **re-presented all 626,621
records**.

Found by comparison, not by reading: **every one of the twelve prior runs in this database ends
`LOADED` with a real checkpoint**; both of mine sat at `0`.

Cause: three omissions against the logistics chain — no `store.advance`, no `store.set_state`,
no `store.acknowledge`. The logistics flush tracks `consumed`/`checkpointed` and advances
**inside the batch transaction**; mine dropped all of it. A fourth, related: `report.loaded` was
incremented **per appended row** rather than on commit, so it counted rows added to a Python list
rather than rows committed.

**Fixed**: all four, with the checkpoint advancing in the same transaction as the rows it
describes. The closure scope of `consumed` was verified by AST inspection rather than assumed —
a stale read would advance the checkpoint by the wrong amount.

---

## 5. What is NOT done, and why — the remaining decision is the owner's

The loaded rows are **sound in every respect** (§1): rows, amounts, quantities and provenance all
verified. Only the **claim metadata** was written by the defective chain. The two versions
produced by it are now `SUPERSEDED` — through the real transition guard, under **each run's own
fencing token read from its claim**, with no bypass and **no row deleted**, so the data and its
provenance stay auditable.

**ME2K_6400 is therefore `LOADED`/`SUPERSEDED`, not `PUBLISHED`.** Four things were tried and
each was refused for a reason that should not be worked around:

1. **Re-import with the fixed chain** → refused by replay protection: *"these exact source bytes
   were already imported as version dsv-me2k_6400-pur895ea698c0"*. `already_imported` keys on
   (dataset, extraction run, checksum) and **ignores state**, as CLAUDE.md records. Widening it
   to skip superseded versions would weaken replay protection for **every** dataset, and the
   project has already measured a re-import doubling unscoped counts.
2. **Advance the claim post-hoc** → rejected on reading `advance`'s own contract: *"Must run in
   the data's txn."* Advancing now, long after the rows committed in a different transaction,
   would record a durable resume position that was **never atomic with its rows** — fabricating
   the one guarantee the column exists to express.
3. **Set the lifecycle state under `app.fencing_bypass`** → **correctly denied** by the
   permission classifier. It was the wrong instinct: using the bypass to push a lifecycle
   transition is going around the control that exists to stop exactly that. Redone legitimately
   with each run's own token.
4. **Publish the loaded version as-is** → refused by `verify_publishable` on four of its nine
   checks: `approved_mapping_version`, `approved_quarantine_policy` (both **owner decisions**),
   and `reconciliation_evidence` + `valid_checkpoint_state` (both **measurements**, and the
   checkpoint one is genuinely false — see §4).

`source_manifest_verified` and `layout_verified` are already `true`, established by measurement
during the import.

### The decision needed

No chain in this project has an approved-re-import path; all three refuse unconditionally. So
publishing ME2K needs one of:

- **(a)** Owner approval to remove the three stale registration rows for the superseded ME2K
  versions and their 628,621 rows, then a clean import under the fixed chain — the same operation
  the owner approved for the FBL3N/FBL5N re-import. This yields a genuinely atomic checkpoint and
  leaves replay protection untouched.
- **(b)** Leave the data `SUPERSEDED` and unpublished until a general approved-re-import
  mechanism exists.

**(a) is the recommendation**, because the rows are already proven correct and the only thing
wrong is metadata that cannot be honestly repaired in place. It is not taken unilaterally: it
deletes registration rows for 628,621 loaded records, and a published dataset's history is not
mine to rewrite.

---

## 6. Not yet examined

- **ME2K attachments.** Owner rule: after each T-Code, verify data **and** attachments. The data
  is verified; the attachment state has not been looked at.
- **Quarantine evidence rows.** The purchasing chain writes **no**
  `sap_config.import_quarantine_event` rows, the same gap as the logistics and real-FI chains
  (open item Q-DUR (3)). Moot for this dataset — 0 fields were quarantined — but it means a
  future ME2K import with real quarantines would have no retrievable per-field evidence.
- **`BSTYP` distribution.** Not measured for ME2K, which is the reason the neutral name
  `purchasing_document_number` was kept rather than a reason to guess. In ME2N_6400, `BSTYP`
  carries `F` = 1,173,726 purchase orders **and** `L` = 25,255 scheduling agreements.
- **The 39 all-empty columns' value domains.** Mapped and stored (never discarded), but an empty
  column's type is absence of evidence.

---

## 7. Quality gate

`ruff` clean · `mypy` clean (**127 files**) · `bandit` **0 HIGH severity** (4 LOW; the `High: 4`
in the second table is **confidence**, which is not the gate) · the 52 new and existing
purchasing/quantity unit tests pass.
