# One physical table per T-Code — inventory, disk assessment and staged plan

**Written 2026-12-08. PLAN FOR REVIEW — no production change has been made.**
Every figure below was measured on production (`historical_data`, Alembic head `0059`)
on 2026-12-08 with read-only queries. Nothing is inferred unless marked *inferred*.

Requirement as stated: a separate physical table per T-Code, named after the T-Code
(not a view), all company codes visible to every authorised user, normal database
authentication and write protection kept.

---

## 1. Inventory — where each T-Code's rows live today

| T-Code | Lives in today | Other T-Codes in that table | Rows (company / version state) | Target |
|---|---|---|---|---|
| FBL1N | `financial_accounting.fbl1n` **and** shared `line_item` | line_item: FBL3N, FBL5N | 1,392,252 @6400 + 11,688 @1885, PUBLISHED | `financial_accounting.fbl1n` — **exists** |
| FBL3N | `financial_accounting.fbl3n` **and** `line_item` | — | 126,874 @1885, PUBLISHED | `financial_accounting.fbl3n` — **exists** |
| FBL5N | `financial_accounting.fbl5n` **and** `line_item` | — | 830 @1885, PUBLISHED | `financial_accounting.fbl5n` — **exists** |
| ME2N | `purchasing.me2n` | none | 1,198,981 @6400 + 8,713 @1885, PUBLISHED | `purchasing.me2n` — **exists** |
| ME2K | `purchasing.document_item` | **ME2J** | 626,621 @6400, PUBLISHED | `purchasing.me2k` — needs a **split** |
| ME2J | `purchasing.document_item` | **ME2K** | 372,099 @6400 + 2,066 @1885, LOADED (unpublished) | `purchasing.me2j` — needs a **split** |
| KSB1 | `controlling.cost_center_line_item` | none loaded (CJI3 planned, §1.2) | 47,046,870 @6400 + 37,535 @1885, LOADED (unpublished) | `controlling.ksb1` |
| MB51 | `logistics.material_document_item` | none | 25,395,902 @6400 + 20,776 @1885, LOADED (unpublished) | `logistics.mb51` |
| ZFI114 | `logistics.stock_transfer` | none | 860,426 @6400, PUBLISHED | `logistics.zfi114` |
| COOIS | `production.production_order` | none | 277,296 @6400, PUBLISHED | `production.coois` |

### 1.1 FI duplication — which copy is authoritative

Both copies carry the **same `dataset_version_id`** and reconcile **cent-exact**
(measured today, `sum` of the local-currency amount):

| Dataset | `fbl*` table | shared `line_item` |
|---|---|---|
| FBL1N@6400 | 1,392,252 / **−1,091,062,891.25 INR** | identical |
| FBL1N@1885 | 11,688 / −350,865,194.55 LKR | identical |
| FBL3N@1885 | 126,874 / 180,459,457.08 LKR | identical |
| FBL5N@1885 | 830 / 170,405,737.45 LKR | identical |

**Proposal: the `fbl*` tables are authoritative.** They are the wider copy (181–191
columns against `line_item`'s 53), already carry RLS + FORCE + policies + fencing
triggers, and reproduce the protected reference. The application still reads
`line_item` in `archive_routes.py`, `real_fi_report.py` and the attachment-evidence
path (`query_builder.py:174`), so `line_item` cannot be retired until those move.
See `per-tcode-table-cutover-evidence-2026-12-07.md`.

### 1.2 CJI3 — an eleventh T-Code that is NOT in the ten-row list

Owner decision CJI3-3 (2026-12-08, revisions `0056`–`0059`) puts CJI3 (8,836,073
package rows) into `controlling.cost_center_line_item` **beside KSB1**, with a
`selection_company_code` column and a policy change for Q3. **Measured today: 0 CJI3 rows are loaded** — the table holds KSB1 only, so a rename is still clean.
Under the new requirement CJI3 needs its **own** table, `controlling.cji3`, and the
decision CJI3-3 ("reuse KSB1's table") is superseded. **Needs owner confirmation.**

### 1.3 ME2N / ME2K "unpublished versions" hold no rows

`sap_config.dataset_version` lists an unpublished ME2N_1885 version and two LOADED +
two SUPERSEDED ME2K versions, but **every row in `purchasing.me2n` and
`purchasing.document_item` belongs to the published version** (or to ME2J's LOADED
one). Those version records are empty; no incomplete ME2N/ME2K data can be exposed.

---

## 2. Disk assessment

All business tables are in `pg_default` on **C:**
(`C:/Program Files/PostgreSQL/18/data`). C: free = **53.42 GiB**, measured 2026-12-08.

| Table | Heap | Indexes | Total |
|---|---|---|---|
| `controlling.cost_center_line_item` | 39 GB | 5.4 GB | **44.0 GiB** |
| `logistics.material_document_item` | 13 GB | 3.4 GB | **16.0 GiB** |
| `financial_accounting.fbl1n` | 935 MB | 160 MB | 1.07 GiB |
| `financial_accounting.line_item` | 557 MB | 141 MB | 0.68 GiB |
| `purchasing.me2n` | 519 MB | 91 MB | 0.60 GiB |
| `purchasing.document_item` | 489 MB | 104 MB | 0.58 GiB |
| `logistics.stock_transfer` | 420 MB | 70 MB | 0.48 GiB |
| `production.production_order` | 355 MB | 47 MB | 0.39 GiB |

**A copy-based migration does not fit.** Copying KSB1 + MB51 needs ~60 GiB of new
table space alone, plus WAL generated at roughly **2× the data** (measured 729 B/record
WAL vs 363 B/record stored, §12 storage report) — against 53.42 GiB free. KSB1 alone
(44 GiB + WAL) does not fit either.

**A rename fits at zero cost.** Where a shared table holds exactly one T-Code,
`ALTER TABLE ... RENAME TO <tcode>` is a catalogue change: no rows are read or written,
no space is used, and **RLS, FORCE, policies, CHECK constraints, indexes, grants and the
fencing trigger all stay attached** (they are bound to the table's OID, not its name).
That is the decisive advantage over `CREATE TABLE AS`, which copies none of them.

Only `purchasing.document_item` needs a real split (ME2K + ME2J, 0.58 GiB). Estimated
*(inferred from the measured per-record figures)*: ≤ 0.6 GiB new tables + ≤ 1.2 GiB WAL.
Fits comfortably.

⚠ **There is no current backup.** Standing owner rule: no backups until the 34 T-Codes
are complete and E: is mounted; never to C:. Renames are reversible by renaming back;
the ME2K/ME2J split keeps `document_item` untouched until verified. Nothing in this plan
deletes data before an explicit, separate approval.

---

## 3. Company-code visibility — a separate decision

Today every business table has FORCE RLS and a policy limiting rows to the session's
`app.company_codes`, plus a source-system predicate. The application also narrows
company scope per T-Code (`authorize_dataset` / `scope_for_dataset`, `group_scope_grant`).

To make every company visible to every authorised user there are three ways. **I
recommend A.**

| Option | How | Schema change | Keeps |
|---|---|---|---|
| **A. Grant change** | give each permission group every company for the T-Codes it may see | **none** | RLS, all tests, the ability to restrict again later |
| B. Policy change | rewrite each policy to drop the company predicate, keep source-system | one revision | RLS mechanism; company tests must be rewritten |
| C. Disable RLS | `ALTER TABLE ... NO FORCE / DISABLE ROW LEVEL SECURITY` | one revision | nothing — also removes the source-system separation that keeps synthetic/fixture rows out |

Under A, the T-Code-level authorisation (who may open FBL1N at all) and the
database login separation are unchanged, exactly as the requirement asks. Q3 (CJI3's
other-company rows) becomes moot under any option.

⚠ **Published-only filtering.** The current views show only PUBLISHED rows. A renamed
table shows **every** row to a direct SQL reader — today that means KSB1, MB51 and ME2J,
which are entirely LOADED and unpublished. The application is unaffected (it always
filters on the published `dataset_version_id`), but `sap_reporting` users querying the
table directly would see unpublished data. Decision needed: accept, or publish those
datasets first, or hold `sap_reporting`'s SELECT on those tables until published.

---

## 4. Staged plan — one stage per approval

Each stage is one Alembic revision plus the matching code change, followed by the full
quality gate and a reconciliation measured on a **separate connection**: row count per
company, per-currency totals, RLS/FORCE/policy/trigger presence, and a request through
the real API as a restricted user.

| Stage | Change | Data moved | Rollback |
|---|---|---|---|
| 1 (pilot) | `production.production_order` → `production.coois` | none | rename back |
| 2 | drop view `logistics.zfi114`; `stock_transfer` → `zfi114` | none | rename back, recreate view |
| 3 | drop view `logistics.mb51`; `material_document_item` → `mb51` | none | same |
| 4 | CJI3 decision (§1.2), then drop view `controlling.ksb1`; `cost_center_line_item` → `ksb1` (and `controlling.cji3` created separately if CJI3 is split) | none for KSB1 | same |
| 5 | create `purchasing.me2k` and `purchasing.me2j` with **explicit** DDL (RLS, FORCE, policies, CHECKs, trigger — never `LIKE`/`CREATE TABLE AS`), copy rows by `t_code`, reconcile, repoint code; drop the two views | ~0.6 GiB copy | `document_item` left untouched |
| 6 | repoint FI reads from `line_item` to `fbl*` | none | revert code |
| 7 | company visibility (§3, option chosen by owner) | none | reverse grants / revision |
| 8 | retire `purchasing.document_item` and `financial_accounting.line_item` | **destructive — separate explicit approval** | backup required first |

Each rename also updates `sap_config.dataset.business_table` and every code reference.
Measured today: **87 files** under `backend/app`, `backend/tests`, `frontend/src` and
`scripts` name one of the shared tables. A rename takes a brief `ACCESS EXCLUSIVE`
lock, so the API should be stopped during each stage.

---

## 5. Decisions needed from the owner

1. Confirm `fbl*` as the authoritative FI copy (§1.1).
2. CJI3: own table `controlling.cji3`, superseding CJI3-3 (§1.2).
3. Company visibility: option A, B or C (§3).
4. Unpublished rows in renamed tables: accept / publish first / withhold from `sap_reporting` (§3).
5. Approve Stage 1 (COOIS rename) as the pilot.
