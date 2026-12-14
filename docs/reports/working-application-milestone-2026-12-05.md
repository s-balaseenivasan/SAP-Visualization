# First working end-to-end application milestone

**Date:** 2026-12-05
**Scope:** owner instruction 2026-12-05, §5 (API contract), §6 (authentication),
§7 (frontend F1–F5), §9 (first vertical slice), §11 (quality gates),
§13 (progress evidence).

Everything below was **executed**, not inferred. Where something was not
measured it says so.

---

## 1. The vertical slice runs end to end

Login → T-Code landing → FBL1N → dynamic selection → execute → HTTP API →
authorisation → PostgreSQL → full-width output → sort → pagination → export.

Proven in a real Chromium browser against the real backend and a real
PostgreSQL database (`sap_provision_test`), not against a mock.

| Evidence | File |
|---|---|
| Login screen | `docs/evidence/01-login.png` |
| T-Code landing | `docs/evidence/02-landing.png` |
| Dynamic selection | `docs/evidence/03-selection.png` |
| Output grid | `docs/evidence/04-output.png` |
| Output, scrolled to amounts | `docs/evidence/05-output-amounts.png` |
| Export delivered | `docs/evidence/06-export.png` |
| Exported workbook | `docs/evidence/FBL1N_6400_export_sample.xlsx` |

**No temporary frontend mock remains.** §9 required them removed before
claiming completion; the two throwaway Playwright specs used to drive the
screenshots were deleted and their coverage rewritten as permanent tests.

---

## 2. Route inventory

Eleven routes. `tests/api/test_app_surface.py` asserts this set by equality,
so an undeclared route fails the gate — it caught the export endpoint when it
was added.

| Method | Path |
|---|---|
| GET | `/health/live` |
| GET | `/health/ready` |
| GET | `/api/v1/meta` |
| GET | `/api/v1/contract` |
| POST | `/api/v1/auth/login` |
| POST | `/api/v1/auth/logout` |
| GET | `/api/v1/auth/me` |
| GET | `/api/v1/catalogue` |
| GET | `/api/v1/catalogue/{key}/selection` |
| GET | `/api/v1/catalogue/{key}/columns` |
| POST | `/api/v1/reports/{key}/execute` |
| POST | `/api/v1/reports/{key}/export` |

No T-Code appears in any route path — a test enforces that, so onboarding a
new T-Code needs no new route.

---

## 3. Browser-to-database retrieval, measured

Mode A over 2015-04-01..2023-03-31 against the synthetic pilot table:

* 400 rows seeded (seed 424242), keyset-paginated, `partition_pruning: true`
* per-currency totals, **no grand total**: `CNY −192,043.23` (17 rows),
  `EUR −156,599.85` (11), `INR −115,072.06` (11), `USD 93,845.64` (13)
* amounts cross the API as **strings**, never JSON numbers
* `2019-09-24` resolves to FY2019 period 12, confirming the Oct–Sep variant

Authorisation, measured per role:

| Actor | Catalogue | Export |
|---|---|---|
| `archive_viewer` | 1 T-Code | **403 AUTHZ_005** (no export permission) |
| `archive_analyst` | 4 T-Codes | 200, file delivered |
| ungranted T-Code | absent | **403 AUTHZ_004** |
| missing CSRF | — | **401 AUTH_001** |
| no session | — | **401 AUTH_001** |

An unauthorised T-Code is **absent** from the catalogue, not greyed out.

---

## 4. The export obeys Q21

Two-step by design: the first call returns the row count and the format and
writes **no file**; only an acknowledged call produces one. §6 of
`docs/export/export_standards.md` prohibits starting a partitioned export with
no warning.

One **Export** button, not one per format — the label becomes "Download Excel"
or "Download CSV archive" once the count is known, because §6 prohibits
labelling a button "Export to Excel" when the result will be CSV.

Verified in the delivered workbook:

* 18 column headers, **all English business names**, no SAP field name
* **no vendor column** (Q20 unresolved)
* dates `DD-MM-YYYY`; identifiers keep leading zeros (`0051000000`)
* amounts written as **text**, so Excel cannot turn `-1091062891.25` into
  `-1.09106E+09`
* a **Manifest sheet** carrying every field §5 requires, including
  `vendor_code (BLOCKED — Q20 …)` and the correlation id
* `DATA CLASSIFICATION: SYNTHETIC DEVELOPMENT DATA` inside the file, because
  the file outlives the screen that said so

Thresholds, measured against the decision function:

| Rows | Format | Parts |
|---|---|---|
| 999,999 | Excel | 1 |
| 1,000,000 | partitioned CSV | 1 |
| 2,300,000 | partitioned CSV | 3 |

The 2,300,000 case reproduces the standard's worked example verbatim.
Partitioning was exercised for real with a reduced partition size: 3 parts,
every part carrying the full header, 400/400 rows accounted for, names
zero-padded so lexical order equals logical order, UTF-8 BOM and CRLF present.

**A row-count or part-count mismatch raises rather than writing a short
file.** Truncation is forbidden, so an overflow is an error, never a quietly
shortened export.

---

## 5. Quality gates

| Gate | Result |
|---|---|
| `ruff check .` | All checks passed |
| `mypy app` | no issues, **71 files** |
| `bandit -r app --severity-level high` | **0 HIGH** |
| `pytest --cov=app` | **1,473 passed, 1 skipped, 93.91% branch** |
| Playwright | **32 passed** (10 smoke + 22 browser journey) |
| `pip-audit` | **42 packages, 0 vulnerabilities** |
| `verify --db sap_drift_test` | **FAIL, 7 errors — as required** |

No gate was weakened. The drift fixture's error count rose from 5 to 7 only
because it legitimately lacks the two schemas migration 0010 adds.

### Unit tests are not proof that the application works

§11 says so, and this was **demonstrated rather than quoted**. A mutation was
injected making the contract emit `BLART` as a column label — a direct Q17
violation, an SAP technical field name rendered as a UI header:

* **1,412 backend tests passed.** Every one.
* The browser suite failed, naming it: `header "BLART" must not expose SAP
  field BLART`.

The gap was real: `SAP_TECHNICAL_FIELD_NAMES` was enforced against the
canonical name but not against the display **label**, an unguarded second path
to the same surface. Four assertions were added to
`tests/unit/test_contract_fields.py`, and re-injecting the mutation now fails
three of them. The mutation was reverted and the file verified byte-identical
to its backup.

---

## 6. Protected assets

| Asset | State |
|---|---|
| `sap_bench` | **1,392,252 rows, `sum(dmshb) = −1,091,062,891.25`** — unchanged |
| `sap_bench` schemas | no `sap_auth`, no `sap_synthetic` |
| `sap_bench` Alembic | no version table — never Alembic-managed |
| Revisions 0001–0009 | unmodified; 0010 is additive and reversible |
| Checksum records | none cleared |
| PostgreSQL config | not modified, service not restarted |
| `Templates/`, `UI Refer/` | **0 files** modified today |
| `Data/` | no write performed; see the note below |

On `Data/`: no tool call in this session wrote to it, and every file this
session created or changed is under `backend/`, `frontend/`, `e2e/`, `docs/`
or `CLAUDE.md`. A full traversal of **232,172 files / 312.75 GB** did not
complete in reasonable time, so the directory-wide check is **partial**: the
one subtree that reported today's timestamps (`Data/KSB1_6400/`) was examined
and its newest file is **00:17**, hours before this session began at 08:38.
Those timestamps carry the signature of a pre-session file copy — identical
mtime and atime, clustered at 00:03 — not of an edit.

---

## 7. Still open — not resolved by this milestone

* **Q20** — the `LIFNR`/`U_LIFNR` vendor pair still needs the Extraction Team.
  No vendor column is exposed anywhere, and the export manifest names the
  omission and its reason.
* **Q27** — ME2N's `BLDAT`/`BEDAT` equality is not equivalence. No ME2N column
  is bound to `purchase_order_date`, and ME2N retrieval returns an honest
  refusal rather than a wrong answer.
* **Attachments (Q5/D2)** — the availability model exists; no attachment
  endpoint is implemented.
* **Export beyond 100,000 rows** — refused with `EXPORT_TOO_LARGE` rather than
  streamed. The 312.75 GB archive needs an asynchronous job; promising one
  synchronously would fail at the socket, not at the boundary.
* **Real historical import** — not started and not authorised. Every row in
  this milestone is synthetic.
* **`sap_provision_test` checksum** — `verify` reports `MIGRATION_AMENDED`
  from an in-development edit of 0010. Clearing a checksum row is forbidden,
  so this needs an owner decision. A **fresh** database installs to head
  cleanly, proven by a test that builds one from empty.
* **Entra ID (Q9)**, **hosting (Q8)**, **concurrency/export benchmarks
  (B9/B10)** — unchanged.
