# Implementation Plan

Phase 0 · 2026-12-04 · **Awaiting approval before Phase 1**

---

## 1. Plan basis

Built on measured evidence, not the brief's stated scale. The differences change the plan
materially:

| | Brief | Measured | Plan impact |
|---|---|---|---|
| Data | 1.4 GB / 1.5 M records | **143.6 GB / ~122 M** | Partitioning from Phase 3, not deferred |
| T-Codes | 3 | **13** | T-Code engine is the core, not a feature |
| Modules | FI | **FI, CO, EC-PCA, PS, MM, QM** | 7 grain tables, not 1 |
| Dominant volume | FI | **EC-PCA 67%, MM-IM 21%** | **Phase 8 ordering changes — see §3** |
| Widest table | 182 cols | **615 cols** | Column virtualisation + wide-table benchmark |

The brief's Phase 8 sequences FBL1N/FBL3N/FBL5N first. Those four datasets total **1,531,644
records — 1.3% of the estate**. KE5Z alone is 82 M records (67%) and is the hardest dataset
(superseded variants, 33 M phantom-record risk, 46 GB). Deferring it to "later" would mean
discovering the architecture's hardest problem last. The plan below therefore front-loads a
**KE5Z vertical slice in Phase 3**, while keeping FI first for *user-facing* delivery, so that
scale risk and delivery risk are retired in the right order.

---

## 2. Phase 0 — Discovery and research (**substantially complete**)

| Wave | Objective | Status | Deliverable |
|---|---|---|---|
| 1 | Repository audit | ✅ Complete | `existing-system-audit.md` — greenfield |
| 2 | Data folder audit | ✅ Complete (snapshot) | `data-inventory.md`, `data-profiling.md` |
| 3 | SAP business requirements | ✅ **Complete** | `tcode-requirements.md` — selection specs for 12 T-Codes, 19 fields, 11 search helps |
| 7 | UI reference review | ✅ **Complete** | `ui-design-review.md` — brand + SAP GUI patterns adopted; scope conflict raised (Q13) |
| 4 | Technology research | ✅ Complete | `research.md` |
| 5 | Architecture alternatives | ✅ Complete | `architecture.md`, `decision-register.md` |
| 6 | PoC benchmarks | ❌ **Blocked** | `benchmark-results.md` — I/O only; **B1–B10 need a database (Q10)** |

### 2.1 Phase 0 exit criteria

| # | Criterion | Status |
|--:|---|---|
| 1 | Repository audited | ✅ |
| 2 | All data folders profiled | ✅ snapshot; re-measure when copy settles (R-18) |
| 3 | Technology research with citations | ✅ |
| 4 | Architecture options compared | ✅ |
| 5 | Benchmarks executed | ❌ **blocked on Q10** |
| 6 | Architecture recommended | ✅ Option A, PROVISIONAL |
| 7 | Implementation plan | ✅ this document |
| 8 | Risks and decisions identified | ✅ |
| 9 | **Stakeholder approval** | ⏳ **pending** |

### 2.2 Phase 0 continuation (no approval needed — non-destructive, read-only)

Per brief rule 17, independent work continues while decisions are pending:

| Task | Why | Effort |
|---|---|---|
| Profile KE5Z columns and business key | 67% of records, key shape unknown (R-19) | 0.5 d |
| SHA-256 `deliverables` vs `deliverables_corrected` | Settles whether content differs (Q1) | 0.5 d |
| KE5Z FY2019 posting-date distribution across both runs | Settles Q2 with evidence | 0.5 d |
| Read `Columns.xlsx` for all G1 datasets | Field mapping (R-11) | 1 d |
| Profile `_sap_raw` JSON schemas | KSB1/ME2K/ME2M/QM03/FBL5N (R-22) | 1 d |
| Per-column null/distinct profiles | Index + JSONB decisions | 1 d |
| Cross-dataset document overlap census | Q4 evidence | 1 d |
| Selection-screen semantics per T-Code | Wave 3 completion | 2 d |

---

## 3. Phase sequence

Dependencies in parentheses. Durations are indicative and assume the environment questions
(Q8, Q10) are resolved.

| Phase | Name | Waves | Depends on |
|---|---|---|---|
| 1 | Foundation | 6 | Phase 0 approval, Q8 |
| 2 | Dataset and metadata engine | 6 | 1 |
| 3 | Database, storage and **KE5Z scale slice** | 7 | 2, B1–B7 |
| 4 | ETL engine | 8 | 3 |
| 5 | Authentication and authorisation | 6 | 1, Q9 |
| 6 | Dynamic T-Code engine | 7 | 2, 3, 5 |
| 7 | Enterprise frontend | 8 | 6 |
| 8 | Dataset onboarding | 7 | 4, 6 |
| 9 | Reporting and export | 6 | 7, 8 |
| 10 | Large-scale validation | 7 | 8, 9 |
| 11 | Production readiness | 7 | all |

### Phase 1 — Foundation

| Wave | Scope | Definition of Done |
|---|---|---|
| 1.1 | **Monorepo layout + selection engine core** | ✅ **DONE** — see below |
| 1.2 | Env config, secrets management, 5 environments (local/dev/test/UAT/prod) | No secret in source; config loads per env |
| 1.3 | PostgreSQL 18 provisioning + 14 schemas (`sap_config`…`sap_audit`) | Schemas created by migration |
| 1.4 | Alembic migration framework + rollback convention | Up/down verified on a scratch DB |
| 1.5 | Structured logging, correlation IDs, field masking, error taxonomy | No confidential field reaches logs (test-asserted) |
| 1.6 | CI/CD, Pytest + Playwright skeletons, coverage gates | Pipeline green on an empty app |

**Risks** R-07, R-27 · **Rollback** Drop schemas; no data yet.

### Phase 1 Wave 1 — delivered 2026-12-04

Scope grew to absorb the three-mode selection requirement, since the engine's shape determines
the schema and the API.

| Deliverable | Detail |
|---|---|
| Project skeleton | `backend/app/{api,core,db,models,schemas,services,selection}`, `backend/tests/{unit,integration}`, `db/sql`, `etl/app`, `frontend/src`, `scripts` |
| `app/selection/fiscal.py` | Fiscal variants with validity ranges, composite period key, period validation incl. 13–16 |
| `app/selection/modes.py` | Modes A/B/C, four-valued field states, validation that never auto-corrects |
| `app/selection/query_builder.py` | Parameterised builder, identifier whitelist, keyset pagination, per-currency totals |
| `app/selection/registry.py` | Seed configuration for 8 (T-Code, dataset) pairs |
| `db/sql/001_selection_engine.sql` | `sap_config.fiscal_year_variant`, `company_fiscal_variant`, `tcode_selection_config` + CHECK guards |
| `docs/fiscal-calendar.md` | Q12 resolved: variant change on 2017-10-01, zero violations |
| `docs/selection-engine.md` | Full specification |
| `docs/test-plan-selection.md` | Coverage map and executed results |

**Tests: 50 passing.** **7 live-data validations** against 1,392,252 real rows.

**Measured in this wave**

| Item | Result |
|---|---|
| Mode A keyset page (partitioned) | 1,787 → **51 buffers, 0.282 ms**, no sort, 1 partition |
| Mode B fiscal page | **61 buffers, 0.282 ms**; `ix_flat_fpk` 54 MB |
| Cross-year fiscal dashboard | **131× faster** from summary (1.9 ms vs 247 ms), exact match |
| Dual-key summary | **354 rows / 72 kB** serving both calendar and fiscal |
| Partial-month hybrid | **exact match** on rows and amount |

**Not done in this wave:** saved variants (Wave 2), B9/B10 (Wave 3), API and UI layers.

### Phase 2 — Dataset and metadata engine

**This phase carries the mitigations for R-01, R-02 and R-11 — the three top correctness risks.**

| Wave | Scope | Definition of Done |
|---|---|---|
| 2.1 | Source-system + company-code registry; plant→company mapping (R-14/R-03) | 6400→INR/EUR, 1885→LKR seeded |
| 2.2 | **Dataset registry with publication state machine (ADR-009)** | DB constraint: one `published` per (source, T-Code, company, period); promotion audited |
| 2.3 | Field-mapping engine: position + occurrence + technical name + transform (R-11) | FBL1N_6400's 5 blank + 3 duplicate headers resolved correctly |
| 2.4 | Schema versioning; per-dataset `date_format` and `sign_rule` (ADR-010) | Registering a dataset requires explicit date-format confirmation |
| 2.5 | Data lineage: dataset version → file → row; ingest producer artefacts (`columns.csv`, `summary.csv`, `reconciliation_sap_totals.csv`) | Any row traceable to source file + row number |
| 2.6 | Data profiling service (null/distinct/min/max per column) | Profiles generated for all registered datasets |

**Acceptance** Registering all 20 dataset folders produces correct T-Code/company/period
identity **from content, not path** — including the misfiled ME2J-inside-CJI3 case (R-32).

**Rollback** Registry is metadata only; truncate and re-register.

### Phase 3 — Database, storage and KE5Z scale slice

| Wave | Scope | Definition of Done |
|---|---|---|
| 3.1 | Business-domain schemas; 7 grain tables (ADR-003) | DDL migrated; no universal table, no per-T-Code table |
| 3.2 | FI line-item table: typed columns, `NUMERIC` amounts, canonical zero-padded keys (R-12) | FBL1N_6400 loads; AWKEY-derived BELNR verified |
| 3.3 | Partitioning by fiscal year; automatic provisioning; pruning verified (`EXPLAIN ANALYZE`) | **B4** executed: partitioned vs not |
| 3.4 | Indexing: B-tree, composite, BRIN, partial, GIN/trgm; measure storage and write cost | **B7** executed; index budget recorded |
| 3.5 | **KE5Z vertical slice** — load 2 fiscal years, prove 82 M-row tractability | **B3, B5** executed; Option A confirmed or Option C triggered |
| 3.6 | Attachment storage: object store, SHA-256 dedup, 5-state model, MIME allow-list excluding `.exe`/`.vbs` (ADR-008, R-28) | Attachment resolves by `(object_type, object_key)` |
| 3.7 | `sap_archive`: immutable originals, manifests, checksums, **Parquet mirror** (ADR-002 escape hatch) | Warehouse rebuildable from archive |

**Acceptance** B1–B7 results published in `benchmark-results.md`. Wave 3.5 is the **go/no-go for
Option A**.

**Rollback** Partition detach + drop; archive untouched; source files never modified.

### Phase 4 — ETL engine

| Wave | Scope | Definition of Done |
|---|---|---|
| 4.1 | Recursive discovery, fingerprinting, SHA-256, **file-stability detection (ETL-R-01, R-18)** | A file being written is not ingested |
| 4.2 | Streaming RFC 4180 parser: quote-aware, embedded newlines/tabs/quotes, encoding + delimiter + quoting-style detection (R-08) | CJI3 count reproduces 8,823,036 exactly |
| 4.3 | Normalisation: per-dataset date rule, trailing/leading minus, thousands separators, lpad, ALV icon parsing (R-02, R-09, R-10, R-12) | **FBL1N_1885 is the acceptance fixture** — exercises all four |
| 4.4 | Staging tables + binary `COPY` + bounded memory + parallel workers | 7.25 GB file loads without exceeding the memory ceiling |
| 4.5 | Duplicate detection + quarantine with reason; **never silently drop** (invariant I11) | Every source row loaded or quarantined; counts balance |
| 4.6 | Pause / resume / cancel / crash recovery / idempotent retry | Kill mid-load; resume completes correctly |
| 4.7 | **Reconciliation engine** — assert against `reconciliation_sap_totals.csv` per (amount column, currency) (R-04) | Load blocked from publication on any mismatch |
| 4.8 | Import monitoring UI (brief §15) | Progress, throughput, ETA, workers, rejects, rollback |

**Acceptance** All 20 datasets ingest with reconciliation MATCH, or fail loudly with a reason.

**Rollback** Staging truncate; published version unchanged until promotion.

### Phase 5 — Authentication and authorisation

| Wave | Scope | Definition of Done |
|---|---|---|
| 5.1 | Entra ID OIDC, session management | Login/logout/expiry |
| 5.2 | User management | Provisioning from Entra groups |
| 5.3 | RBAC: roles, permission groups | Admin UI functional |
| 5.4 | **Data-level permissions + RLS on `BUKRS` column value (R-03, invariant I3)** | **B8** executed; test proves a 6400 user cannot see CJI3's 5,218 foreign rows |
| 5.5 | Audit logging (brief §27) | All 18 event types logged, tamper-protected |
| 5.6 | Security testing | SQLi, XSS, CSRF, IDOR, privilege escalation, cross-company, cross-source |

**Rollback** Feature-flag auth provider; RLS policies droppable per migration.

### Phase 6 — Dynamic T-Code engine

| Wave | Scope | Definition of Done |
|---|---|---|
| 6.1 | Transaction registry (all brief §16 attributes) | 13 T-Codes registered as data, zero bespoke pages |
| 6.2 | Input metadata + validation + dependencies + defaults | Selection screens generated from metadata |
| 6.3 | **Query builder — whitelist composition, parameterised only (R-16, invariant I2)** | Injection test suite passes; no raw SQL from config |
| 6.4 | Search help (F4) | Vendor/customer/G-L/cost-centre/WBS lookups |
| 6.5 | Output metadata: labels, technical names, formatting, 615-column support | ME2M renders |
| 6.6 | Execution: cursor pagination, timeouts, cost guard, cancellation, **full-filtered-set totals (invariant I7)** | Totals ≠ page totals, test-asserted |
| 6.7 | Saved variants + layouts | Per-user persistence |

### Phase 7 — Enterprise frontend

| Wave | Scope |
|---|---|
| 7.1 | Design system — SAP Fiori-informed, high information density |
| 7.2 | Login |
| 7.3 | SAP Logon-style landing: T-Code input, recents, favourites, modules, search, system/company context |
| 7.4 | Dynamic selection screen: single/multiple/range/include/exclude, F4, variants, coverage info |
| 7.5 | **Advanced grid** — full-height, row + column virtualisation (615 cols), server filter/sort, cursor pagination, resize/reorder/pin/visibility, multi-sort, subtotals, grand totals, saved layouts, full-screen, copy, export |
| 7.6 | Document detail: header, line items, related records, original SAP fields, lineage |
| 7.7 | Attachment viewer: PDF preview, MSG safe preview, download, **5-state display (R-17)** |
| 7.8 | Administration portal (brief §19) |

**Gate** Wave 7.5 decides ADR-005 (TanStack retained vs AG Grid escalation).

### Phase 8 — Dataset onboarding (reordered by volume and risk)

| Wave | Dataset | Records | Rationale |
|---|---|---:|---|
| **8.0** | **QM03 (1885 + 6400)** | **~3,300** | **New first slice.** One input field (NC Number) exercises the full path — registry → selection screen → query builder → grid → export — without fighting data-quality issues at the same time (`tcode-requirements.md` §8.1) |
| 8.1 | FBL1N 6400 | 1,392,252 | FI flagship; 5 blank + 3 dup headers; MM/DD/YYYY |
| 8.2 | **FBL1N 1885** | 11,688 | **Format outlier** — trailing minus, ALV icons, DD.MM.YYYY. Smallest and hardest |
| 8.3 | FBL3N + FBL5N 1885 | 127,704 | Completes FI; BSID/BSAD provenance |
| 8.4 | CJI3 6400 + 1885 | 8,836,073 | 7.25 GB single file; technical-name dialect |
| 8.5 | MB51 6400 + 1885 | 25,416,358 | 176 monthly files; plant↔company mapping |
| 8.6 | ME2N/M/K/J both companies | ~4.1 M + 2.6 M EKET | PO-item grain; 615-column ME2M |
| 8.7 | **KE5Z 6400** | ~81,723,427 | Largest + highest risk. **Blocked on Q1, Q2** |
| 8.8 | KSB1, QM03 + cross-dataset reconciliation | ~41 k | Completes estate; Q4 resolution |

Each wave: load → reconcile → security test → E2E test → publish.

### Phase 9 — Reporting and export

| Wave | Scope |
|---|---|
| 9.1 | CSV export, streaming, formula-injection escaping (R-35) |
| 9.2 | XLSX export with **multi-sheet chunking at 1,048,576 rows (R-14)** |
| 9.3 | Background export engine: progress, cancel, retry, expiring links, permission revalidation |
| 9.4 | Saved report layouts |
| 9.5 | Financial dashboards — per-currency only (invariant I4) |
| 9.6 | Analytical optimisation per ADR-004 ladder |

### Phase 10 — Large-scale validation

| Wave | Scope |
|---|---|
| 10.1–10.4 | Benchmarks at 10 / 50 / 100 / 200 GB |
| 10.5 | Concurrency 1/10/25/50/100/200 users — P50/P95/P99 (**B9**) |
| 10.6 | Infrastructure sizing from measured results |
| 10.7 | 500 GB / 1 TB projection — **synthetic data labelled as synthetic** |

### Phase 11 — Production readiness

| Wave | Scope |
|---|---|
| 11.1 | Security audit |
| 11.2 | Full regression |
| 11.3 | Load testing (Locust) |
| 11.4 | Backup, PITR, restore testing, DR runbook, RPO/RTO sign-off |
| 11.5 | UAT |
| 11.6 | Deployment — **explicit approval required (brief rule 13)** |
| 11.7 | Production verification |

---

## 4. Per-wave required artefacts

Every wave produces, per brief §32: objective · scope · requirement IDs · dependencies ·
technical design · database changes · API changes · frontend changes · implementation tasks ·
test cases · performance criteria · security requirements · acceptance criteria · risks ·
rollback strategy · Definition of Done.

Standing Definition of Done for all waves:

| # | Criterion |
|--:|---|
| 1 | Code reviewed and merged |
| 2 | Migrations applied with a verified rollback |
| 3 | Tests written **and executed**; results recorded (brief rule 25) |
| 4 | No failing test; defects fixed before completion (rule 19) |
| 5 | Performance measured against the wave's criteria — no untested claims (rule 24) |
| 6 | Security requirements verified |
| 7 | Reconciliation passed where financial data is touched |
| 8 | Documentation and `progress-tracker.md` updated (rule 20) |
| 9 | Invariants I1–I14 (`architecture.md` §6) still hold |

---

## 5. Traceability

`requirements/` maps brief section → requirement ID → design doc → implementation → test ID,
maintained from Phase 1. Current coverage:

| Brief stage | Requirements | Design doc | Status |
|---|---|---|---|
| §3 Research | RSH-01..18 | `research.md` | ✅ |
| §4 Audit | AUD-01..18 | `existing-system-audit.md` | ✅ |
| §5 Data analysis | DAT-01..35 | `data-inventory.md`, `data-profiling.md` | ✅ |
| §6 Architecture | ARC-01..14 | `architecture.md` | ✅ |
| §7 Stack | STK-01..20 | `research.md` §5 | ✅ |
| §8–12 Database | DBD-01..40 | `database-design.md` | 🟡 Phase 3 |
| §13–15 ETL | ETL-01..45 | `etl-design.md` | 🟡 Phase 4 |
| §16–17 T-Code | TCD-01..30 | `tcode-engine.md` | ⏳ Phase 6 |
| §18–19 UI | UIX-01..60 | `design.md`, `uird.md` | ⏳ Phase 7 |
| §20–23 Performance | PRF-01..35 | `performance.md`, `benchmark-results.md` | 🟡 blocked Q10 |
| §24–25 Attachments | ATT-01..25 | `database-design.md` §7 | 🟡 Phase 3 |
| §26–27 Security | SEC-01..40 | `security.md`, `permissions.md` | ⏳ Phase 5 |
| §28 Export | EXP-01..20 | `api-design.md` | ⏳ Phase 9 |
| §29–30 Infrastructure | INF-01..25 | `infrastructure-sizing.md`, `deployment.md` | 🟡 blocked Q8 |
| §31 Testing | TST-01..∞ | `test.md` | ⏳ Phase 1 onward |

Remaining documents from brief §33 (`prd.md`, `brd.md`, `database-design.md`, `etl-design.md`,
`tcode-engine.md`, `api-design.md`, `design.md`, `uird.md`, `security.md`, `permissions.md`,
`error-handling.md`, `performance.md`, `infrastructure-sizing.md`, `deployment.md`,
`backup-restore.md`, `disaster-recovery.md`, `test.md`, `data-dictionary.md`,
`data-lineage.md`, `reconciliation.md`, `database-partitioning.md`, `release-readiness.md`)
are authored in the phase that owns them, not pre-written as empty stubs.

---

## 6. What blocks what

| Blocker | Blocks | Severity | Status |
|---|---|---|---|
| ~~**Q10** DB provisioning~~ | B1–B10 | — | ✅ **Resolved** — PostgreSQL 18.4 already installed; B1/B1b/B4/B6/B7 executed |
| **Q11** Free ~100 GB disk | B2, B3, B5 → final sign-off of ADR-002/004 | **Critical** | **Open** |
| **Q1, Q2** KE5Z authority | Phase 8.7 — 67% of all records | **Critical** | 🔄 With extraction team |
| **Q8** Hosting decision | Tuning depth, backup/PITR design | High | 🔄 **Deferred by user** — design stays portable |
| Q6 Fiscal-year convention | Phase 3.3 partition boundaries (ADR-015) | High | Open |
| Q3 Cross-company visibility | Phase 5.4 | High | Open |
| Q9 Entra ID details | Phase 5.1 | High | Open |
| Q4 Cross-T-Code overlap | Phase 3.1, 8.8 | Medium | Open |
| Q5 Attachment completeness | Phase 3.6 | Medium | Open |
| ~~Q7 +200 GB composition~~ | Phase 2 | — | ✅ **Answered** — see §6.1 |
| R-18 Data still arriving | Re-measurement before final sizing | Medium | Ongoing |

### 6.1 Q7 answered: new T-Codes and new modules are expected

This materially raises the priority of **Phase 2** and changes its acceptance bar. The registry
cannot be built to accommodate "the 13 known reports plus a bit of slack" — it must absorb
**arbitrary new T-Codes, new SAP modules and new business grains as configuration, with no schema
migration**. Concretely:

| Requirement | Consequence for Phase 2 |
|---|---|
| New T-Code onboarding must be config-only | Transaction registry, field mapping and output metadata are all data, never code (Phase 2.2–2.3, 6.1) |
| New **grains** may appear (not just new reports over existing grains) | Grain registry must be extensible; a new grain means a new table + registry row, not a redesign (Phase 2.1) |
| New modules → new schemas | `sap_*` schema creation must be a migration template, not hand-written each time |
| Unknown future widths | Wide typed tables are safe — B6 measured 615 columns at 24 kB TOAST (ADR-014) |
| Unknown future date/sign conventions | Per-dataset **and per-column** format declaration already required (ADR-010) |
| Possible new source systems | Source system stays first-class in keys, partitioning and RLS (ADR-011) |

**Phase 2 acceptance is therefore strengthened:** onboarding a synthetic, previously-unseen T-Code
with a new grain must require **zero code changes and zero migrations beyond the new grain table**.
That test becomes a Phase 2 exit criterion.

---

## 7. Recommended immediate next steps

1. **Q11 — free ~100 GB, ideally on a separate volume.** This is now the top blocker. B2, B3 and
   B5 are the tests that settle whether Option A holds unaided at KE5Z scale; without them the
   ~17.8 s dashboard projection stays an extrapolation across a 59× range.
2. **Q1/Q2 — KE5Z authority** (with the extraction team). 67% of records are parked until
   resolved; getting it wrong means 33 M phantom records.
3. **Approve the plan** so Phase 1 can start. Phase 2 is now the critical path, given Q7.
4. Meanwhile, Phase 0 continuation (§2.2) proceeds — read-only, needs no approval — plus **B8
   (RLS overhead)**, which fits within current disk.
