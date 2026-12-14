# KSB1 — processed package verified against the original extracts (2026-12-07)

**Scope.** `Data/KSB1/` (a processed, unified KSB1 package with `README_HANDOVER.md`,
timestamped 2026-12-07 19:11) checked against the original extracts in `Data/KSB1_1885/` and
`Data/KSB1_6400/` and against SAP's own validation workbooks. Read-only on all three trees.
**Authorship of `Data/KSB1/` is not established**: neither peer session wrote it, and no
extraction run produced it. Every README claim was treated as a claim and measured.

Scripts (re-runnable): `scripts/ksb1_verify_cells.py`, `scripts/ksb1_verify_aggregate.py`,
`scripts/ksb1_verify_attachments.py`.

## 1. Verdict

| Check | Result | Status |
|---|---|---|
| Rows, original vs processed | **47,084,405 = 47,084,405** (179 original files → 178 processed) | verified |
| Cells compared | **6,544,430,638**, every row, every column | verified |
| Cell differences outside declared transformations | **13 cells in 3 rows** (doc `139658872`, the declared repair) | verified |
| Rows vs SAP workbook | **all 177 months** (6400) and both runs (1885) equal | verified |
| `WKGBTR` vs SAP workbook | **equal to the cent in all 177 months** | verified |
| Per-currency sums `WOGBTR`, `WTGBTR`, original vs processed | identical (RMB folded into CNY) | verified |
| Attachment metadata rows | **108,021 = 108,021**, identical per (dataset, run, status) | verified |
| Attachment payloads | **5,936/5,936** file rows matched by SHA-256; 0 missing, 0 extra, 0 from quarantine | verified |

## 2. Layout

- `discover_layout` + `validate_layout` (the project's own code): KSB1_1885 Jul2009-Mar2019
  **`POSITION_VERIFIED` 132/132**, Apr2019-Mar2024 **`POSITION_VERIFIED` 130/130**.
  ⚠ **The "36/130" recorded in CLAUDE.md and in `publication.py`'s message does NOT reproduce**
  against today's `column_names.csv`; it is stale, not a property of this data.
- KSB1_6400 headers are `LABEL_AND_TECH`: 104/139 cells carry a technical name, all 104 agree
  with the package mapping; the other 35 are `COEP-<FIELD>` labels. The two 6400 runs have the
  **same 139 columns in a different order** (57/139 positions equal), so mapping by technical
  name was required — and was done.
- Package technical names agree with each run's own map at **every** position
  (132/132, 130/130, 139/139, 139/139).
- Duplicate label `Posting row` (BUZEI / REFBZ) corroborated against SAP `COEP`: REFBZ agrees in
  **18,079/18,079** and **19,456/19,456** rows. `Object type` pair is code vs text
  (`CTR` / `Cost center`).

## 3. Declared transformations, each measured

| Transformation | Rows | Evidence |
|---|---:|---|
| `DD.MM.YYYY` → ISO dates | all | cell compare |
| Thousands commas stripped (1885) | 1885 only | cell compare, Decimal-exact |
| `RMB` → `CNY` in `transaction_currency_code`, delivered code kept in `source_transaction_currency_code` | 6,994 | every row's source code checked |
| `document_date` quarantined, raw kept in `document_date_raw` | 120 malformed + 200 implausible-year = 320 | each has raw + flag |
| Tab-overflow repair, doc `139658872` lines 1–3 | 3 | SAP `COEP` holds `MEINB='ST'`, `MBGBTR=1.000` for all three: **sourced, not inferred**. That `LOGSYSTEM`/`AWSYS` were empty is **inferred** (COEP does not carry them) |

Not found anywhere: width anomalies, whitespace trimmed, leading zeros lost in integer columns,
decimal scale beyond the column type, duplicate `(KOKRS, BELNR, BUZEI)` within a file, identical
lines within a file. Duplicates **across** files were not checked (each file is one posting month).

## 4. README claims found WRONG

1. **"Company 1885 fiscal year: Variant K4 (calendar year Jan–Dec)" — wrong.** Measured from
   37,535 postings: calendar year through Sep 2017, **Oct 2017 = next FY period 1**, Oct–Sep
   from FY2018, FY2017 a nine-month stub — identical to 6400 and to the 2026-12-07 FI
   measurement. SAP's own extract `COEP_1000_1885_2017_001_009` covers 9 periods. `T009B` shows
   K4 is year-dependent, so the label alone misleads. **Do not follow README rule 3.**
2. **The WTGBTR and WOGBTR "subtotals" add LKR, INR, EUR, USD together** — not financial
   figures. Correct per-currency totals are in §6.
3. **"Follows project standards" — the package DDL has no RLS** (no ENABLE/FORCE, no policy),
   no fencing, no provenance, and `source_system = 'SAP_GEI_900'` where every other dataset
   uses `SAP-ECC`. Its SQL scripts are not to be run; import goes through the project pipeline.

## 5. Found while checking

- **6 COEP rows are absent from KSB1 by SAP's own selection**: value type `WRTTP = 9`, cost
  center 18851050, FY2016 P9–P10, three ± pairs netting **0.00**. KSB1 delivers actual line
  items; no delivered record is missing. Meaning of value type 9 not asserted.
- **Column-name conflict with the registry**: the package names CO `REFBN` (the originating
  FI/MM document) `reference_document_number`, which the registry (concept 1022) binds to FI
  `XBLNR` (an external reference). Must be renamed before import.

## 6. Reconciled totals (from the ORIGINAL files, Decimal)

| | 1885 | 6400 |
|---|---:|---:|
| Rows | 37,535 | 47,046,870 |
| `WKGBTR` (EUR, controlling area) | 1,445,867.59 | 1,518,983,805.55 |
| `WOGBTR` (object currency) | LKR 454,761,076.42 | INR 133,747,461,136.80 |

`WTGBTR` by transaction currency — 1885: EUR 168,051.42 · INR −6,964,230.46 ·
LKR 576,188,922.49 · USD −2,147,983.87. 6400: 16 delivered codes incl. RMB 38,044,915.70 and
CNY −7,462,964.30 (= **CNY 30,581,951.40** after Q19); INR 122,059,980,458.80. Full list in
`ksb1_verify_aggregate.py` output.

## 7. Storage (measured on one month, not the whole dataset)

Real processed month `ksb1_6400_2019-04.csv` (541,201 rows) loaded into a throwaway table in
disposable `sap_alembic_test` (dropped afterwards): **788.7 B/row heap+toast, 855.1 B/row with
five btree indexes, ≈807 B/row WAL generated**. Projection for 47,084,405 rows ≈ **37.5 GiB
persistent** before provenance columns (not in the probe, unmeasured). C: free at measurement:
**89.6 GiB**. This is one month of one company; the import's own preflight is the authority.

## 8. Owner decisions (2026-12-07, after this verification)

1. **Column names APPROVED** as delivered by the package, with one change: CO `REFBN` is named
   **`originating_document_number`**, not `reference_document_number` (registry 1022 = FI `XBLNR`).
2. **The 3 tab-overflow rows load REPAIRED** (COEP-sourced `MEINB`/`MBGBTR`), keeping the
   `tab_overflow_repaired_from_coep` flag; the delivered shifted values stay in
   `Data/KSB1/metadata/ksb1_quarantined_records.csv`.
3. **Import to C:** (`historical_data`, pg_default), **after** the concurrent ME2N import finishes.
4. **`variable_amount_*` stored as `numeric(23,6)`** (WKVBTR, WRVBTR, WOVBTR only), a
   deliberate deviation from the `numeric(23,2)` amount standard. Measured over all 47,084,405
   rows: **10 values** carry six decimals, e.g. `-9888872711.059999` beside a row total of
   `-9888872711.06` with fixed part `0`. These are floating-point artefacts, and the
   **original** `Data/KSB1_6400/KSB1_6400_2013-10.csv` and `..._2024-02.csv` carry the identical
   bytes, so they are source values. Rounding is forbidden; storing at scale 6 keeps them exact.

## 9. Import (2026-12-07)

**Path.** Migration `0050` creates schema `controlling` (owner `sap_migration`) and
`controlling.cost_center_line_item`. It has 149 source columns, 5 date quarantine flags with
CHECKs, provenance NOT NULL, RLS ENABLE + FORCE with 2 policies, and 1 fencing trigger. Every
control is verified in `upgrade()`. Loader: `backend/app/importer/controlling_import.py`. CLI:
`backend/scripts/import_controlling_dataset.py --dataset KSB1_xxxx --db <db>`. It COPYs into a
per-run `sap_staging` table, which `0030`'s event trigger fences (the chain checks this), then
`loading.transfer_sql`. Ownership is validated and the checkpoint advanced per batch. The chain
stops at **LOADED**; publication is not offered.

**Column types measured** (`scripts/ksb1_profile_columns.py`, full population):
- Every varchar width holds its measured maximum, and every integer fits its range.
- Quantities reach 8 integer digits at scale 3, so they are `numeric(15,3)`, the ME2N type.
- NOT NULL is declared only where the package says NOT NULL **and** all 47,084,405 rows are
  populated.
- 18 columns are empty in every row and are created anyway.

**Measured results:**

| Run | Database | Rows | Reconciliation | Notes |
|---|---|---:|---|---|
| KSB1_1885 limit 5,000 | sap_provision_test | 5,000 | NOT_MEASURED (rehearsal) | 0.7 s |
| KSB1_1885 full | sap_provision_test | 37,535 | WKGBTR, WOGBTR, WTGBTR **RECONCILED** | 3 repaired rows present |
| KSB1_6400 limit 600,000 | sap_provision_test | 600,000 | NOT_MEASURED (rehearsal) | crossed 25+ files; 15 package-quarantined document dates loaded flagged; 0 rejected |
| **KSB1_1885 full** | **historical_data** | **37,535** | **all three RECONCILED** | run `CO208C21E678`, checkpoint consistent, 0 rejected, LOADED |
| KSB1_6400 full | historical_data | *running* | — | ~2,650 rows/s measured, about 5 h; stops at a file boundary below 15 GiB free |

Throughput: Python validation alone measured **~24,000 rows/s**, so about 90% of the time is
database-side (two fenced writes per row, plus four indexes).

**Found while doing this:**
- `alembic/env.py::_record_checksums` recorded **every** revision file, not only those at or
  below the applied head, as its docstring says. A no-op `downgrade 0049` stored a checksum
  for the **unapplied**, then-broken `0050` in `sap_alembic_test`. The recorder now skips
  revisions above the head. ⚠ **That one false row in `sap_alembic_test` is untouched**:
  removing a checksum row is the owner's decision.
- The conformance tests scan only `sap\_%` schemas, so they inspect none of the fact tables in
  `financial_accounting`, `logistics`, `purchasing` or `controlling`. They do see an in-flight
  KSB1 staging table in `sap_staging`. Its three scale-6 columns (owner-approved), `amount_class`
  (SAP `BTRKL`, a one-character code, not money) and its `*_currency_code` companions (a name the
  companion rule does not recognise; ME2N's `document_currency_code` is in the same position)
  would fail there **only while a KSB1 run is in flight in `sap_provision_test`**. The rules
  were not changed.
- **Scale of that coverage gap, measured by the peer session in `historical_data`
  2026-12-07:** the `sap\_%` scan covers **4 schemas / 521 columns** (configuration). It does
  **not** cover **4 schemas / 1,100 columns**: every fact table, namely
  `controlling.cost_center_line_item` 162, `financial_accounting.fbl1n/fbl3n/fbl5n`
  191/187/186, `financial_accounting.line_item` 53, `document_attachment` 23 (+16 state),
  `logistics.stock_transfer` 64, `purchasing.document_item` 134 and `purchasing.me2n` 84.
  This is the same failure class as "renaming a schema breaks prefix queries", now in a
  second suite. Widening the scan is a scope and sequencing decision for the owner; neither
  session changed it.
- **Free-space guard:** it reads the real free space on the volume holding the database
  (`C:/Program Files/PostgreSQL/18/data`, which also contains `pg_wal`) at every file
  boundary. Retained WAL is therefore inside the measurement, not projected. It is
  conservative in one direction only: it can stop a run that would have fitted, but it cannot
  miss WAL that is actually retained.
- **`sap_alembic_test` checksum table REBUILT (owner instruction, 2026-12-07)**, using the
  recorded procedure:
  1. The 50 rows were saved first to
     `docs/reports/sap-alembic-test-checksum-table-before-rebuild-2026-12-07.tsv`.
  2. Premise: 49 rows matched their files, 1 was stale (`0050`, never applied there), 0 files
     were missing.
  3. The table was dropped and recreated in one transaction with `0007`'s DDL verbatim
     (CREATE, COMMENT, `GRANT SELECT TO sap_migration`).
  4. The recorder was triggered with a no-op `alembic upgrade 0049`. Result: **49 rows**
     (0001–0049) for a database at 0049. 49 hashes are identical to before, 0 changed,
     0 added, and only `0050` was removed.
  5. Mutation test: one comment line appended to `0032` was detected as a mismatch, and the
     byte-exact restore was verified by sha256, returning 0 mismatches.

  `sap_provision_test` and `historical_data` were not touched: each still has 50 rows at
  head 0050.
- **Before any KSB1 publication: two weak checks** (both already existed, reported by the
  peer session on publishing ME2N_6400, 2026-12-07; not KSB1-specific):
  - `completeness_evidence` compares two empty sets. `required_requirements` and
    `satisfied_requirements` are not persisted, so the check cannot fail from stored state.
  - `authorized_publication_decision` passes on `registry.py`'s all-UNVERIFIED default record.
    KSB1 has no completeness record there.
  If KSB1 is published, report these as weak passes. Never quote "9 of 9" as if all nine
  were evidence. The stronger evidence for KSB1 is the reconciliation against the original
  extracts and SAP's workbooks (§1, §6, §9).
- ⚠ **The ORIGINAL `Data/KSB1_1885` and `Data/KSB1_6400` directories were REMOVED on
  2026-12-07**, during the KSB1_6400 load. They were found absent while re-checking R-67; this
  session did not delete them. Consequences:
  - The running import is **not** affected: it reads only `Data/KSB1`.
  - `scripts/ksb1_verify_cells.py`, `ksb1_verify_aggregate.py` and
    `ksb1_verify_attachments.py` can no longer be re-run. The measurements in §1–§6 stand as
    recorded, and the expected totals in `controlling_sources.py` were taken before removal.
  - Parts that existed only in the originals are gone unless a copy exists elsewhere: `_sap_raw`
    (SAP COEP and related raw extracts, ~17 GiB for 6400), the SAP validation workbooks,
    `_report/`, and `attachments_quarantine_swapped/`. This session has not verified any
    off-disk copy; E: was not mounted at the last check.
- **UPDATE 2026-12-07: the originals exist on `D:\SAP\Data`, and all three checks were re-run
  against them** (D: is a 4.6 TB fixed "One Touch" drive). Per the owner, nothing was copied
  back; the scripts now read `KSB1_ORIGINALS_ROOT=D:/SAP/Data`.
  - Inventory: `KSB1_6400` **17,563 files / 88.53 GiB**, identical to the inventory taken on
    C: before removal; `KSB1_1885` **424 files / 0.23 GiB**.
  - `ksb1_verify_cells.py`: all **179** per-file results are **byte-identical** to the C: run.
  - `ksb1_verify_aggregate.py`: **47,084,405** rows, **6,544,430,638** cells compared, **179**
    SAP workbook controls checked, **0 problems**. WKGBTR is **1,520,429,673.14** in both the
    originals and the package. The only cell differences are the **3 declared tab-overflow
    repairs** (1885 Apr2019-Mar2024, rows 13346-13348).
  - `ksb1_verify_attachments.py`: 108,021 = 108,021 metadata rows with an identical status
    breakdown. **5,936** referenced files, 0 missing, 0 wrong stated SHA-256. **0** original
    payload hashes are absent from the package, and **0** package hashes are not in the
    originals.
  - ⚠ The script's per-row field `original_file_rows_without_package_file` reports **56**.
    That is a **harness artefact, not loss.** Each of those keys (dataset, run, object type,
    object id, entry) has **two** package rows, one carrying the file and one with an empty
    path, and the script's index keeps only the last. Measured directly: **0** original file
    rows lack a package row carrying their file.
  - So the removal of the C: copies cost **nothing measurable**: the D: copy reproduces every
    result in §1–§6. The SAP validation workbooks and `attachments_quarantine_swapped/` were
    **read** from D: by the re-run (179 controls checked, 2,886 quarantine files hashed).
    `_sap_raw` and `_report/` are **present** on D: for both companies and both runs, but
    their contents were not re-verified.

## 10. Resume rehearsal: a killed import could not be resumed (found and fixed 2026-12-07)

Every speed-up considered for the running KSB1_6400 import requires stopping it and resuming,
so resume was rehearsed first, on `sap_provision_test`, with a `--limit 300000` run killed by
process handle at a polled checkpoint.

- **Kill:** run `COB9EBF3D6BB` stopped with `records_committed = 113,041`, 12 batches, state
  `IMPORTING`, token 1, and **113,041** fact rows. The checkpoint matched the data exactly.
- **Defect:** the re-run was **refused before takeover**: *"this exact manifest was already
  imported as version dsv-ksb1_6400-cob9ebf3d6bb"*. The chain registers its dataset version
  inside the claim's own transaction. `already_imported` then matched that `IMPORTING` version
  and refused. So **every** killed or crashed KSB1 run was permanently unresumable, even one
  stopped deliberately. The free-space guard's documented "resumable" stop was not.
- **Fix** (`app/importer/controlling_import.py`):
  - An `IMPORTING` version for the same bytes is treated as an interrupted run, and the claim
    takeover decides. A live lease is still refused by PostgreSQL, and a `LOADED` or later
    version still refuses up front.
  - The resumed run must resolve to that same version id.
  - A takeover at checkpoint 0 restarts from record 1 only if the database holds **0** rows
    for the run.
- **Proof:** the re-run took over at **113,041**, loaded **186,959**, and ended at
  **300,000** rows. Token **2**, checkpoint consistent, staging dropped. Compared with the
  earlier uninterrupted rehearsal `CO94E86E15DC` over records 1..300,000:
  - **300,000** distinct `source_record_number` in both;
  - an **identical** md5 over all 156 business columns in record order
    (`32fe5619fbda27a6016e20c7758f7579`);
  - identical object-currency (**1,300,369,595.53 INR**) and controlling-area
    (**24,863,878.27 EUR**) totals.
- **The other three chains had the same defect, measured the same way.** A real process
  was killed by handle after its first committed batch, and the chain re-run after the
  300 s lease lapsed:

  | Chain | Killed run | Re-run after lapse |
  |---|---|---|
  | Purchasing (ME2N_1885, `--limit 40000`) | `PUR1146FECEC4`, 5,004 committed | refused, "already imported" |
  | Logistics (ZFI114_6400, `--limit 40000`) | `LOGF58E6026FA`, 5,000 committed | refused, "already imported" |
  | FI (FBL3N_1885, 40,000-record scratch copy) | `RFI3D54B93DE5`, 5,000 committed | refused, "already imported" |

  Purchasing and logistics were worse than KSB1 behind the refusal. Purchasing refused any
  takeover with committed records ("no resume path"), and logistics never attempted a
  takeover at all.
- **Purchasing and logistics fixed** (owner request). Shared guards are in
  `catalogue_store.py`:
  - `is_interrupted_import`: only `IMPORTING` qualifies.
  - `resumable_prior_rows`: refuses committed rows under another version, duplicate record
    numbers, or a row beyond the checkpoint.

  Each chain now:
  - takes over the lapsed claim, inside a savepoint for logistics;
  - re-derives the run and version ids from the claim;
  - skips re-registration;
  - re-reads the committed range through the **same** per-record checks without inserting,
    so rejection and quarantine counts stay exact for the whole file;
  - refuses unless the accepted count in that range equals the rows the database holds for
    the run.
- **Proof:** both killed runs resumed. Each was compared with an unbroken rehearsal at limit
  40,001 over records ≤ 40,000:

  | | Resumed | Unbroken | md5 over business columns |
  |---|---|---|---|
  | Purchasing | `PUR1146FECEC4` 8,713 rows | `PURC9F1887055` 8,713 rows | `c9a9ab6c…` = `c9a9ab6c…` (79 cols) |
  | Logistics | `LOGF58E6026FA` 40,000 rows | `LOG32C8A45F91` 40,000 rows | `112c86dd…` = `112c86dd…` (58 cols) |

  - Stored counts are identical: 8,719 / 8,713 / 6 and 40,000 / 40,000 / 0.
  - The resumed purchasing run found **all 6** listed shifted lines. Three of them (1829,
    1830, 1831) precede its checkpoint of 5,004, so they were counted by the re-read.
  - Both runs ended with token 2, checkpoint consistent, and staging dropped.
  - Re-running the now-`LOADED` purchasing import is still **refused**.
- `tests/unit/test_resume_guards.py` (12 tests) pins both guards in both directions.
  Mutation-tested: disabling the checkpoint bound fails its test.
- **FI chain fixed too** (owner request). It uses the same design plus one FI-specific rule.
  Each batch commits quarantine **evidence** and durable **counters** in the same
  transaction as its rows. So the re-read of the committed range must not persist evidence
  or advance counters again; it only recomputes the counts and parser totals. The resume
  refuses unless:
  - the evidence rows already committed for the run lie at or before the checkpoint;
  - they all carry the resumed version;
  - the evidence the re-read would produce equals the evidence committed, together with the
    row count.
  - **First proof** (`RFI3D54B93DE5`, the stuck FBL3N_1885 run): resumed, `RECONCILED`,
    md5 identical over 47 columns with the unbroken `RFIA9B63C3FC9`. That range holds
    **0** quarantine events, so the evidence path was **not** exercised.
  - **Evidence proof:** an FBL1N_6400 scratch copy holding the first 40,000 records. It
    contains 9 real quarantined document dates, and the amounts of records 3 and 25,000
    were deliberately corrupted to force rejections; `Data/` was untouched. Run
    `RFI0E3EA5A0DC` was killed at **15,001** committed with **6** evidence rows. Resumed, it
    ended `RECONCILED`: 39,989 clean + 9 field-quarantined + 2 rejected = 40,000, with
    **11** evidence rows. Compared with the unbroken `RFI02A9D0D3A4` over records ≤ 40,000:
    - an identical md5 over the 39,998 stored rows, and an identical total
      (−30,115,084.43 INR);
    - an **identical evidence md5 over 23 columns**, including the original source values,
      with the same 11 record numbers;
    - identical counters: 2 rejected and 11 occurrences each, checkpoint = records processed.
- The controlling chain keeps its own inline check and does not yet use
  `resumable_prior_rows`.
- The production KSB1_6400 import was started before the fix and runs the old code. It is
  unaffected unless it is stopped. A restart now runs the fixed code.

## 11. Load speed: benchmarked, baselined, and left unchanged (2026-12-07)

- **Benchmark** (`sap_provision_test`, a throwaway `bench_ksb1` table holding 2.0 M real
  KSB1 rows, loading one real month of 541,201 rows per option; WAL measured per statement
  with `EXPLAIN (ANALYZE, WAL)`):

  | Option | Rows/s | WAL B/row | Index rebuild |
  |---|---|---|---|
  | baseline | 4,714 | 1,642 | — |
  | `wal_compression = lz4` (session) | 6,444 | 1,339 | — |
  | autovacuum off | 6,620 | 1,642 | — |
  | no secondary indexes | 10,336 | 1,257 | +103.7 s |
  | all three | 9,049 | 962 | +96.3 s |

  - lz4 compresses full-page images by **at least ~72%**: it saved 303 B/row of at most
    ~418 B/row of FPI.
  - Elapsed time is **not attributable**. Autovacuum-off left WAL unchanged yet ran as fast
    as lz4, so the baseline, which ran first, was slowed by something else.
  - Dropping the indexes lost overall at this size: the rebuild cost more than the load
    saved.
  - The schema was dropped afterwards. While it existed it failed two
    `test_provisioning.py` checks in the peer's suite; both were correct findings.
- **Production baseline** before applying lz4, over 5 minutes with the import running
  alone: **3,508 rows/s, 1,341 WAL bytes per record, 0.006 FPI per record**, 4.5 MiB/s.
  - The earlier diagnosis of **~32 KB WAL per row, mostly full-page images, at ~2,400
    rows/s** did **not** reproduce. It was taken while this session's benchmark and resume
    rehearsals shared the server, so treat it as contention, not as the import's own
    profile.
  - With FPIs under 1% of records, lz4 has nothing material to compress.
- **Decision:** following the owner's rule (*keep lz4 only if measurably faster*), the
  import was **not** stopped. A restart costs a 300 s lease lapse plus a re-read of the
  committed range, for no expected gain.
- `scripts/import_controlling_dataset.py` gained `--wal-compression` (session-only, verified
  with `SHOW`) for a future import whose WAL really is FPI-dominated.
- **KSB1 resume made exact.** Records up to the checkpoint are now re-read through every
  check without inserting them. The committed rows and their quarantine flags must equal
  the re-read, and the *"counts cover this process only"* blocker is gone. Rehearsal
  `CO4087D7C98C`:
  - killed at **199,621** with 3 flagged rows, then resumed;
  - **5** quarantined fields across the whole range;
  - md5 identical over 156 columns to the unbroken `CO94E86E15DC` for 290,000 rows.
