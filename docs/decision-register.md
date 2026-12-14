# Decision Register (ADRs)

Phase 0 · 2026-12-04

Status values: **Accepted** · **Provisional** (pending named benchmark) · **Open** (needs input)

| ADR | Decision | Status |
|---|---|---|
| 001 | PostgreSQL 18 as single primary database | **Accepted** — B1/B4/B6/B7 passed |
| 002 | Architecture Option A, Option C as designed escape hatch | **Accepted** — B5 confirms A holds with pre-aggregates |
| 003 | Tables by business grain, not per-T-Code, not universal | Accepted |
| 004 | Dashboards **must** read pre-aggregates; live fact scans forbidden | **Accepted — measured (100–170×)** |
| 014 | **Wide typed tables, NOT typed-core + JSONB tail** | **Accepted — measured** |
| 015 | **Declarative partitioning by posting date; boundaries are calendar years, not fiscal** | **Accepted — measured, CORRECTED twice** |
| 016 | **Keyset (cursor) pagination only; OFFSET forbidden for deep pages** | **Accepted — measured** |
| 017 | **Transformation happens in Polars before `COPY`, not in SQL after** | **Accepted — measured** |
| 018 | **Dual authentication: local credentials AND Entra ID SSO** | **Accepted — user decision** |
| 019 | **Default output layouts come from the Templates workbook, stored positionally** | **Accepted — verified** |
| 020 | **Read-only historical archive; no live SAP connectivity** | **Accepted — user confirmed** |
| 021 | **Master/reference-data grains are first-class, loaded early to power F4 search helps** | **Accepted — evidence-driven** |
| 022 | **Three configurable selection modes (date / fiscal period / combined), per T-Code** | **Accepted — Phase 1 requirement** |
| 023 | **Cross-year fiscal ranges use one monotonic composite key, never two BETWEENs** | **Accepted — measured** |
| 024 | **Fiscal year variants are per (company, validity period); SAP periods preserved, calendar derived** | **Accepted — measured** |
| 025 | **Fail-closed RLS: unset scope sees nothing; scope bound via `set_config`, never `SET`** | **Accepted — measured** |
| 026 | **Four least-privilege DB roles; session guards applied per LOGIN role, not group** | **Accepted — bug found and fixed** |
| 027 | **Secrets are an opaque type; redaction is a logging filter, not a convention** | **Accepted — bug found and fixed** |
| 028 | **14 schemas, all owned by `sap_migration`; no application role owns any object** | **Accepted** |
| 029 | **RLS must be applied per partition, and views need `security_invoker`; matviews cannot enforce RLS** | **Accepted — leaks measured and closed** |
| 030 | **Idempotent means convergent: migrations re-assert attributes, not just skip** | **Accepted — bug found and fixed** |
| 031 | **Cluster roles in bootstrap, schema in Alembic; one authoritative history** | **Accepted** |
| 032 | **Never stamp blindly: adoption verifies the live database against the baseline** | **Accepted — caught a real defect** |
| 033 | **No data backfills in schema migrations; large ops follow a documented safety policy** | **Accepted** |
| 034 | **One exception class with categories; RFC 9457 allow-list responses** | **Accepted** |
| 035 | **SQLSTATE-based DB error mapping, never message text** | **Accepted** |
| 036 | **Single correlation source in `app.core.context`; logging delegates** | **Accepted — defect found and fixed** |
| 005 | TanStack Table + TanStack Virtual (MIT) for the grid | **Accepted — IMPLEMENTED 2026-12-05, see ADR-050** |
| 006 | Polars + PyArrow + psycopg 3 binary `COPY` for ETL | Accepted |
| 007 | FastAPI + Python backend | Accepted |
| 008 | Attachments keyed by `(object_type, object_key)`, content-addressed | Accepted |
| 009 | Dataset publication is registry-controlled, never filesystem-inferred | Accepted |
| 010 | Date format declared per dataset; parser fails loudly | Accepted |
| 011 | Layered record identity (business / source / dataset / T-Code visibility) | Accepted |
| 012 | Locust over k6 for load testing | Accepted |
| 013 | Hand-written parameterised SQL on hot retrieval paths, ORM elsewhere | Accepted |

---

## ADR-001 — PostgreSQL 18 as single primary database

**Status** **Accepted.** B1, B1b, B4, B6, B7 executed on real data; **every brief §22 target met
at 1.39 M rows on an untuned server**. B2/B3/B5 still outstanding (disk-blocked), so KE5Z-scale
behaviour remains extrapolated — see `benchmark-results.md` §11.

**Context** 143.6 GB / ~122 M records measured today, ~1.5 TB projected. Workload is
retrieval-dominant (W1–W4, W9) with a secondary analytical load (W5–W6). Financial exactness and
database-enforced company-code isolation are hard requirements.

**Alternatives** ClickHouse-primary · DuckDB-primary · MySQL · SQL Server · Oracle.

| Factor | Assessment |
|---|---|
| Performance | Best-in-class for indexed point lookups and filtered pagination; published comparisons report PostgreSQL *faster* than DuckDB for these (`research.md` §2.2). Weakest at large scans. |
| Scalability limit | Analytics over 82 M-row KE5Z is the identified ceiling, not retrieval. |
| Operational complexity | Lowest — one engine, one backup/PITR/DR story. |
| Licensing | PostgreSQL Licence, free, permissive. |
| Infrastructure | RAM and NVMe-sensitive; see `infrastructure-sizing.md`. |
| Maintenance | Mature tooling, widely held skills. |
| Security | Native RLS — decisive, see ADR-002 rationale. |

**Decision** PostgreSQL 18. **Consequences** Must prove W5/W6 via the mitigation ladder in
`architecture.md` §4.3. **Reversal** If B5 fails, add Option C (ADR-002) — not a re-platform.

---

## ADR-002 — Architecture Option A with Option C as escape hatch

**Status** Provisional — pending B5

**Context** Four options specified in the brief; comparison in `architecture.md` §3.

**Decision** Implement Option A (PostgreSQL only). Build the immutable `sap_archive` with a
Parquet mirror from Phase 3 regardless, so Option C (DuckDB over Parquet for analytics) can be
switched on without re-platforming retrieval.

**Why B rejected** (a) RLS cannot be reproduced in ClickHouse without reimplementing
company-code isolation in a second place — and `CJI3_6400` provably contains 5,218 rows of other
company codes, so this is a live leak risk; (b) dual-write consistency on *which version is
published*, against a measured 33 M phantom-record risk; (c) two decimal implementations for
money.

**Why D rejected** Three-plus engines with no measurement yet justifying them; the brief requires
the simplest architecture meeting verified requirements.

**Why C not adopted now** It weakens W3 (no stable cursor pagination over Parquet) and W2 for
Parquet-resident datasets — the platform's primary purpose.

**Consequences** Parquet mirror is mandatory in Phase 3, not optional.

---

## ADR-003 — Tables by business grain

**Status** Accepted

**Context** 13 T-Codes, 6 modules, five distinct business-key shapes (`data-profiling.md` §9).
Same T-Code has different layouts across companies: MB51 70 vs 217 columns, FBL1N 177 vs 182.

**Alternatives** (a) one universal table — prohibited by the brief and contradicted by five key
shapes; (b) one table per T-Code — would split FBL1N/FBL3N/FBL5N, which share the FI line-item
grain, and ME2N/M/K/J, which share the PO-item grain, producing four near-identical tables;
(c) grain-based — chosen.

**Decision** Seven grain tables across `sap_fi`, `sap_pca`, `sap_mm`, `sap_co`, `sap_qm`.
T-Codes are metadata-driven views over grains. Per-dataset column variance handled by the
field-mapping registry.

**Consequences** T-Code → grain mapping is registry data. Row visibility per T-Code is
many-to-many, which is what prevents double counting when one document appears in several
reports.

---

## ADR-004 — Pre-aggregates are mandatory infrastructure for dashboards

**Status** **Accepted — settled by measurement (B5)**

**Measured** on 11,886,475 real KE5Z rows:

| Approach | Monthly dashboard | Profit-centre dashboard | Size |
|---|---:|---:|---:|
| Raw scan of the fact table | **3,328–3,540 ms** | 3,178–3,226 ms | 4.43 GB |
| Pre-aggregated summary table | **20.7–32.7 ms** | 35.4–35.5 ms | **3.6 MB** |

**100–170× faster; 1,250× smaller.** And it reconciles exactly — raw and summary both report
11,886,475 rows and −9,142,698,511.93 INR.

Raw scans already miss the 1–3 s target at 11.89 M rows (3.3 s); [EXTRAPOLATED] to KE5Z's full
81.7 M rows that becomes **~22–24 s**.

**Decision** Dashboard endpoints **must** read pre-aggregated summary tables or materialised
views. **Live scans over fact tables are forbidden for dashboard endpoints.** This is a hard
design rule, not an optimisation to apply later.

Mitigation ladder, unchanged in order but with step 3 promoted to mandatory: partition pruning →
composite/covering indexes → **pre-aggregated summary tables (mandatory)** → materialised views →
parallel-query tuning → Option C → read replica.

**Why this keeps Option A viable** A 3.6 MB summary answers in 21 ms what a 4.43 GB scan takes
3.3 s to answer. Projected to full KE5Z a monthly summary is ~230,000 rows / ~25 MB — trivial to
build, refresh and index. **ClickHouse (Option B) and DuckDB (Option C) are not required for this
workload.** They remain the escape hatch if a future requirement defeats pre-aggregation (e.g.
arbitrary ad-hoc grouping over full history).

**Consequences**
- Every aggregate must reconcile against the source `reconciliation_sap_totals.csv` **and**
  against the raw fact table — B5-c is the template for that test.
- Summary refresh is part of dataset publication, and publication invalidates permission-aware
  caches.
- Summary grain must cover the dashboard set in `prd.md` (month × company × profit centre ×
  account × currency × debit/credit proved sufficient for the tested queries).
- Any dashboard requirement that cannot be served from a pre-aggregate is an escalation trigger
  for Option C, not a reason to run a live scan.

---

## ADR-005 — TanStack Table + TanStack Virtual

**Status** Accepted

| Factor | TanStack | AG Grid Enterprise |
|---|---|---|
| Licence | MIT | Commercial, per developer |
| Cost (5 devs) | £0 | ~$4,995 |
| Column virtualisation (615 cols needed) | Via TanStack Virtual | Built in |
| Build effort | Higher — grid chrome hand-built | Lower |

**Decision** TanStack. The brief forbids paid dependencies without explicit approval, and because
filtering, sorting, pagination and aggregation are all server-side, most AG Grid Enterprise
value-adds (client-side pivot/group/chart) are out of scope anyway — we must never pull millions
of rows client-side.

**Consequences** Phase 7 Wave 5 carries real frontend cost. **Reversal** If Wave 5 misses
interaction targets, escalate to AG Grid as an explicit approved purchase.

---

## ADR-006 — Polars + PyArrow + psycopg 3 binary `COPY`

**Status** Accepted

**Evidence** Binary `COPY` ~34% faster than text and ~3× less wire volume; Polars+PyArrow+psycopg
exceeds 100 k rows/s; `COPY … FORMAT BINARY` is streaming-friendly (`research.md` §3.1).
At 100 k rows/s, ~122 M records load in ~20 min ideal, 1–3.5 h realistic — making
rebuild-from-archive viable, which underpins ADR-002.

**Alternatives rejected** pandas (the 7.25 GB CJI3 file would not fit comfortably); row-by-row
`INSERT`; text-only `COPY`.

**Licensing note** psycopg 3 is **LGPL-3.0** — acceptable for internal server-side use; flag to
legal if ever redistributed. Risk `R-23`.

**Consequences** PostgreSQL 18 forbids `UNLOGGED` partitioned tables, so bulk loading relies on
`COPY`, large `maintenance_work_mem`, deferred index builds and WAL tuning.

---

## ADR-007 — FastAPI + Python

**Status** Accepted

**Decision** FastAPI. Shares the language of the ETL, so CSV parsers, date/sign rules, currency
handling and validators are written once and reused across ingestion and query paths — material,
given 4 header dialects, 2 date formats and 2 sign conventions.

---

## ADR-008 — Attachment model

**Status** Accepted

**Context** Measured: two linking conventions; `OBJTYPE` values are SAP Business Object
Repository types (`BKPF`, `BUS2012`, `BUS2081`, `BUS1001006`, `LFA1`/`LFB1`/`LFM1`); one
attachment serves many line items (`"2, 3"` BUZEI lists); SHA-256 already computed; five distinct
availability states; 718,771 attachment documents of which only 365 files delivered.

**Decision**
1. Relationship is `(object_type, object_key) → attachment`; documents resolve to object keys.
2. Content stored once, content-addressed by SHA-256; **all** document relationships preserved.
3. Status is an enumeration, not a boolean: `delivered`, `linked_not_fetched`,
   `exists_in_sap_not_delivered`, `no_link_in_sap`, `not_checked` — plus the original SAP message.
4. Metadata in PostgreSQL, bytes in object storage; access authorised per request;
   short-lived URLs; no physical path exposed.
5. `.exe` / `.vbs` excluded from the pipeline (16 such files exist in the data tree).

**Consequences** UI must never render "no attachment" when the truth is "not delivered".

---

## ADR-009 — Registry-controlled dataset publication

**Status** Accepted

**Context** The largest correctness risk found. `KE5Z_6400` has `deliverables/` and
`deliverables_corrected/` with six overlapping fiscal years, plus FY2019 in two runs with
*different* counts. Naive load = 114,606,057 rows vs authoritative 81,723,427 — **32,882,630
phantom records (+40.2%)**. Six further superseded markers exist across the estate, plus CSV/XLSX
mirrors.

**Decision**
1. Every candidate file registered with SHA-256, size, mtime, discovered path.
2. **Exactly one version per (source system, T-Code, company code, period) may be `published`.**
   Enforced by a database constraint.
3. Promotion to `published` is an explicit, authorised, audited action — **never** inferred from
   a folder name, filename or timestamp.
4. Aggregates and user queries read only `published` versions.
5. Superseded versions retained for reconciliation, excluded from aggregation.

**Consequences** Blocks on Q1 and Q2 (`data-inventory.md` §9) before KE5Z can be published.

---

## ADR-010 — Per-dataset declared date format, fail loudly

**Status** Accepted

**Context** Both MM/DD/YYYY and DD.MM.YYYY are present. Six datasets use one, six the other
(`data-profiling.md` §4.1). `03/04/2015` is unresolvable without the dataset rule.

**Decision** `date_format` is mandatory, human-confirmed registry metadata per dataset. The
parser applies only the declared format; a value that does not match is **quarantined with a
reason**, never coerced and never guessed. No row-level auto-detection, ever.

**Consequences** Registering a new dataset requires a human decision on date format. Deliberate:
a silent wrong guess corrupts posting dates, fiscal periods and aging irrecoverably.

---

## ADR-011 — Layered record identity

**Status** Accepted

**Context** The brief requires both *preserve conflicting source records for reconciliation* and
*prevent financial double counting* — contradictory under a single identity.

**Decision** Four distinct layers: **business identity** (SAP key per grain) · **source record
identity** (`dataset_version_id` + `source_file_id` + `source_row_number`) · **dataset
membership** · **T-Code visibility** (many-to-many).

**Consequences** One business record may have many source records; aggregates read only the
published version; conflicting extractions are retained and comparable. Resolves the tension
without discarding data.

---

## ADR-014 — Wide typed tables, not typed-core + JSONB tail

**Status** **Accepted — settled by measurement (B6)**

**Context** `ME2M_6400` has 615 columns. The assumption was that a 615-column row would TOAST
badly and that sparse tail columns belonged in JSONB.

**Measured** (23,345 rows × 615 columns, `ME2M_6400_…_2010.csv`):

| Variant | Heap | TOAST | Total | Bytes/row | Tail filter |
|---|---:|---:|---:|---:|---:|
| 615 typed/text columns | 24 MB | **24 kB** | **24 MB** | **1,097** | **13.4 ms** |
| 20 core + JSONB tail (595 keys) | 4.6 MB | **63 MB** | **68 MB** | **3,048** | **159.2 ms** |

**Decision** Keep wide typed tables. **JSONB is 2.8× larger and ~12× slower** here, because JSONB
repeats all 595 key names in every row and spills to TOAST.

**Consequences** The TOAST concern is retired — 615 columns produced 24 kB of TOAST. This
empirically confirms the brief's own instruction not to move fields to JSONB merely for sparsity.
JSONB remains available for genuinely schema-less extension data, never for known SAP columns.
Closes risk R-13.

---

## ADR-015 — Declarative partitioning by fiscal year is mandatory

**Status** **Accepted — settled by measurement (B4)**

**Measured** on 1,392,252 rows, single-fiscal-year filtered aggregate:

| | Partitioned | Non-partitioned |
|---|---|---|
| Plan | Seq scan of 1 of 17 partitions | Bitmap heap scan via BRIN |
| Buffers | **4,971** | 9,879 |
| Index recheck waste | — | 42,888 rows discarded |
| **Execution** | **38.49 ms** | **222.96 ms** |

**Decision** Partition by posting date, one partition per fiscal year, with a DEFAULT partition
for NULL/out-of-range posting dates.

**⚠ CORRECTED TWICE 2026-12-04 — partition on calendar-year boundaries of `BUDAT`.**

*First correction:* boundaries are not April–March (that was inferred from folder names).

*Second correction (Phase 1):* nor are they universally January–December. Company 6400 FI switched to an **October–September** fiscal variant on 2017-10-01 (ADR-024), so a partition scheme keyed to the *fiscal* year would need to change shape mid-history.

**Resolution: partition on `BUDAT` using plain calendar-year boundaries** (`YYYY-01-01` → `YYYY+1-01-01`). Calendar years are stable across variant changes, every dataset has a posting date, and Mode A filters `BUDAT` directly so pruning applies (measured: only `fi_part_fy2019` scanned, `fi_part_fy2020` never executed). Fiscal-period retrieval is served by the indexed `fiscal_period_key` (ADR-023), **not** by partitioning — which keeps the two concerns independent and is why the variant change costs nothing here.

Partition *labels* must therefore be read as calendar years. The evidence that drove the first correction:
The original decision used Apr–Mar, inferred from folder names like `…_20090701_20240331`. Loading
the data disproved it:

| Module | Evidence | Verdict |
|---|---|---|
| EC-PCA (KE5Z) | `RYEAR` ↔ calendar year of `BUDAT` **1:1 for all 11,886,475 rows**; `POPER` ↔ calendar month 1:1; `BUDAT` spans 2016-01-01 → 2016-12-31 | **Jan–Dec** (FY2016 only — pre-cutover) |
| FI (FBL1N) | `GJAHR` ↔ calendar year of `BUDAT` 1:1 **up to 2017-09-30**; boundaries land on `YYYY-01-01 → YYYY-12-31` | **Jan–Dec, then Oct–Sep** |

`20090701_20240331` is the **extraction window**, not a fiscal-year boundary. The Apr–Mar
partitions in B4 still *worked* (they are date ranges) but were **mislabelled** — a user asking
for "fiscal year 2019" would have received Apr 2018–Mar 2019. Partition boundaries are therefore
`YYYY-01-01` to `(YYYY+1)-01-01`.

**Why partition at all** 5.8× faster and 2× fewer buffers **at only 1.39 M rows**; the advantage
grows with volume. Storage overhead measured at **+2.9%** (556 → 572 MB). BRIN remains as a cheap
safety net (64 kB) but is **not** a substitute — its lossy recheck is what partitioning eliminates.

**Consequences**
- Unique constraints must include the partition key.
- Automatic partition provisioning required.
- **Fiscal-year variant is per (module, company code / controlling area) configuration, derived
  from data and confirmed by a human — never inferred from folder or file names.** Different SAP
  fiscal-year variants per controlling area are normal, and the +200 GB may introduce companies
  that genuinely do use Apr–Mar.
- **Q6 answered** for FI and EC-PCA on company 6400. Still to confirm for company 1885 and for
  the other modules.
- **~~New Q12 raised~~ — RESOLVED in Phase 1 (ADR-024):** the two conventions are a fiscal year
  variant change on 2017-10-01, not a defect. Original observation: `MONAT` in FBL1N_6400 shows **two** posting-period conventions (period =
  calendar month, and an Oct-start pattern). Period-based filters and subtotals are untrustworthy
  until clarified. Fiscal-year partitioning is unaffected — it keys on `BUDAT`.

**Lesson** This error was invisible from file inspection and was caught only by loading the data
and querying it. It is the clearest argument in this project for benchmarking against real data
rather than reasoning about it.

---

## ADR-016 — Keyset pagination only; OFFSET forbidden for deep pages

**Status** **Accepted — settled by measurement**

**Measured** vendor with 52,173 matching rows, page 200:

| Method | Warm |
|---|---:|
| `OFFSET 20000 LIMIT 100` | 21.2 ms |
| `WHERE (budat,belnr,buzei) > (…) LIMIT 100` | **0.60 ms** |

**Decision** All paginated endpoints use keyset/cursor pagination over a deterministic, total sort
key. `OFFSET` is permitted only for the first few pages of small result sets.

**Why** **35× faster at 52 k rows**, and OFFSET degrades linearly with depth while keyset is
flat. At KE5Z scale (82 M rows) OFFSET-based deep paging would be unusable.

**Consequences** Sort keys must be total (ties broken to a unique key) or cursors become
non-deterministic. Satisfies the brief's "stable and deterministic sorting" requirement.

---

## ADR-017 — Transform in Polars before `COPY`, not in SQL after

**Status** **Accepted — settled by measurement (B1b)**

**Measured** on 1,392,252 rows × 177 columns:

| Stage | Throughput |
|---|---:|
| Text `COPY` into all-text staging | **49,196 rows/s** |
| In-SQL row-wise typed transform | **10,713 rows/s** |

**Decision** Date parsing, sign normalisation, separator stripping, zero-padding and ALV icon
decoding happen in the **Polars/PyArrow streaming stage before `COPY`**. The all-text staging
table is retained only for quarantine and reconciliation, not as a transformation workbench.

**Why** The in-SQL transform is **4.6× slower than the load that feeds it** — per-row SQL function
invocation dominates. At 122 M records that difference is hours.

**Consequences** Refines ADR-006. Parsers become shared Python code used by both ingestion and
validation, which is also why the backend is Python (ADR-007).

---

## ADR-018 — Dual authentication: local credentials and Entra ID SSO

**Status** **Accepted — user decision (Q14)**

**Context** The login mockup offers both. The brief specified Entra ID only. I recommended
SSO-only on attack-surface grounds; the user chose both as co-equal paths.

**Decision** Support both. SSO is presented as the primary path; local credentials are fully
supported, not a degraded fallback.

**Mandatory controls for the local path** — this application holds vendor names, amounts, bank
details and `PERNR`, so the local path is built to standard, not minimally: Argon2id hashing;
min-12-character policy screened against breached-password lists; **MFA required**; per-account
and per-IP throttling with lockout; signed single-use short-expiry reset tokens; session rotation
on login with idle and absolute timeouts; a separately revocable "remember me" token (never a
stored password); enumeration-resistant responses and timing; full audit of login, failure,
lockout, reset and MFA events; local accounts listed separately in the admin portal with
last-login and MFA status.

**Consequences** Phase 5 Wave 1 grows to cover credential lifecycle and MFA. Risk **R-47**
records the residual: local accounts bypass tenant conditional access, device compliance and
centralised leaver revocation. If the underlying need is external auditors, **Entra ID B2B guest
access** would achieve the same with no local passwords — flagged for revisit, not blocking.

---

## ADR-019 — Default output layouts from the Templates workbook, stored positionally

**Status** **Accepted — verified against the data**

**Context** The requirements spreadsheet specifies selection inputs only. Datasets carry 69–615
columns; "show all" is unusable.

**Evidence** `Templates/VEPL_Bubka_VRP_SRP_GEP_Migration Templates.xlsx` supplies ordered default
column lists for 11 T-Codes. Verified against the extracts:

| T-Code | Template | Data | Positional prefix match |
|---|---:|---:|---|
| FBL1N | 27 | 177 | **27 of 27** ✅ |
| FBL3N | 52 | 178 | **52 of 52** ✅ |
| ME2N | 29 | 83 | **29 of 29** ✅ |
| FBL5N | 15 | 177 | via its own `template_15_fields.csv`, byte-identical ✅ |

**The template is exactly the first N columns of the extract, in order** — the extraction was
designed that way, with template columns first and the remaining "all columns" appended.

**Decision**
1. Seed `tcode_output_layout` directly from this workbook; no business workshop needed for the
   11 covered T-Codes.
2. Resolve against the extract **positionally first**, by normalised name as fallback.
3. Normalise dialect D (`Heading (TECHNICAL)`) by stripping the trailing parenthesised technical
   name before name matching — this is why FBL5N's all-columns file appeared not to match.
4. Store layout entries **positionally with an occurrence index**: duplicate labels occur inside
   the templates too (FAGLL03H has `Tax Code` ×4 and `Item` ×4), so label identity fails on the
   output side exactly as it does on ingestion.
5. Keep the full column set available via the column chooser, preserving SAP layout fidelity.

**Consequences** Closes R-44. Outstanding: no templates yet for KE5Z, KSB1, CJI3, MB51, ME2M,
ME2K, ME2J, QM03 (**Q25**) — apply the same prefix convention once supplied. The registry must
also accept customer-namespace codes such as `/n/SGRE/SR_SD_SALE_REP`, not just 4–8 character
T-Codes.

---

## ADR-020 — Read-only historical archive; no live SAP connectivity

**Status** **Accepted — user confirmed (Q13)**

**Context** All four UI mockups depicted a connected SAP system ("Connected to SAP",
`PRD – Production`) with write transactions (MM01, MM02, ME21N, FB60, MDG) and workflow counters.
The brief states the opposite three times, and none of those T-Codes exists in the 143.6 GB of
extracted data.

**Decision** The mockups' live-SAP elements are **illustrative only**. The platform is the
read-only historical archive described in the brief.

**Consequences** Adopt the mockups' visual language and SAP GUI interaction patterns (Easy Access
tree, T-Code command field, F8/F3/Shift+F3/F12, Variant dropdown, from/to ranges with F4, status
bar). Remove the "Connected to SAP"/PRD framing, the write-transaction quick actions, and the
Approvals / Worklist / Pending Tasks counters — replaced with Data Coverage, Recent Transactions
and Saved Variants. Invariant I1 (historical data is read-only) stands unchanged. No impact on
architecture, benchmarks or the data model. Closes R-43.

---

## ADR-021 — Master/reference data is a first-class grain, loaded early

**Status** **Accepted — driven by evidence in the `Templates/` folder**

**Context** ADR-003 assumed every T-Code yields a transaction grain. Inspecting the nine
`GEP - <TCODE>.XLSX` templates disproved that: `ZMM173` is a **plant directory**, `ZMM198` a
**storage-location directory**, and `MKVZ` / `VCUST` are **vendor / customer lists**. At least
four of ~31 T-Codes produce master data.

**Why it matters**

| | Transaction grain | Master-data grain |
|---|---|---|
| Volume | 10⁵–10⁸ rows | 10²–10⁴ rows |
| Change rate | Immutable history | Slowly changing |
| Partitioning | By fiscal year (ADR-015) | **None** |
| Indexing | Composite + BRIN + partial | Small B-tree, often fully cached |
| Primary use | Reporting | **Dimensions and F4 search helps** |
| Key | Document + line item | Entity key (plant, vendor, customer) |

**Decision**
1. Add a `sap_master` schema for reference/master grains, separate from the transaction domains.
2. Master-data tables are **not partitioned** — partitioning 10³ rows is pure overhead.
3. **Load master data in Phase 2/3, before transactional onboarding.** The selection screens
   depend on it: the brief requires F4 search help on 11 fields (vendor, customer, G/L account,
   cost centre, plant, …) and these T-Codes are the lookup sources. Treating them as "just more
   reports for Phase 8" would leave every selection screen without its search helps.
4. Model slowly-changing behaviour explicitly — a vendor's name at extract time may differ from
   its name when a 2011 document was posted. Master data is **as-of the extract**, and the UI
   must not imply it is as-of the transaction date.

**Immediate payoff** `ZMM173` supplies the **plant → company code mapping** that risk R-14 flagged
as missing. Sample row: plant `6411` → company `6400` ("SGRE Pvt. Ltd."). MB51's selection screen
has no company-code field, yet company-code authorisation must still be enforced (invariant I3) —
this mapping is what makes that possible. **R-14's missing input now exists as data.**

**Consequences** `database-design.md` gains `sap_master`. Phase 2 Wave 1 extends to master-data
registration. Phase 6 Wave 4 (search help) can be built against real data rather than stubs.

---

## ADR-022 — Three configurable selection modes per T-Code

**Status** **Accepted — Phase 1 requirement**

**Context** Phase 0 assumed a date-range selection screen. The business requires retrieval by
**date range**, by **SAP fiscal period range**, or by **both combined** — and the correct mode
differs by T-Code.

**Decision** Modes A (date), B (fiscal period) and C (combined, AND logic) are configured per
`(t_code, dataset)` in `sap_config.tcode_selection_config`. No mode is hardcoded.

**Why this is not over-engineering** The measured data forces it:

| T-Code family | Has posting period? | Modes |
|---|---|---|
| FI / CO / PCA (FBL1N, FBL3N, FBL5N, KE5Z, KSB1, CJI3) | Yes | A, B, C |
| Material documents (MB51) | No — document year only | A |
| Purchasing (ME2N/M/K/J) | No | A |
| QM notifications (QM03) | No — NC Number only | neither |

Forcing Mode B on purchasing documents would be meaningless; forcing Mode A on a user who thinks
in fiscal periods loses SAP fidelity.

**Consequences** Field states are four-valued (`mandatory` / `optional` / `hidden` / `disabled`).
`hidden` removes a field entirely; `disabled` shows it greyed **with a reason**, used where
posting-period semantics are not yet validated — so users see the capability exists and is
pending, rather than silently missing. Administrators reconfigure standard report types with no
code change. Implemented in `backend/app/selection/`, 50 unit tests passing.

---

## ADR-023 — Cross-year fiscal ranges use one monotonic composite key

**Status** **Accepted — settled by measurement**

**Context** A fiscal range such as FY2018/P10 → FY2019/P03 spans a year boundary.

**Measured on 1,392,252 real FBL1N rows:**

| Implementation | Rows | Span returned |
|---|---:|---|
| `gjahr BETWEEN 2018 AND 2019 AND monat BETWEEN 10 AND 3` | **0** | nothing |
| `gjahr BETWEEN 2018 AND 2019 AND (monat >= 10 OR monat <= 3)` | **129,535** | 2018/01–2019/12 ✗ |
| **`(gjahr*100 + monat) BETWEEN 201810 AND 201903`** | **66,906** | **2018/10–2019/03 ✓** |

**Decision** Build the predicate on a single monotonic key `fiscal_period_key = GJAHR*100 + MONAT`,
materialised as a `GENERATED ALWAYS AS ... STORED` column and indexed.

**Why** One ordered `BETWEEN` over one monotonic value is correct for same-year and cross-year
alike, and is index-friendly. Special periods 13–16 sort naturally after period 12 of the same
fiscal year, which is the correct SAP ordering.

**Critically, both wrong forms fail silently** — no error, just wrong numbers. That is why this is
an ADR and a permanent regression test rather than an implementation note.

**Measured cost** `ix_flat_fpk` 54 MB; fiscal-range page **0.282 ms / 61 buffers**.

---

## ADR-024 — Fiscal variants are per (company, validity period); SAP periods preserved

**Status** **Accepted — settled by measurement. Resolves Q12 and reclassifies R-42.**

**Context** Phase 0 flagged FBL1N 6400 as having two coexisting posting-period conventions and
recorded it as a data-quality risk.

**Measured** It is not a defect. Company 6400 **changed its SAP fiscal year variant on
2017-10-01**:

| Regime | Period | Rows | `GJAHR` | `MONAT` |
|---|---|---:|---|---|
| Calendar | 2009-07-01 → 2017-09-30 | 626,095 | = calendar year | = calendar month |
| Oct–Sep | 2017-10-01 → 2024-03-31 | 766,157 | = calendar year +1 for Oct–Dec | = calendar month +3 |

`GJAHR` shifts in lockstep with `MONAT` (Oct 2017 → FY2018 P01), which is the signature of a
variant change rather than a parsing error. A deterministic rule reproduces `(GJAHR, MONAT)` from
`BUDAT` for **all 1,392,252 rows with zero violations**.

**Decision**
1. Model variants with **validity date ranges** — one company may use several across history.
2. **Preserve original `BUDAT`, `GJAHR`, `MONAT`, `RYEAR`, `POPER`.** Never overwritten.
3. Derive `cal_year`, `cal_month`, `cal_period_key` as **separate generated columns**.
4. Keep **SAP posting period** and **calendar reporting period** distinct in the model, the API
   and the UI. Under the Oct–Sep regime they differ by three months and one year, so substituting
   one for the other would misstate every period figure for 766,157 rows.
5. Per-dataset `sap_period_filtering_enabled` gate; default `false` until the dataset's semantics
   are validated.

**Consequence for the brief's instruction** The brief asked that SAP period filtering stay
disabled for affected datasets. The gate is built and enforced — but for FBL1N 6400 the semantics
are now *confirmed*, so the flag is set to enabled on the evidence above. The instruction's
mechanism is honoured; its premise (an unexplained discrepancy) no longer holds. Datasets that
remain unprofiled stay disabled.

---

## ADR-025 — Fail-closed row-level security

**Status** **Accepted — measured**

**Decision** RLS policies read the scope from `app.company_codes` / `app.source_systems`. An
unset scope resolves to an **empty array**, so the session sees **nothing**.

**Why fail-closed** `CJI3_6400` contains **5,218 rows belonging to other company codes** (R-03).
If an unset scope meant "no filter", a single missed call would expose every company's data. A
session that forgets its scope returning zero rows is a visible bug; returning everything is a
silent breach.

**Scope is bound, not interpolated.** `apply_session_scope()` uses
`set_config('app.company_codes', %s, false)`. Verified live: a payload of
`6400';DROP TABLE rls_demo;--` was stored as inert data and the table survived intact.
`SessionScope` additionally validates each code against a strict pattern.

**`FORCE ROW LEVEL SECURITY`** is applied so even a table owner is subject to policy, and
application roles never own tables.

**Measured** (20,000 rows; 19,500 × 6400, 500 × 1885): no scope → **0 rows**; scoped to 6400 →
19,500, only 6400; explicit `WHERE bukrs='1885'` → **0**; wrong source system → **0**.

---

## ADR-026 — Four least-privilege roles; guards applied per login role

**Status** **Accepted — a real bug was found and fixed here**

**Decision** `sap_migration` (DDL only), `sap_app` (read, **no writes to fact tables**),
`sap_worker` (ETL staging), `sap_reporting` (read-only, 60 s timeout). None bypasses RLS. DDL
authority is deliberately withheld from the running application.

**The bug** `ALTER ROLE … SET` writes `pg_roles.rolconfig`, which applies **only to the role that
logs in**. Group membership conveys privileges, not session settings. A login role in
`sap_reporting` therefore reported `statement_timeout = 0` and
`default_transaction_read_only = off`, and **successfully created a temp table** — the read-only
guarantee was not in force.

**Fix** `sap_config.apply_role_guards(login_role, role_kind)`, called for every login role. After
the fix the same role reports `1min` / `on` and its write is rejected.

**Why it matters** This would have shipped as a *configured but ineffective* control — the SQL
looked correct and no error was raised. Only querying `show statement_timeout` **as the login
role** revealed it. Now covered by integration tests.

---

## ADR-027 — Secrets are an opaque type; redaction is a filter

**Status** **Accepted — a real bug was found and fixed here**

**Decision** Secrets are `SecretValue`, whose `repr`/`str`/f-string/`format`/`%` all render
`***REDACTED***`; only `.reveal()` returns plaintext. Redaction is installed as a **logging
filter** so every record is covered regardless of the emitting module.

**The bug** The original `key=value` redaction used a `` boundary. Since `_` is a word
character, **`DB_PASSWORD=secret` and `AZURE_CLIENT_SECRET=x` were not redacted** — exactly the
spellings used in env files and container configs. Fixed to allow prefixes and suffixes;
regression test added.

**Verified** The plaintext does not survive messages, `extra` fields, nested dicts, exception
tracebacks, Pydantic validation errors, `repr(Settings)`, `safe_dump()`, or the DSN.

**Consequence** `redact_secrets` cannot be disabled by configuration.

---

## ADR-028 — Fourteen schemas, owned by the migration role

**Status** **Accepted**

**Decision** Implement the 14 approved schemas, every one owned by `sap_migration`.
**No application role owns any object.**

Ownership is the point. A table owner bypasses RLS unless `FORCE ROW LEVEL SECURITY` is set, and
an owner can always drop a policy. Keeping ownership with a role that never serves traffic makes
"disable the policy" impossible for the application, not merely forbidden.

**Schema list and documented deviations** from the brief's original 14 are in
`schema-responsibility-matrix.md` §1: `sap_pca` added (KE5Z is 67% of all records),
`sap_master` added (ADR-021), `sap_aa` reserved, and `sap_sd`/`sap_pp`/`sap_hr` deferred until
data exists rather than created empty.

**Consequences** `sap_audit` is INSERT-only for app and worker, so the component being audited
cannot rewrite its own history. Default privileges are declared per schema, so a table created
later automatically receives correct grants instead of needing a blanket `GRANT ALL`.

---

## ADR-029 — Partition, view and materialised-view RLS bypass prevention

**Status** **Accepted — three leaks measured, two of them real**

**Context** RLS on a partitioned parent is not the whole story. Measured on a disposable database
with 4 rows across two company codes, as a role scoped to company 6400:

| Access path | Before | After |
|---|---|---|
| Parent table | 2 rows, 6400 only ✅ | 2 rows ✅ |
| **Direct child partition** | **3 rows, BOTH companies** ❌ | permission denied ✅ |
| View without `security_invoker` | 0 rows (owner-context quirk) ⚠ | 2 rows, correctly scoped ✅ |
| View with `security_invoker` | 2 rows ✅ | 2 rows ✅ |
| **Materialised view** | **both companies** ❌ | permission denied ✅ |

**Decision**
1. `apply_fact_rls_recursive()` applies policies to the parent **and every descendant partition**.
2. `revoke_partition_access()` removes direct grants on children — access goes through the parent.
3. `enforce_view_security_invoker()` sets `security_invoker = true` on every app-facing view, so
   the view executes as the **caller** rather than its owner.
4. `revoke_matview_exposure()` revokes matview access from all application roles. **A
   materialised view cannot enforce RLS** — it stores rows physically and applies no policy at
   read time. Re-granting requires documented review that the grain is safe.
5. `v_security_posture` reports all four conditions; all must be 0.

**Why this matters** The partition leak is the dangerous one: the parent query looked perfectly
correct and returned correctly-scoped data. Only querying the child directly exposed it. Any
user who learned a partition name — they follow an obvious convention — could have read every
company's data.

---

## ADR-030 — Idempotent means convergent

**Status** **Accepted — bug found and fixed**

**Context** V001 created roles with `CREATE ROLE … NOINHERIT` guarded by `IF NOT EXISTS`. The
roles already existed from Wave 1.2, so the guard skipped — leaving `sap_app` with
`rolinherit = true`, contrary to what the migration declared.

**Decision** A migration must **converge** the object to its declared state, not merely avoid an
error. V001 now follows every guarded `CREATE ROLE` with an unconditional
`ALTER ROLE … NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOREPLICATION`.

**Why** "Runs twice without error" is a weaker property than "produces the declared state". The
first hides drift; only the second is worth calling idempotent. The same reasoning applies to
grants and default privileges, which V001 re-asserts on every run.

**Related finding** Revoking `ALL ON DATABASE … FROM PUBLIC` without granting `CONNECT` back left
every application role unable to connect (`FATAL: permission denied for database`). Also fixed in
V001, with `TEMPORARY` deliberately withheld from `sap_app` and `sap_reporting`.

---

## ADR-031 — Cluster roles in bootstrap; schema evolution in Alembic

**Status** **Accepted**

**Context** Wave 1.3 put roles and schemas in the same `V*.sql` scripts. Alembic needs one
authoritative history, and the brief forbids duplicated responsibility.

**Decision** PostgreSQL **roles are cluster objects**, so they live in
`db/bootstrap/00_roles.sql`, run once per cluster by a superuser. **Alembic owns database schema
evolution** and nothing else.

**Why** A per-database migration history that creates roles means every database in the cluster
believes it owns one shared object — the dev database's migration would alter the role production
depends on. Alembic can only honestly version what belongs to its own database.

**Disposition** `V001` split (roles → bootstrap, schemas → revision `0001`); `V002` → `0002`;
`V003` → `0003`; `db/sql/001` → `0004`. `db/sql/002` is superseded by V001+V002 and is retained
as historical reference, never executed. The `V*.sql` files remain read-only provenance for the
baseline.

**Consequences** `alembic.ini` holds no URL and no credentials; `env.py` builds the connection
from the Wave 1.2 `Settings` object and **refuses** a URL in the ini. Migrations run as
`sap_migration`, which the runtime never holds.

---

## ADR-032 — Adoption verifies; it never stamps blindly

**Status** **Accepted — caught a real defect on first use**

**Context** `alembic stamp` records a revision without checking the database matches it. On an
existing provisioned database that is a lie waiting to be discovered during an incident.

**Decision** `migrate_cli adopt` runs nine checks before stamping: schemas and ownership, roles
and attributes, required functions, RLS coverage and FORCE, view `security_invoker`, matview
exposure, direct partition grants, runtime-owned objects, and SECURITY DEFINER functions. Any
**error** refuses adoption; warnings are reported and allow it.

**It immediately earned its place.** Adopting the Wave 1.3 database was refused with three
`PARTITION_DIRECT_GRANT` errors: `revoke_partition_access()` covered `sap_app` and
`sap_reporting` but **not `sap_worker`**, leaving an R-52 partition bypass for the worker role.
Fixed in revision `0006`; the database then verified clean.

**Consequences** The same verifier doubles as drift detection (`migrate_cli verify`) and as the
pre-production gate in the runbook. A database that drifts from its recorded revision is
detectable before a deploy rather than during one.

---

## ADR-033 — Migration safety policy for large tables

**Status** **Accepted**

**Context** The estate is ~122 M rows today and projected toward 1 TB. CJI3 is 8.8 M rows and
KE5Z ~82 M. A careless `ALTER TABLE` would hold `ACCESS EXCLUSIVE` for minutes and generate tens
of GB of WAL.

**Decision**

| Operation | Rule |
|---|---|
| `CREATE INDEX` | `CONCURRENTLY`, outside a transaction |
| `ADD COLUMN` constant default | Allowed (metadata-only, PG 11+) |
| `ADD COLUMN` volatile default | **Forbidden** — rewrites the table |
| `ALTER COLUMN TYPE` | **Forbidden** on large tables — add/backfill/swap |
| `NOT NULL` | `CHECK … NOT VALID` → `VALIDATE` → convert |
| **Data backfill** | **Never in a schema migration** — resumable background batches |

Every revision declares `Reversibility:` (REVERSIBLE / FORWARD-FIX-ONLY / IRREVERSIBLE) and
`Large-table impact:`. Both are **enforced by tests**, as is the rule that forward-fix-only
revisions must `raise` in `downgrade()`, and that no revision writes to a fact table.

**Why declarations rather than guidance** A reviewer cannot infer lock duration from DDL at a
glance. Forcing the author to state it moves the analysis to where the knowledge is.

---

## ADR-034 — One exception class with categories; RFC 9457 allow-list responses

**Status** **Accepted**

**Decision** A single `AppError` carrying a `Category`. The category declares HTTP status,
user-facing message, retryability, log severity and operational handling **once**, in a table.
**37 categories** cover the 20 required areas.

**Why not a class hierarchy** Forty exception classes is ceremony: the behaviour would be spread
across forty definitions and the status/severity mapping would drift between handlers. The brief
explicitly asks to avoid unnecessary classes where a reusable category suffices.

**Response contract** RFC 9457 `application/problem+json`, built as an **allow-list**: every
field is constructed deliberately and nothing is copied from an exception message, driver error
or traceback. A leak therefore requires adding a field on purpose, rather than forgetting to
strip one.

Verified live: an unexpected `ValueError` whose message embedded a password and a filesystem path
produced a body containing neither, nor the exception type, nor a traceback.

**Consequences** Authorisation categories share one shape and never disclose whether a record
exists. Zero rows is HTTP 200, never an error. `AppError.context` is log-only and never
serialised.

---

## ADR-035 — Map database failures by SQLSTATE, never by message text

**Status** **Accepted**

**Decision** 31 SQLSTATE codes mapped explicitly, then by SQLSTATE **class**, then by exception
**type name**. Message text is never matched.

**Why** SQLSTATE is a stable documented five-character code; exception classes are stable.
Message text is neither — it varies by server version and locale, and frequently embeds query
fragments, identifiers and values. Matching on it is both fragile and a leak risk.

**The `57014` ambiguity** A statement timeout and a user cancellation share one SQLSTATE. The
caller tags genuine cancellations; the **default is timeout**, because advising a user to narrow
their selection is useful whereas telling them they cancelled when they did not is simply wrong.

---

## ADR-036 — A single correlation source

**Status** **Accepted — a real defect was found and fixed here**

**Context** Wave 1.2's `logging.py` owned a `correlation_id_var`. Wave 1.5 added
`app.core.context` with a richer `RequestContext`.

**The defect** `JsonFormatter` wrote `payload["correlation_id"]` from **its own** (empty)
ContextVar, and the extra-field loop then skipped keys already present. The real correlation ID
**silently vanished from every error log** while `request_id` survived — so a user's support
reference would not have matched anything in the logs.

Found because a Wave 1.5 test asserted the ID was present; it passed in isolation and failed in
the full suite, which is what exposed the clash.

**Decision** `app.core.context` is the single source of correlation identity. `logging.py` keeps
its public API for compatibility but **delegates**. The formatter now protects only the fixed
envelope keys, so an explicit `extra` value wins over ambient context.

**Why it matters beyond the bug** This is exactly the "second competing logging framework" the
brief warns against. Two sources of one identity will always disagree eventually, and the failure
is silent.

---

## ADR-037 — Exact version pins, not compatible-release ranges

**Status** Accepted

**Context** A historical-archive platform is judged on reproducibility. A query that returned a
figure in an audit must return the same figure when re-run, and that includes the behaviour of
the stack beneath it.

**Decision** `backend/pyproject.toml` pins every direct runtime dependency to an **exact**
version (`==`), not a compatible-release range (`~=`) and not a lower bound. Current pins:
`fastapi==0.141.1`, `starlette==1.6.0`, `pydantic==2.13.4`, `sqlalchemy==2.0.54`,
`psycopg==3.3.4`, `alembic==1.20.0`, `uvicorn==0.52.4`.

**Why not ranges** `~=` admits patch releases, and a patch release that changes a SQL dialect
quirk, a JSON serialisation detail or a `Decimal` coercion changes reported financial figures.
The risk is not that the build breaks — a broken build is visible. The risk is that it keeps
working and reports a slightly different number.

**Consequence accepted** Upgrades become deliberate, scheduled work with a changelog review
rather than something that happens by rebuilding. That cost is the point. Dependency review is a
standing Phase 2 item, carrying R-58 with it.

---

## ADR-038 — Strict markers and strict config; no silent test skipping

**Status** Accepted

**Context** The wave's constraints forbid weakening quality checks to get a green pipeline, and
forbid marking failing tests as skipped or expected-failure to pass CI.

**Decision** pytest runs with `--strict-markers --strict-config`. Thirteen markers are declared
in `pyproject.toml`: `unit`, `api`, `integration`, `database`, `security`, `migration`,
`reconciliation`, `performance`, `e2e`, `slow`, `rls`, `benchmark`, `planned`.

**`--strict-markers` proved itself during this wave.** `rls`, `benchmark` and `planned` were
used in test files and in a CI selector before being declared. Rather than silently deselecting
every RLS test — and silently matching nothing for `-m "not planned"` in the CI coverage gate —
collection failed with `'rls' not found in markers configuration option`. Without strict markers
the `rls` marker would have selected **zero** tests while appearing to work, and the coverage
gate would have run against an unintended selection. The 36 RLS tests
(`TestRlsEnforcement`, `TestPrivilegeEscalation`, `TestSessionScopeIsolation`,
`TestRlsFailClosed`, `TestRoleGuards`) are now selectable as a group, which matters because RLS
is the control behind R-03, R-52 and R-53.

**What each strictness buys**
- `--strict-markers` — a typo'd marker (`@pytest.mark.databse`) is an **error**, not a silently
  unselected test. Without it, `-m database` quietly runs fewer tests than intended and the
  suite still reports success.
- `--strict-config` — an unknown ini key is an error, so a mis-typed coverage threshold cannot
  silently disable the gate.

**The `planned` marker is the honest alternative to a fake test.** Future SAP workflow scenarios
are catalogued as `planned` and **deselected by default**; they are not written as passing tests
against UI that does not exist. A `planned` test is a documented gap, and the catalogue says so.
`xfail` is **not** used to hide a real failure — R-57 was fixed, not marked.

---

## ADR-039 — CI database is an ephemeral service container, never a developer or benchmark database

**Status** Accepted

**Context** The wave explicitly forbids connecting CI tests to `sap_bench`, production databases,
customer databases, or existing developer databases. `sap_bench` holds 1,392,252 real rows and
its reconciliation total is evidence.

**Decision** The `database` job starts a `postgres:18` **service container**, created empty each
run and destroyed with the job. It is bound to `127.0.0.1:5432` — loopback only, not `0.0.0.0` —
so the service is not reachable beyond the runner. Credentials are throwaway values generated for
the job, and `PROTECTED_DATABASES` in `migration_safety.py` independently refuses to run
migrations against a protected name even if a connection string were mis-set.

**Two independent controls, deliberately** Configuration says *connect here*; the protected-name
check says *refuse there*. A single mis-set environment variable cannot reach a retained
database, because the second control does not read that variable.

**Consequence** CI verifies migrations from an empty database to head, which is a genuinely
different and weaker assertion than adoption of a populated database. Adoption against a
populated database is verified locally against the three disposable databases, and the Phase 1
audit records which of the two each claim rests on.

---

## ADR-040 — Playwright covers only routes that exist; Chromium is the gate

**Status** Accepted

**Context** The wave forbids creating fake passing E2E tests for frontend features that do not
exist. At the close of Phase 1 the application exposes exactly three routes:
`/health/live`, `/health/ready`, `/api/v1/meta`. There is no SAP UI yet.

**Decision** `e2e/tests/smoke.spec.ts` contains **ten real tests against those three routes**
and nothing else. Firefox and WebKit projects are configured in `playwright.config.ts` but
Chromium is the only browser in the default gate; the other two are available on demand and
become gating when there is a UI whose rendering can differ between engines.

**What the smoke tests actually assert** Response shape and status, that liveness does not touch
the database, that readiness reports component status, that no unexpected console errors or
failed requests occur, and that the correlation header round-trips. Page objects
(`BasePage`, `HealthPage`) collect console errors and failed requests so a future UI inherits the
collection rather than retro-fitting it.

**Why Chromium alone for now** Three JSON endpoints do not exercise engine differences. Running
three browsers over them would triple pipeline time to assert the same thing three times — which
would be CI theatre, not coverage.

---

## ADR-041 — Error-response `instance` is sanitised, not echoed

**Status** **Accepted — closes an information-disclosure path**

**Context** RFC 9457's `instance` member names the specific occurrence, and the obvious
implementation is to echo the request path. The brief forbids exposing whether an unauthorized
record exists.

**The problem with echoing** A 403 or 404 whose body contains
`/api/v1/documents/4900012345?vendor=0001234567` has disclosed a document number and a vendor
number in a response that was meant to disclose nothing — and that body is exactly what gets
pasted into a support ticket or a screenshot.

**Decision** `safe_instance()` strips the query string entirely and replaces identifier segments
with `{id}`, via two patterns: a named-segment pattern for known entity prefixes
(`document`, `belnr`, `vendor`, `lifnr`, `customer`, `kunnr`, `attachment`, `file`, `material`,
`matnr`, `order`, `ebeln`, `account`, `hkont`, `export`, `job`) and a numeric-run pattern for any
segment of four or more digits. The result is a route **template**, not a request URL.

**Correlation carries the specificity instead** The response still identifies its occurrence
exactly — through `correlation_id` and `request_id`, which are opaque and meaningless to anyone
without log access. The full path is logged server-side where authorisation already applies.

**Residual** The named-segment list is a whitelist and a new entity route will not be matched by
name. The numeric-run fallback covers the common case, but a new route carrying a
**non-numeric** sensitive identifier must be added to `_SENSITIVE_SEGMENT`. This is a
review-checklist item for every new route, recorded in `frontend-error-contract.md`.

---

## ADR-042 — One application, one standard, enforced by tests

**Status** **Accepted — mandated by the project owner 2026-12-04**

**Context** The platform ingests many SAP T-Codes whose source formats are genuinely
inconsistent: three date formats varying **per column**, 15 currencies including a non-ISO
`RMB` alongside `CNY`, duplicate header labels, and differing fiscal variants. Left alone that
inconsistency propagates into reported financial figures.

**Decision** One standard for dates, currency, database naming, APIs, UI, reports, exports and
configuration, binding on every current and future module. Deviation requires a documented
reason approved by the project owner, recorded as an ADR.

**The part that makes it real:** the standard lives in `backend/app/standards/` as importable
code and is enforced by tests — 126 unit tests on the validators plus 8 conformance tests that
run against a **live database schema**. A standard that exists only in a document drifts; one
that fails a build does not.

**Why centralised code, not a style guide** A module that formats its own date is a defect even
when the output happens to match, because the two copies diverge eventually and silently. That
is exactly R-56 (two correlation sources) and R-02 (per-dataset date handling) — both of which
produced silent wrong behaviour, not visible errors.

**Scope boundary** `sap_bench` is **exempt and frozen**. It is benchmark evidence (1,392,252
rows, sum −1,091,062,891.25); migrating it would invalidate every measured figure in
`benchmark-results.md`. Its naming defects are documented as known and deliberately unmigrated
rather than hidden.

---

## ADR-043 — KE5Z FY2019 is a split fiscal year, not a duplicate

**Status** **Accepted — resolves blocking questions Q1 and Q2 by measurement**

**Context** KE5Z for company 6400 arrived as two extraction runs, and
`KE5Z_final_FY2019.csv` exists in **both**. The obvious reading is "two versions of FY2019,
pick one", which was recorded as risk R-01 with a **32,882,630-record (+40.2%)** phantom-record
exposure.

**What measurement showed** The two files cover **disjoint halves of one fiscal year**, because
the 31.03.2019 extraction boundary cuts the Oct–Sep fiscal year in half:

| | Posting months | Rows |
|---|---|---|
| run 1 FY2019 (periods 1–6) | Oct 2018 – Mar 2019 | 5,972,236 |
| run 2 FY2019 (periods 7–12) | Apr 2019 – Sep 2019 | 6,328,349 |

Scanning every byte of all 17 files: **0 overlapping months, 0 missing months, 177 consecutive
months (Jul 2009 – Mar 2024), total exactly 88,051,776** — matching the extraction team's
SAP-reconciled figure. Their own checks report `Duplicate keys: 0` and "no document in both".

**Decision** **Load both halves.** There is no deduplication to perform. Taking only one loses
~6 M rows — a shortfall that yields plausible wrong totals rather than a visible failure.

**Second decision: the correction overlay wins.** Run 1 ships `deliverables_corrected/` with
**exactly six** files (FY2012, 2013, 2014, 2015, 2017, 2019) in which 88 `SGTXT` values had a
TAB restored; a TAB in that field caused the value to be DROPPED (verified 2026-12-05 over all 26,554,281 rows: 88 rows differ, **0** differ in field count — the columns are NOT shifted; column 59 is empty in the primary and populated in the corrected file). These **replace** the primary
files. Run 1's own `summary.txt` predates the correction and lists the *uncorrected* names, so
following that list reintroduces the defect. FY2019 therefore exists in three places and exactly
two are wanted.

**Implementation** `backend/app/etl/ke5z_sources.py` resolves all 17 files deterministically and
**raises rather than substituting** when a file is missing. The measured per-file counts and
month windows are pinned as constants, and 23 tests reproduce the no-overlap and no-gap
arithmetic independently.

**Also confirmed here** The fiscal-variant timeline of ADR-024, from a second dataset: FY2016
ends in December, FY2017 is a 9-month stub (Jan–Sep 2017), and FY2018 onward runs Oct–Sep.

---

## ADR-044 — Company code is the authorisation boundary; plant is a filter

**Status** **Accepted — measured**

**Context** KE5Z carries both `RBUKRS` (receiver company code) and `WERKS` (plant). Both look
like four-digit site codes, and for company 6400 there is also a *plant* numbered 6400 — which
invites conflating them.

**Measured, run 1 FY2019, 5,972,236 rows**

| Field | Observation |
|---|---|
| `RBUKRS` | `6400` for **100%** of rows |
| `WERKS` | **51 distinct values** — 3700 (916,828), 3710 (896,579), 6220, 5600, 6102 … |
| `WERKS` blank | **2,830,152 rows** |
| `WERKS` = 6400 | only **600,409 rows** |

**Decision** Company-code filtering and authorisation use **the company-code field
(`RBUKRS`/`BUKRS`) only, never `WERKS`**. Plant is a separate user-facing selection filter. Both
are independently selectable; company code is the RLS boundary.

**Why this is not a style preference** Filtering company 6400 by plant would have returned
600,409 of 5,972,236 rows — **excluding ~90% of legitimate data**, including every blank-plant
row — while appearing to work. A report short by 90% with no error is the worst failure mode this
project has.

---

## ADR-045 — Vayona branding; no SAP marks

**Status** **Accepted — owner decision 2026-12-04, closes R-45**

**Decision** The UI uses the **Vayona logo and neutral Vayona branding**. The SAP logo, the
label "SAP Logon 900" (an SAP product name) and "Enterprise SAP Access" as a branded title are
**not used**.

**Retained:** T-Code conventions (`FBL1N`, `KE5Z`…) and the SAP-Logon-*style* interaction model —
selection screen, results, drill-down. That is what makes the application familiar to finance
users, and it carries no trademark exposure.

**Reasoning** The mockups placed the SAP logo in four locations within a third-party
application. Describing the content as SAP data and naming T-Codes is factual; presenting the
application *as* an SAP product is not. Neutral branding plus T-Code conventions delivers the
same user familiarity without the legal and brand exposure.

---

## ADR-046 — Local authentication now; Entra ID built, configured later

**Status** **Accepted — owner decision 2026-12-04**

**Decision** Implement **local username/password authentication now**, and **build** the
Microsoft Entra ID SSO path as a co-equal option, with tenant configuration deferred.

**Effect on the blockers** This **unblocks the start of Phase 5**, which was waiting on Q9. The
tenant id, app registration and group→role mapping are still required to *activate* SSO, but no
longer block beginning the work.

**Both paths sit behind one authentication abstraction** so neither is bolted on later.

**Local accounts carry the full ADR-018 mitigation set:** Argon2id, minimum-12 passwords screened
against breached-password lists, **mandatory MFA**, per-account and per-IP throttling with
lockout, signed single-use reset tokens, session rotation with idle and absolute timeouts, a
separate revocable "remember me" token, enumeration-resistant responses, and full audit of
login, failure, lockout, reset and MFA events.

**Residual risk R-47 stays open.** Local credentials sit outside the tenant's conditional access,
MFA enforcement and centralised leaver revocation, on an application holding vendor names,
amounts, bank details and `PERNR`. If the driver is external auditors, **Entra ID B2B guest
access** would achieve the same outcome with no local passwords — worth revisiting.

---

## ADR-047 — T-Code onboarding is additive; archived data is immutable

**Status** **Accepted — owner clarification 2026-12-04**

**Context** It was unclear whether existing T-Code datasets would be re-extracted or corrected
in place, which determines whether the platform needs merge/upsert machinery.

**Decision** **New T-Codes arrive; existing T-Codes are never updated.** Ingestion is therefore
**append-only**, and archived T-Code data is immutable.

**Consequences**
- Build **no** upsert, merge, or "latest version wins" logic for facts.
- A new `(T-Code, dataset)` pair must be absorbed by **configuration, with no schema change** —
  the registry is already built this way.
- Duplicate-handling rules apply **within** one delivery (see ADR-043), never **across**
  re-deliveries, because re-deliveries do not happen.
- `extraction_run_id` is retained per row regardless, because one delivery can span multiple
  runs — KE5Z spans two, and FY2019 straddles both.
- **Never combine records from different T-Codes** without an approved business rule. Default:
  never (Q4 open).

---

## ADR-048 — Four standardization decisions approved; Q20 remains pending

**Status** **Accepted — owner approval 2026-12-04.** Documentation only; **no code or database
change has been made under this ADR.**

**Context** `docs/architecture/standardization-gap-analysis.md` §6 listed decisions that only the
project owner could make, because each one fixes a convention across every module and a wrong
unilateral choice would be expensive to unwind. Four have now been approved and one is explicitly
held open.

### Decision 1 — Q17, column naming: two layers

> ⚠ **SUPERSEDED IN PART by ADR-049 (owner clarification, same date).** The layering in this
> table is **no longer current**: English business names now apply to the **business and fact
> table columns themselves**, and SAP field names are preserved as **provenance metadata only**.
> The table is retained as the historical record of what was approved first. **For the current
> standard see ADR-049 and `docs/architecture/standards.md` §Column naming.**

| Layer | Name used |
|---|---|
| Raw database storage | **original SAP field name**, lowercased (`budat`, `rbukrs`, `wrshb`) |
| **API and reporting** | **standardised English business alias** (`posting_date`, `company_code`, `amount_transaction_currency`) |

A **documented mapping** between SAP source fields and business aliases is maintained in
`docs/database/data_dictionary.md`, which carries a mandatory `Business alias` column.

**Consequences**
- The dictionary **is** the mapping; no module derives an alias from a field name, and an alias
  not in the dictionary cannot be exposed.
- **The alias is a projection, never a transformation.** Renaming must not change a value, type
  or meaning.
- **Never silently change an existing SAP field mapping.** Repointing a published alias is a
  breaking change requiring an API version bump.
- **Every amount alias names its currency basis.** A bare `amount` is forbidden — the archive
  carries both transaction and company currency amounts.
- The SAP field name stays discoverable via `/api/v1/meta` and the dictionary; it is hidden from
  the response body, not from the user.
- **Why storage keeps the SAP name:** the raw layer is the evidence layer. `budat` can be
  compared byte-for-byte against the extract; a column renamed at ingestion cannot, so a renaming
  defect would be undetectable.

### Decision 2 — Q18, timezone

| Concern | Rule |
|---|---|
| Database storage | **UTC** (`TIMESTAMPTZ`) |
| Application display | **IST, `Asia/Kolkata`** |
| Scope | consistently across **all modules, APIs, reports and exports** |

**Consequences**
- Audit timestamps (`created_at`, `updated_at`, ingestion-run times) are stored UTC, displayed
  IST, and **always rendered with the zone label** — `04-12-2026 14:45 IST`.
- **Business `DATE` fields are exempt and must never be timezone-converted.** `budat`, `bldat`,
  `cpudt`, `augdt`, `netdt` carry no time and no zone. Applying a zone to a posting date can
  shift it across a day boundary and move the record into the **wrong fiscal period** — a total
  that is wrong in a way nobody notices.
- Display uses the **IANA zone name**, never a hardcoded `+05:30`. India does not currently
  observe DST, but a fixed offset encodes that assumption permanently into every module, and the
  point of a single timezone standard is that the assumption lives in one place.
- A **naive datetime is rejected, not assumed** —
  `app/standards/dates.py::format_api_datetime` already raises on a missing `tzinfo`.
- Timezone is **not user-selectable** in Phase 2.

### Decision 3 — Q19, currency standardization

**`CNY` is approved as the standardized reporting currency code for the RMB/CNY grouping.**
This supersedes the "awaits owner approval" marker that stood in
`docs/data/sap_data_standards.md` §6 and partially resolves **R-39**/**R-66**.

| Approved | **Not** approved |
|---|---|
| `CNY` as the standardized code for reporting and grouping | changing any stored monetary value |
| Grouping `RMB` and `CNY` into one reporting currency | converting between currencies |
| Normalising the **code** at the reporting/API layer | rewriting the source extract |

**Consequences**
- **`source_currency_code` retains the original value permanently** — an `RMB`-extracted row
  still reads `RMB` there.
- **Original monetary values are preserved exactly.** Normalisation renames a code; it performs no
  arithmetic.
- **No monetary conversion** unless separately authorised, with an approved exchange rate and a
  conversion date stored with the result. Q19 does **not** authorise conversion.
- **Auditability is mandatory.** Any report, response or export showing `CNY` where the source
  said `RMB` must also carry `source_currency_code`. A normalised code with no audit trail is a
  silent restatement of a financial figure.
- The map stays **centralised** in `app/standards/money.py::NON_ISO_ALIASES`.
  `normalise_currency_code()` still **refuses `RMB` by default**; aliasing is opt-in per call
  site, so an unreviewed code path cannot silently relabel a currency.
- **Why the grouping was needed:** `RMB` and `CNY` are one currency under two labels. Left
  unnormalised, a currency-grouped total splits into two rows a finance user would read as two
  currencies, and neither reconciles against an SAP screenshot showing the combined figure.

### Decision 4 — Q21, export threshold

| Result row count | Format |
|---|---|
| **below ~1,000,000** | single **Excel** workbook (`.xlsx`) |
| **above ~1,000,000** | **partitioned CSV**, delivered as one archive |

**Consequences**
- **Users are notified** of the selected format and the partition count **before** the export
  starts, and of the delivered row count after it completes.
- **Excel's actual worksheet limit — 1,048,576 rows including the header, so 1,048,575 usable
  data rows — is respected absolutely.** The ~1 M threshold sits deliberately below it, leaving
  headroom; the hard limit is never used *as* the threshold and never discovered at write time.
- **Truncation is forbidden.** If the data does not fit the chosen format, the format changes —
  the data does not. A partial workbook is never delivered.
- Format selection is **deterministic and precedes writing**, driven by a `COUNT(*)` under the
  same filters and the same authorisation predicate as the data query.
- Export runs under the **same row-level security** as the query, filtered on `BUKRS`/`RBUKRS`,
  **never `WERKS`** (ADR-044). Export is not a bypass route.
- Threshold and partition size are **centralised configuration**, never per-module constants.
- Specified in full in `docs/export/export_standards.md` (new). **No export code exists**; B9 and
  B10 remain unmeasured and block sizing.

### Explicitly pending — Q20, duplicate SAP column mapping

**Status** **Open — needs the Extraction Team.** The owner's instruction: *"Do not guess SAP
business semantics. Do not rename production columns until the Extraction Team confirms their
meaning."*

| Pair | Columns | Unknown |
|---|---|---|
| Vendor | `lifnr_p028`, `lifnr_p084` | which is the vendor and which the alternative payee |
| User | `usnam_p024`, `usnam_p037` | which is the entering and which the changing/parking user |
| Clearing status | `clr_status_p029`, `clr_status_p100` | both derive from an ALV icon column; neither maps to a named SAP field |

**Consequences while pending**
- **No business alias is assigned.** The dictionary's alias cell reads `⚠ Q20 PENDING`, not a
  plausible guess.
- **No production rename.** The `_pNNN` names stay exactly as extracted in the frozen
  `sap_bench` table.
- **No production fact table may expose these six columns**, because standards §3.8 forbids
  `_pNNN` in production. This is a **sequencing dependency** on Q20, not merely a documentation
  gap.
- **No UI column, report column or export column** for them.
- A wrong guess is worse than an absent one: it would silently mislabel a vendor on every report
  and export using the field, and would be believed, because a column headed `vendor_code` looks
  authoritative in a way `lifnr_p084` does not.

### Clarification 2026-12-04 — ADR-049 supersedes Decision 1's layering

Decision 1 (Q17) as recorded above placed the SAP field name in the **storage** layer. The owner's
*Global English Column Naming Standard* of the same date **moves the English business name into
the business and fact table columns themselves**. See **ADR-049**. The mapping requirement, the
"projection not transformation" rule and the Q20 pending status are all unchanged; what changed is
which layer carries which vocabulary.

### Scope of this ADR

Documentation changes only. Files updated: `CLAUDE.md`, `docs/architecture/standards.md`,
`docs/database/data_dictionary.md`, `docs/api/api_standards.md`,
`docs/data/sap_data_standards.md`, `docs/frontend/design_standards.md`,
`docs/architecture/standardization-gap-analysis.md`, `docs/risk-register.md`, this register.
Created: `docs/export/export_standards.md`.

**No migration was written, no schema was altered, no production data was modified, and no
application code was changed under this ADR.** Implementing Q17's alias layer, Q18's IST
formatter, Q19's normalisation call sites and Q21's export engine is Phase 2 work that has not
started.

---

## ADR-012 — Locust over k6

**Status** Accepted

k6 is AGPL-3.0; Locust is MIT and Python, sharing the stack's language so scenarios can reuse API
clients and fixtures.

---

## ADR-013 — Parameterised SQL on hot paths

**Status** Accepted

SQLAlchemy 2 for schema, migrations, metadata and admin CRUD. Hot retrieval paths (W1–W6) use
hand-written parameterised SQL for predictable plans at 122 M rows and partition-pruning control.
**Never** string-concatenated SQL — the T-Code engine composes from a validated whitelist of
columns and operators, so configuration cannot inject SQL.

---

## ADR-049 — English business column names everywhere application-facing

**Status** **Accepted — owner clarification 2026-12-04.** Documentation and plan revision only;
**no code, schema or production data change has been made.**

**Context** ADR-048 Decision 1 (Q17) established two naming layers, with SAP field names retained
as the *storage* column names and English aliases exposed at the API. The owner then clarified
that English business names must apply to the **database business/fact table columns** as well,
and that **no SAP technical field name may be exposed as an application-facing column name**.

**Decision** The naming standard is now single-vocabulary for everything a user or API consumer
can reach:

| Layer | Vocabulary | Application-facing? |
|---|---|---|
| Business / fact table columns | **English business names** | **YES** |
| API request **and** response fields | English business names | **YES** |
| Frontend headers, filters, **search fields** | English business names | **YES** |
| Reports, dashboards | English business names | **YES** |
| Excel and CSV exports | English business names | **YES** |
| **Source metadata and provenance mappings** | **original SAP field names** | **no** |

Owner-prescribed names: `BUKRS`→`company_code`, `LIFNR`→`vendor_code`, `KOSTL`→`cost_center`,
`WERKS`→`plant_code`, `BUDAT`→`posting_date`. **Spelling is US English.**

**Consequences**

- **One English name is shared across T-Codes only where business equivalence is verified.** This
  required **replacing** ADR-048's rule *"Two SAP fields must never share an alias"*, which would
  have made the owner's rule 2 impossible: `GJAHR` and `RYEAR` are both fiscal year, and `MONAT`,
  `PERIO` and `POPER` are all posting period. The replacement rule permits sharing **only** with a
  recorded approval reference.
- **Provenance is preserved by a different mechanism, not weakened.** The original reason for
  SAP-named storage was byte-level traceability to the extract. That is now carried by the
  registry's `sap_field_name` / `source_provenance` and by the ingestion audit recording source
  file, header text and column position per column. **The check moves into the audit; it is not
  dropped.**
- **Enforcement is structural.** The registry gets
  `CHECK (business_column_name <> sap_field_name)` plus a known-SAP-field blocklist in the
  application validator, so a compliant-looking but SAP-named column cannot be approved. A
  US-spelling check rejects `centre`.
- **Filters and search fields are in scope.** A filter whose query parameter is `?budat=` leaks an
  SAP field name into a bookmarkable URL, so it violates the standard even though nothing renders.
- **Cost is near zero now and would not have been later.** The production fact schema does not
  exist: there is no column to rename, no API consumer to break, no report to re-point.
  `sap_bench` is frozen, `PROTECTED` and not application-facing, so it is untouched.
- **Five British spellings were corrected** in the data dictionary (`cost_centre_code` →
  `cost_center`, `profit_centre_code` → `profit_center`). The other 59 names already complied.
- **Q20, Q22 and Q23 remain PENDING.** `LIFNR → vendor_code` is the approved name for the
  *concept*; it is **not** applied to `lifnr_p028` / `lifnr_p084`, because which of the two
  carries it is exactly what Q20 does not know. Naming one of them `vendor_code` would be the
  guess the standard forbids.
- **Two new questions arise from the clarification**, both logged and neither blocking Phases 1–4:
  **Q26** — must `tcode_selection_config`'s field columns hold `posting_date` or `budat`? (It must
  be the English name, since generated SQL references the real column; that makes it a config-table
  **data** change, which is why it sits in Phase 5.) **Q27** — `ME2N.bedat` is the purchase-order
  document date, **not** a posting date, so it must not be named `posting_date`.

**Explicitly not authorised by this ADR:** Phases 5 and 6 of the column-matching plan, and any
production database modification.

**Scope** Documentation and plan revision only. Files updated: `CLAUDE.md`,
`docs/architecture/standards.md`, `docs/architecture/column-matching-engine-plan.md`,
`docs/database/data_dictionary.md`, `docs/api/api_standards.md`,
`docs/data/sap_data_standards.md`, `docs/frontend/design_standards.md`, `docs/risk-register.md`,
this register. **No migration, no schema change, no production data change, no application code
change.**

---

## ADR-050 — Real FI datasets loaded; ADR-005's React + TanStack stack implemented

**Date** 2026-12-05 · **Status** Accepted (implemented and measured)

### What changed

Three real archived datasets were loaded into a new fact table, and the
frontend was migrated to the stack this register had already accepted.

### Part A — the documented stack was not the built stack

Measured 2026-12-05: `research.md` §5 records **React + TypeScript + Vite**
and **Tailwind/shadcn** as *Accepted*, and **ADR-005** accepts **TanStack
Table + TanStack Virtual**, with nothing superseding either. The frontend as
built was **vanilla ES modules with a hand-written `<table>` and no build
step** — approximately 5,800 lines across 11 JS files.

Neither side had recorded the divergence. The vanilla implementation had its
own coherent rationale, stated in `frontend/src/index.html`: *"No build step.
No bundler. No npm dependencies… we are not adding hundreds of unaudited
packages to a read-only archive viewer."*

Two facts decided it:

* **ADR-005's reason still holds and was unmet.** It chose TanStack
  specifically for **column virtualisation**, because the datasets are wide —
  measured, FBL1N_6400 has 177 columns, FBL3N_1885 has 178, and ME2M_6400's
  column map describes 615. A hand-written table renders every `<td>`; at 615
  columns the browser, not PostgreSQL, becomes the bottleneck.
* **The dependency objection was measured and did not hold.** The install is
  **73 packages with 0 known vulnerabilities**, not "hundreds of unaudited
  packages". esbuild's postinstall script was left **unapproved** — verified
  by execution that esbuild works without it, so no arbitrary install script
  runs.

**Decision** Migrate, as ADR-005 and research.md §5 already specified.
React 19 + TypeScript 5.9 (strict, `noUncheckedIndexedAccess`,
`exactOptionalPropertyTypes`) + Vite 7 + TanStack Table 8 / Virtual 3.

**Measured result** Row AND column virtualisation: **22 row elements rendered
for a 1,392,252-record dataset**. TypeScript strict passes with 0 errors;
production build 329 kB JS / 98.8 kB gzipped in 859 ms.

**What was NOT adopted** Tailwind/shadcn. The existing `tokens.css` design
tokens are reused directly, so the two frontends look alike and the brand
(Vayona, neutral — never an SAP logo) is unchanged. Adopting a second styling
system would have been a separate, unforced change.

**The vanilla frontend was retained** at `frontend/src` during the migration
and served when no build existed. It was **deleted on 2026-12-05 once React
reached parity** — see Part F below, which records why the fallback itself
was a hazard.

**Consequence** The project now has a build step. `frontend/dist` must be
built before the backend serves the React application.

### Part B — real data, and a constraint that had to change

| Dataset | Rows | Company | Currency | Date form (PROVEN) |
|---|---|---|---|---|
| FBL1N_6400 | 1,392,252 | 6400 | INR | `MM/DD/YYYY` + ISO |
| FBL3N_1885 | 126,874 | 1885 | LKR | `MM/DD/YYYY` |
| FBL5N_1885 | 830 | 1885 | LKR | **`DD.MM.YYYY`** |

**1,519,956 real records**, each reconciled **to the cent against its own
source file**, computed independently rather than read back from the
database. FBL1N sums to **−1,091,062,891.25**, matching the protected
`sap_bench` reference exactly — without touching that database.

FBL5N's `DD.MM.YYYY` was **proven, not assumed**: over all 830 rows, field 1
reaches **31** while field 2 never exceeds **12**. Reading it month-first
would return the wrong date silently for the 1st–12th of each month.

Columns are resolved **by label, never by position**: all 13 mapped labels
appear exactly once in all three delivered headers, while their positions
disagree completely (`Company Code` at 0 / 5 / 18). Matching all three
headers simultaneously is what caught `G/L Account` being wrongly scoped to
FBL1N alone in the first draft.

**Deliberately unmapped:** vendor (Q20 open), payment date (Q22 open), and
line item number — FBL3N has `Item` at two positions and FBL5N separates
`Line item (BUZEI)` from `Line item ID (BUZID)`, so they are not proven
equivalent. A test asserts these stay blocked.

### Part C — `document_date` made nullable (migration 0028)

The first full FBL1N import **rejected 75 records**, every one for the same
reason on the same column: `DATE_IMPLAUSIBLE_YEAR` on `document_date`. The
values are SAP typing slips — `1010-04-19`, `0201-02-13`, `211-…` — thirteen
distinct bad years with valid months and days.

`posting_date` was **valid in all 75**, and they carry **−26,576,677.50
INR**.

Rejecting them discarded financially sound records to punish one field, which
owner §18 forbids. **Repairing the year from `posting_date` was considered,
measured and refused**: the month and day match `posting_date` in **0 of 75**
records (document `1010-04-19` against posting `2010-08-20`), so
`posting_date` cannot supply the year by correspondence — a repair would
fabricate a business fact, not recover one.

**Decision** `document_date` becomes nullable, paired with a NOT NULL
`document_date_quarantined` flag and a CHECK that the two agree. The UI
renders **"corrupt in source"**, never a blank: a blank meaning *"none
supplied"* and a blank meaning *"an impossible value was supplied"* are
different facts. `posting_date` stays NOT NULL — it anchors the fiscal period.

**Measured result** All **1,392,252** records load, 0 rejected, 75 flagged.

### Part D — a defect the tests could not catch

The first browser render produced a grid whose columns were **crushed and
misaligned with their headers** — the `<thead>` used table layout while the
virtualised body rows used `display: flex`, so the two width models
disagreed. Every assertion passed: the rows were present, the totals were
right, the console was clean. **Only the screenshot showed it.**

Recorded as a standing lesson: *a grid can be correct in every value it holds
and still be unreadable. Assertions check data; a screenshot checks the
product.*

### Part E — the remaining screens ported; four defects only execution found

The React migration was completed on 2026-12-05 by porting the T-Code
landing, selection and results screens, plus a hash router. **41 of 41**
Playwright tests pass (10 smoke + 23 journey + 8 §16 evidence captures). The
real-data archive browser still reconciles to **−1,091,062,891.25** over
1,392,252 FBL1N records.

Four defects were found, none by reading the code:

**1. The login selectors did not match the contract.** The ported Login view
used `#username` / `#password` / `button[type="submit"]`; the page objects
require `#login-username`, `#login-password`, `.login-submit`, and a
`button[aria-label="Show password"]` toggle that did not exist at all.
**All 31** non-smoke tests failed at step one. A missing feature and a
renamed selector are indistinguishable from a failing locator.

**2. The request field names were invented, and the server ignored them
silently.** `ExecuteRequest` declares `fy_from` / `period_from` / `fy_to` /
`period_to`; the client sent `fiscal_year_from` and friends. Pydantic
**ignored the unknown keys** and the server answered *"Missing mandatory
field(s): Fiscal Year From, …"* — a request that looked complete and arrived
empty. `sort` was likewise a list of `"column:asc"` **strings**, not objects,
and only ascending is accepted because the keyset builder refuses a
descending cursor.

**3. A decoration changed a column's name.** The sort indicator was a `<span>`
holding `↕`, which put the arrow inside the header's `textContent`: a caller
asking for `"Accounting Document"` received `"Accounting Document ↕"` and
matched nothing. The column was correct and present; only its **name** had
been changed by a decoration. Moved to a CSS `::after` marker, which renders
identically and leaves the accessible name and text content alone.

**4. Ten CSS custom properties were invented rather than read.** `app.css`
referenced `--color-surface`, `--color-border`, `--color-text-muted` and
seven more; `tokens.css` defines `--surface-card`, `--border-default`,
`--text-secondary`. **An undefined custom property yields nothing and the
element renders unstyled** — so the landing screen showed correct content
with no cards, no borders and no accent colour, and nothing failed. This is
the project's own *"look for the existing mechanism"* rule: a design system
already present is not improved by a parallel set of names.

Two further issues were visible only in the screenshot, as in Part D:
`fiscal_year` rendered as **`2,019`** (the server correctly declares it
`integer`; a thousands separator in a year is simply a wrong value, and the
same holds for a period and a line-item number — these are identifiers, not
quantities), and the landing cards showed ISO coverage dates where the
display standard is `DD-MM-YYYY`.

**Also corrected:** `test_production_requires_password` passed **vacuously**
in the documented run configuration. It removed `DB_PASSWORD` from its own
dict, but a name absent from `env_map` falls through to
`build_secret_provider`, which reads the ambient `SECRETS_DIR` — so a real
provisioned secret satisfied the requirement and the refusal was never
reached. It now supplies an explicit empty provider, and the refusal was
**mutation-tested**: removing the check makes the test fail, restoring it
makes the test pass.


### Part F — the vanilla frontend deleted, and the fallback with it

With all **41** Playwright tests passing against React, the pre-React vanilla
application (`frontend/src`, 17 files, 316 KB) was deleted. `tokens.css` is
**byte-identical** in both trees (sha256 `8f2650f179050886…`, 9,644 bytes),
so the Vayona design system survives in `frontend-react/src/styles/`; the
built `frontend/dist` was verified self-contained, with **0 of 32** sourcemap
sources referencing the deleted tree.

**The silent fallback was removed with it.** `main.py` chose
`frontend/dist` if a build existed and `frontend/src` otherwise. That reads
as resilience and behaves as concealment: during this migration the server
quietly served the **old application** through a full round of verification,
and nothing reported that the build being asked for was absent. The two
outcomes — *"the new build is serving"* and *"the new build is missing and
you are looking at the old one"* — were indistinguishable from the outside.

`FRONTEND_DIR` is now unconditionally `frontend/dist`. A missing build skips
the mount and `/app` answers **404**, which is a legible failure. Same class
as the measured defects above: a mechanism that cannot fail visibly cannot be
trusted when it reports success.

---

## ADR-051 — Keyset pagination requires a surrogate tiebreaker

**Date** 2026-12-05 · **Status** Accepted · **Owner decision §5**

### Context

An intermittent Playwright pagination failure was investigated rather than
dismissed. It exposed a **real data-loss defect**.

The keyset paged on the business key `(company_code,
accounting_document_number, fiscal_year, line_item_number)`. That key is
**deliberately not unique** here: migration `0021` removed the uniqueness
constraint because *"a business-key uniqueness constraint makes legitimate
historical duplicates unstorable"*, and the fixture carries two
`SAME_KEY_OTHER_VALUES` pairs to prove it.

A strict `(key) > (cursor)` predicate **skips every row whose key equals the
cursor**. Measured over the 100-row fixture, page sizes **1, 2, 4, 7, 8, 14
and 16** each lost records (page size 1 lost two); sizes 3, 5, 6, 9–13, 15
and 17–30 did not. The user saw fewer records than the archive holds, with
no error.

**The intermittency was never randomness** — it was whether a page boundary
landed on the first member of a duplicate pair.

### Decision

Append `fact_id` (surrogate `bigint NOT NULL`, verified unique) to every
keyset ordering and to the projection, since the cursor is read back out of
the returned rows. Re-measured across page sizes 1–30: **0 lost, 0
repeated**. Mutation-tested: removing only the tiebreaker fails the
regression with *"4 lost, 0 unexpected"*.

### Consequence

**A business key may never order a keyset in this archive.** Duplicate
business keys are legitimate historical data, so any ordering built from
business columns alone is partial, and a partial ordering silently loses
rows at page boundaries. This generalises to the real `sap_fi.line_item`
table and to every future T-Code.

### Also decided — the e2e suite runs SERIALLY, with no retries

`fullyParallel: true` with unlimited workers was justified by the comment
*"no accidental reliance on shared state"*, which was untrue: every spec
drives one database and one published dataset version. Measured — parallel:
intermittent failures; serial: **41/41 on every run**. `retries` is set to
**0** everywhere, including CI: a retry converts an intermittent failure
into a green run and destroys the evidence. The cost is ~16 seconds.

**Not claimed:** that this defect caused the specific red test observed.
That was never reproduced with the fix in place and is retained as an
unresolved intermittent issue. See
`docs/reports/pagination-investigation-2026-12-05.md` §5.

## ADR-052 — FBL3N@1885 and FBL5N@1885 mapping approved; reports executable

**Date:** 2026-12-06 · **Decided by:** project owner (in session:
*"enable FBL3N and FBL5N execute also"*, option *"Approve + proper import"*)

### Context

Both datasets were in `sap_fi.line_item` only as TRIAL loads
(`TRIAL_FBL3N_1`, `TRIAL_FBL5N_1`): no claim, no fence, no reconciliation,
no publication, and mapping version `real-fi-label-resolved-v1`
(*layout-verified, not owner-approved*). Report execution refused both with
*"no approved source mapping"*. The trial chain also truncated over-long
codes, read an empty amount as `0.00` and rounded excess precision.

### Decision

1. The 13 shared FI columns are **owner-approved** for FBL3N_1885 and
   FBL5N_1885 (`app/datasets/real_fi_report.py`, mapping version
   `real-fi-owner-approved-v1`). Each is resolved by a delivered-header
   label present exactly once. FBL3N is `LABEL_ONLY`, so its mappings carry
   **no** SAP field name; FBL5N's header names them. `XBLNR` gets its own
   concept `reference_document_number` (id 1022), never `ZUONR`'s.
2. Both files were **re-imported** from `Data/` through a fenced,
   claimed, reconciled chain (`app/importer/real_fi_import.py`,
   `scripts/provision_real_fi.py`) that **rejects** what the trial chain
   altered, and publishes only if nothing was rejected, the checkpoint
   equals the records consumed and the database totals match the parser
   to the cent. The trial rows were **not modified**.
3. Not covered: line item number, vendor (Q20), payment date (Q22),
   customer, and fiscal-period **filtering** (R-48 — displayed, refused as
   a filter).

### Measured result (sap_provision_test)

| Dataset | Source | Loaded | Rejected | LKR parser = database | Version |
|---|---|---|---|---|---|
| FBL3N_1885 | 126,874 | 126,874 | 0 | 180,459,457.08 | `dsv-fbl3n_1885-rfi552102610a` PUBLISHED |
| FBL5N_1885 | 830 | 830 | 0 | 170,405,737.45 | `dsv-fbl5n_1885-rfif5d9817617` PUBLISHED |

Both totals equal the independent parse-only dry run taken earlier.
FBL1N@6400's real rows are unchanged (1,392,252, −1,091,062,891.25).

### Consequences, each found by running it

* **Archive browser would have doubled** both datasets (trial + import):
  `_VERSION_VISIBLE` now hides registered-unpublished versions and, once a
  T-Code has a published version, every other row. Mutation: removing it
  reports **253,748** against 126,874.
* **Export count was never version-scoped** while its rows were; it agreed
  only because the synthetic table held one version. Fixed. Mutation fails
  the pinning test.
* `ClaimStore.advance` **adds** to the checkpoint; the first run passed a
  running total and overshot. Caught by the import's own
  `checkpoint_consistent` check before any real data was loaded.
