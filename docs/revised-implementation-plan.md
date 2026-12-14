# Revised Implementation Plan — Historical SAP Data Retrieval and Visualization

**Date:** 2026-12-05
**Supersedes:** the Phase 1–6 roadmap, for scope and sequencing only. All
**approval gates and execution boundaries remain in force.**

This plan was written after inspecting the repository, not from the earlier
roadmap. §1 states what actually exists.

---

## 1. Measured current state

### 1.1 What is implemented and tested

| Area | State | Evidence |
|---|---|---|
| Config, secrets, redaction | complete | `app/core/` |
| Error handling (RFC 9457, SQLSTATE mapping, retry) | complete | `app/errors/` |
| Standards validators (naming, dates, money, pagination) | complete | `app/standards/` |
| DB session, transactions, migration safety | complete | `app/db/` |
| Alembic migrations 0001–0009 | applied, checksummed | 9 revisions, head `0009` |
| Fail-closed RLS, least-privilege roles, `security_invoker` views | complete | revisions 0002–0003, `verify` PASS |
| Global Business Column Registry (4 tables) | schema complete | revision 0009 |
| Column discovery / matching / validation | complete | `app/columns/` |
| **Selection engine (modes A/B/C, fiscal calendar, 8 T-Codes configured)** | **complete as library code** | `app/selection/` |
| Registry resolution, layout validation, reconciliation spec | complete | Wave 5.0–5.3 |
| KE5Z two-run source resolution | complete | `app/etl/ke5z_sources.py` |

**977 tests passing, 1 skipped, 93.37% branch coverage** (re-verified
2026-12-05 — no regression). Ruff clean, mypy clean (40 files), bandit
0 HIGH, Playwright 10/10, `verify sap_provision_test` PASS,
`verify sap_drift_test` FAIL with 5 errors as required.

### 1.2 What does NOT exist

This is the honest gap, and it is larger than the test count suggests.

| Area | State |
|---|---|
| **HTTP API surface** | **3 routes only**: `/health/live`, `/health/ready`, `/api/v1/meta`. No selection, retrieval, export or auth endpoint. |
| **Frontend** | **`frontend/` contains `src/` and zero files.** No application. |
| **Authentication** | **Settings flags only** (`local_auth_enabled`, `local_auth_require_mfa`, `entra_tenant_id`). No login, no session, no user table, no password handling. |
| **Export** | **Mentioned in comments only.** The Q21 standard is documented; no implementation. |
| **Attachments** | No implementation. |
| **Import pipeline** | **`etl/app/` is empty.** No streaming reader, no bulk loader, no checkpointing. |
| **Fact tables** | None. No historical data is in any database. |
| **Cloud archive** | No implementation (correctly — unauthorized). |
| **T-Code landing screen** | No implementation. |

**The selection engine is library code that no HTTP route calls.** That is
the single most important fact in this section: the hardest business logic
is done and unreachable.

### 1.3 Scope to remove or consolidate

Found by inspection, as §4 and §16 require.

| Item | Finding | Action |
|---|---|---|
| **Two query builders** | `app/selection/query_builder.py` (187 lines, tested, has `build_totals`) and `app/columns/query_builder.py` (Wave 5.3, adds registry resolution, keyset cursors, completeness reporting). **Two `BuiltQuery` classes.** | **Consolidate into one.** Violates one-application-one-standard. See Wave A3. |
| `db/migrations/*.sql` (V001–V003) | Parallel SQL schema definitions alongside Alembic 0001–0009 | Confirm which is authoritative; retire the duplicate path |
| `etl/` top-level package | Empty, duplicates `backend/app/etl/` | Remove the empty one |
| `frontend/src/` empty tree | Placeholder | Replaced in Phase E |
| MDM scope | **Never built** — no vendor/customer/material creation, no approval workflows, no RFC/BAPI/OData/IDoc, no sync | Nothing to remove; confirmed absent |

**No completed work is discarded by this plan.**

### 1.4 Wave A3 completed — query-builder consolidation

Executed 2026-12-05. `app/columns/query_builder.py` (Wave 5.3) is **removed**;
`app/selection/query_builder.py` is now the **only** place SQL is built.

Comparing them before choosing, the selection builder was the better one:

| Property | selection (kept) | columns (removed) |
|---|---|---|
| Enforces a **total ordering** before keyset paging | yes | no |
| **Refuses a descending keyset cursor** | yes | no — would have paged wrongly |
| Reports partition pruning | yes | no |
| Company-code scoping | **left to fail-closed RLS** via `app.company_codes` | emitted an in-SQL predicate |
| `build_totals` | yes | no |

The RLS point decided it: a forgotten predicate leaks, whereas RLS applies
unconditionally. My in-SQL predicate was redundant *and* weaker.

What the removed module uniquely contributed survives as
**`app/columns/projection.py`**: resolving stable registry identifiers to
physical columns, carrying currency/quantity basis columns, deduplicating,
and reporting omissions with a `completeness_note()` a report must display
when it cannot be complete. Clean split — **projection decides WHICH
columns, the selection builder decides HOW to query them.**

**A gap found by the audit:** the surviving builder refuses a descending
keyset cursor, but **nothing tested it**. A mixed ASC/DESC ordering with a
row-comparison cursor silently skips or repeats rows — no error, just wrong
pages. Three tests added (`test_descending_sort_with_a_cursor_is_refused`,
`..._without_a_cursor_is_allowed`, `test_cursor_arity_mismatch_is_refused`).

Test count: 977 → **953**. That is 42 duplicate-builder tests removed, 15
projection tests and 3 cursor tests added — a deliberate consolidation, not
a regression. Coverage 93.37% → **93.17%**; ruff, mypy (40 files) and bandit
0 HIGH all clean.

---

## 2. Scope confirmation

Per §1 and §3 of the clarification, the application is a **read-only
historical archive retrieval and visualization platform** that operates with
no access to the original SAP system.

Re-checked against the code: there is no SAP connectivity anywhere, no write
path to any source, and no operational master-data function. `MKVZ`,
`VCUST`, `ZMM173`, `ZLO04` are treated as **historical reference extracts**
to preserve and visualize, not as master-data modules.

Retained technical controls (§3): column mapping approval, data import
authorization, application user administration.

---

## 3. The fastest safe route to a working application

The critical path is short, because the blocking work is already done:

> **Wire the existing selection engine to HTTP → add auth → build the
> output screen → load one dataset.**

Four things gate a demonstrable vertical slice:

1. An HTTP API over the selection engine (**the engine exists**).
2. Authentication (**not started** — hard prerequisite for authorization).
3. A frontend (**not started**).
4. One fact table with data (**needs mapping approval + import authorization**).

Items 1–3 need **no new approvals** and can start immediately. Item 4 needs
two approvals I cannot grant myself, so the slice runs on **synthetic
fixtures** until they arrive — which §14 explicitly permits.

### 3.1 Parallelisable work

| Track | Depends on | Can start |
|---|---|---|
| Query-builder consolidation | nothing | **now** |
| HTTP API over selection engine | consolidation | **now** |
| Authentication + session + RBAC | nothing | **now** |
| Frontend shell, landing, selection screen | API contract (not implementation) | **now** |
| Output table component | API contract | **now** |
| Import pipeline (streaming, checkpointing) | nothing — testable on synthetic files | **now** |
| Cloud archive design | nothing — **design only**, no uploads | **now** |
| Real mapping activation | **owner approval of batch 1** | blocked |
| Real data import | **import authorization** | blocked |
| Attachment serving | attachment integrity verification | partly blocked |

Seven of ten tracks can proceed now.

---

## 4. Phases

### Phase A — Foundation and registry completion

| Wave | Work | Approval |
|---|---|---|
| A1 | Map existing work into this plan; retire duplicate scope (§1.3) | none |
| A2 | Decide `db/migrations` vs Alembic authority; remove empty `etl/` | none |
| **A3** | **DONE 2026-12-05** — consolidated (see §1.4) | none |
| A4 | Registry resolution integration: selection config references stable `business_column_id` instead of SAP field names (`budat`, `gjahr`, `monat`) — **Q26** | none (disposable DBs) |
| A5 | Batch 1 mapping activation | **OWNER APPROVAL REQUIRED** |

`app/selection/registry.py` currently configures 8 T-Codes using **SAP field
names**. A4 is where Q17/Q26 actually bite: those names must become registry
references, with R-48 gating preserved per dataset.

### Phase B — Dataset inventory and source processing

| Wave | Work | Approval |
|---|---|---|
| B1 | Generic dataset registration (the §5 16-step framework), configuration-driven | none |
| B2 | Complete layout verification for all delivered datasets incl. the 6 new ones and `KSB1_6400` | none |
| B3 | Full-file column profiling (value classes, always-empty, formats) | none |
| B4 | Class B/D consolidation into approval batches 2+ | catalogue only |
| B5 | Business-key and selection-capability determination per dataset | none |

### Phase C — Cloud archive and import pipeline

| Wave | Work | Approval |
|---|---|---|
| C1 | Streaming multi-delimiter reader: comma, semicolon, tab and pipe; quoted fields, duplicate headers, BOM, encoding detection | none |
| C2 | Typed conversion: exact decimals, per-column date formats, **leading-zero preservation** | none |
| C3 | Quarantine and reporting — never silently discard | none |
| C4 | Chunked bulk load, durable checkpoints, resume, duplicate-import prevention | none |
| C5 | Record-count and **currency-specific** reconciliation | none |
| C6 | Progress monitoring and error reporting | none |
| C7 | Cloud archive **design**: manifests, checksums, dataset/extraction identity, per-file status, resumable upload, integrity, duplicate detection | design only |
| C8 | Real historical import | **IMPORT AUTHORIZATION REQUIRED** |
| C9 | Actual cloud upload | **BLOCKED — Q8 hosting, credentials, access policy** |

C1–C6 are testable end-to-end on synthetic files with **no** approval.

### Phase D — Authentication and authorization

| Wave | Work | Approval |
|---|---|---|
| D1 | User, role, permission tables; secure local password storage | none (disposable DBs) |
| D2 | Login, session, logout, MFA path (`local_auth_require_mfa` is already enforced true) | none |
| D3 | RBAC: administrator / data user / read-only auditor | none |
| D4 | Company-code and source-system authorization bound to RLS session context | none |
| D5 | T-Code, report-view, export and attachment permissions | none |
| D6 | Audit logging of access and export | none |
| D7 | Entra ID activation | **BLOCKED — Q9 tenant** |

**Company-code authorization only — never plant.** `ZMM173` now proves why:
company `6400` spans **61 plants**, and `6400` is simultaneously a plant ID
and a company code, so a mis-targeted filter returns one plant's rows
instead of the company's, silently.

### Phase E — T-Code landing and dynamic selection

| Wave | Work | Approval |
|---|---|---|
| E1 | Frontend shell, Vayona branding, no SAP marks | none |
| E2 | Login screen | none |
| E3 | T-Code landing: command input, Execute, authorized catalogue, module grouping, favorites, recents, search, dataset availability, coverage dates | none |
| E4 | Selection-screen generator driven by registry capability | none |
| E5 | Modes A/B/C wired to the existing engine; **unsupported fields never rendered** | none |
| E6 | Code/text selection for master datasets — **no date forced on every T-Code** | none |
| E7 | Execute / Reset / Back | none |

### Phase F — Retrieval and full-width visualization

| Wave | Work | Approval |
|---|---|---|
| F1 | Selection and retrieval HTTP endpoints over the consolidated builder | none |
| F2 | Server-side filter, sort, keyset pagination | none |
| F3 | One reusable full-width output table | none |
| F4 | Column visibility, resize, reorder, frozen columns | none |
| F5 | Currency-aware totals, record count | none |
| F6 | Loading / empty / error states, query cancellation | none |
| F7 | English business column headers throughout | none |

### Phase G — Search, layouts, exports

| Wave | Work | Approval |
|---|---|---|
| G1 | Global search where supported; advanced filters | none |
| G2 | Saved layouts | none |
| G3 | Excel export under the Q21 threshold | none |
| G4 | Partitioned CSV above it, with manifest and user notification | none |
| G5 | Background/streaming export for large result sets | none |

### Phase H — Attachments and verified lookups

| Wave | Work | Approval |
|---|---|---|
| H1 | Attachment inventory from **verified file existence, relationship and integrity** | none |
| H2 | Authorized viewing and download | none |
| H3 | Verified master lookups: vendor/customer/plant/company code → name | none |
| H4 | Join-safety: lookups must not multiply transaction rows | none |

**H1 is a correction, not a feature.** Measured 2026-12-04: all **4,321**
attachment-audit rows across 11 datasets say `Already downloaded = no`, yet
~800 files exist on disk. The download flag is **not trustworthy** — §13
already requires availability to rest on verified existence instead.

Also measured: **4,281 of 4,321 rows (99.1%)** have `Object key` unpadded
(`110973`) while `SAP object id` is zero-padded (`0000110973`), and the
vendor master stores unpadded. Attachment joins need explicit padding
normalisation or they return 0 matches silently.

**H3 is already evidenced:** MKVZ covers **100.0%** of FBL1N's 11,208
distinct vendor codes (0 missing). A vendor *name* is therefore available
from the master without resolving Q20 — but it is an enhancement, and per §8
it must not gate transaction retrieval.

### Phase I — Performance, security, deployment readiness

| Wave | Work | Approval |
|---|---|---|
| I1 | **Playwright end-to-end: login → landing → selection → execute → output → export** | none |
| I2 | B9 concurrency benchmark | none |
| I3 | B10 large-export benchmark | none |
| I4 | Security regression suite (17 attack classes) | none |
| I5 | `pip-audit` dependency CVE scan | **needs network/install authorization** |
| I6 | Representative workload benchmarking for sizing | none |
| I7 | Deployment readiness | **BLOCKED — Q8 hosting** |

The current E2E suite is **one** `smoke.spec.ts` covering the 3 health
routes. Per §17, that is not application functionality; I1 is the real test.

---

## 5. Vertical slice — FBL1N@6400 (§14)

The first deliverable. Order is dependency-driven:

| # | Step | Phase | Blocked? |
|---|---|---|---|
| 1 | Query-builder consolidation | A3 | no |
| 2 | Auth: users, login, session, RBAC | D1–D3 | no |
| 3 | Company-code authorization into RLS context | D4 | no |
| 4 | Retrieval endpoint over the engine | F1 | no |
| 5 | Frontend shell + login | E1–E2 | no |
| 6 | T-Code landing | E3 | no |
| 7 | FBL1N selection screen, date range | E4–E5 | no |
| 8 | Fiscal period selection | E5 | enabled for FBL1N@6400 only |
| 9 | Execute → query → retrieval | F1–F2 | no |
| 10 | Full-width output table | F3 | no |
| 11 | Filter, sort, pagination | F2 | no |
| 12 | Export | G3 | no |
| 13 | Authorization enforcement test | D4 + I4 | no |
| 14 | Error handling | existing | done |
| 15 | Playwright end-to-end | I1 | no |

**All 15 steps run on synthetic fixtures with no further approval.**

Real data requires: batch 1 mapping approval (A5) **and** import
authorization (C8).

### 5.1 Documented pilot limitation

Per §14, with Q20 unresolved:

- **No vendor column** is exposed in the FBL1N pilot output.
- The pilot is **not** a complete FBL1N report, and will not be described as
  one. 49 of 177 FBL1N columns are also always-empty (full-file verified).
- Fiscal period selection is enabled for FBL1N@6400 only; the other 6
  datasets stay gated (R-48).

---

## 6. Blocker classification (§15)

| Blocker | Class | Blocks | Does NOT block |
|---|---|---|---|
| **Q8 hosting** | Global | cloud upload, deployment | all local development |
| **Q9 Entra tenant** | Feature-specific | Entra SSO | local auth, all of Phase D except D7 |
| **Batch 1 approval** | Global (data) | real mapping activation | every synthetic-fixture track |
| **Import authorization** | Global (data) | real historical import | pipeline development and testing |
| **Q20** | Field-specific | FBL1N vendor column | FBL1N retrieval, auth, output, export |
| **Q22 `NETDT`/`FAEDT`** | Field-specific | due-date selection in FBL5N_1885 | everything else |
| **Q23 `CPUDT`/`U_CPUDT`** | Field-specific | entry-date selection where both occur | everything else |
| **Q27 `ME2N.BEDAT`** | Field-specific | ME2N date mapping activation | the approved *name* |
| **R-48 fiscal semantics** | Dataset-specific | period filtering on 6 datasets | FBL1N@6400 and KE5Z@6400 |
| **Q3 CJI3 cross-company** | Dataset-specific | CJI3_6400 visibility rules | other datasets |
| **Q4 cross-T-Code overlap** | Optional | — | default: never combine |
| **Q5 attachments** | Feature-specific | attachment completeness claims | H1 verified-existence inventory |
| **R-46 custom `Z*`** | Dataset-specific | 5 of 7 unprofiled `Z*` T-Codes | `ZMM173`, `ZLO04` now profiled |
| **`MB51_6400`, `QM03_DR509`** | Dataset-specific | those two datasets (0% field recovery) | the other 13 |
| **`ME2K_1885`, `ME2M_6400`** | Dataset-specific | those two (metadata-only, no extract) | the other 13 |
| **B9/B10 benchmarks** | Optional | final infrastructure sizing | functional development |
| **`pip-audit`** | Optional | CVE claims | development |

**No blocker prevents the vertical slice.**

---

## 7. Architecture retained unchanged (§4)

PostgreSQL native typed tables · FastAPI · Global Business Column Registry ·
global English naming · immutable source archives · append-only history ·
source provenance · Alembic · fail-closed RLS · company-code authorization ·
source-system isolation · exact financial reconciliation · calendar-year
partitioning where appropriate · composite fiscal-period selection · keyset
pagination · centralized error handling · automated testing · local auth with
future Entra.

### 7.1 Master/reference datasets (§8)

`MKVZ`, `VCUST`, `ZMM173`, `ZLO04` get typed structures **without** forcing
amounts, fiscal periods or transaction partitioning. They are
code/text-selectable, independently retrievable, and visualizable.

Two cautions recorded from measurement:

- **A delivered snapshot is not a historical attribute series.** MKVZ is one
  point-in-time vendor extract; it must not be presented as the vendor's
  attributes throughout 2009–2024.
- **New delimiter convention.** `MKVZ`/`VCUST`/`ZLO04` are **semicolon**-
  delimited — the first in this project. C1 must detect, never assume.

---

## 8. Approvals required

| # | Approval | Unblocks |
|---|---|---|
| 1 | **Batch 1 canonical names** (16, awaiting review) | A5, real mapping activation |
| 2 | **`EBELN` → `purchasing_document_number`** (evidence submitted) | purchasing concept naming |
| 3 | **Class E handling** (40 verified / 40 unverified split) | exclusion recording |
| 4 | **Real historical import authorization** | C8 |
| 5 | **Cloud destination, credentials, access policy** (Q8) | C9, Phase I7 |
| 6 | **Entra tenant / app registration** (Q9) | D7 |
| 7 | **`pip-audit` install/network** | I5 |
| 8 | **Phase E/F frontend build authorization** | the frontend itself |

Approval 8 is the one I most need: **the frontend does not exist**, and
§14's vertical slice cannot be demonstrated without it.

---

## 9. Proposed immediate next step

Starting now, needing no approval:

1. **A3** — consolidate the two query builders (removes the standards
   violation I introduced).
2. **A4** — selection config to stable registry IDs (Q26), disposable DBs.
3. **D1–D3** — authentication, the hard prerequisite for all authorization.
4. **F1** — retrieval endpoint, making the selection engine reachable.

That sequence produces a demonstrable authorized retrieval path over
synthetic fixtures, after which the frontend (E1–E3) makes it visible.
