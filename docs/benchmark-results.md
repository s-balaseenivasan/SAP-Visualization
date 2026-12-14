# Benchmark Results

**Phase 0 / Wave 6**
Date: 2026-12-04
Status: **B1, B1b, B4, B6, B7 EXECUTED on real data. B2, B3, B5, B8, B9, B10 outstanding.**

---

## 1. Scope and honesty statement

The brief forbids fabricated benchmarks and performance claims at untested scale. Accordingly:

| | |
|---|---|
| ✅ **Measured on real SAP data** | Record counts; file-read throughput; `COPY` load rate; typed-transform rate; table/index/TOAST storage; partition pruning; query latency for W1–W6; wide-table typed-vs-JSONB |
| ⚠ **Extrapolated, labelled as such** | Behaviour at KE5Z scale (82 M rows) and full-estate storage |
| ❌ **Not measured** | Concurrency (B9), RLS overhead (B8), export streaming (B10), full CJI3 load (B2), KE5Z load (B3), dashboard at 82 M rows (B5) |

Every extrapolation below is marked **[EXTRAPOLATED]** and states its basis. No figure is presented
as measured unless it was.

---

## 2. Environment

| Property | Value |
|---|---|
| CPU | Intel Core i7-12700H — 14 cores / 20 logical |
| RAM | **15.7 GB** |
| Storage | 477 GB NVMe SSD — **32.7 GB free at time of test** |
| OS | Windows 11 Home Single Language 10.0.26300 |
| PostgreSQL | **18.4**, x86_64-windows, msvc-19.44.35227 |
| Server timezone | Asia/Kolkata (+05:30) |
| Benchmark DB | `sap_bench` (isolated, droppable); final size **2,090 MB** |
| Data location | Same NVMe volume as the database |

### 2.1 Server configuration — stock installer defaults, untuned

| Parameter | Value | Note |
|---|---|---|
| `shared_buffers` | 128 MB | Default; **very low** for 15.7 GB RAM |
| `effective_cache_size` | 4 GB | |
| `work_mem` | 4 MB | Raised to 256 MB per session in tests |
| `maintenance_work_mem` | 64 MB | Raised to 1 GB per session in tests |
| `max_connections` | 100 | |
| `max_parallel_workers` / `_per_gather` | 8 / 2 | |
| `random_page_cost` | 4 | Default — **not tuned for NVMe** (should be ~1.1) |
| `effective_io_concurrency` | 16 | |
| `max_wal_size` | 1 GB | |
| `jit` | on | |

**The server was not reconfigured and was not restarted** — it is the user's installation, and
changing `postgresql.conf` would require a restart affecting their environment. Only session-level
parameters were set. **Every result below is therefore a pessimistic floor**: `shared_buffers` at
128 MB and `random_page_cost` at 4 on NVMe both work against the measured numbers.

### 2.2 Measurement caveat

A large file copy was writing into the data directory throughout (29.2 GB → 143.6 GB during the
session). The disk was contended, so timings are lower bounds and show run-to-run variance.

### 2.3 Hard constraint discovered

**Only 32.7 GB free on the single NVMe volume, against 143.6 GB of source data on the same disk.**
Consequences:

- B1 ran at **full scale** (FBL1N_6400, all 1,392,252 rows).
- B6 ran on a **labelled subset** (ME2M_6400 FY2010, 23,345 rows × 615 columns).
- **B2 (full CJI3, 8.8 M rows) and B3 (KE5Z fiscal year, 6–12 M rows) cannot run here** — they
  need an estimated 15–25 GB and 10–20 GB respectively plus WAL and index headroom.

This is itself an infrastructure finding: this machine cannot host both the archive and the
database. See `infrastructure-sizing.md`.

---

## 3. B1 — Staging load (text `COPY`), full scale

**Dataset** `FBL1N_6400_2009-07-01_2024-03-31.csv` — 890 MB, 1,392,252 rows, **177 columns**
**Target table** `stg_fbl1n_6400`, all 177 columns `text`, `UNLOGGED`
**Method** client-side streaming `\copy … FORMAT csv, HEADER true`

| Metric | **Measured** |
|---|---:|
| Rows loaded | **1,392,252** |
| Expected | 1,392,252 — **exact match** ✅ |
| Wall-clock | **28.3 s** |
| Throughput | **49,196 rows/s** |
| Throughput | **31.4 MB/s** |
| Heap size | **859 MB** |
| TOAST size | **0 bytes** |
| Total relation | **859.2 MB** = **0.97× CSV** |
| Bytes per row | **647** |

Notes:
- 49 k rows/s is text `COPY` with 177 columns over a contended disk. Published figures of
  >100 k rows/s refer to **binary** `COPY` (`research.md` §3.1); binary was not tested here
  because it needs psycopg 3, and the no-install path was preferred.
- **Zero TOAST at 177 columns** — rows fit comfortably in an 8 KB page.

### 3.1 Column-mapping validation (R-11, R-12 mitigation proof)

Position-based naming was generated from the header and correctly disambiguated the real defects:

| Position | Original header | Generated column |
|---:|---|---|
| 24 | `User Name` | `c024_user_name` |
| 37 | `User Name` | `c037_user_name` |
| 28 | `Vendor` | `c028_vendor` |
| 84 | `Vendor` | `c084_vendor` |
| 29 | `Cleared/open items symbol` | `c029_cleared_open_items_symbol` |
| 100 | `Cleared/open items symbol` | `c100_cleared_open_items_symbol` |
| 162–166 | *(blank)* | `c162_unnamed` … `c166_unnamed` |

All 5 blank headers and all 3 duplicate labels resolved without collision. **Position is a
sufficient stable identity.**

---

## 4. B1b — Typed transformation, full scale

Staging (all-text) → typed table with the real ETL transformations: MM/DD/YYYY date parsing,
thousands-separator strip, trailing- and leading-minus handling, BELNR zero-padding to SAP
width 10, duplicate-label columns preserved separately.

| Metric | **Measured** |
|---|---:|
| Rows | **1,392,252** — exact match ✅ |
| Wall-clock | **129.96 s** |
| Throughput | **10,713 rows/s** |
| Heap | **411 MB** |
| Indexes (8) | **144 MB** |
| Total | **556 MB** |
| Index : heap ratio | **0.35** |
| Bytes per row (heap) | **295** |
| Bytes per row (total) | **399** |
| vs CSV (heap) | **0.46×** |
| vs CSV (total incl. indexes) | **0.62×** |

### 4.1 Finding: in-database row-wise transformation is the bottleneck

Transformation ran at **10,713 rows/s — 4.6× slower than the `COPY` that fed it** (49,196 rows/s).
The cost is per-row `IMMUTABLE` SQL function invocation for date and numeric parsing.

**Architectural consequence:** transformation belongs in the **Polars/PyArrow stage before
`COPY`**, not in SQL after it. This is a measured correction to the naive
"stage-as-text-then-transform-in-SQL" pattern and is now reflected in `etl-design.md`
and ADR-006.

### 4.2 Correctness verification

| Check | Result |
|---|---|
| Posting-date range | **2009-07-01 → 2024-03-31** — exactly matches declared Jul 2009–Mar 2024 coverage ✅ |
| Distinct fiscal years | 16 ✅ |
| BELNR zero-padding vs AWKEY | `belnr = substring(awkey,1,10)` — **true** for sampled rows ✅ |
| Debit/credit split | `H` 933,067 rows / `S` 459,185 rows ✅ |
| Local currency | **INR for all 1,392,252 rows** — single-currency, so local-amount sums are valid |
| Net local-currency position | **−1,091,062,891.25 INR** (credit-heavy, expected for a vendor subledger) |

### 4.3 NEW FINDING — a third date format inside a single file

The load **failed initially** with `date/time field value out of range: "1010-06-17"`. Investigation
produced a full per-column format census:

| Column | Blank | MM/DD/YYYY | **ISO `YYYY-MM-DD`** | **Implausible year** | NULL |
|---|---:|---:|---:|---:|---:|
| Entry date | 0 | 1,392,252 | 0 | 0 | 0 |
| **Document date** | 0 | 1,392,201 | **51** | **25** | 0 |
| **Net due date** | 0 | 1,390,180 | **2,072** | **35** | 0 |
| Posting date | 0 | 1,392,252 | 0 | 0 | 0 |
| Clearing date | 0 | 1,380,587 | 0 | 0 | **11,665** |

ISO-form year distribution (the anomalous subset): `0001` ×2,028, `0214` ×14, `1010` ×13,
`0211` ×12, `0212` ×12, `0216` ×10, `0215` ×10, `0217` ×10, `1013` ×5, `1111` ×1, …

These are **SAP-internal `YYYYMMDD` sentinel/corrupt values** (e.g. `00010205` rendering as
`0001-02-05`) leaking into a file whose declared format is MM/DD/YYYY. A further 60 values are
correctly formatted but carry implausible years (2104, 2201, 2203, 2214) — SAP data-entry errors.

**Why this matters more than its 0.15% frequency suggests:** a lenient parser would have silently
converted `0001-02-05` into a real date in year 1 AD. Net due date drives **aging analysis**, so
2,072 poisoned values would have produced plausible-looking, wrong aging buckets with no error
raised anywhere.

**Resolution** — strict parser, quarantine not coercion (ADR-010). Re-run result:

| Column | Flag | Count |
|---|---|---:|
| document_date | `sap_internal_iso` | 51 |
| document_date | `implausible_year` | 25 |
| net_due_date | `sap_internal_iso` | **2,072** |
| net_due_date | `implausible_year` | 35 |
| | **Total quarantined** | **2,183** |

All 1,392,252 rows loaded; 2,183 date values NULLed **and flagged**; nothing silently coerced;
nothing dropped. This upgrades ADR-010: format varies not only per dataset but **per column
within a dataset**.

> ⚠ **SCOPE NOTE added 2026-12-05.** This 2,183 is correct **for the 20-column subset this run
> loaded**, not for the file. A full-file scan of **all six** date columns measured **4,195** bad
> values — 4,056 of them SAP's null date (year `0001`, now classified *absent*, not a defect) and
> **139** with an impossible year. `Payment Date` was **never profiled here** and carries an
> identical 2,072 to `net_due_date`. The slash form is also now **proven `MM/DD/YYYY`**, and two
> forms were found coexisting **inside one column** — so "per column" is itself not sufficient.
> See `docs/reports/fbl1n-date-conversion-evidence-2026-12-05.md`.

### 4.4 NEW FINDING — 15 document currencies, not 4

| Currency | Rows | Sum (document currency) |
|---|---:|---:|
| INR | 1,336,387 | 19,790,041,603.42 |
| EUR | 36,491 | −220,657,196.41 |
| USD | 17,769 | −87,365,972.46 |
| **RMB** | 479 | −3,473,356.72 |
| **CNY** | 460 | −24,911,132.48 |
| JPY | 294 | −50,850,545.00 |
| LKR | 220 | −55,490,828.72 |
| GBP | 82 | −2,302.03 |
| CHF | 29 | 0.00 |
| SGD | 24 | −2,026.95 |
| BRL | 6 | −682,993.54 |
| DKK | 4 | 0.00 |
| AED | 3 | −4,437.80 |
| MVR | 2 | −8,562.70 |
| HKD | 2 | −133.00 |

The brief anticipated "INR, EUR, LKR, USD, or other currencies". The reality is **15 distinct
codes in one dataset**, and **`RMB` and `CNY` are both present for the same currency** — a
currency-code normalisation issue that must be handled as a dimension mapping, never by
collapsing the source values. Raised as DQ-19 / R-39.

Useful nuance: **local** currency is uniformly INR, so `DMSHB` sums are safe within company 6400;
**document** currency varies across 15 codes, so `WRSHB` must always be grouped by `WAERS`.

---

## 5. B4 — Partitioning payoff (the central question)

Two variants of the same 1,392,252 rows:

| Variant | Heap | Indexes | Total |
|---|---:|---:|---:|
| `fi_line_item_flat` (non-partitioned) | 411 MB | 144 MB | **556 MB** |
| `fi_line_item_part` (16 FY partitions + default) | 411 MB | 160 MB | **572 MB** |

Partitioning by posting date, one partition per Indian fiscal year (April–March). Row
distribution confirms correct routing:

| Partition | Rows | | Partition | Rows |
|---|---:|---|---|---:|
| FY2010 | 5,033 | | FY2018 | 133,266 |
| FY2011 | 31,802 | | FY2019 | 130,131 |
| FY2012 | 54,505 | | FY2020 | 137,096 |
| FY2013 | 46,202 | | FY2021 | 96,703 |
| FY2014 | 61,968 | | FY2022 | 104,846 |
| FY2015 | 78,371 | | FY2023 | 116,169 |
| FY2016 | 106,606 | | FY2024 | 121,794 |
| FY2017 | 167,760 | | **Total** | **1,392,252** ✅ |

### 5.1 Pruning proof — `EXPLAIN (ANALYZE, BUFFERS)`

Query: `count(*), sum(dmshb) WHERE budat BETWEEN '2018-04-01' AND '2019-03-31' AND blart='RE'`

| | **Partitioned** | **Non-partitioned** |
|---|---|---|
| Plan | `Parallel Seq Scan on fi_part_fy2019` | `Parallel Bitmap Heap Scan` via BRIN |
| Partitions touched | **1 of 17** | n/a |
| Buffers | **896 hit + 4,075 read = 4,971** | 2,075 hit + 7,804 read = **9,879** |
| Index recheck waste | — | **42,888 rows removed by index recheck** |
| Lossy heap blocks | — | 4,424 |
| Planning time | 0.176 ms | 0.169 ms |
| **Execution time** | **38.49 ms** | **222.96 ms** |

> **Partitioning is 5.8× faster and reads 2.0× fewer buffers** on a single-fiscal-year query —
> at only 1.39 M rows. Both variants returned identical results (58,832 rows,
> −51,881,801,190.27). **Partitioning is justified by measurement.**

The advantage comes from eliminating BRIN's lossy recheck: the BRIN scan identified 98,240
candidate rows and then discarded 42,888 by recheck, whereas pruning went straight to the right
partition.

---

## 6. Query latency vs the brief's §22 targets — measured

Vendor `223614` (52,173 rows), posting-date range FY2017–FY2019. Best-of-3 warm; cold run shown
separately.

| Workload | Target | Cold | **Warm** | Verdict |
|---|---|---:|---:|---|
| **W1** single document lookup | <500 ms | 0.91 ms | **0.44 ms** | ✅ ~1,100× better |
| **W2** filtered first page, 100 rows (non-part.) | <2,000 ms | 16.2 ms | **0.26 ms** | ✅ |
| **W2** filtered first page (partitioned) | <2,000 ms | 13.9 ms | **0.40 ms** | ✅ |
| **W3** next page — `OFFSET 20000` | <500 ms | 200.5 ms | **21.2 ms** | ✅ |
| **W3** next page — **keyset/cursor** | <500 ms | 7.5 ms | **0.60 ms** | ✅ |
| **W4** multi-column filter, 1 FY (non-part.) | 1–3 s | 218.8 ms | **40.9 ms** | ✅ |
| **W4** multi-column filter, 1 FY (partitioned) | 1–3 s | 39.1 ms | **36.0 ms** | ✅ |
| **W5** total over full filtered set, per currency | within W2 | 40.7 ms | **5.0 ms** | ✅ |
| **W6** dashboard, monthly totals, full history | 1–3 s | 703.4 ms | **301.5 ms** | ✅ |
| **W6** same, partitioned | 1–3 s | 707.0 ms | **274.9 ms** | ✅ |
| **W-open** open items via partial index | — | 66.5 ms | **4.7 ms** | ✅ |

**Every §22 target is met at 1.39 M rows**, on an untuned server with 128 MB `shared_buffers`.

### 6.1 Keyset pagination is 35× faster than OFFSET — measured

| Method | Warm |
|---|---:|
| `OFFSET 20000 LIMIT 100` | 21.2 ms |
| `WHERE (budat,belnr,buzei) > (…) LIMIT 100` | **0.60 ms** |

A **35× difference at only 52,173 matching rows**, and OFFSET degrades linearly with depth while
keyset does not. This is direct measured justification for the brief's cursor-pagination
requirement (invariant I9 / §20).

### 6.2 W5 proves per-currency aggregation works

```
 waers | rows  |     total
-------+-------+---------------
 EUR   |    34 |          0.00
 INR   | 15085 | -171815293.15
 USD   |    43 |          0.00
```

Totals are returned **per currency over the complete filtered set** — not per page — satisfying
invariant I7 and I4 together in 5.0 ms.

### 6.3 Index storage, measured

| Index | Definition | Size |
|---|---|---:|
| `ux_flat_bk` | UNIQUE (bukrs, gjahr, belnr, buzei) | 54 MB |
| `ix_flat_doc` | (belnr, gjahr) | 38 MB |
| `ix_flat_vendor` | (lifnr, budat) | 24 MB |
| `ix_flat_augbl` | (augbl) WHERE NOT NULL | 18 MB |
| `ix_flat_hkont` | (hkont, budat) | 10 MB |
| `ix_flat_open` | (lifnr, budat) WHERE augdt IS NULL | **232 kB** |
| `ix_flat_ebeln` | (ebeln) WHERE NOT NULL | **136 kB** |
| `ix_flat_budat_br` | **BRIN** (budat) pages_per_range=32 | **64 kB** |
| | **Total** | **144 MB** |

Two measured lessons:

1. **BRIN on correlated posting date costs 64 kB** where an equivalent B-tree would be ~30 MB —
   roughly **500× smaller**. But B4 shows BRIN's lossy recheck makes it *slower* than partition
   pruning, so BRIN is a cheap safety net, not a substitute for partitioning.
2. **Partial indexes are nearly free**: the open-item index is 232 kB because only 11,665 of
   1,392,252 rows have no clearing date. Exactly the brief's "partial indexes for open items".
3. A covering composite index can beat BRIN: a wide-range scan chose
   `Index Only Scan using ix_flat_hkont` (Heap Fetches: **0**) at **6.5 ms** for 46,202 rows.

Index build time for all 16 indexes across both variants: **138.1 s**.

---

## 7. B6 — Wide table: 615 typed columns vs typed-core + JSONB tail

**Dataset** `ME2M_6400_Jul2009-Mar2024_2010.csv` — 30.1 MB, **23,345 rows × 615 columns**
**[SUBSET — one of 16 yearly files, chosen to fit the 32.7 GB disk constraint]**

| Variant | Heap | **TOAST** | **Total** | **Bytes/row** |
|---|---:|---:|---:|---:|
| **A** — all 615 columns as `text` | 24 MB | **24 kB** | **24 MB** | **1,097** |
| **B** — 20 core columns + `jsonb` tail (595 keys) | 4.6 MB | **63 MB** | **68 MB** | **3,048** |

Filter on a tail column (`c300_ekpo_retpc IS NOT NULL`, 23,345 matches both ways):

| Variant | Run 1 | Run 2 |
|---|---:|---:|
| **A** — real column | 18.7 ms | **13.4 ms** |
| **B** — `tail->>'key' IS NOT NULL` | 175.9 ms | **159.2 ms** |

Load/build time: variant A `COPY` **0.48 s (48,635 rows/s)**; variant B build from A **24.4 s**.

### 7.1 Conclusion — JSONB is the wrong answer here, by a wide margin

> **The JSONB variant is 2.8× larger on disk and ~12× slower to filter.**

Why: JSONB stores **every key name in every row**. At 595 keys/row the key text dwarfs the values,
and it all spills to TOAST (63 MB vs 24 kB).

This **empirically confirms the brief's own instruction** — *"Do not move fields into JSONB solely
because they are infrequently populated"* — and settles R-13 / ADR-014 in favour of **wide typed
tables** for ME2M. It also retires the TOAST concern: 615 columns produced only **24 kB** of TOAST.

**Caveat:** measured on 23,345 rows of one yearly file, with tail columns as `text`. A
fully-typed tail (`numeric`/`date`) would likely shrink variant A further, strengthening the
conclusion rather than weakening it.

---

## 6A. B2 — Full CJI3 streaming load (7.08 GB single file)

Disk freed to 53.7 GB mid-session, so the previously blocked benchmark ran.

**Dataset** `CJI3_final_dataset.csv` — 7.08 GB, **8,823,036 rows × 114 columns**, SAP
technical-name headers (dialect B), **every field quoted** (~2.0 billion quote characters),
**4 newlines inside quoted fields**, 16,387 tabs inside fields.

| Metric | **Measured** |
|---|---:|
| Rows loaded | **8,823,036** |
| Producer's `summary.csv` states | 8,823,036 — **exact match** ✅ |
| Wall-clock | **240.4 s** |
| Throughput | **36,701 rows/s** / **30.2 MB/s** |
| Heap | **5.63 GB** |
| TOAST | **0 MB** |
| Total | **5.63 GB** = **0.80× CSV** |
| Bytes per row | **686** |

**The 4 embedded newlines were handled correctly** — PostgreSQL's CSV reader produced exactly the
producer's row count, confirming R-08's mitigation end to end. Provenance columns confirmed as
`c001_source_unit`, `c002_line_key`, `c003_duplicate_status` (114 = 111 business + 3).

---

## 6B. B3 — KE5Z fiscal year load

**Dataset** `KE5Z_final_FY2016.csv` — 6.13 GB, **11,886,475 rows × 98 columns** (quote-aware),
header dialect **D** (`Heading (TECHNICAL)`), dates **DD.MM.YYYY**, amounts leading-minus with
thousands separators.

> **This load was for performance measurement only. It does not constitute publishing KE5Z data** —
> authority between `deliverables` and `deliverables_corrected` is still with the extraction team
> (Q1/Q2). FY2016 happens to exist *only* in `deliverables`, so no authority conflict applies to
> this particular file.

| Metric | **Measured** |
|---|---:|
| Columns | **98** |
| Rows loaded | **11,886,475** — matches the independent file scan ✅ |
| Wall-clock | **227.2 s** |
| Throughput | **52,317 rows/s** / **27.6 MB/s** |
| Total size | **4.43 GB** = **0.72× CSV** |
| TOAST | **0 MB** |
| Bytes per row | **400** |

Three amount/currency pairs confirmed: `HSL`/`HSL_CURR` (company code, **INR**),
`KSL`/`KSL_CURR` (profit centre, **EUR**), `TSL` (transaction) — plus `DRCRK` debit/credit.

---

## 6C. FISCAL YEAR CONVENTION — settled by evidence, and it is **not** April–March

The Apr–Mar assumption (taken from folder names like `…_20090701_20240331`) was **wrong**. Both
modules were tested directly.

### KE5Z (EC-PCA), 11,886,475 rows

| Check | Result |
|---|---|
| `RYEAR` vs calendar year of `BUDAT` | **2016 ↔ 2016 for all 11,886,475 rows** — a single group |
| `POPER` vs calendar month of `BUDAT` | **1↔1, 2↔2, … 12↔12** — perfect 1:1 |
| `BUDAT` range | **2016-01-01 → 2016-12-31** |

### FBL1N (FI), 1,392,252 rows

| Check | Result |
|---|---|
| `GJAHR` vs calendar year of `BUDAT` | **1:1 for every year** (2016↔2016, 2017↔2017, …) |
| `GJAHR` boundaries | `2010: 2010-01-01 → 2010-12-31`; `2011: 2011-01-01 → 2011-12-31`; … |

> **At the periods sampled, both FI and EC-PCA for company 6400 used a January–December fiscal
> year.** Phase 1 later found company 6400 FI switched to an **October–September** variant on
> 2017-10-01 (`docs/fiscal-calendar.md`, ADR-024). The FBL1N check above spans both regimes but
> compared `GJAHR` to the calendar year of `BUDAT` only where they agree; the full picture is in
> `fiscal-calendar.md`.
> The `20090701_20240331` in folder names is the **extraction window**, not a fiscal-year boundary.

### Consequence — a correctness bug found and corrected

The B4 partitioning used April–March boundaries. The partitions functioned (they are date ranges)
but were **mislabelled**: a user asking for "fiscal year 2019" would have received
Apr 2018–Mar 2019 instead of Jan–Dec 2019. **ADR-015 is corrected to calendar-year boundaries.**

Caught only because the data was loaded and queried — not visible from file inspection.

### ~~New question (Q12)~~ — posting period has two conventions — **RESOLVED in Phase 1**

> **Update:** not a defect. Company 6400 changed its SAP fiscal year variant on **2017-10-01**;
> a deterministic rule reproduces `(GJAHR, MONAT)` from `BUDAT` for all 1,392,252 rows with
> **zero violations**. See `docs/fiscal-calendar.md` and ADR-024. The analysis below is the
> original observation that prompted the investigation.

`MONAT` does **not** consistently equal the calendar month of `BUDAT` in FBL1N_6400:

| `MONAT` | `BUDAT` month | Rows | Implied variant |
|---:|---:|---:|---|
| 1 | 1 | 49,443 | Jan-start |
| 1 | **10** | 62,471 | **Oct-start** |
| 4 | 4 | 48,821 | Jan-start |
| 4 | **1** | 63,770 | **Oct-start** |
| 6 | 6 | 54,875 | Jan-start |
| 6 | **3** | 88,851 | **Oct-start** |
| 7 | 7 | 59,051 | Jan-start |
| 7 | **4** | 48,766 | **Oct-start** |

Two posting-period conventions coexist in one dataset — one where period = calendar month, and
one consistent with an **October–September** variant (period 1 = Oct, 4 = Jan, 6 = Mar, 7 = Apr).
Meanwhile `GJAHR` equals the calendar year for *all* rows, which is inconsistent with an Oct–Sep
variant under standard SAP semantics.

**~~This needs business clarification (Q12)~~ — resolved by measurement in Phase 1, see above.**
*(original note)* This needs business clarification before posting-period filters or period-based
subtotals can be trusted.** Fiscal-year *partitioning* is unaffected — that uses `BUDAT`.
**Do not infer a period→month mapping from this data.**

---

## 6D. B5 — Dashboard at scale: raw scan vs pre-aggregates — **THE DECISIVE TEST**

Typed PCA fact table built from KE5Z FY2016: **11,886,475 rows** (8.5× the FBL1N row count, so
this replaces the earlier 59× linear extrapolation with a measured 8.5× data point).

### B5-a — Raw scan over 11.89 M rows

| Dashboard query | Run 1 | Run 2 | Run 3 |
|---|---:|---:|---:|
| Monthly totals by currency (the W6 shape) | 3,328 ms | 3,454 ms | 3,540 ms |
| Profit-centre totals | 3,178 ms | 3,226 ms | — |
| G/L account × month (worst-case cardinality) | 3,498 ms | 3,525 ms | — |

**~3.2–3.5 s at 11.89 M rows — marginally outside the 1–3 s target already.**
[EXTRAPOLATED] at KE5Z's full 81.7 M rows (×6.9): **~22–24 s**, which closely corroborates the
earlier ~17.8 s estimate.

### B5-b — Same dashboards from a pre-aggregated summary table

Summary built as `GROUP BY company, year, month, profit centre, account, currency, debit/credit`:

| Metric | Value |
|---|---:|
| Build time | 22.9 s |
| **Summary rows** | **33,176** (from 11,886,475) |
| **Summary size** | **3,624 kB** (from 4.43 GB) — **1,250× smaller** |

| Dashboard query | Run 1 | Run 2 | Run 3 |
|---|---:|---:|---:|
| Monthly totals by currency | 32.7 ms | 29.4 ms | **20.7 ms** |
| Profit-centre totals | 35.4 ms | 35.5 ms | — |

> **~21–35 ms from pre-aggregates vs ~3,200–3,500 ms raw — a 100–170× speedup.**

### B5-c — Reconciliation: the summary must equal the raw data

```
   src   | hsl_curr |    n     |     total
---------+----------+----------+----------------
 raw     | INR      | 11886475 | -9142698511.93
 summary | INR      | 11886475 | -9142698511.93
```

**Exact match on both row count and amount.** The pre-aggregate is financially faithful, which is
the condition the brief sets ("every analytical calculation must reconcile with the underlying
authorized dataset").

### 6D.1 Verdict on Option A

| | |
|---|---|
| Raw full-history dashboard scans | ❌ **Fail** — 3.3 s at 11.89 M, ~23 s projected at 81.7 M |
| Pre-aggregated dashboards | ✅ **Pass with a 30–140× margin** — 21–35 ms, reconciling exactly |

**Option A holds — but only because pre-aggregates are treated as mandatory infrastructure, not
an optimisation.** ADR-004 is therefore strengthened rather than merely confirmed: unscoped
full-history dashboards **must** read summary tables. Live scans over the fact tables are
forbidden for dashboard endpoints.

The economics are decisive: a 3.6 MB summary answers in 21 ms what a 4.43 GB scan takes 3.3 s to
answer. Projected to full KE5Z, a monthly summary is roughly 230,000 rows / ~25 MB — trivial to
build, refresh and index. **ClickHouse (Option B) and DuckDB (Option C) are not needed for this
workload.**

### 6D.2 In-SQL transform confirmed slow at scale

The typed `INSERT … SELECT` for 11,886,475 rows took **441.9 s (7 m 22 s)** — **26,900 rows/s**,
against `COPY`'s 52,317 rows/s for the same data. ADR-017 (transform in Polars before `COPY`)
is confirmed at scale, not just at 1.39 M rows.

---

## 7A. B8 — Row-level security: leakage test and overhead

Reproduces the measured CJI3 contamination (`data-inventory.md` §4): a table named for one
company containing rows belonging to another. 1,392,252 rows seeded as **6400: 1,387,034** and
**1885: 5,218** — the same 5,218 count found in `CJI3_6400`.

Policy: `USING (bukrs = current_setting('app.company_code', true))`, applied to a non-superuser
role `app_user_6400`.

### 7A.1 Leakage test — the assertion that matters

| Test | Result |
|---|---|
| `SELECT bukrs, count(*) … GROUP BY bukrs` as `app_user_6400` | **Returns only `6400: 1,387,034`** — the 5,218 foreign rows are invisible ✅ |
| Explicit `WHERE bukrs = '1885'` | **0 rows** ✅ |
| Aggregate result identical to the unfiltered 6400 subset | `1,387,034 / 31,225,512,691.17` in both ✅ |

**Invariant I3 is enforceable in the database and it works.** A user scoped to company 6400
cannot see the contaminating rows, even though they sit in the same table — which is precisely
the failure mode that folder-name-based authorisation would have allowed.

### 7A.2 Overhead

| Query | **No RLS** (superuser) | **With RLS** | Overhead |
|---|---:|---:|---:|
| Full aggregate `count(*), sum(dmshb)` | 291.2 ms | 294.2 ms | **+1%** |
| Vendor query, 52,173 matching rows | 22.5 ms | 56.7 ms | +152% (abs. +34 ms) |

`EXPLAIN` under RLS:

```
Bitmap Heap Scan on fi_rls (actual rows=52173)
  Filter: ((bukrs)::text = current_setting('app.company_code'::text, true))
  ->  Bitmap Index Scan on fi_rls_lifnr_p028_budat_idx (actual rows=52173)
Execution Time: 49.058 ms
```

### 7A.3 Design finding — keep the RLS predicate index-friendly

The policy appears as a **post-index `Filter`**, not an index condition, because comparing
`char(4)` to `current_setting()`'s `text` forces a `(bukrs)::text` cast. Index use is preserved
(the vendor index is still chosen) but every candidate row is re-checked.

**Consequences for the design:**

1. Store company code as `varchar(4)`, not `char(4)`, so the comparison needs no cast.
2. For multi-company users, prefer `bukrs = ANY (string_to_array(current_setting(...), ','))`
   over a subquery against a permission table — avoids a per-row join.
3. Put `bukrs` **first** in composite indexes that serve company-scoped queries, so the policy
   predicate can be satisfied by the index rather than by a recheck.

Absolute cost is acceptable either way (+34 ms on a 52 k-row query, +1% on a full aggregate), and
these three changes should remove most of it. **Risk R-24 closed; R-03's mitigation is proven.**

---

## 8. Storage model — measured constants

The basis for all sizing in `infrastructure-sizing.md`.

| Constant | **Measured** | Source |
|---|---:|---|
| Staging (all-text) vs CSV | **0.97×** | B1 |
| Typed heap vs CSV | **0.46×** | B1b |
| Typed heap + indexes vs CSV | **0.62×** | B1b |
| Index : heap ratio | **0.35** | B1b |
| Bytes/row — 177-col FI, typed heap | **295** | B1b |
| Bytes/row — 177-col FI, heap + indexes | **399** | B1b |
| Bytes/row — 177-col FI, all-text staging | **647** | B1 |
| Bytes/row — 114-col CO, all-text staging | **686** | B2 |
| Bytes/row — 98-col PCA, all-text staging | **400** | B3 |
| Bytes/row — 615-col purchasing, all-text | **1,097** | B6 |
| Staging vs CSV — CJI3 (114 cols) | **0.80×** | B2 |
| Staging vs CSV — KE5Z (98 cols) | **0.72×** | B3 |
| Partitioning storage overhead | **+2.9%** (556 → 572 MB) | B4 |
| Text `COPY` — 177 cols, 890 MB | **49,196 rows/s / 31.4 MB/s** | B1 |
| Text `COPY` — 114 cols, 7.08 GB | **36,701 rows/s / 30.2 MB/s** | B2 |
| Text `COPY` — 98 cols, 6.13 GB | **52,317 rows/s / 27.6 MB/s** | B3 |
| In-SQL transform — 1.39 M rows | **10,713 rows/s** | B1b |
| In-SQL transform — 11.89 M rows | **26,900 rows/s** | B5 |
| Pre-aggregate compression | **1,250×** (4.43 GB → 3.6 MB) | B5 |
| Pre-aggregate speedup | **100–170×** | B5 |
| Sequential file read | **320–840 MB/s** | §9 |

### 8.1 `COPY` is byte-bound and CPU-bound, not row-bound

Across three large files of 98, 114 and 177 columns, **MB/s stayed in a narrow 27.6–31.4 band**
while rows/s varied widely (36.7 k–52.3 k) with row width. So throughput tracks **bytes parsed**,
not rows or columns.

Critically, 30 MB/s is **~20× below the 589–840 MB/s the disk delivers** (§9), so `COPY` is
**CPU-bound in parsing, not I/O-bound**. Two consequences:

1. **Parallel loading will scale well** — 8 workers at 30 MB/s is 240 MB/s, still inside disk
   capacity. Load projections in `infrastructure-sizing.md` §9 assume this.
2. Binary `COPY` (34% faster, ~3× less wire volume per `research.md` §3.1) should lift the
   per-worker ceiling, and is worth measuring once psycopg 3 is available.

(B6's apparent 62.7 MB/s on a 30 MB file is a small-file caching artefact, not a counter-example.)

---

## 9. Measured file-read throughput

| File | Size | Time | Throughput |
|---|---:|---:|---:|
| `FBL1N_6400…csv` | 890 MB | 1.1 s | **840 MB/s** |
| `FBL3N_1885…csv` | 66.8 MB | 0.1 s | 815 MB/s |
| `attachment_documents.csv` | 77.1 MB | 0.1 s | 616 MB/s |
| `CJI3_final_dataset.csv` | 7,246.9 MB | 12.3 s | **589 MB/s** |
| `ME2M_6400…2017.csv` | 306.2 MB | 0.6 s | 529 MB/s |
| `attachment_links…GEI.tsv` | 621.9 MB | 1.3 s | 484 MB/s |
| `ME2J_final_dataset.csv` | 248.7 MB | 0.6 s | 427 MB/s |
| `ME2N_6400…csv` | 470.9 MB | 1.5 s | 319 MB/s |

Full estate scan: **80.64 GB in ~4 minutes**. Raw I/O is **not** the ETL bottleneck — at
49 k rows/s, `COPY` is ~16× slower than the disk can feed it.

---

## 10. Record-count validation (method proof)

| Dataset | Brief states | Measured | Match |
|---|---:|---:|:--:|
| FBL1N / 6400 | 1,392,252 | 1,392,252 | ✅ |
| FBL3N / 1885 | 126,874 | 126,874 | ✅ |
| FBL1N / 1885 | 11,688 | 11,688 | ✅ |
| FBL5N / 1885 | 830 | 830 | ✅ |

Plus producer cross-check — `CJI3_6400/summary.csv` states 8,823,036:

| Step | Value |
|---|---:|
| Physical `LF` count | 8,823,040 |
| − newlines inside quoted fields | −4 |
| − header | −1 |
| **= records** | **8,823,036** ✅ |

Five independent confirmations. Also demonstrates that a line-based reader would report 4 phantom
records — quote-awareness is mandatory (R-08).

Estate-wide: **311 files, 80.64 GB, 170,148,485 rows** scanned (includes mirrors, intermediates
and superseded files; authoritative total is ~122 M — see `data-inventory.md` §3).

---

## 11. [EXTRAPOLATED] Projection to KE5Z scale

**These are not measurements.** Basis: linear scaling from measured 1.39 M-row results. Stated so
the Option A risk is quantified rather than hand-waved.

| Workload | Measured @ 1.39 M | Scale factor | [EXTRAPOLATED] @ 82 M | Target | Verdict |
|---|---:|---:|---:|---|---|
| W1 point lookup | 0.44 ms | ~log | **<5 ms** | <500 ms | ✅ safe |
| W2 filtered page | 0.26 ms | ~log | **<10 ms** | <2 s | ✅ safe |
| W3 keyset page | 0.60 ms | ~log | **<10 ms** | <500 ms | ✅ safe |
| W4 one-FY filter (partitioned) | 36.0 ms | ~FY rows | **~250 ms** | 1–3 s | ✅ likely |
| W5 filtered total | 5.0 ms | ~matched rows | **~300 ms** | within W2 | ✅ likely |
| **W6 dashboard, full history** | **301 ms** | **×59 linear** | **~17.8 s** | **1–3 s** | ❌ **FAILS** |

**The index-bound workloads (W1–W5) scale sub-linearly and stay comfortably inside target.
The scan-bound dashboard (W6) does not.** 17.8 s against a 1–3 s target means roughly a **6–18×**
gap to close.

This is precisely the risk `architecture.md` §4.3 identified, and the mitigation ladder is sized
for it:

| Step | Expected effect |
|--:|---|
| Partition pruning (dashboard scoped to a fiscal year) | ÷16 → ~1.1 s — **target met for scoped dashboards** |
| Pre-aggregated monthly summary tables | ÷100+ → milliseconds |
| Materialised views for the fixed dashboard set | milliseconds |
| Option C: Parquet + DuckDB | only if the above fail |

**Interpretation: Option A survives, provided unscoped full-history dashboards are served from
pre-aggregates rather than live scans.** That is a design requirement, not an architecture change
— and it is now backed by a number rather than an assumption. **B5 must still be run** to
confirm, because linear extrapolation across a 59× range is not proof.

---

## 12. Outstanding benchmarks

| # | Benchmark | Status | Blocker |
|--:|---|---|---|
| B1 | FBL1N load + storage | ✅ **DONE** | — |
| B1b | Typed transform | ✅ **DONE** | — |
| B4 | Partitioning payoff | ✅ **DONE** | — |
| B6 | 615-col typed vs JSONB | ✅ **DONE** (subset) | — |
| B7 | Index storage / BRIN vs B-tree | ✅ **DONE** | — |
| B8 | RLS leakage + overhead | ✅ **DONE** | — |
| B2 | Full CJI3 stream load (8.8 M × 114) | ✅ **DONE** | — |
| B3 | KE5Z fiscal year (11.9 M rows) | ✅ **DONE** | — |
| B5 | Dashboard: raw vs pre-aggregates | ✅ **DONE** at 11.9 M | Full 81.7 M still projected |
| B8 | RLS leakage + overhead | ✅ **DONE** | — |
| B9 | Concurrency 1→200 users, P50/P95/P99 | ❌ | Needs Locust harness |
| B10 | Export 8.8 M rows streaming | ❌ | Not yet run — CJI3 now loaded, so unblocked |
| — | **Binary** `COPY` vs text | ❌ | Needs psycopg 3 install |

**9 of 11 benchmarks executed.** The two outstanding (B9 concurrency, B10 export) do not affect
the architecture decision; they affect sizing and the export engine's design.

### 12.1 What is needed to finish

| Need | Why |
|---|---|
| Locust harness | B9 concurrency — the main remaining sizing input |
| psycopg 3 + Polars install | Binary `COPY`, and the real Polars transform path (ADR-017) |
| Load 2–3 more KE5Z fiscal years (~15 GB) | Confirm the 8.5× → 69× dashboard extrapolation |
| Server tuning + restart approval | All results are on stock defaults (128 MB `shared_buffers`) |
| Q1/Q2 resolution | Before any KE5Z data is *published* (B3 was measurement only) |

---

## 13. Summary of what changed as a result of benchmarking

| Finding | Effect |
|---|---|
| Partitioning **5.8× faster**, 2× fewer buffers | ADR-002 partitioning confirmed by measurement |
| JSONB **2.8× larger, 12× slower** | ADR-014 added: wide typed tables for ME2M; R-13 closed |
| 615 columns → **24 kB TOAST** | TOAST concern retired |
| All §22 targets met at 1.39 M rows | Option A credible for retrieval workloads |
| W6 extrapolates to **~17.8 s** at 82 M | Pre-aggregates become a **requirement**, not an option |
| In-SQL transform **4.6× slower** than `COPY` | Transform moves to Polars pre-`COPY` (ADR-006 refined) |
| Keyset pagination **35× faster** than OFFSET | Cursor pagination enforced, with evidence |
| **Third date format** found inside one file | ADR-010 strengthened to per-column; 2,183 values quarantined |
| **15 currencies**, `RMB` + `CNY` duplication | New DQ-19 / R-39 |
| Zero-padded vendor search returned **0 rows** | R-12 demonstrated live; canonical-key search is mandatory |
| Storage constants measured | `infrastructure-sizing.md` now evidence-based |
| **RLS blocks the 5,218-row leak; +1% on aggregates** | R-03 mitigation proven, R-24 closed; 3 index-friendliness changes adopted |
| **32.7 GB free disk** | Cannot host archive + database on one volume |

Architecture status: **Option A remains the recommendation, now with measured support for
retrieval and a quantified, mitigable gap on unscoped dashboards.** B2, B3 and B5 remain
required before it is final.
