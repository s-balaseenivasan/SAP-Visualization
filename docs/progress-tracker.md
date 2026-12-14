# Progress Tracker

**Last updated** 2026-12-04 (Phase 1 Wave 1.6 complete — **Phase 1 foundation complete**)
**Current phase** Phase 1 — Foundation (Waves 1.1–1.5 complete; 1.6 next)
**Overall status** 🟢 **Phase 1 Waves 1.1–1.5 COMPLETE. 424 tests passing.**

> **Architecture verdict: Option A (PostgreSQL 18 only) is confirmed**, conditional on one design
> rule — dashboards must read pre-aggregated summary tables, never live fact scans. Measured
> 100–170× speedup with exact reconciliation. Neither ClickHouse nor DuckDB is required.

This file is the resume point after any interruption. Read it first.

---

## 1. Phase status

| Phase | Name | Status | Progress |
|---|---|---|---|
| **0** | **Discovery and research** | ✅ **Complete, approved** | 9 of 11 benchmarks run |
| **1** | **Foundation + selection engine** | ✅ **6 of 6 waves complete — foundation complete, NOT production-ready** | **564 tests passing, 92.09% coverage**; 7 live-data validations |
| 2 | Dataset and metadata engine | ⏳ Not started | — |
| 3 | Database, storage, KE5Z slice | ⏳ Not started | B2/B3/B5 now done; Q1/Q2 still pending |
| 4 | ETL engine | ⏳ Not started | — |
| 5 | Auth and authorisation | ⏳ Not started | Blocked: Q9 |
| 6 | Dynamic T-Code engine | ⏳ Not started | — |
| 7 | Enterprise frontend | ⏳ Not started | — |
| 8 | Dataset onboarding | ⏳ Not started | 8.7 blocked: Q1, Q2 |
| 9 | Reporting and export | ⏳ Not started | — |
| 10 | Large-scale validation | ⏳ Not started | — |
| 11 | Production readiness | ⏳ Not started | — |

## 1A. Phase 1 progress

| Wave | Scope | Status |
|---|---|---|
| 1.1 | Project structure **+ selection engine core** | ✅ **Complete** |
| 1.2 | **Env config, secrets, roles, logging, health** | ✅ **Complete** |
| 1.3 | **PostgreSQL provisioning + 14 schemas** | ✅ **Complete** |
| 1.4 | **Alembic migration framework** | ✅ **Complete** |
| 1.5 | **Error taxonomy, handlers, correlation IDs** | ✅ **Complete** |
| 1.6 | CI/CD, Pytest + Playwright skeletons | ⏳ **Next** |

### Wave 1.1 delivered

**Selection modes A (date) / B (fiscal period) / C (combined)**, configured per
`(t_code, dataset)` — never hardcoded. Purchasing and QM get Mode A only because they genuinely
have no posting period; FI/CO get all three.

| Measured | Result |
|---|---|
| Unit tests | **50 passed, 0 failed** |
| Live-data validations | **7**, against 1,392,252 real rows |
| Mode A keyset page | 1,787 → **51 buffers, 0.282 ms** |
| Mode B fiscal page | **61 buffers, 0.282 ms** |
| Cross-year fiscal dashboard | **131×** faster from summary, exact reconciliation |
| Partial-month hybrid | **exact match** |

**Q12 resolved.** Not a data defect — company 6400 changed fiscal year variant on **2017-10-01**.
A deterministic rule reproduces `(GJAHR, MONAT)` from `BUDAT` for **all 1,392,252 rows, zero
violations**. SAP period filtering **enabled** for FBL1N 6400; still gated for 6 unprofiled
datasets (R-48).

**Cross-year fiscal ranges**: the naive two-`BETWEEN` form returns **0 rows**, the `OR` form
returns **129,535** spanning the wrong period — against a correct **66,906**. Both fail silently.
Hence ADR-023 and a permanent regression test.

### Wave 1.2 delivered

Environment separation, typed settings, secret handling, DB roles, RLS enforcement, structured
logging, health endpoints, env templates.

| Measured | Result |
|---|---|
| Tests | **199 passing** (50 + 79 + 38 + 19 integration), 0 failed |
| Unsafe production configs rejected | **13 / 13** |
| RLS with no scope set | **0 rows — fail-closed** |
| RLS cross-company read attempt | **0 rows leaked** |
| App role write / DDL / disable-RLS / drop-policy | **all denied** |
| Reporting role after guard fix | `statement_timeout=1min`, read-only **on**, writes rejected |
| Scope injection payload | stored as inert data; table intact |
| Secret in logs / tracebacks / errors / DSN | **never present** |

**Observed during the wave:** the PostgreSQL service restarted, emptying the three `UNLOGGED`
staging tables (`sap_bench` 14 GB → 3.4 GB). **No evidence lost** — all permanent tables
survived and the headline measurements were re-verified after the restart (0 variant
violations, 66,906 cross-year rows). Logged as **R-51** with a consequence for Phase 4
resumable imports. The server configuration itself was **not** modified.

**Two real bugs found and fixed** — both would have shipped silently:

1. **Role guards did not inherit** (R-49). `ALTER ROLE … SET` on a NOLOGIN group has no effect on
   member login roles. A reporting login role had **no statement timeout and could write**.
   Only `show statement_timeout` *as that role* revealed it.
2. **Prefixed secrets escaped redaction** (R-50). `` fails after `_`, so `DB_PASSWORD=…` and
   `AZURE_CLIENT_SECRET=…` — the usual spellings — were logged in plaintext.

### Wave 1.3 delivered

14 schemas, roles, grants, default privileges, RLS enforcement, partition/view/matview bypass
prevention, repeatable migrations.

| Measured | Result |
|---|---|
| Tests | **278 passing** (199 + 79 provisioning), 0 failed, 0 warnings |
| Schemas created | **14 / 14**, all owned by `sap_migration` |
| Migration idempotency | 3 consecutive runs + fresh-install, all clean |
| Security posture | **all four checks = 0** |
| Privilege-escalation attempts blocked | 15 / 15 |
| `sap_bench` | **intact** — 1,392,252 rows, reconciliation exact |

**Three real leaks found and closed** — all by testing the bypass routes you listed:

1. **Child partitions do not inherit RLS** (R-52, Critical). Parent returned 2 rows scoped
   correctly; the **child partition returned 3 rows across both companies**. Partition names are
   predictable, so this was reachable by guesswork.
2. **Materialised views cannot enforce RLS** (R-53). A matview over a protected fact table
   returned both companies — and default privileges granted every new matview to
   `sap_worker`/`sap_reporting` automatically.
3. **Guarded `CREATE` left roles non-conformant** (R-54). `sap_app` still had `INHERIT` from Wave
   1.2 because `CREATE ROLE … NOINHERIT` was skipped by `IF NOT EXISTS`.

**R-51 investigated and my earlier report corrected:** there were **two** restarts, not one — a
clean stop at 15:32 **and a genuine crash recovery at 15:56**. A clean restart does *not* truncate
UNLOGGED tables; crash recovery does. The ungraceful-stop cause remains undetermined.

### Wave 1.4 delivered

Alembic framework with secure credential loading, drift detection, safe baseline adoption,
concurrency protection and a migration safety policy.

| Measured | Result |
|---|---|
| Tests | **313 passing** (278 + 35 migration), 0 failed, 0 warnings |
| Revisions | **6**, single head `0006`, linear history |
| Fresh install | **~1.0 s** (994 / 1070 / 1061 ms over 3 runs) |
| Repeat `upgrade head` | 0 revisions applied — idempotent |
| Drift detection | 3 injected defects, **3 detected** |
| Protected-target refusal | `sap_bench`, `postgres`, `template*` |
| Concurrency | advisory lock serialised two simultaneous runs |
| Security posture on fresh DB | **all four = 0** |

**Two real defects found:**

1. **R-55 — `sap_worker` kept direct partition grants.** R-52 was reported closed in Wave 1.3;
   it was closed for two of three roles. The new adoption verifier refused the Wave 1.3 database
   and named the gap. Fixed in revision `0006`.
2. **Revision `0005`** — `sap_config.company_fiscal_variant` carries `bukrs`/`source_system` but
   had no RLS, caught by the posture check on a *fresh* database.

**Responsibility split (ADR-031):** cluster roles → `db/bootstrap/`, schema evolution → Alembic.
`db/sql/002` is superseded; `V*.sql` retained read-only as baseline provenance.

**`sap_bench` confirmed never managed by Alembic** — it has the 14 schemas from Wave 1.3's V001
but no `alembic_version` table, and its data is intact (1,392,252 rows).

### Wave 1.5 delivered

Error taxonomy, RFC 9457 contract, SQLSTATE mapping, correlation propagation, retry policy,
migration immutability enforcement.

| Measured | Result |
|---|---|
| Tests | **424 passing** (313 + 111), 0 failed, 0 warnings |
| Error categories | **37** across all 20 required areas |
| SQLSTATE mappings | **31** explicit + class fallback |
| Leak check (live app) | secret, path, exception type, traceback — **all absent** |
| Concurrent isolation | **60 requests, 0 correlation mismatches** |
| Log injection | `bad
value`, 500-char header — both rejected and replaced |
| Empty result | **HTTP 200**, not an error |
| Retry safety | 15 categories never retried; backoff jittered |

**One real defect found (R-56).** Wave 1.2's `logging.py` and Wave 1.5's `context.py` each owned
a correlation ContextVar. The formatter wrote its own empty value and the extra-field loop
skipped the key — so **`correlation_id` silently vanished from every error log** while
`request_id` survived. A user quoting their on-screen support reference would have matched
nothing. Found because a test passed in isolation and failed in full-suite order. Fixed by making
`app.core.context` the single source (ADR-036).

**§2 migration immutability resolved.** The 0003 amendment reached **only disposable local
databases** — no shared or production environment exists, and `sap_bench` was never
Alembic-managed. All three test databases show **0 residual partition grants**, so revision 0006
brought them to the same end state as a fresh install. No history inconsistency. Revision **0007**
now records a SHA-256 per revision file; `verify` detects any later amendment — proven by
amending 0005 (detected) and reverting it (clean).

**§3 database retention** — all four retained, documented in `docs/test-databases.md`.

### Wave 1.6 delivered

CI/CD pipeline configuration, quality gates, pytest framework, Playwright E2E. **Closes Phase 1
foundation development. This is not application production readiness.**

| Measured 2026-12-04 | Result |
|---|---|
| Tests | **564 passing**, 0 failed, 1 known third-party warning (R-58) |
| Branch coverage | **92.09%** (was 86%); gate `fail_under = 88` |
| Ruff | **All checks passed** (64 findings resolved: 42 auto, 2 behavioural, 5 reviewed exclusions) |
| Mypy | **Success, no issues in 24 source files** (10 errors fixed; 4 `type: ignore` removed, 0 added) |
| Bandit | **0 HIGH**, 2 MEDIUM, 3 LOW — all five individually reviewed |
| Secret scan | **0 findings** across the source tree |
| Playwright | **10 passed** (Chromium) |
| Injection corpus | **15 hostile identifiers, all rejected**; 7 legitimate accepted |
| RLS tests selectable | **36** (`rls` marker added) |
| Alembic | head **0008**, single head, all 4 databases retained |
| `sap_bench` | **1,392,252 rows, sum −1,091,062,891.25** — re-verified, 0 `alembic_version` tables |
| Drift detection | clean DB **PASS**; drift fixture **FAIL (5 errors)** — proven both directions |

**Four defects found, all closed.** Every one came from *executing* something rather than reading
it:

- **R-57** — sync FastAPI endpoints lost the support reference on 500s, because
  `run_in_threadpool` does not carry the middleware's `ContextVar`. Found by a new API-level
  test. Exactly the responses a user reports to support had no reference to quote.
- **R-59** — `KeyboardInterrupt`, `SystemExit` and `CancelledError` were mapped to
  `GEN_500 Unexpected error`. Hidden for a whole wave behind `pytest.raises(Exception)` — an
  assertion that could not fail. Found by `ruff`'s `B017` forcing it to be made specific.
- **R-60** — the CI workflow would have failed on first push **four ways**: a formatter check
  failing on 31 files, 2 lint errors outside the locally-checked paths, a bandit invocation
  exiting 1 on reviewed findings, and a secret scan dying with `MemoryError` after trying to read
  **144 GB** of SAP CSVs. All invisible to reading the YAML.
- **R-61** — `/openapi.json` stayed public when `/docs` was closed, publishing the full schema in
  production.

**R-62 was the most serious, and no gate could have caught it.** `.gitignore` did not exclude
`Data/`, `Templates/` or `UI Refer/`. A first `git add -A` would have staged **144 GB** of
confidential SAP extracts into permanent history. Found by *verifying* a pre-push checklist line
instead of writing it down as done.

**Coverage rose where it mattered.** The three low modules were not untestable plumbing — they
were gaps in code that enforces something: `migrate_cli` 44%→88% (the blind-stamp refusal and
protected-database guards), `redaction` 74%→96% (the SAP-sensitive-key branch protecting IBAN,
SWIFT, GSTIN, PAN, PERNR), `registry` 55%→100% (the R-48 period-filtering gate is now
test-enforced).

**The CI pipeline has never executed remotely.** No git repository exists; pushing requires
approval. YAML is valid, 14/14 actions SHA-pinned, `contents: read`, and every gate command
passes locally — but no run has happened, and the runner-only paths are unverified.

**Phase 1 audit:** `docs/phase-1-completion-audit.md` — requirement-to-implementation-to-test
traceability across all six waves, each item marked Implemented-and-verified / Implemented-not-
fully-verified / Planned / Blocked / Deferred.

## 2. Phase 0 waves

| Wave | Objective | Status | Output |
|---|---|---|---|
| 0.1 | Repository audit | ✅ Complete | `existing-system-audit.md` |
| 0.2 | Data folder audit | ✅ Complete (snapshot) | `data-inventory.md`, `data-profiling.md` |
| 0.3 | SAP business requirements | ✅ **Complete** | `tcode-requirements.md` — selection specs for 12 T-Codes from `UI Refer/SAP Visualization Report.xlsx` |
| 0.7 | UI reference review | ✅ **Complete** | `ui-design-review.md` — 4 mockups reviewed; scope conflict raised |
| 0.4 | Technology research | ✅ Complete | `research.md` — 23 cited sources |
| 0.5 | Architecture alternatives | ✅ Complete | `architecture.md`, `decision-register.md` |
| 0.6 | PoC benchmarks | 🟢 **Executed (partial)** | `benchmark-results.md`, `infrastructure-sizing.md` |

---

## 3. Benchmark status

| # | Benchmark | Status | Headline result |
|--:|---|---|---|
| B1 | FBL1N_6400 staging load, **full scale** | ✅ **DONE** | 1,392,252 rows, 28.3 s, **49,196 rows/s**, 859 MB, **0 TOAST** |
| B1b | Typed transform + quarantine | ✅ **DONE** | 411 MB heap, **295 bytes/row**, 2,183 dates quarantined |
| B4 | Partitioning payoff | ✅ **DONE** | **38.49 ms vs 222.96 ms — 5.8× faster**, 2× fewer buffers |
| B6 | 615-col typed vs JSONB | ✅ **DONE** (subset) | **JSONB 2.8× larger, 12× slower** — typed wins |
| B7 | Index storage / BRIN | ✅ **DONE** | 144 MB total; **BRIN 64 kB**; open-item partial index 232 kB |
| B8 | RLS leakage + overhead | ✅ **DONE** | **5,218-row leak blocked**; +1% on aggregates |
| B2 | Full CJI3 stream load, 7.08 GB | ✅ **DONE** | **8,823,036 rows exact**; 240 s; 0.80× CSV; **4 embedded newlines handled** |
| B3 | KE5Z FY2016, 6.13 GB | ✅ **DONE** | **11,886,475 rows exact**; 227 s; 98 cols; 0.72× CSV |
| B5 | Dashboard: raw vs pre-aggregate | ✅ **DONE** at 11.89 M | **3,328 ms raw vs 20.7 ms pre-agg — 100–170×**; reconciles exactly |
| B9 | Concurrency 1→200 users | ❌ Not run | Needs Locust harness |
| B10 | Export 8.8 M rows streaming | ❌ Not run | Now unblocked — CJI3 is loaded |

**9 of 11 benchmarks executed.** The two outstanding do not affect the architecture decision.

### 3.1 Brief §22 targets — measured at 1.39 M rows

| Operation | Target | **Measured (warm)** | Verdict |
|---|---|---:|---|
| Indexed document lookup | <500 ms | **0.44 ms** | ✅ |
| First page of results | <2 s | **0.26 ms** | ✅ |
| Subsequent page (keyset) | <500 ms | **0.60 ms** | ✅ |
| Common filtered query | 1–3 s | **36.0 ms** | ✅ |
| Full-filtered-set total, per currency | within above | **5.0 ms** | ✅ |
| Common dashboard query | 1–3 s | **274.9 ms** | ✅ |

**All met, on a server with stock 128 MB `shared_buffers` and `random_page_cost = 4`.**
T-Code navigation and selection-screen rendering are frontend targets — not yet testable.

---

## 4. Completion report — Phase 0

### Completed
- Repository audited — **no application code exists**; greenfield confirmed
- 20 dataset folders / 46,258 files / **143.62 GB** enumerated; **~122 M authoritative records**
- Record-count method validated **5/5** against brief figures and a producer artefact
- Superseded-variant exposure quantified: **32,882,630 phantom records (+40.2%)** in KE5Z
- 5 layout generations, 4 header dialects, 2 date formats, 2 sign conventions profiled
- 21 data-quality issues (DQ-01..21), 40 risks (R-01..40), 11 questions (Q1..11)
- Technology research with 23 cited sources; Options A–D compared
- **PostgreSQL 18.4 benchmarked on real data** — 5 of 11 benchmarks executed
- 17 ADRs recorded; 4 added from measurement (ADR-014..017)
- Infrastructure sizing rebuilt on **measured** storage constants

### Files created
| File | Purpose |
|---|---|
| `docs/existing-system-audit.md` | Greenfield finding |
| `docs/data-inventory.md` | What exists, measured |
| `docs/data-profiling.md` | How it is encoded |
| `docs/research.md` | Cited technology research |
| `docs/architecture.md` | Options, recommendation, invariants I1–I14 |
| `docs/benchmark-results.md` | **Measured results + labelled extrapolations** |
| `docs/infrastructure-sizing.md` | **Evidence-based sizing + tuning deltas** |
| `docs/decision-register.md` | ADR-001..017 |
| `docs/risk-register.md` | R-01..40, Q1..11 |
| `docs/implementation-plan.md` | Phases 1–11 |
| `docs/progress-tracker.md` | This file |

### Files modified
None in the data tree. **No SAP source file was modified, moved, renamed or deleted.**
All reads used `FileShare.ReadWrite` so as not to interfere with the copy in progress.

### Database changes
Created isolated benchmark database **`sap_bench`** (2,090 MB) containing
`stg_fbl1n_6400`, `fi_line_item_flat`, `fi_line_item_part` (+17 partitions),
`me2m_wide_text`, `me2m_core_jsonb`, 16 indexes, 3 helper functions.
**Droppable with `DROP DATABASE sap_bench;`** — no other database touched, no server config
changed, no service restarted.

### Tests executed
| | |
|---|---|
| Application tests | 0 — no application code exists yet |
| Benchmarks executed | **5** (B1, B1b, B4, B6, B7) |
| Correctness assertions | Row counts 5/5 exact; posting-date range exact; BELNR↔AWKEY verified; partition routing verified (sums to 1,392,252) |
| Load failures found and fixed | 1 — invalid date (led to DQ-20) |

### Performance measured
See §3.1 and `benchmark-results.md`. Key constants: `COPY` **49,196 rows/s**; typed heap
**0.46× CSV**; heap+indexes **0.62× CSV**; index:heap **0.35**; partitioning **+2.9%** storage
for **5.8×** query speedup.

### Security findings
| # | Finding |
|--:|---|
| 1 | `CJI3_6400` contains **5,218 rows of other company codes** — folder-based authorisation would leak data (R-03) |
| 2 | 3 `.exe` + 13 `.vbs` in the data tree — must never be served (R-28) |
| 3 | Confidential content present (vendor names, `PERNR`, user IDs, bank fields) — no external transmission (R-37) |
| 4 | PostgreSQL `pg_hba.conf` has `trust` auth on `127.0.0.1/32` — acceptable for local dev, **must not ship to any shared environment** |

### Reconciliation results
Not performed against SAP totals — no dataset published. Source reconciliation artefacts were
read and confirmed usable as ETL assertions (`CJI3_6400`: 787 matches / 0 differences;
`FBL1N_1885`: per-account MATCH across DMSHB/WRSHB in LKR and INR). The benchmark load produced a
debit/credit split (`H` 933,067 / `S` 459,185) and a net local position of
**−1,091,062,891.25 INR**, consistent with a vendor subledger.

### Remaining issues
| # | Issue |
|--:|---|
| 1 | **B2/B3/B5 blocked by disk** — KE5Z-scale behaviour (67% of records) still extrapolated |
| 2 | KE5Z schema and business key unprofiled — ±50% on all DB sizing |
| 3 | W6 dashboard extrapolates to **~17.8 s** at 82 M rows vs a 1–3 s target → pre-aggregates mandatory |
| 4 | Source data still arriving — counts are a snapshot |
| 5 | `Columns.xlsx` (G1 datasets) and `_sap_raw` JSON schemas unread |
| 6 | Wave 0.3 selection-screen semantics incomplete |
| 7 | All benchmarks ran on stock server config — real figures will be better |

---

## 5. Decisions

### Answered
| Q | Answer |
|---|---|
| Q10 | ✅ **PostgreSQL provisioning approved** — found already installed (18.4); benchmarks run |
| Q7 | ✅ **New T-Codes and new modules expected** in the +200 GB → metadata-driven registry prioritised so new reports onboard as configuration, no schema change |
| Q1, Q2 | 🔄 **User confirming KE5Z authority with the extraction team** — KE5Z parked; other 12 T-Codes proceed |
| Q8 | 🔄 **Hosting deferred** — design stays portable; tuning depth deferred with it |

### Still required
| Q | Question | Blocks | Priority |
|---|---|---|---|
| **Q1/Q2** | KE5Z authority (with extraction team) | 67% of all records | **1 — Critical** |
| ~~Q12~~ | ~~Posting period: two conventions in FBL1N_6400~~ | ✅ **RESOLVED** — fiscal variant change 2017-10-01, 0 violations (ADR-024) | — |
| **Q27** | Confirm proposed KE5Z (26 col) and CJI3 (22 col) default layouts | 2 results screens | **3 — Medium** |
| **Q28** | Layouts still missing for ME2J, MB51-1885, KSB1, ME2K, ME2M, QM03, VCUST, COOIS, ZQM36, ZLO04 | 10 results screens | **4 — Medium** |
| ~~Q26~~ | ~~MB51 layout~~ | ✅ **Resolved** — `GEP - MB51.XLSX` supplies 68 columns; first 24 match the extract exactly | — |
| ~~Q24~~ | ~~`VRP`/`SRP`/`GEP`/`GEI` meaning~~ | ✅ **Ignore** — T-Code and field list only | — |
| ~~Q25~~ | ~~Missing templates~~ | ✅ **First-N convention applied** — ME2M 68, ME2K 32, MB51-6400 24 derived | — |
| ~~Q15~~ | ~~Language selector / i18n~~ | ✅ **Out of scope** — single language (English) | — |
| ~~Q19~~ | ~~KE5Z profit-centre selection~~ | ✅ **In scope** — add profit centre, cost centre, plant | — |
| ~~Q21~~ | ~~Attachment indicators~~ | ✅ **In scope** — five-state indicator column | — |
| ~~Q20~~ | ~~MB51-6400 / ME2N-6400 in scope?~~ | ✅ **In scope** — only input specs outstanding | — |
| ~~Q13~~ | ~~Live-SAP elements in scope?~~ | ✅ **Illustrative only** — read-only archive confirmed (ADR-020) | — |
| ~~Q14~~ | ~~SSO only or local credentials?~~ | ✅ **Both, co-equal** (ADR-018); R-47 records the residual | — |
| ~~Q22~~ | ~~Default output columns~~ | ✅ **Templates workbook** — verified as positional prefix (ADR-019) | — |
| Q3 | Should CJI3's 5,218 foreign-company rows be visible to 6400 users? | Phase 5.4 | 6 — High |
| Q9 | Entra ID tenant, app registration, group→role mapping | Phase 5.1 | 7 — High |
| Q21 | Attachment display — which T-Codes, what actions? | Phase 3.6, 7.7 | 8 — Medium |
| Q19 | KE5Z profit-centre selection; FBL5N "G/L account" should be customer? | Phase 6.2 | 9 — Medium |
| Q6b | Confirm fiscal year for **company 1885** and the other modules | Partition boundaries | 10 — Medium |
| Q4 | Cross-T-Code overlap — dedupe or keep per T-Code? | Phase 3.1 | 11 — Medium |
| Q5 | Are the 24,944 "linked, not fetched" attachments still coming? | Phase 3.6 | 12 — Medium |
| Q18 | CJI3: PO/WO/SO one field or three? | Phase 6.2 | 13 — Low |
| Q20 | MB51-6400 / ME2N-6400 marked "Not Received" but data exists — in scope? | Phase 8 | 14 — Low |
| Q23 | Timing for the 12 awaited T-Codes (7 custom `Z*`) | Phase 2 sizing | 15 — Low |
| Q15 | Language selector — real i18n requirement? | Phase 7 scope | 16 — Low |
| Q16 | SAP logo / "SAP Logon" wording — brand & legal cleared? | Phase 7.1 | 17 — Low |
| Q17 | SAP client — 100 or 900? | Source-system registry | 18 — Low |
| Q8 | Hosting (deferred by user) | Tuning depth, backup/PITR design | — |
| ~~Q6~~ | ~~Fiscal year Apr–Mar?~~ | ✅ **Answered: not Apr–Mar.** Jan–Dec to 2017-09, then Oct–Sep (ADR-024) | — |
| ~~Q11~~ | ~~Free disk for B2/B3/B5~~ | ✅ **Resolved** — disk freed to 53.7 GB; all three ran | — |

**Plus: approval of the architecture recommendation and implementation plan** before Phase 1.

---

## 6. Next steps

### Needs no approval — read-only Phase 0 continuation
| # | Task | Effort | Addresses |
|--:|---|---|---|
| 1 | Profile KE5Z columns, business key, header dialect | 0.5 d | R-19, sizing ±50% |
| 2 | SHA-256 compare `deliverables` vs `deliverables_corrected` | 0.5 d | Q1 evidence |
| 3 | KE5Z FY2019 posting-date distribution, both runs | 0.5 d | Q2 evidence |
| 4 | Read all G1 `Columns.xlsx` field mappings | 1 d | R-11 |
| 5 | Profile `_sap_raw` JSON schemas | 1 d | R-22 |
| 6 | Per-column null/distinct profiles | 1 d | Index selection |
| 7 | Cross-dataset document overlap census | 1 d | Q4 |
| 8 | Selection-screen semantics per T-Code (completes Wave 0.3) | 2 d | — |
| ~~9~~ | ~~Run B8 (RLS overhead)~~ | ✅ **done** | R-24 closed |
| 9 | Build Locust harness for B9 (concurrency) — fits in current disk | 1 d | R-15 |

### Needs disk (Q11)
B2 (full CJI3 load) → B3 (KE5Z fiscal year) → B5 (dashboard at scale). These settle whether
Option A holds unaided or Option C is required.

### Needs plan approval
Phase 1 Wave 1.1 — project structure.

---

## 7. Key measured facts (carry forward)

| Fact | Value |
|---|---|
| **T-Codes in scope** | **~31** (13 in data + 12 from tracker + 7 from templates); **20 have default layouts** |
| **Default layout example** | FBL1N shows **27 of 177** columns; ME2M **68 of 615** |
| **Master-data grains** | ZMM173 (plant), ZMM198 (storage loc), MKVZ (vendor), VCUST (customer) — power F4 search helps |
| **Plant → company mapping** | Found in `GEP - ZMM173.XLSX` (plant 6411 → company 6400) — closes R-14 |
| **Company 6400** | = "SGRE Pvt. Ltd."; purch. org 9004 "Gamesa India"; sales org 6400 "MADE India" |
| **Fiscal year** | Company 6400 FI: **Jan–Dec to 2017-09-30, then Oct–Sep** (variant change, ADR-024). Never Apr–Mar |
| **Dashboard: raw vs pre-aggregate** | **3,328 ms vs 20.7 ms** at 11.89 M rows — 100–170×, 1,250× smaller, reconciles exactly |
| **Posting period** | Two regimes in FBL1N_6400 = **fiscal variant change on 2017-10-01**, fully characterised; SAP period filtering enabled |
| Dataset folders / files / size | 20 / 46,258 / **143.61 GB** (2026-12-04, stable) |
| T-Codes / modules / companies | 13 / 6 / 2 (+2 QM scopes) |
| Authoritative transaction records | **~122,000,000** |
| Authoritative source CSV | **~62.4 GB** (57% of disk contents is non-authoritative) |
| Largest dataset | KE5Z_6400 — ~81,723,427 records, 89 GB |
| Largest single file | `CJI3_final_dataset.csv` — 7.25 GB, 8,823,036 records |
| Widest table | ME2M_6400 — **615 columns** (24 kB TOAST — fine) |
| Phantom-record exposure if naive | **32,882,630 (+40.2%)** in KE5Z |
| Date formats | MM/DD/YYYY and DD.MM.YYYY per dataset, **plus SAP-internal ISO per column** |
| Dates quarantined in FBL1N_6400 | **2,183** |
| Open items in FBL1N_6400 | **11,665** (NULL clearing date) |
| Currencies in FBL1N_6400 | **15**, incl. `RMB`+`CNY` duplicate |
| Trailing-minus dataset | FBL1N_1885 — 81% of rows |
| ALV icon status dataset | FBL1N_1885 — 100% of rows |
| Attachment documents / files delivered | 718,771 / **365** (CJI3) |
| Datasets exceeding Excel's row limit | **6** |
| Cross-company contamination | 5,218 rows in CJI3_6400 |
| **`COPY` throughput** | **49,196 rows/s** (177 cols); 48,635 (615 cols) |
| **In-SQL transform** | **10,713 rows/s** — 4.6× slower than `COPY` |
| **Typed storage** | **0.46× CSV** heap; **0.62× CSV** with indexes; 399 bytes/row |
| **Partitioning** | **5.8× faster**, +2.9% storage |
| **Keyset vs OFFSET** | **35× faster** |
| **JSONB vs typed (615 cols)** | **2.8× larger, 12× slower** |
| **Projected DB size** | ~66 GB today; ~250 GB with +200 GB source |
| Hardware | i7-12700H 14C/20T, **15.7 GB RAM**, NVMe, **32.7 GB free** |
| File read throughput | 320–840 MB/s |
