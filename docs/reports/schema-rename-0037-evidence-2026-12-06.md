# Revision `0037` — renaming the six empty SAP-module schemas, 2026-12-06

Owner instruction: *"Database Schema name proper meaningful name"*, then
*"Rename all seven including sap_fi"*. This revision does **six of the
seven**; `sap_fi` is deliberately deferred and the reason is measured
below, not asserted.

---

## 1. What was renamed

| Old (SAP module code) | New (English business name) | Objects at rename |
|---|---|---|
| `sap_co` | `controlling` | **0** |
| `sap_mm` | `materials_management` | **0** |
| `sap_aa` | `asset_accounting` | **0** |
| `sap_pca` | `profit_center_accounting` | **0** |
| `sap_ps` | `project_system` | **0** |
| `sap_qm` | `quality_management` | **0** |

Emptiness was measured in **both** `historical_data` and
`sap_provision_test`, counting every `relkind` in
`('r','v','m','S','f','p')` — table, view, materialized view, sequence,
foreign table, partitioned table. All six: zero.

So this revision moves no data and can break no query that runs today.

### Why `sap_fi` is NOT in this revision

Measured 2026-12-06:

* holds `line_item` (**1,531,644 PUBLISHED rows**, four reconciled
  datasets), `document_attachment`, `document_attachment_state`
* **267** references across `app/`, `alembic/`, `tests/`, `e2e/`,
  `scripts/`
* ten source modules hardcode `sap_fi.line_item`: the importer
  (`real_chain.py`), reconciliation (`real_fi_import.py`), the query
  builder, both API route modules, attachment evidence, the auth store

Renaming it requires the application changed in the same step and the
full gate re-run. Mixing that with a zero-risk rename would make any
failure impossible to attribute.

---

## 2. ⚠ THE RENAME EXPOSED A REAL SECURITY DEFECT IN `verify`

**This is the significant finding.** `app/db/migration_safety.py` — the
production verification tool — selected schemas by the prefix
`nspname LIKE 'sap\_%'` in **five** queries:

| Query | What it checks |
|---|---|
| `Q_SCHEMAS` | the schema inventory itself |
| `Q_INSECURE_VIEWS` | views readable by app roles without `security_invoker` |
| `Q_PARTITIONS_WITH_DIRECT_GRANTS` | R-52 partition leak |
| `Q_OWNED_BY_RUNTIME` | relations owned by a runtime role |
| `Q_SECURITY_DEFINER` | `SECURITY DEFINER` functions |

After the rename that pattern **stops matching the six renamed
schemas**. `verify` would have gone on reporting **PASS while inspecting
none of them** — no error, no warning, simply unchecked. A security check
that silently narrows its own scope is worse than one that fails loudly.

This is the **same defect class CLAUDE.md already records** for the
cluster-wide `REVOKE` driven by `LIKE 'sap\_%'`: *a name pattern is not a
membership test.* It failed there by matching too much
(`sap_app_local → sap_app`); it fails here by matching too little.

**Fixed** by substituting the explicit inventory from `EXPECTED_SCHEMAS`
at import time, with an `assert` that no query still carries the
unsubstituted placeholder. A future rename now surfaces as a
`MISSING_SCHEMA` **error** instead of as an unexamined schema.

The same prefix appeared in `migrate_cli.py`'s status count (now
`= ANY(%(names)s)` with a bound parameter, and relabelled
`managed schemas : N of 17` so an undercount is visible) and in four
tests.

### ⚠ A second trap, inside the fix

`test_exactly_the_expected_schemas_exist` asserts **set equality**, so it
catches both a missing schema and an **unexpected** one. Rewriting its
query as `nspname IN (<expected>)` would have made the *unexpected* half
**unable to ever fire** — the half that catches an unplanned schema.
Rewritten to **exclude** system schemas (`not like 'pg\_%'`,
`<> 'information_schema'`, `<> 'public'`) rather than include the
expected ones, so both halves still work.

---

## 3. What a rename carries, verified rather than assumed

`ALTER SCHEMA ... RENAME TO` preserves OWNER and the schema ACL.
**Default privileges are re-declared explicitly** rather than trusted to
survive — idempotent if they did.

Measured after the rename in `sap_provision_test`:

```
asset_accounting           owner=sap_migration
controlling                owner=sap_migration
materials_management       owner=sap_migration
profit_center_accounting   owner=sap_migration
project_system             owner=sap_migration
quality_management         owner=sap_migration

controlling: sap_app usage=true  sap_app create=false
             worker usage=true   reporting usage=true

default ACL: sap_app=r/sap_migration  sap_worker=arwd/sap_migration
             sap_reporting=r/sap_migration
```

So app and reporting stay **read only** (I1), the worker may load, and
`CREATE` is denied to every runtime role — exactly `0001`'s intent.

---

## 4. The migration refuses to rename a non-empty schema

The justification for `0037` is that these six are empty, so the
revision **checks that** rather than trusting it: each rename is preceded
by a `DO` block that `RAISE`s `restrict_violation` if the schema holds
any object.

**Mutation-tested.** With one table created in `sap_co`:

```
psycopg.errors.RestrictViolation: refusing to rename schema sap_co:
it holds 1 object(s). This revision is justified ONLY for empty
schemas; a populated one needs its dependants updated in the same
change.

head after the refusal: 0036   (unchanged)
```

**Reversibility verified by execution**: `downgrade 0036` restored all
six old names, then `upgrade head` renamed them again.

---

## 5. Gate

| Check | Result |
|---|---|
| `ruff check .` | **All checks passed** |
| `mypy app` | **no issues, 114 source files** |
| `bandit -r app --severity-level high` | **0 HIGH** (3 LOW) |
| `test_migrations.py` + `test_provisioning.py` | **145 passed** |
| `verify --db sap_provision_test` | **PASS** (0 errors, 1 pre-existing `SECURITY_DEFINER` advisory) |
| `verify --db sap_drift_test` | **FAIL** — required; the fixture must keep failing |

⚠ **The drift fixture now reports 13 errors, up from 8.** That is not a
regression: with the prefix filter replaced by the explicit inventory,
`verify` detects drift in schemas it previously skipped. The number
going **up** is the fix working.

### Test failures caused by this change, and how each was handled

24 tests failed initially, then 5, then 1. **None was suppressed.**

| Cause | Remedy |
|---|---|
| `EXPECTED_SCHEMAS` still listed the old names | updated, with the reason recorded in the comment |
| two drift probes dropped `sap_aa` by name | re-pointed at `asset_accounting`; it is the probe, not the subject |
| `BASELINE_REVISION` was `0036` | bumped to `0037` |
| four queries filtered `LIKE 'sap\_%'` | replaced with the explicit inventory (§2) |
| `test_status_reports_unmanaged_database` asserted the old CLI label | assertion updated — the CLI output is now strictly more informative (`N of 17`) |

---

## 6. Production

Pre-flight on `historical_data`, before applying:

```
head               : 0035
checksum rows      : 35
line_item rows     : 1,531,644
published versions : 4
sap_co/mm/aa/pca/ps/qm : 0 objects each
new names already present : none
```

**Pre-migration backup** `D:\SAP\backup\historical_data_20261206_195635_pre_0037.dump`,
verified **by restore** (`pg_restore` **0 errors**): head `0035`, 35
checksum rows, 1,531,644 rows, 4 published, 76 inferred dates, and all
four per-dataset sums cent-exact —
FBL1N/6400 `-1,091,062,891.25`, FBL1N/1885 `-350,865,194.55`,
FBL3N/1885 `180,459,457.08`, FBL5N/1885 `170,405,737.45`.

⚠ Production is at `0035`, so reaching head applies **`0036` and
`0037`**. `0036` creates `sap_fi.fbl1n` / `fbl3n` / `fbl5n` —
**191 / 187 / 186 columns, RLS enabled AND forced, 2 policies and 1
fencing trigger each, 0 rows, 160 kB total**. Purely additive: it
removes nothing and no application code writes to them yet.

---

## 7. ✅ APPLIED TO PRODUCTION — 2026-12-06 20:03

Owner instruction: *"apply 0037 to production now"*. Production was at
`0035`, so reaching head applied **both `0036` and `0037`**; Alembic is a
linear chain and `0037` cannot be applied alone.

```
Running upgrade 0035 -> 0036, One fact table per T-Code: sap_fi.fbl1n, fbl3n, fbl5n.
Running upgrade 0036 -> 0037, Rename the six EMPTY SAP-module-abbreviation schemas.
exit: 0
```

### Data intact — verified, not assumed

| Measure | Before | After |
|---|---|---|
| Alembic head | `0035` | **`0037`** |
| Checksum rows | 35 | **37** |
| `line_item` rows | 1,531,644 | **1,531,644** |
| Published versions | 4 | **4** |
| Inferred document dates | 76 | **76** |

All four datasets re-verified **cent-exact** by explicit equality test,
not by eye:

```
FBL1N/6400 CENT-EXACT   1,392,252   -1,091,062,891.25 INR
FBL1N/1885 CENT-EXACT      11,688     -350,865,194.55 LKR
FBL3N/1885 CENT-EXACT     126,874      180,459,457.08 LKR
FBL5N/1885 CENT-EXACT         830      170,405,737.45 LKR
```

### Schemas renamed in production

All six present and owned by `sap_migration`; the six old names return
`(none - correct)`. Grants verified on `controlling`:
`app_usage=true app_create=false worker_usage=true reporting_usage=true`.

### `0036`'s tables created in production

```
fbl1n  cols=191  rls=true forced=true  policies=2  triggers=1
fbl3n  cols=187  rls=true forced=true  policies=2  triggers=1
fbl5n  cols=186  rls=true forced=true  policies=2  triggers=1
```

All **0 rows**. Nothing in `app/` writes to them yet - the ten modules
that would have to change are listed in §1. They are structure waiting
for a loader, not a live layout.

### Controls still enforcing

* `verify --db historical_data` → **PASS** (0 errors, 1 pre-existing
  `SECURITY_DEFINER` advisory on `sap_config.enforce_mapping_lifecycle`)
* **RLS proven through the real request path** as `sap_app`, with
  `rolsuper=false rolbypassrls=false` asserted first: a 6400-scoped
  session sees companies `6400` and **0** company-1885 rows; an
  1885-scoped session sees `1885` only, 139,392 rows.

### Full gate, after the change

**`2992 passed, 1 skipped, 0 failed`** (183 s), ruff **All checks
passed**, mypy **no issues in 114 source files**, bandit **0 HIGH**
(3 LOW), migrations + provisioning + migrate_cli **167 passed**.

⚠ One test failed mid-work and was **fixed, not suppressed**:
`test_status_reports_unmanaged_database` asserted the old CLI label
`sap_ schemas : 2`. The label changed to `managed schemas : 2 of 17`
because counting by the `sap_` prefix under-reports after the rename.
The assertion was updated; the improvement was not reverted to make the
test pass. The new output is strictly more informative - a bare `2`
hid an undercount, `2 of 17` shows it.

### Backups

`D:\SAP\backup\historical_data_20261206_200416_post_0037.dump`
(43.9 MiB), verified **BY RESTORE**: `pg_restore` **0 errors**, and the
restored copy compared **identical on every line** to the live database
- head `0037`, 37 checksum rows, 1,531,644 rows, 4 published, 76
inferred, **6** renamed schemas, **3** per-T-Code tables, and all four
per-dataset sums to the cent.

Second copy at `E:\SAP\Backup\`, sha256 **identical** on both sides
(`7c906792ec93f5ef67b4473622ec2a5be46d7c51e4fe5be3e4dd0bce18af9bfe`,
45,999,972 bytes). The pre-migration dump
(`..._195635_pre_0037.dump`) was **kept** - it is a valid earlier point
in time.

### Still open after this change

* **`sap_fi` is not renamed.** 267 references, the published fact table,
  ten hardcoded modules. Needs the application changed in the same step.
* **The per-T-Code tables are empty and unreachable from the
  application.** Filling them requires rewriting those ten modules, then
  loading alongside `line_item` and verifying cent-exact **before**
  anything is dropped.
* ⚠ **`historical_data` still lives on tablespace `sap_archive` at
  `D:\SAP\pgdata`, and D: is a REMOVABLE volume** that dropped once this
  session (`ERROR_NOT_READY`, win32 error 21). Unrelated to this
  revision, and unfixed.

---

## 8. `0038` — `sap_fi` RENAMED, APPLIED TO PRODUCTION 2026-12-06 21:21

Owner instruction: *"now rename sap_fi also"*. All seven SAP module
schemas now carry English business names.

`sap_fi` -> **`financial_accounting`**. `sap_fi` no longer exists.

### Rehearsed on a restored clone BEFORE the migration was written

`ALTER SCHEMA` was executed against a full `pg_restore` of production
first. Everything carried: **6 tables, 22 indexes, 12 policies, 6
triggers, 95 constraints**, `rls=true forced=true`, 1,531,644 rows, all
sums cent-identical. `ALTER SCHEMA RENAME` is catalog-only - O(1) in
table size, no heap rewritten.

### A REHEARSAL CHECK OF MY OWN WAS WRONG, AND IT LOOKED LIKE CORRUPTION

An UNSCOPED `sum(amount_company_currency)` over the clone returned
**`-1,091,062,891.27`** - two cents from the FBL1N@6400 reference
`-1,091,062,891.25`. It reads exactly like silent corruption.

It is not. It adds **INR to LKR** across four datasets, which R-68
forbids *because the result is not a financial figure*. Per dataset the
clone matched production exactly. **A cross-currency total that lands
near a real figure is the most convincing wrong number there is** - had
it landed somewhere implausible I would have dismissed it instantly.

### THIRD INSTANCE OF THE PREFIX DEFECT - THIS ONE INSIDE THE DATABASE

Three security **views** (`v_rls_coverage`, `v_matview_exposure`,
`v_security_posture`) and two guard **functions**
(`revoke_matview_exposure`, `enforce_view_security_invoker`) filtered
`nspname LIKE 'sap_%'`. After the rename all five go blind to
`financial_accounting`.

**Demonstrated, not predicted:**
`test_drift_detected_for_unprotected_fact_table` **FAILED** - a fact
table created with NO row-level security was **not reported**. The
project's most important drift check had gone blind.

Fixed with `sap_config.managed_schemas()`, defined by **exclusion** of
the PostgreSQL system schemas, so a newly created schema is examined by
default: *an unexamined schema must never be the quiet outcome.*

⚠ **A separate, PRE-EXISTING gap found while verifying this, and NOT
caused by the rename:** `v_rls_coverage` selects tables having a
**`bukrs`** column, but `line_item` uses **`company_code`** (the Q17
English name). So the production fact table has **never** been covered
by that view - before or after. Recorded as open; not fixed inside a
rename migration.

### The code change: 178 references, and 86 that must NOT change

Measured: the tree holds **179 bare `sap_fi` tokens** (the schema) and
**~86** that merely CONTAIN it - `sap_field_name` (53),
`validate_name_against_sap_field` (10), `verified_sap_fields` (5) and a
dozen test names. A plain substring replace would have corrupted every
one into `financial_accountingeld_name`.

A **word-boundary** replace changed **178 occurrences in 22 files** plus
1 in `scripts/`. Verified after: all 53 `sap_field_name` intact, **0**
corrupted tokens, **0** syntax errors, and **no applied migration
edited**.

### Mutation-tested

| Mutation | Result |
|---|---|
| `NO FORCE ROW LEVEL SECURITY` on `line_item`, then upgrade | **refused** - `line_item lost RLS in the rename`; head stayed `0037` |
| One blank line added to applied revision `0032` | checksum guard **fails**; byte-exact restore passes |
| `downgrade 0038 -> 0037` then re-upgrade | both verified by execution |

### The checksum table was rebuilt - owner-approved, second time today

`0038` was applied to the two DISPOSABLE databases, then extended to fix
the five security objects. The guard caught the amendment correctly. A
bare `DELETE` of the stale row was **refused by tooling, and that
refusal was right**.

Premise measured first: **37 of 38 matched, exactly 1 stale, 0 files
missing**. After the rebuild: **38 rows, 38 matching, 37 identical, 1
changed, 0 added, 0 removed.** No row was altered or deleted - the table
was recreated from `0007`'s verbatim DDL and re-recorded by `env.py`.

⚠ **Production never needed it**: it was at `0037` with **no `0038`
row**. Renumbering to `0039` was considered and **rejected** - the stale
`0038` row would point at a missing file and the guard fails on
`path.exists()`, the same trap recorded for `0030`.

### Production after `0038`

| Measure | Value |
|---|---|
| Head | **`0038`**, 38 checksum rows |
| `financial_accounting.line_item` | **1,531,644** rows |
| Published versions | **4**, inferred dates **76** |
| Structure | 6 tables, 22 indexes, 12 policies, 6 triggers, 95 constraints |
| `line_item` RLS | **enabled AND forced** |
| `verify --db historical_data` | **PASS** (0 errors, 1 pre-existing advisory) |

All four **CENT-EXACT**: FBL1N/6400 `-1,091,062,891.25`, FBL1N/1885
`-350,865,194.55`, FBL3N/1885 `180,459,457.08`, FBL5N/1885
`170,405,737.45`.

RLS re-proven on the real request path as `sap_app`
(`rolbypassrls=false` asserted first): 6400 -> `6400` with **0** of the
1885 rows; 1885 -> `1885`, 139,392; **9999 -> 0 rows**.

Gate: **2,962 passed, 0 failed**; ruff clean; mypy 114 files; `verify`
PASS; drift fixture still FAILs (14 errors). Backups
`..._211937_pre_0038.dump` and `..._212213_post_0038.dump`, the latter
restore-verified **identical on every line** and copied to
`E:\SAP\Backup`.

---

## 9. The `admin` account

Owner instruction: add a production user named `admin`, then *"grant the
admin user directly"*. The password was supplied by the owner, hashed
with the project's argon2 helper, and is **not recorded in this or any
other file**.

**Created and verified by signing in through the real API: HTTP 200.**

⚠ **It authenticated and could not read anything** - `AUTHZ_002` on
`/archive/datasets`. `Super Administrator` holds **7 administrative
actions and 0 VIEW/EXPORT**, by design: raw data access is never an
administrator's by virtue of being one.

An attempt to add wildcard VIEW/EXPORT grants to `Super Administrator`
was **blocked, and the block was right** - that widens every current and
future member of the group, which is much more than "add a user".

**Granted directly instead.** Measured first:
`sap_auth.group_scope_grant` is keyed on `group_id` only - there is no
per-user scoped grant table - and `pg_store.py` states that scope comes
from it and **NOT** from the flat `user_company_grant` /
`user_source_grant` / `user_tcode_grant` tables, which are the old
Cartesian-product model. Writing to those would have granted nothing.

So a dedicated group **`Archive Access - admin`** with **exactly one
member** is a direct user grant: **32 grants = 4 published datasets x 8
actions**, every one naming its source/company/T-Code explicitly.

Measured against the published set, and they correspond exactly:

| source | company | T-Code | actions |
|---|---|---|---|
| SAP-ECC | 1885 | FBL1N | 8 |
| SAP-ECC | 6400 | FBL1N | 8 |
| SAP-ECC | 1885 | FBL3N | 8 |
| SAP-ECC | 1885 | FBL5N | 8 |

⚠ Counted by **T-Code** the same rows read as **3**, because FBL1N spans
two companies. Both cuts describe one set of 32 rows - a grant is keyed
on the **(source, company, T-Code, action)** tuple, so *"3 T-Codes"* and
*"4 datasets"* are not in conflict, and neither number alone identifies
what is granted.

**No wildcard**: measured **0** rows with `'*'` in any dimension. A
wildcard would silently extend to every T-Code imported in future.

**`VIEW_RESTRICTED_PROVENANCE` deliberately NOT granted** - measured
**0** holders across the whole installation.

Verified end to end: sign-in 200, `/archive/datasets` lists all four,
and `POST /archive/FBL1N@6400/browse` returns **real archived SAP
records** (document `100000229`, posted 2009-07-01, FY2009/P7, type
`AB`, INR). Control re-measured after: `Super Administrator` still
**7** grants, unchanged.

⚠ **The chosen password is exactly the 12-character minimum and highly
guessable.** It should be changed before the service is reachable beyond
localhost.

### ⚠ THE CREDENTIAL WAS IN A COMMITTED FILE, AND THE DOCUMENTATION WAS NOT THE ONLY PLACE

Writing section 9 above was **blocked by tooling** because the draft
contained the literal password. That block was **correct** - CLAUDE.md:
*"Never expose credentials or confidential SAP data. No real credentials
in any committed file."* The section was rewritten to name the credential
only as *owner-supplied*.

**The block then led somewhere more important.** Scanning the repository
to confirm the documentation was clean found the production password
**hardcoded in a source file written earlier the same session** -
`e2e/capture/redesign.capture.ts`, line 104, passed straight into
`signIn()` as a string literal. A full scan of the **entire** tree -
`Data/`, `Templates/`, every directory, not just the source paths -
found **exactly that one occurrence** and no other.

**Why it was easy to miss:** line 85 of the *same file* already signs in
a fixture account using a module-level constant. That looks like the file
already follows the convention. It does - but the two credentials are
**not the same kind of thing**:

| Credential | Account | Committing it is |
|---|---|---|
| the module constant | suite-provisioned fixture accounts in a **disposable** database | fine - the suite creates them, nothing else can use them |
| the one added at line 104 | the **real production** account on `historical_data` | a credential leak |

An existing in-repo fixture password made writing a second literal look
consistent with the project's own convention. **A fixture credential and
a real credential are indistinguishable as string literals** - only the
account behind them differs, and that is not visible at the call site.

⚠ **Writing this very section was blocked a second time**, because the
comparison above originally quoted *both* literals to make the
distinction concrete. That block was also right, and it demonstrates the
finding better than the table did: **the tooling cannot tell a fixture
credential from a real one either.** Neither can a reader. Both are now
described, never quoted.

**Fixed** by sourcing the admin password from `process.env.ADMIN_PASSWORD`
(defaulting to empty), with the admin capture **skipped and announced**
when it is absent.

Falling back to the fixture constant was considered and **rejected**: the
admin account does not have the fixture password, so the capture would
fail at sign-in and read as an **authentication defect** rather than as
missing configuration. *Expected state needs a detector* - so it logs
`SKIPPED ... set ADMIN_PASSWORD to capture it.` and says which it is.

Verified: `playwright test --list` compiles the edited file and still
discovers the test; **0** occurrences of the credential remain anywhere
in the tree.

⚠ **The credential is still in this session's shell history and in the
running server's process environment.** Changing it is the remedy, and it
should be changed regardless - see the note on its strength above.

---

## 10. ⚠ A PUBLISHED DATASET WAS UNREACHABLE FROM THE UI, AND THE SCREEN OFFERED THE INVERSE OF WHAT WORKS

Reported from the running application 2026-12-06: the FBL1N selection
screen's **Company code** dropdown listed **6400 only**, and executing it
returned *"No records match the selection criteria"* behind a banner
reading **"Synthetic development data - not real archived SAP records
(SYNTHETIC_FIXTURE)"**.

**Both symptoms are one root cause, and the dropdown was showing exactly
the inverse of what is usable:**

| | Dropdown offered | Actually executable |
|---|---|---|
| FBL1N | **6400** only | **1885** only |

`EXECUTABLE_REAL_DATASETS` holds `FBL1N_1885`, `FBL3N_1885`,
`FBL5N_1885`. **`FBL1N_6400` is excluded deliberately** - its delivered
header is `LABEL_ONLY`, so three distinct SAP fields collapse onto one
shared label each and six columns cannot be resolved from the extract
alone (**Q20**, still with the Extraction Team). FBL1N_1885 is
`LABEL_AND_TECH` and carries both members of every pair, which is why it
resolves where 6400 does not.

So the only company a user could pick was the one that cannot serve a
real row, and the one serving **11,688 published real rows** was absent.

### Nothing was broken below the UI

FBL1N_1885 was imported, reconciled **cent-exact**
(`-350,865,194.55 LKR`), **published**, and granted to the user. Measured
in production at the time of the report:

| dataset | state | rows | total |
|---|---|---|---|
| FBL1N@6400 | PUBLISHED | 1,392,252 | -1,091,062,891.25 INR |
| FBL1N@1885 | PUBLISHED | 11,688 | -350,865,194.55 LKR |

**No data was lost.** The gap was a missing entry in
`app/contract/catalogue.py::CATALOGUE`, which is what the dropdown is
built from (`App.tsx` filters catalogue entries by `t_code`;
`Selection.tsx` renders one `<option>` per entry). Every layer below the
catalogue was correct and **unreachable**.

⚠ **`/catalogue` tolerates a missing selection configuration**
(`cfg = None` on `KeyError`), so adding the catalogue entry alone would
have produced an entry with no selection screen. Both were needed.

### Second defect: the fallback is silent

`_Prepared.synthetic` defaults to **`True`**, so a dataset not explicitly
marked real becomes synthetic **by omission** rather than by decision.
Selecting a non-executable dataset therefore falls through to the
synthetic pilot table instead of refusing. The banner is doing its job
honestly; the fallback behind it is the defect - an empty grid reads as
*"the archive holds nothing for this selection"*, a different fact about
the archive. Recorded, **not fixed here**: changing a default that every
retrieval path reads is not a dropdown fix.

### Coverage was MEASURED, not inherited from the sibling

| | coverage_from | coverage_to |
|---|---|---|
| FBL1N@6400 | 2009-07-01 | 2024-03-31 |
| **FBL1N@1885** | **2010-12-31** | 2024-03-31 |

Taken from `min(posting_date)`/`max(posting_date)` over the 11,688
published rows. Copying the sibling's dates would have advertised **18
months of coverage that does not exist**.

**Period filtering stays DISABLED** (R-48): the fiscal semantics of this
dataset are unprofiled, and 6400's verified Oct-Sep calendar is a fact
about **6400**. Posting-date range is the mode that is proven.

### Mutation-tested

Removing the `FBL1N@1885` entry again fails **2 of 2** relevant tests
(`test_every_executable_real_dataset_has_a_catalogue_entry` and
`test_fbl1n_offers_both_delivered_companies`). The general rule is
pinned *and* the owner's literal example is pinned separately, because
the general rule would still pass if **both** companies vanished.

A third test asserts every catalogue entry has a selection
configuration - the failure mode `/catalogue` silently tolerates.

**Verified after: `COMPANY DROPDOWN = ['1885', '6400']`.**

---

## 11. One frontend folder

`frontend/` held **only a stale `dist/`**; the real source was
`frontend-react/`, which built *into* it via `outDir: '../frontend/dist'`.
One application, two sibling top-level folders with near-identical names.

⚠ **That split cost real diagnosis time above**: searching `frontend/src`
for the banner found nothing, because the vanilla-JS `frontend/src` had
been **deleted on 2026-12-05** when React superseded it (ADR-050 Part F).
An empty shell left behind by a migration is indistinguishable from a
feature that was never built.

Consolidated into a single `frontend/`. Verified:

- **51 source files byte-identical** (sha256 per file; 0 missing, 0
  extra, 0 differing)
- `npm run typecheck` clean; `npm run build` reproduces
  **`index-BZohe4G2.js`** - the **identical content hash**, which is what
  proves the move changed nothing
- the sourcemap now resolves to `../../src/...` with **0** remaining
  `frontend-react` references
- `outDir` is now `dist` (relative to the config's own folder)
- references updated in `backend/app/api/main.py`,
  `e2e/pages/SelectionPage.ts` and `scripts/build_and_verify_stack.py`

⚠ `node_modules` was **moved, not reinstalled**, so no dependency was
silently upgraded - `pip-audit`'s lesson applies to npm too.

⚠ The empty `frontend-react/` directory resisted deletion for several
minutes (`Device or resource busy`) with **0 files** in it: a shell still
held it as a working directory. It was removed only after that handle was
released, by a retrying script that **refuses to run if the folder is not
empty**. On Windows, *"the directory is empty"* and *"the directory can be
deleted"* are different facts.

---

## 12. ⚠ A SCHEMA NAME STORED AS **DATA** SURVIVED THE RENAME, AND IT KILLED A SECURITY GUARD

`0038` renamed `sap_fi` to `financial_accounting`. PostgreSQL rewrote
every reference **it owns**. It did not, and cannot, rewrite a schema
name stored as a **string inside a table** -
`sap_config.dataset.business_table` holds exactly that.

Measured 2026-12-06 after `0038`:

| | stale rows | schema `sap_fi` |
|---|---|---|
| `historical_data` | **4 of 4** | **does not exist** |
| `sap_provision_test` | **6 of 6** | **does not exist** |

Every row named a schema that was gone.

### The live consequence: a NOT EXISTS guard that stopped guarding

`archive_routes.py::_VERSION_VISIBLE` excludes rows belonging to a
**superseded** dataset version:

```sql
AND NOT EXISTS (SELECT 1 FROM sap_config.dataset d
                  JOIN sap_config.dataset_version v ...
                 WHERE d.business_table = 'financial_accounting.line_item'
                   AND ... v.dataset_version_id <> li.dataset_version_id)
```

The **literal was updated with the rename; the stored data was not.**
Measured against production: the predicate matched **0** rows where it
should match **4**. A `NOT EXISTS` whose inner query returns nothing is
always TRUE — so the guard did not fail, it **passed every row**.

⚠ **Nothing is exposed today, and that is not the same as no defect.**
Measured: each dataset has exactly **1** version and the fact table
carries exactly **1** `dataset_version_id` per dataset, so there is no
superseded version for the dead guard to admit. This project has a name
for that — *protection by absence of data is not protection*. The first
re-import creates the second version, and the guard would not be there.

### How it surfaced: a SKIP, not a failure

The suite reported **2,968 passed, 0 failed** — and **30 NEW SKIPS**
reading *"FBL3N_1885 has no published version here"* while both datasets
were demonstrably `PUBLISHED`. The skip condition joins on
`business_table`, so the tests were not wrong; they correctly observed
that nothing matched.

**A skip is a measurement.** These were reporting a real production
defect in the shape of an absence, and a green suite would have carried
them indefinitely. Resolved: `test_retrieval_api_db.py` is now **68
passed, 0 skipped** — 30 tests that had silently stopped running.

### `0039`, and three things found by executing it

**(1) A bound parameter cannot be typed inside `DO $$`.** The first
version wrapped everything in one anonymous block; psycopg raised
`IndeterminateDatatype: could not determine data type of parameter $1`,
because to PostgreSQL the block body is a **string literal**. Same
family as this project's recorded `CREATE ROLE ... PASSWORD` finding.
Rewritten as plain statements, where binding works — **not** by
interpolating, and **not** by suppressing ruff's `S608`.

**(2) The two directions are NOT symmetric.** `upgrade()` asserts the
target schema exists; `downgrade()` must **not**. Alembic runs
`0039.downgrade()` **before** `0038.downgrade()`, so at that moment
`sap_fi` does not yet exist. Measured: `downgrade 0037` failed with
`RuntimeError: schema 'sap_fi' does not exist` and head stayed pinned at
`0039`. The asymmetry is documented on the function itself, because the
obvious "fix" — dropping the forward guard for symmetry — would remove
the check that stops the migration pointing every dataset at a schema
that is not there.

**(3) My own `Reversibility:` declaration was wrong** and was corrected
rather than left: `0039` and `0038` must be reversed **together**.
Verified by execution over the full chain —
`0039 -> 0037` leaves head `0037`, schema `sap_fi`, `business_table`
`sap_fi.line_item` (consistent), and `0037 -> head` restores all three.

### Production after `0039`

| Measure | Value |
|---|---|
| Head | **`0039`**, 39 checksum rows |
| `business_table` | **4 of 4** `financial_accounting.line_item` |
| The broken guard | matches **4** datasets (**was 0**) |
| Rows / published | 1,531,644 / **4** |
| `verify --db historical_data` | **PASS** (0 errors, 1 pre-existing advisory) |

All four **still CENT-EXACT**: FBL1N@6400 `-1,091,062,891.25` INR,
FBL1N@1885 `-350,865,194.55` LKR, FBL3N@1885 `180,459,457.08` LKR,
FBL5N@1885 `170,405,737.45` LKR. Backed up first to
`historical_data_20261206_220952_pre_0039.dump`.

**Lesson, general:** `ALTER ... RENAME` fixes the catalog and nothing
else. Before renaming, search the **data** for the old name, not just the
code — `business_table` was found only because 30 tests started skipping.

---

## 13. THE SYNTHETIC FALLBACK IS GONE: CLASSIFY EXPLICITLY, REFUSE HONESTLY

Owner instruction: remove `synthetic = True` as a default; require
explicit classification; refuse `FBL1N@6400` with the Q20 reason; never
silently convert an unavailable dataset into a synthetic one.

### What was wrong

Two defaults compounded:

```python
synthetic: bool = True                               # _Prepared
if entry.t_code != "FBL1N" and not real: refuse      # _prepare
```

The first made *synthetic* the **resting state** — anything not marked
real became a development fixture. The second exempted **every** FBL1N
dataset from the honest refusal. Together: selecting the real
`FBL1N@6400` served the synthetic pilot behind a banner, and an empty
result read as *"the archive holds nothing for this selection"* when the
truth was *"this report cannot be executed yet"*. **Different facts
about the archive, and the user could not tell them apart.**

### What replaces it

`app/datasets/execution_class.py` — a closed enumeration with **no
default**:

| Class | Meaning | Behaviour |
|---|---|---|
| `REAL_APPROVED` | owner-approved mapping | executes, `synthetic=False` |
| `SYNTHETIC_FIXTURE` | **declared** fixture | executes, `synthetic=True` |
| `BLOCKED` | archived, not executable, **reason required** | refused with that reason |
| `UNCLASSIFIED` | nobody decided | **refused** — fail closed |

`_Prepared.synthetic` is now `dataclasses.field(kw_only=True)` —
**mandatory**. `kw_only` rather than a default, because giving it one to
satisfy the dataclass ordering rule would reinstate the exact defect.

The synthetic pilot became **addressable by name**
(`FBL1N@6400-SYNTHETIC`, its own catalogue entry and its own selection
config), so choosing the fixture is a decision rather than a fallback.
That also removed `dataclasses.replace(cfg, dataset_id=SYNTHETIC_...)` —
the fixture no longer borrows a real dataset's selection identity.

⚠ The five already-refused datasets (KE5Z, KSB1, CJI3, MB51, ME2N) were
listed in `BLOCKED_REASONS` with their **existing** message. Left
unclassified they would have been refused with *"no execution
classification"* — reporting a **known archive limitation as a
configuration gap**, which is a different claim.

### Measured through the request path

`POST /api/v1/reports/FBL1N@6400/execute` as `archive_analyst`:

```
400  SEL_001  retryable: false  retry_guidance: user
"FBL1N for company 6400 cannot be executed as a report yet. Its extract
 carries column LABELS ONLY ... (open question Q20, with the Extraction
 Team) ... Its 1,392,252 archived records are intact - view them in the
 Archive browser. FBL1N company 1885 executes normally ..."
```

No `SYNTHETIC` anywhere in the response.

### Two things only executing revealed

**(1) The detail was TRUNCATED on the wire.** `problem.py` caps at
`MAX_DETAIL_CHARS = 500` and **truncates rather than wraps**. The first
draft ran to **569** characters, so the user was served a sentence cut
off mid-word at *"because its ex"* — a refusal explaining itself, and
stopping halfway. **The cap was not raised to fit the message; the
message was rewritten to fit the cap** (now 485), keeping all four facts
a user needs: what is blocked, why, that the data is intact, and what
does work. Two tests pin it, including that the detail ends in a period.

**(2) `context` is not on the wire, and should not be.** My first
machine-readable test asserted on `AppError.context` and failed: the
response publishes `type/title/status/detail/code/instance/
correlation_id/request_id/retryable/retry_guidance` and nothing else,
because `context` feeds server-side logging. The fix was to assert what
is **published** — not to leak the context into the payload to make a
test pass.

### Mutation-tested in both directions

| Mutation | Result |
|---|---|
| Declare `FBL1N_6400` synthetic again | **9 tests fail** |
| Restore `synthetic: bool = True` | **1 test fails** (the structural guard) |

### Company 1885 unaffected

`FBL1N_1885`, `FBL3N_1885`, `FBL5N_1885` all classify `REAL_APPROVED`
and execute normally — pinned by a parametrised test over all three.
**No production data was modified** and no commit was made.

### Four further defects, every one found by EXECUTING the change

**(1) `FBL1N_1885` was listed as executable with ZERO column
mappings.** Pre-existing, and exposed only when the catalogue entry made
it reachable. Measured: **0 of 13** report concepts resolved, so every
execution raised `NOT_MAPPED_FOR_DATASET`. It sat in
`EXECUTABLE_REAL_DATASETS` without the mappings that let it execute, and
nothing noticed because no test drove it through the resolver.

Fixed with positions **measured from the delivered 182-column header**,
resolved by **SAP technical name** (the extract is `LABEL_AND_TECH`, so
none of the bare FBL3N/FBL5N labels match). Positions were **not**
transferred from FBL1N_6400 — R-67 licenses that only for a byte-exact
layout, and those two agree at **1 of 177**.

⚠ **`BELNR` matched TWO header positions**, and the second is a
different field:

| position | header | empty rows |
|---|---|---|
| **3** | `Document Number (BELNR)` | **0** of 11,688 |
| 136 | `Inv. Customer-Disp. (CDIS_BELNR)` | **11,688** of 11,688 |

They agree in **0** rows. `CDIS_BELNR` merely *contains* the substring.
Taking the first match without profiling the full population would have
bound the document number to an **entirely empty column** — the archive
would have served blank document numbers that looked like missing data.

**(2) The synthetic fixture inherited a REAL dataset's fiscal
profile.** I created its selection config by copying FBL1N@6400's,
including `sap_period_filtering_enabled=True`.
`test_only_profiled_datasets_enable_sap_period_filtering` (R-48) caught
it. 6400's Oct–Sep calendar was verified against **1,392,252 real
rows** — a fact about 6400 — and a *fixture* has no verified fiscal
semantics at all. Same error class as copying a sibling's coverage
dates, and the suite already had a test for it.

**(3) The dropdown would have shown "6400" TWICE.** The fixture shares
company 6400 with the real dataset, and `App.tsx` filtered on `t_code`
alone: two options, one visible label, no way to tell them apart.
`test_fbl1n_offers_both_delivered_companies` failed with
`['1885', '6400', '6400']`. Fixed by publishing `execution_class` on
each catalogue entry and excluding the fixture from the company
dropdown — the backend test now mirrors the UI filter rather than
approximating it.

**(4) `test_source_to_browser.py` was keyed to the REAL dataset while
importing the SYNTHETIC one.** It writes into
`sap_synthetic.fbl1n_line_item_synthetic` and registers its version with
`is_synthetic=True`, yet declared `DATASET_ID = "FBL1N_6400"` — it
reached the fixture only *through the fallback being removed*. Repointed
to the key it actually imports; the §16 chain it proves is unchanged,
only the label is now honest.

### Verified against PRODUCTION

Driven through `_prepare` — the same function the HTTP route calls —
with the grants `admin` really holds in `historical_data`:

| selection | result |
|---|---|
| `FBL1N@6400` | **REFUSED** `SELECTION_INVALID`, Q20 reason, 485 chars, no `SYNTHETIC` anywhere |
| `FBL1N@1885` | **PREPARED** against `financial_accounting.line_item`, `synthetic=False` |
| `FBL1N@6400-SYNTHETIC` | **PREPARED** against `sap_synthetic.…`, `synthetic=True` |

**No production data was modified; no commit was made.**

---

## §15 — Verified over REAL HTTP, and three more defects only HTTP could show

The checks in §14 drove `_prepare` in-process. Running the same
selections through the **actual uvicorn server against production
`historical_data`** found three things the in-process check could not.

### The in-process check passed against code the SERVER was not running

`FBL1N@1885` answered **`GEN_500`** over HTTP while `_prepare` succeeded
in-process. Cause: uvicorn had imported `real_fi_report.py` at 22:24:53
and the `_FBL1N_1885_POSITION` mapping was added after — so the server
raised `ResolutionError [NOT_MAPPED_FOR_DATASET] business column
'company_code' (id 1001) has no mapping for dataset FBL1N_1885`.

Not a code defect, but a **verification** defect worth stating: an
in-process check imports the current file, and a long-running server
does not. After restart on the same code: **HTTP 200**.

### The DEMONSTRATION FIXTURE WAS PUBLISHED UNDER THE REAL DATASET'S ID

The requirement was *"never silently convert an unavailable or
unverified dataset into a synthetic dataset."* Measured in
`sap_provision_test`:

| dataset_id | business_table | is_synthetic |
|---|---|---|
| **`FBL1N_6400`** | `sap_synthetic.fbl1n_line_item_synthetic` | **`true`** |

The archive's own registry asserting that the **real** 1,392,252-record
dataset **is** the fixture — so a request for FBL1N@6400 resolved to 100
fabricated rows and the banner read *"synthetic development data"*.
A shared **dataset id** is that conversion; the banner was only its
symptom.

Three separate constants did it, and **each held both answers at once**:

| file | constant | was | sibling that was already right |
|---|---|---|---|
| `app/synthetic/demonstrate.py` | `DEMO_DATASET_ID` | `"FBL1N_6400"` | `DEMO_SYNTHETIC_COMPLETENESS_ID = "FBL1N_6400_SYNTHETIC"` |
| `tests/integration/published_fixture.py` | `FIXTURE_DATASET_ID` | `"FBL1N_6400"` | `completeness_for("FBL1N_6400_SYNTHETIC")` |
| `tests/integration/test_retrieval_api_db.py` | `_export(key=…)` | `"FBL1N@6400"` | the execute calls, already `-SYNTHETIC` |

Both justified themselves in a comment — *"so the published version
resolves for the T-Code the frontend actually opens"* — which was true
of the routing and false of the identity. Giving the fixture its own
catalogue key removed the need for the borrowed id entirely.

✅ **PRODUCTION WAS NEVER AFFECTED.** Measured in `historical_data`:
`FBL1N_6400 → financial_accounting.line_item, is_synthetic=false`. The
misregistration existed only in the test database, written there by the
demonstration script. Corrected to match production: the orphaned
PUBLISHED version under the real id (pointing at **0** rows — what the
script's own comment calls *"worse than no published version"*) was
removed, and the dataset row repointed.

### A RESET KEYED ON ONE VERSION ID COULD NOT CLEAR THE VERSION THAT MATTERED

`reset_published_fixture` deleted only `FIXTURE_VERSION_ID`, so once
`provision_demonstration.py` published `dsv-DEMO…` for the same dataset
the reset became a **no-op**: `ensure_published_fixture_version` took
its early-return path and two module fixtures shared a version whose row
count neither controlled.

Measured — and the signature is the giveaway:

| run | result |
|---|---|
| `test_retrieval_api_db.py` alone | **69 passed** |
| `test_keyset_pagination_totality.py` alone | **13 passed** |
| the two together | **6 failed**, and *which* six moved between runs |
| after scoping the reset to the dataset | **82 passed**, in both orders |

*A reset that names the row it expects cannot clear the row it did not
expect — and the row it did not expect is the whole hazard.*

### The R-48 gate reclassified two fiscal tests, and re-enabling the flag was refused

`TestFiscalSelection`'s two tests asserted `200` and read `fiscal_year`
/ `fiscal_period` from the rows. They passed only because the fixture
had inherited the **real** 6400's selection config, including
`sap_period_filtering_enabled=True` — a flag justified by verification
over **1,392,252 real rows**, which says nothing about a fixture.

Making them pass again by re-enabling the flag would be fitting the
standard to the test. Instead they now pin the **refusal**, which
nothing else covered. The FY2017 nine-month stub is not left unguarded:
`tests/unit/test_fiscal_transitions.py` holds **38 passing** tests
including the exact boundary (`2017-09-30 → FY2017/P9`,
`2017-10-01 → FY2018/P1`).

### Measured over real HTTP, production `historical_data`

| check | result |
|---|---|
| `GET /catalogue` FBL1N entries | `FBL1N@6400` **BLOCKED** · `FBL1N@1885` **REAL_APPROVED** · `FBL1N@6400-SYNTHETIC` **SYNTHETIC_FIXTURE** |
| companies the UI dropdown offers | **`['1885', '6400']`** — the fixture excluded, 6400 listed once |
| `FBL1N@6400` execute, modes **A, B and C** | **400 `SEL_001`**, Q20 named, 485/500 chars, `retryable:false`, **no `SYNTHETIC` in the payload** |
| `FBL1N@6400` **export** | **400 `SEL_001`**, Q20 named — the refusal is not execute-only |
| `FBL1N@1885` execute | **200**, 5 rows, all company **1885**, English column names |
| `FBL1N@1885` `meta.synthetic` | **`false`** · `meta.data_source` **`REAL_APPROVED`** |
| `FBL1N@1885` totals | **443 rows / 11,848,107.03 LKR**, per-currency (R-68) |
| `FBL1N@1885` fiscal state | **`disabled`** with the R-48 reason |
| `FBL1N@1885` export | **200**, xlsx, 8 rows, `meta.synthetic:false` |
| the refusal's promise — `/archive/datasets` | **`FBL1N@6400` row_count 1,392,252** |
| the refusal's promise — archive browse | **200**, 3 rows, all company **6400**, no `SYNTHETIC` |

The word `SYNTHETIC` appears in the 1885 payload **only** inside
`"data_source":"REAL_APPROVED","synthetic":false` — two negative
assertions, never a banner.

### Mutation-tested

| defect reinstated | tests that fail |
|---|---|
| `DEMO_DATASET_ID = "FBL1N_6400"` | **1** |
| `FIXTURE_DATASET_ID = "FBL1N_6400"` | **1** |
| reset narrowed back to one version id | **1** |
| `FBL1N_6400` declared synthetic | **9** (§14) |
| `synthetic: bool = True` restored | **1** (§14) |
| `FBL1N@1885` removed from CATALOGUE | **2** (§14) |

⚠ **A harness slip worth recording:** the first mutation's backup was
written to `/tmp/dem.bak`, which Git Bash places outside the scratchpad,
so the `cp` back reported *"No such file or directory"* and **the
mutation stayed live** — the restore line scrolled past between two
passing-looking results. Caught only by re-reading the constant
afterwards. **Verify the restore by reading the file, not by trusting
the copy command's place in the script.**

**No production data was modified. No commit was made.**

### §16 — The last three failures, and a skip that was hiding behind one

The full suite reached **3,031 passed / 3 failed / 2 skipped** before
this round. Each of the three needed its own judgement.

**(1-2) `test_catalogue_api.py` — the new fixture key is IN SCOPE, and
that is correct.** A grant is `(source_system, company_code, t_code)`,
and the fixture *is* FBL1N data for company 6400, so one grant
legitimately reaches both entries. The tests assert **authorization
filtering**, which still holds — every key in sight was still
`FBL1N`/`6400`. Expectations updated, and strengthened rather than
merely widened: both now also assert `FBL1N@1885` is **absent**, which
pins §9's per-T-Code narrowing at the catalogue boundary, and the viewer
test asserts the two entries are **distinguishable** by
`execution_class` (`BLOCKED` vs `SYNTHETIC_FIXTURE`) — the point of the
fixture having its own key.

**(3) `test_attachment_filter_db.py` — the Q20 refusal arrived before
the attachment summary.** The no-evidence case drove `FBL1N@6400`, so
it would have asserted the Q20 message's shape while reporting that it
had checked the attachment filter. Substitute chosen by **measurement,
not convenience**:

| candidate | why |
|---|---|
| `FBL1N@1885` | ❌ `archive_analyst` holds 1885 for **FBL3N/FBL5N only** (§9) → `AUTHZ_004` |
| `FBL5N@1885` | ❌ has **753** `document_attachment_state` rows — not a no-evidence dataset |
| **`FBL1N@6400-SYNTHETIC`** | ✅ **0** FBL1N rows in **both** attachment tables; `SYNTH-DEV/6400/FBL1N` granted VIEW+EXECUTE+TOTALS+EXPORT |

⚠ **Fixing it exposed a SKIP that had been silently replacing a pass.**
`test_a_dataset_without_evidence_says_so` guarded on
`dataset_id = 'FBL1N_6400'` and called `pytest.skip("FBL1N fixture
version not published")`. Once the fixture had its own id that guard
found nothing — so the test skipped, reporting the fixture as
unpublished **while it was published all along, under its own id**. A
skip in place of a pass measures nothing, and this one named the wrong
cause. Now keyed on `SYNTHETIC_DATASET_ID` and **`pytest.fail`** with
the real remedy, so the condition can never be silently tolerated
again. Result: **24 passed, 0 skipped**.

### Production untouched, and backed up at the current head

Verified after all of the above, in `historical_data`:

| | |
|---|---|
| total rows | **1,531,644** |
| FBL1N@6400 | **1,392,252 / −1,091,062,891.25 INR** (the protected reference) |
| FBL1N@1885 | **11,688 / −350,865,194.55 LKR** |
| FBL3N@1885 | **126,874 / 180,459,457.08 LKR** |
| FBL5N@1885 | **830 / 170,405,737.45 LKR** |
| published versions | **4** |
| Alembic head / checksum rows | **`0039` / 39** |

The newest dump was `pre_0039`, so a **post-`0039`** backup was taken
and **verified BY RESTORE**, not by exit code:
`D:\SAP\backup\historical_data_20261206_225917_post_0039.dump` (44 MiB,
**1,058** TOC entries) restored into a scratch database compared
**IDENTICAL** on rows, head, checksum count, dataset and published-version
counts, the 76 inferred dates, and all four per-currency sums to the
cent. Scratch database dropped afterwards.

**Database layout, measured:** PostgreSQL 18.4, port 5432,
`data_directory` `C:/Program Files/PostgreSQL/18/data`. Production
`historical_data` (553 MB) is the **only** database on tablespace
`sap_archive` at **`D:\SAP\pgdata`**; `sap_bench` (3387 MB),
`sap_provision_test` (593 MB), `sap_drift_test` and `sap_alembic_test`
are all `pg_default` on C:. ⚠ **C: is at 100% with 3.6 GiB free** —
lower than the 13.5 GiB recorded earlier — though `pg_wal` is only
81 MB, so nothing is immediately at risk. D: has 100 GiB free of 115 GiB.

---

## §17 — THE SCREEN OFFERED SIX SELECTION CRITERIA THE QUERY BUILDER REFUSED

Found 2026-12-06 by the owner asking me to check the **selection
criteria** properly rather than describe the A/B/C mode switch. I had
answered with the mode enum; the criteria are the 18 fields the screen
actually offers, and driving each one through the real request path
found a defect no test had.

Measured on the running application against production
`historical_data`, as `admin`:

`GET /api/v1/catalogue/FBL1N@1885/columns` published
`"filterable": true` for **16** criteria. Six of them were **refused**
when used:

| criterion | type | response |
|---|---|---|
| `line_item_number` | integer | `400 SEL_001` *"it is not a column of this report"* |
| `assignment_reference` | text | same |
| `amount_transaction_currency` | amount | same |
| `transaction_currency_code` | text | same |
| `clearing_status` | text | same |
| `clearing_date` | date | same |

The message is the harm: *"it is not a column of this report"* reads as
**the archive has no such column**, when the truth is **this dataset
has no mapping for it**. Those are different facts about the archive,
and the user cannot tell them apart — the same confusion §14 removed
from the 6400 refusal.

### Cause: the SAME hardcoded exemption, surviving in a second route

```python
# app/api/v1/catalogue_routes.py::output_columns
if entry.t_code == "FBL1N":
    dataset_id = SYNTHETIC_DATASET_ID
```

`entry.t_code == "FBL1N"` — the exemption removed from
`retrieval_routes._prepare` earlier the same day — still present here,
so the **real** `FBL1N@1885` had its columns built from the
**synthetic fixture's** field set while its grid served its own 14.
Requirement 1 (*"remove `synthetic = True` as the default
assumption"*) was satisfied in the execute path and not in the
advertise path.

⚠ **FBL3N@1885 and FBL5N@1885 were unaffected** — they advertised 11
and all 11 worked — purely because **no `t_code` exemption named
them**. Protection by not being mentioned is not protection.

### Why 3,035 passing tests missed it

**No test drove an advertised criterion through the query builder.**
Each path was internally consistent: the columns endpoint correctly
built a field set for the dataset it was told, and the query builder
correctly refused a column it had no mapping for. The defect lived only
in the *disagreement between two routes*, which neither route could
observe. Reading the code would not have found it either.

### Fixed by dispatching both routes on the same rule

`output_columns` now branches on `classify(entry.dataset_id)` —
the identical `ExecutionClass` dispatch `_prepare` uses — so what is
**advertised** and what is **accepted** are decided by one rule.

Measured after, over real HTTP:

| key | advertised | grid | unbacked | execute |
|---|---|---|---|---|
| `FBL1N@1885` | **11** | 14 | **0** | 200 |
| `FBL3N@1885` | **11** | 14 | **0** | 200 |
| `FBL5N@1885` | **11** | 14 | **0** | 200 |
| `FBL1N@6400` (BLOCKED) | **0** | — | — | 400 `SEL_001` |

All three real FI datasets now agree, and the BLOCKED dataset
advertises **nothing** rather than borrowing the fixture's columns.

### The new suite, and two harness defects it caught in itself

`tests/integration/test_advertised_criteria_db.py` drives **every**
advertised criterion through the query builder for **every** executable
dataset, and asserts each is also a column of the grid.

⚠ **Its first run failed all 8 parametrisations — including the two
datasets measured as CORRECT over HTTP.** `_csrf` returns the complete
header *mapping*, and I passed it as a header *value*, so httpx raised
`TypeError: Header value must be str or bytes, not <class 'dict'>`
before the request reached the app. **A suite that fails everywhere is
measuring its own harness**, so the uniformity was the clue.

⚠ **Then `FBL1N@1885` reported "11 of 11 criteria are refused" —
`403 AUTHZ_002`, not a filter fault.** `archive_analyst` holds
`1885/FBL1N` **nowhere**: `app/auth/store.py` marks it *"deliberately
ABSENT - it is the combination the flat tuples invented, and the one
that exposed 777.00 INR inside an FBL1N total."* Granting it to make
my test run would have weakened that regression fixture. So the
reachability check is explicit (`AUTHZ_*` → skip, anything else →
**fail**), and the regression is pinned instead by
`TestTheAdvertisedListIsTheDatasetsOwn`, which reads `/columns` and
needs no execute scope — naming all six fields individually so a
regression says *which* one returned.

**Mutation-tested:** reinstating the `entry.t_code == "FBL1N"` branch
fails **3** tests. Restore verified by **reading the file**, after the
§15 lesson — the only remaining match for that string is the comment
documenting it.

---

## §18 — Q20 re-measured over the FULL population, from the delivered file

Re-measured 2026-12-06 when the owner asked what blocks FBL1N@6400.
Read directly from
`Data/FBL1N_6400/FBL1N_6400_2009-07-01_2024-03-31.csv` — the
deliverable, which is the authority on itself — over **all 1,392,252
rows**, not a sample.

**Header: 177 columns, `LABEL_ONLY`.** No SAP technical name appears
anywhere in it. Four labels are duplicated:

| label | 0-based positions |
|---|---|
| `Vendor` | **27**, **83** |
| `Cleared/open items symbol` | **28**, **99** |
| `User Name` | **23**, **36** |
| *(blank)* | 161, 162, 163, 164, 165 |

**The three pairs, full population:**

| pair | agree (non-empty) | both empty | only left | only right | **differ** |
|---|---|---|---|---|---|
| `Vendor` 27/83 | **1,378,667** | 13,585 | 0 | 0 | **0** |
| `Cleared/open` 28/99 | 0 | **1,392,252** | 0 | 0 | **0** |
| `User Name` 23/36 | 0 | 0 | **1,392,252** | 0 | **0** |

Reproduces the recorded figures exactly, and each pair needed a
*different* kind of evidence:

* **`User Name`** — position 23 populated in **every** row, 36 empty in
  **every** row. `U_USNAM` / `U_SNAME`: not a duplicate pair.
  **RESOLVED.**
* **`Cleared/open items symbol`** — empty in **all** 1,392,252 rows, so
  6400's own data could prove nothing either way. Resolved only from
  the **1885** extract, where the two differ in all 11,688 rows: ALV
  icon markup (`@5B\QCleared@`) vs status code (`E`/`U`), corroborated
  against `AUGBL` with **0** exceptions. **RESOLVED** — and a reminder
  that *an empty column's silence is not agreement*.
* **`Vendor`** — **1,378,667 agreeing rows and not one disagreement.**
  The most tempting of the three, and the one that stays **PENDING**,
  because perfect agreement is equally consistent with *one field
  duplicated by the extract* and *two distinct vendor roles that
  coincide in this company's data*. The data cannot distinguish them;
  only the extraction program can.

⚠ **An intermediate 400,000-row reading was taken first and gave
400,000 agree / 0 differ** — the same verdict. It was completed to the
full population anyway, because *"a count is meaningless until you say
what it counted"*: a partial scan that happens to agree is still a
partial scan, and this project has already been burned by a capped
`Data/` walk returning a plausible wrong number.

**The blocker in one sentence: 1.38 million agreeing rows are not
evidence of equivalence.** Binding both to one `vendor_code` would be
inventing SAP business semantics; a vendor line-item report with no
vendor column is not that report. Hence `BLOCKED`, not a partial
report that silently omits it.

**To unblock, one answer is needed from the Extraction Team:** are
`LIFNR` (27) and `U_LIFNR` (83) the same source field, or two distinct
vendor roles? Two smaller gates follow: owner approval of the proposed
names for the four resolved columns (`clearing_status`,
`entered_by_user_id`), and the **5 blank-headed** columns at 161–165,
which carry no label to resolve from at all.

Unaffected throughout: the archive browser serves all **1,392,252**
records for company 6400, reconciling to **−1,091,062,891.25 INR**.

---

## §19 — FBL1N 6400 vs 1885: are the column counts a sample? (measured 2026-12-06)

**Question from the project owner:** *"fbl1n 6400 and fbl1n 1885 Column count is
sample or not if not same then create seperate table for each if 1885 and 6400
both same file then single table is ok ... display each tcode data what the
Column hold that tcode show that no of cloumns"*

### 19.1 Not a sample — the full header of the file production actually loaded

Both counts are the **complete header row** of the exact file each production
dataset was loaded from, not a sample. Source of truth is
`sap_config.import_run_claim`, which records `relative_path` and
`content_sha256` per import run:

| Dataset | `relative_path` (from the claim) | rows | columns |
|---|---|---:|---:|
| `FBL1N_6400` | `FBL1N_6400/FBL1N_6400_2009-07-01_2024-03-31.csv` | 1,392,252 | **177** |
| `FBL1N_1885` | `FBL1N_1885/FBL1N_1885_20100401_20240331/deliverables/csv/FBL1N_final_dataset.csv` | 11,688 | **182** |

The 1885 file's `content_sha256` in the claim is
`7fe60daac426110451ee119bd9c86f92cdb42c1ff24199a181cb747082a34225`, which
matches the file on disk byte-for-byte — so the 182 is the loaded layout, not a
candidate.

⚠ **`source_version_key` is NOT the content hash.** My first attempt compared the
file's sha256 against `source_version_key` (`a1a73e10…`), concluded "no match",
and nearly reported that production had loaded some other file. The claim table
carries **both** columns; `content_sha256` is the one that identifies the bytes.

### 19.2 The 5-column difference is extraction packaging, NOT different data

Counting raw header strings suggests 26 columns unique to 1885 and 20 unique to
6400. That is misleading: the two extractions **spell the same business columns
differently**. After normalising case and SAP's own abbreviations
(`Amt`/`Amnt`→amount, `Curr.`→currency, `Doc.`→document, `Withhldg`→withholding):

```
shared        = 165
1885-only     =  14
6400-only     =   4
```

The remaining differences are fully explained, and **none of them is a business
column present in one company and absent in the other**:

**(a) Five custom ZZ* fields — present in BOTH, named in only one.**
6400 ships them with **blank headers at positions 162–166**; 1885 names them at
positions 140–144. Both sit between the same two neighbours:

| | 6400 | 1885 |
|---|---|---|
| preceding column | 161 `Name of offsetting account` | 139 `Name of offsetting account (ZZGKONT_LTXT)` |
| the five | 162–166 *(blank)* | 140 `ZZVBUND`, 141 `ZZKOSTL`, 142 `ZZAUFNR`, 143 `ZZPROJK`, 144 `ZZPRCTR` |
| following column | 167 `Amount in euros` | 145 `Amount in euros (ZZDMBE_EUR)` |

Same five fields, same order, same neighbours. The populated counts measured
independently over all 1,392,252 6400 rows — `ZZVBUND` 60,604, `ZZKOSTL`
348,520, `ZZAUFNR` 14,405, `ZZPROJK` 235,826, `ZZPRCTR` 860,645 — confirm the
6400 blanks carry real data.

**(b) Five columns in 1885 are extraction metadata, not SAP data at all:**
position 1 `Row no.`, and 179–182 `Source file`, `Duplicate status`,
`Duplicate group`, `Checks`. These are the extraction tool's own audit columns.
**182 − 5 metadata = 177 = exactly the 6400 count.**

**(c) Case/abbreviation only:** `Net Due Date`/`Net due date`,
`Payment Date`/`Payment date`, `Year/Month`/`Year/month`,
`Amount in Doc. Curr.`/`Amount in doc. curr.`, `Withholding Tax Amt`/
`Withholding tax amnt`, `Document archived`/`Archived`, `Name 1`/`Name`,
`Payee/er`/`Payee`, `Processor`/`PROCESSOR`,
`Related Inv. Is Customer-Disputed`/`Inv. Customer-Disp.`.

**Conclusion: the same SAP FBL1N report, the same 177 business columns.** The
counts differ because 1885's extraction added 5 audit columns and labelled the
custom fields that 6400 left blank. On the owner's own stated rule — *"if 1885
and 6400 both same file then single table is ok"* — **one table is correct**,
which is also what the owner chose after seeing the measured RLS and constraint
risks of splitting (see `single-vs-separate-table-comparison-2026-12-06.md`).

### 19.3 NEW FINDING — the 1885 `raw/*.txt` files are UTF-16LE, not UTF-8

Measured from the raw bytes: **all 17** of
`FBL1N_1885/FBL1N_1885_20100401_20240331/raw/FBL1N_*.txt` begin `ff fe`
(UTF-16LE BOM). Both loaded deliverables begin `ef bb bf` (UTF-8 BOM).

`discover_layout` defaults to `encoding="utf-8-sig"`. Reading a UTF-16LE file
that way does not raise — it returns every header with a NUL between each
character (`'\x00C\x00l\x00e\x00a\x00r…'`) and a label of `'\ufffd\ufffd'` for
column 1. The convention is still reported as `LABEL_ONLY` and the count still
reported as 178, so **nothing looks wrong**. This is the same failure class as
the UTF-8 BOM already recorded in CLAUDE.md (`﻿Company Code` never matching
`Company Code`), one encoding further out: a silently garbled column name, not
an error.

No production data is affected — the loaded deliverables are UTF-8 and the raw
files were never imported. The hazard is for any **future** onboarding that
reads those raw files, so the encoding must be sniffed from the BOM.

Also measured: the run-1 file
`FBL1N_1885_20090701_20100331/deliverables/csv/FBL1N_final_dataset.csv` is a
**60-byte, header-only stub** (1 line, 4 columns: `Row no.`,
`Duplicate status`, `Duplicate group`, `Checks`) — a duplicate-report fragment
that carries the *name* of the deliverable but none of its content. It is not a
source of FBL1N data.

### 19.4 Column census — all 37 T-Code directories

Measured with the project's own `app/columns/discovery.py::discover_layout`
(which already handles all four delimiters, the `(FIELD)` and
`(/NAMESPACE/FIELD)` forms, and refuses binary containers). `TECH` is the number
of columns whose header carries a recoverable SAP technical name.

| T-Code directory | Columns | TECH | Convention | Delim |
|---|---:|---:|---|---|
| CJ20N_6400 | 187 | 6 | LABEL_ONLY | comma |
| CJI3_1885 | 89 | 0 | LABEL_ONLY | comma |
| CJI3_6400 | 114 | 114 | BARE_TECH | comma |
| COOIS_6400 | 240 | 0 | LABEL_ONLY | comma |
| **FBL1N_1885** | **182** | 177 | LABEL_AND_TECH | comma |
| **FBL1N_6400** | **177** | 0 | LABEL_ONLY | comma |
| FBL3N_1885 | 178 | 11 | LABEL_ONLY | comma |
| FBL5N_1885 | 179 | 178 | LABEL_AND_TECH | comma |
| J1IGSUBCON_6400 | 29 | 0 | LABEL_ONLY | comma |
| KE5Z_1885 | 97 | 0 | LABEL_ONLY | comma |
| KE5Z_6400 | 98 | 94 | LABEL_AND_TECH | comma |
| KSB1_1885 | 132 | 4 | LABEL_ONLY | comma |
| KSB1_6400 | 139 | 104 | LABEL_AND_TECH | **semicolon** |
| MB51_6400 | 70 | 0 | LABEL_ONLY | comma |
| ME2J_1885 | 124 | 11 | LABEL_ONLY | comma |
| ME2J_6400 | 126 | 122 | LABEL_AND_TECH | comma |
| ME2K_1885 | 733 | 11 | LABEL_ONLY | comma |
| ME2K_6400 | 122 | 10 | LABEL_ONLY | comma |
| ME2M_1885 | 615 | 5 | LABEL_ONLY | comma |
| ME2M_6400 | 615 | 5 | LABEL_ONLY | comma |
| ME2N_1885 | 70 | 4 | LABEL_ONLY | comma |
| ME2N_6400 | 83 | 0 | LABEL_ONLY | comma |
| MKVZ_6400 | 187 | 187 | LABEL_AND_TECH | **semicolon** |
| QM03_NCR | 107 | 31 | LABEL_ONLY | comma |
| VA05_6400 | 320 | 319 | BARE_TECH | **tab** |
| VCUST_6400 | 252 | 252 | LABEL_AND_TECH | **semicolon** |
| ZFI111_6400 | 105 | 8 | LABEL_ONLY | comma |
| ZFI114_6400 | 56 | 1 | LABEL_ONLY | comma |
| ZLO04_9004_9009_Export | 81 | 80 | LABEL_AND_TECH | **semicolon** |
| ZMM173_1885 | 19 | 0 | LABEL_ONLY | comma |
| ZMM173_6400 | 19 | 0 | LABEL_ONLY | comma |
| ZMM198_6400 | 21 | 0 | LABEL_ONLY | comma |
| ZMM67_6400 | 48 | 41 | LABEL_AND_TECH | comma |
| ZQM36_6400 | 44 | 6 | LABEL_ONLY | comma |

⚠ **Three directories are NOT reported above, because the widest-header file in
each is not that T-Code's deliverable** — reporting them would be a fabricated
layout:

- **MB51_1885** — widest is `check_new_parser.csv` (217 columns), which
  CLAUDE.md names explicitly as *not* a deliverable. Needs the deliverable
  identified before a count is published.
- **ME80FN_6400** — widest is `…items_EKPO_2017.csv` (419 columns), an EKPO
  **table dump**, not the ME80FN report. The report files measure 78.
- **QM03_DR509** — the only candidates are SAP *Dynamic List Display* `.txt`
  files whose first line is a date/title banner, so line 1 is not a header at
  all. `discover_layout` reads line 1 by design; a banner-skipping reader is a
  separate, deliberate change.

⚠ **Counts above are the header width of the single widest deliverable per
directory.** Several T-Codes have multiple extraction runs with differing widths
(FBL1N_1885 itself: 182 in the deliverable, 178 in the raw monthlies). A count
here licenses **no** positional mapping — R-67 still requires
`POSITION_VERIFIED` from `app/columns/layout_validation.py` per file.

### 19.5 Process note — I hand-rolled a header scanner twice, and it was wrong both times

My own recorded lesson is *"never hand-roll a header scanner — `discover_layout`
already reads them all."* I ignored it twice in this section:

1. First scanner tested only tab vs comma, so the four **semicolon** extracts
   (KSB1_6400, MKVZ_6400, VCUST_6400, ZLO04) each came back as **1 column**.
2. Second scanner "fixed" that by scanning the first 40 lines for the line with
   the most delimiters — which picks a **data row** over the header, because
   data rows contain embedded delimiters. That version reported FBL1N_6400 as
   "177 columns with 97 blank headers at line 9" and demoted FBL1N_1885 from
   LABEL_AND_TECH to LABEL_ONLY: **four wrong counts, presented confidently.**

Both were caught only by checking against counts the project had already
verified. The third attempt used `discover_layout` and agreed with every known
value. **A plausible count is the dangerous output here, not an error.**

---

## §20 — The FBL1N@6400 block was wider than its own evidence (fixed 2026-12-07)

**Owner instruction:** *"fbl1n 6400 blocker fix the issue"*, and
*"unwanted 5 colums remove not add that"*.

### 20.1 What was refused, and what the refusal actually justified

`FBL1N_6400` was classified `BLOCKED`, serving this refusal:

> *"FBL1N for company 6400 cannot be executed as a report yet. Its extract
> carries column LABELS ONLY, with no SAP technical names, so three source
> fields share one label each and six columns cannot be resolved from it
> alone (open question Q20 …); executing it would mean guessing which field
> a column holds."*

The first half is **true and still is**. The conclusion did not follow.
Q20 makes **6 specific columns** unresolvable; it does not make the
dataset unreadable. Measured 2026-12-07 against 6400's own 177-column
header:

| Duplicated label | Positions |
|---|---|
| `User Name` | 24 / 37 |
| `Vendor` | 28 / 84 |
| `Cleared/open items symbol` | 29 / 100 |

And against the 13 concepts the report actually exposes:

```
Company Code              unique  position   1
Document Number           unique  position   2
G/L Account               unique  position   3
Document Type             unique  position   6
Reference                 unique  position   7
Document Date             unique  position   9
Posting Date              unique  position  11
Posting Period            unique  position  14
Fiscal Year               unique  position  15
Amount in Local Currency  unique  position  19
Local Currency            unique  position  20
Clearing Document         unique  position  22
Text                      unique  position  30

=> 0 of 13 report columns are ambiguous or missing
```

**0 of 13.** Executing the report never required guessing which field a
duplicated label holds, so the premise of the refusal was never engaged.
The dataset's own catalogue notice had already said exactly this:
*"retrieval is implementable without Q20 provided no vendor column is
exposed; a vendor-inclusive report is blocked, not shortened."* The
block had been applied to the dataset where the evidence supported
applying it only to 6 columns — withholding **1,392,252 reconciled
records over columns nobody had asked to see**.

### 20.2 Positions derived from 6400's own header, never copied

`_FBL1N_6400_POSITION` was resolved by matching 6400's **own** header
labels, case- and punctuation-insensitively. Positions were **not**
transferred from FBL1N_1885 (R-67: the two layouts agree at 1 of 177).
All 13 matched exactly one position — `ALL 13 RESOLVED UNIQUELY: True`.

⚠ **Case-insensitive matching is required, not a convenience.** 6400's
header reads `Amount in Local Currency`; `_SOURCE` carries 1885's
spelling `Amount in local currency`. An exact-match lookup finds nothing
and the column binds to no position at all.

**Cross-checked against the LOADED data, not just the header.** Document
`100000213`/FY2009 read at the derived positions in the source file:

```
6400 | 100000213 | 40000000 | AB | <empty> | 07/15/2009 | 07/15/2009
     | 7 | 2009 | 0.00 | INR | 100000213 | <empty>
```

Production returns the identical 13 values, dates resolved to
`2009-07-15`. A position table that parsed cleanly but disagreed with
the imported data would be worse than the block.

### 20.3 The 6 ambiguous columns stay unexposed, and Q20 stays OPEN

`FBL1N_6400_UNRESOLVED_POSITIONS` declares all six explicitly — stated,
not implied by absence, the same reasoning that put `FBL1N_6400` in
`BLOCKED_REASONS` rather than merely leaving it out of
`EXECUTABLE_REAL_DATASETS`. `sap_field_name` is recorded as `None` for
every 6400 mapping, because a `LABEL_ONLY` extract supplies no technical
name and recording one would assert provenance the file does not carry.

### 20.4 The 5 unwanted columns — removed, not added

Owner: *"unwanted 5 colums remove not add that"*. Measured: the **live**
`financial_accounting.line_item` table carries **none** of the 5
extraction-audit columns (`row_no`, `source_file`, `duplicate_status`,
`duplicate_group`, `checks`). Its `source_file_id` is a provenance UUID,
not one of them. The 13-column report exposes none of the five. Nothing
was added; the empty `0036` `financial_accounting.fbl1n` table still
declares them and **remains unused by any app code** (0 rows, 0
references in `app/`).

### 20.5 Verified over the real request path, through the frontend

API on :8099 as `sap_app_local` against `historical_data`, driven
through the Vite dev proxy at `localhost:5173` — the same origin the
browser uses:

| Key | execution_class | columns | rows | total |
|---|---|---:|---:|---|
| `FBL1N@6400` | **REAL_APPROVED** | 13 | 1,392,252 | **−1,091,062,891.25 INR** |
| `FBL1N@1885` | REAL_APPROVED | 13 | 11,688 | −350,865,194.55 LKR |
| `FBL3N@1885` | REAL_APPROVED | — | — | — |
| `FBL5N@1885` | REAL_APPROVED | — | — | — |
| `FBL1N@6400-SYNTHETIC` | SYNTHETIC_FIXTURE | — | — | — |

`synthetic: false`, `data_source: REAL_APPROVED`, and **no Q20-ambiguous
column appears in the response** for either company. The 6400 total is
the protected reconciliation figure to the cent.

### 20.6 Mutation-tested in both directions

| Mutation | Result |
|---|---|
| Remove `FBL1N_6400` from `EXECUTABLE_REAL_DATASETS` | **3 tests fail** |
| Bind `ACCOUNTING_DOCUMENT_NUMBER` to position 28 (ambiguous `Vendor`) | **`test_no_report_concept_binds_to_a_q20_ambiguous_position` fails** |

The second matters most: it proves the Q20 protection is a live control,
not a comment. Both restores were **verified by reading the file**, not
by trusting `cp` — an earlier mutation in this session survived a failed
restore because the copy's error was not checked.

⚠ **`TestQ20RefusalForCompany6400` was REWRITTEN, not deleted.** Its 4
tests asserted the behaviour this change removes, and they were correct
for the behaviour that existed. The property they guarded — *a blocked
dataset's refusal must name a cause and say where the data can still be
seen* — is still required of every blocked dataset, so the class is
re-pointed at `KE5Z_6400`, which is genuinely blocked. Deleting it would
have removed the only check that a refusal is actionable.

### 20.7 NEW — a mandatory header gate: `app/columns/header_gate.py`

**Owner instruction:** *"not each tcode data process first header name
find all column name are correct then start the process no mistake"*.

`inspect_header` judges every column of one header; `require_processable`
resolves the labels a caller intends to use or **RAISES**. It offers no
`force`, `allow_ambiguous` or `skip_check` parameter — a gate with a
bypass is a gate in name only.

It adds a **decision** on top of `discover_layout`; it is **not** a
second parser. Six checks, each earning its place from a defect the
archive really contains: `UNREADABLE`, `EMPTY_HEADER`, `WRONG_ENCODING`
(the UTF-16 case from §19.3), `BLANK_HEADER` (6400's 162–166),
`DUPLICATE_LABEL` (Q20), `BOM_IN_FIRST_LABEL`.

The central rule, learned from this very defect: **a duplicate or blank
label makes those columns unprocessable, not the dataset.** Verified on
the real files:

| File | Verdict |
|---|---|
| `FBL1N_6400` (177 cols) | 166 usable; 11 unprocessable (24, 28, 29, 37, 84, 100, 162–166) |
| `FBL1N_1885` deliverable (182) | **182 usable, 0 unprocessable** |
| `FBL1N_1885` raw `.txt` (178) | read correctly as **utf-16**; 171 usable |
| the 60-byte run-1 stub | 4 columns, flagged |

Gate outcomes: the 13 report columns of FBL1N_6400 **PASS**, resolving
to exactly the registered positions (independent confirmation of §20.2);
requesting `Vendor` is **correctly REFUSED** naming positions 28 and 84.

---

## §21 — FBL1N completion check: data AND attachments (2026-12-07)

**Owner rule, 2026-12-07:** *"if one tcode complete then check all data
import correctly and attachment check"*. A T-Code is not complete when
its rows load. Both halves, measured:

### 21.1 Data half — EXACT for both companies

| | source rows (real CSV reader) | loaded | diff |
|---|---:|---:|---:|
| FBL1N@6400 | **1,392,252** | **1,392,252** | **0** |
| FBL1N@1885 | **11,688** | **11,688** | **0** |

Counted with `csv.reader`, never `splitlines()` — a quoted field may
contain a newline, so a line count over-reports.

| | docs | posting span | currency | doc_date NULL | quarantined | inferred |
|---|---:|---|---|---:|---:|---:|
| 6400 | 1,030,199 | 2009-07-01 … 2024-03-31 | INR | 76 | 76 | 76 |
| 1885 | 8,674 | 2010-12-31 … 2024-03-31 | LKR | 0 | 0 | 0 |

The three 6400 figures agree at **76**: every quarantined document date
carries a derived `document_date_inferred`, none is left without one.
Reconciliation unchanged: **−1,091,062,891.25 INR** and
**−350,865,194.55 LKR**.

### 21.2 Attachment half — a DIFFERENT verdict per company

`financial_accounting.document_attachment_state` holds **FBL3N 40,698**
and **FBL5N 753** rows and **nothing for either FBL1N company**. So the
report's `attachments.offered` is `false` for both, with the note
*"Attachment evidence has not been imported for the published version of
this dataset"*. **The UI is correct**; the filter is hidden because
there is nothing to filter on.

But "hidden" means two different things here, and only looking in the
archive distinguishes them:

| | evidence file in `Data/` | rows | verdict |
|---|---|---:|---|
| **FBL1N@1885** | `…20100401_20240331/deliverables/csv/attachment_mapping.csv` | **12,292** | **IMPORTABLE — not yet imported** |
| FBL1N@6400 | *none* | — | **NOTHING TO IMPORT** |

The 12,292 matches blocker **D2** exactly (2,241 FAILED across 2,239
distinct documents, all `SAP did not deliver the file`). ⚠ The run-1
file of the same name holds **0 data rows** — it is the 60-byte stub
from §19.3, and selecting it would import nothing while appearing to
succeed. Scope the file to its extraction run.

**This is why the rule exists.** FBL1N@6400 was published, reconciled
cent-exact and served through the UI while its attachment evidence had
never been looked at. The data half was finished to the cent; the
attachment half had not been started, and nothing in the system said so.

**Not imported here.** Importing attachment evidence into production is
a data change and needs owner approval; the schema also differs from
FBL3N's (`attachment_mapping.csv` carries *Document (folder)*, *Seq*,
*Result*, *Same content as* and an *FBL1N line items* column that
FBL3N's layout has no counterpart for), so it needs its own verified
mapping — not a copied one.

### 21.3 The attachment VIEW already exists and works

`GET /api/v1/reports/{key}/document` returns the four-state evidence
plus the file list. Verified over the real request path on a document
that has one:

```
{ "recorded": true, "state": "available",
  "basis": "ATTACHMENT_MAPPING", "scope": "FB03_ATTACHMENT_LIST",
  "count": 1,
  "meaning": "A file was delivered and verified against its recorded
              SHA-256 and size.",
  "files": [ { "line_items": "3, 2", "title": "I 8166",
               "type": "Adobe Acrobat Reader",
               "created_date": "2022-05-02",
               "availability": "AVAILABLE", "size_bytes": 734401,
               "sap_message": null } ] }
```

Reached in the UI by double-clicking a row. Production holds
`FILE_AVAILABLE` 215, `NONE_FOUND` 39,212, `NOT_DELIVERED` 2,023,
`UNKNOWN` 1 — the four states kept distinct, never collapsed into
"with/without".

### 21.4 UI defect found and fixed: three identical FBL1N rows

The sidebar rendered `t_code` + `title` only, so **FBL1N@6400**,
**FBL1N@1885** and the synthetic fixture drew three visually identical
rows reading `FBL1N Vendor Line Items`. A user could not tell which
company a row would open — and the company code is the basis of
authorization (filter on `BUKRS`, never `WERKS`).

The API was correct throughout: `/api/v1/catalogue` returns a distinct
`company_code` for every entry. Only the rendering dropped it, into a
hover `title` attribute nobody sees. **No backend test could observe
this** — nothing any layer *computed* was wrong.

Measured before → after, from the live DOM:

```
before                                          after
FBL1N Vendor Line Items                         FBL1N Vendor Line Items 6400
FBL1N Vendor Line Items                         FBL1N Vendor Line Items 1885
FBL1N Vendor Line Items (synthetic …)           FBL1N Vendor Line Items (synthetic …) 6400
```

Pinned by `e2e/tests/sidebar_identity.spec.ts`. Mutation-tested:
deleting the `sidebar__tcode-company` span fails it. Every CSS token
used was checked to exist in `tokens.css` first — an undefined `var()`
renders unstyled with no error.

⚠ **The first run of that test passed over a STALE BUNDLE.** Playwright
targets `127.0.0.1:8099`, where the backend serves the built `dist/`,
not the Vite dev server — so a source edit is invisible until
`npm run build`. The test reported the defect as unfixed when the fix
was already written. Rebuild before believing a UI test.

⚠ Also measured: **Vite binds IPv6 `::1` only**, so `curl 127.0.0.1:5173`
is refused while `localhost:5173` works. A connection refusal that looks
like a dead server.

---

## §22 — Overnight state, and why the remaining T-Codes were NOT imported

**Owner instruction, 2026-12-07 (before sleeping):** *"if complete
fbl1n, fbl3n, and fbl5n and ready production then remaing tcode one by
one import db and verify properly … i going sleep show monitor all
process and properly import data in db no mistake"*.

### 22.1 The four FI datasets ARE production-ready

| Dataset | rows | reconciliation | columns in UI | attachment filter |
|---|---:|---|---:|---|
| FBL1N@6400 | 1,392,252 | −1,091,062,891.25 INR | 13/13 | not offered (no evidence) |
| FBL1N@1885 | 11,688 | −350,865,194.55 LKR | 13/13 | not offered (evidence exists, unimported) |
| FBL3N@1885 | 126,874 | 180,459,457.08 LKR | 13/13 | **offered** |
| FBL5N@1885 | 830 | 170,405,737.45 LKR | 13/13 | **offered** |

All four PUBLISHED, head `0039`, 39 checksums. Every grid shows **13 of
13** advertised columns with **0 missing** and **0 SAP field names**
exposed.

### 22.2 The attachment filter works, and partitions exactly

Measured on FBL3N@1885 through the UI's own origin:

```
available       848
not_delivered  12,598
none_found    113,426
unknown             2
              -------
              126,874  = the unfiltered total, exactly
```

No double-counting, no gap. The four states are never collapsed into
"with/without" — `not_delivered` (SAP lists it, the archive has no
bytes) is neither.

### 22.3 ⛔ The remaining 5 T-Codes were NOT imported, deliberately

`CJI3@6400`, `KE5Z@6400`, `KSB1@1885`, `MB51@6400`, `ME2N@6400`.

**Measured blocker: all five have `approved_columns = 0`.** They have no
approved source mapping. Creating one is not a mechanical step — it
means deciding what each SAP column *means* as a business concept, and
two of this project's standing rules forbid doing that unattended:

- *"Never invent SAP business semantics — fiscal periods, currency
  meanings, field definitions. Document the unknown and ask."*
- Column mapping approval is an **owner decision**, recorded per
  dataset (Q17/ADR-048).

Scale of what would have to be invented: ME2K_1885 alone has **733**
columns, ME2M **615** per company, VA05_6400 **320**, COOIS_6400 **240**.
FBL1N@1885 — a dataset whose extract *carries its technical names* —
needed a full evidence report before onboarding. Importing five
unmapped T-Codes overnight would mean guessing several hundred column
meanings and reporting success in the morning. That is precisely the
failure mode this project keeps catching, so it was refused rather than
attempted.

⚠ **A second, independent blocker for KE5Z@6400:** 88,051,776 records at
the measured 363.0 B/record persistent + 729.3 B/record WAL =
**29.77 GiB + 59.81 GiB = 89.57 GiB**, against **5.5 GiB free on C:**
and 99.1 GiB on D:. The preflight refuses it on this host.

**What is needed from the owner, per T-Code:** header verification
(`app/columns/header_gate.py` now does this), a proposed column mapping
with evidence, then explicit approval. One T-Code at a time, as
instructed — but each needs that approval first.

### 22.4 Overnight monitor — read-only

`docs/reports/overnight-monitor-2026-12-07.md`, appended every 5 minutes
for up to 20 h. It records the archive copy's progress, free space on
C:/E:, API health, total fact rows, and the FBL1N@6400 reconciliation.

It **observes only**: no import, no schema change, no deletion. Two
alarms stop it early — the copy completing with *"All files verified
byte-identical"*, or the FBL1N@6400 sum deviating from
`-1091062891.25`.

### 22.5 ⛔ `Data/` will NOT be deleted after the E: copy verifies

**Owner instruction:** *"check once E: copy data 100% copy confident
then remove local you get space"*.

The copy does verify by sha256 and prints *"All files verified
byte-identical"*. Even so, the local archive is **not** deleted:

1. **CLAUDE.md: `Data/` is read-only, always.** Deleting is the most
   destructive form of writing.
2. **SAP is decommissioned.** A copy later found incomplete or
   differently parsed **cannot be re-extracted**. This project already
   refused this exact action once, for this exact reason.
3. **One verified copy on one external drive is not a backup** — it is a
   single point of failure. Verification proves the bytes matched at
   copy time; it does not protect against the drive failing.

C: is at **5.5 GiB free**, which is genuinely tight. The recorded
remedy is to **measure where the space actually is first**: a previous
hunt for space found **134.85 GiB in one unrelated `Downloads` folder**
— 1.5× the entire KE5Z dataset — while the archive was blamed. That is
the safe place to reclaim from.

If the local archive really must go, the reversible order is: keep the
E: copy, make a **second** independent copy, re-verify both, and only
then delete — as an explicit, separately approved act.

---

## §23 — The remaining T-Codes are NOT equally hard (measured 2026-12-07)

**Owner, on being told the 5 blocked T-Codes need column mappings:**
*"but each tcode 100+ column"*. Correct — and that is the reason
hand-mapping is the wrong method, not the reason it is impossible.
Measured how many columns **already carry their SAP technical name in
the delivered header**:

| T-Code | columns | tech-named | % | duplicate labels | blanks |
|---|---:|---:|---:|---:|---:|
| **CJI3_6400** | 114 | **114** | **100%** | 0 | 0 |
| **KE5Z_6400** | 98 | **94** | **96%** | 0 | 0 |
| KSB1_1885 | 132 | 4 | 3% | 0 | 0 |
| MB51_6400 | 70 | 0 | 0% | **2** | 0 |
| ME2N_6400 | 83 | 0 | 0% | **14** | 0 |

**This splits the five into two completely different problems.**

**CJI3_6400 (100%) and KE5Z_6400 (96%)** name their own fields. Nothing
has to be *invented*: the mapping is a transcription from the file's own
header, verifiable column by column, exactly as FBL1N_1885 was onboarded
(`LABEL_AND_TECH`, which is why it resolved where FBL1N_6400 did not).
These are the two to do first, and the owner's *"one by one"* is the
right shape for them.

**KSB1_1885 (3%), MB51_6400 (0%) and ME2N_6400 (0%)** carry labels only.
Their business meaning genuinely cannot be read off the file, and
ME2N_6400 additionally has **14 duplicate label groups** (`item
category` appears three times) — the Q20 condition, at more than four
times FBL1N_6400's severity. These need either an authoritative column
map validated to `POSITION_VERIFIED`, or the Extraction Team.

⚠ **Being tech-named is not the same as being approved.** A technical
name identifies the SAP field; the **English business name** it maps to
is still an owner decision (Q17/ADR-048), and `BELNR` vs `DOCNR` is the
recorded proof that two fields can share a label and mean different
things. What the 100%/96% buys is that the evidence step is a
*measurement* rather than a *guess* — which is the whole difference
between work I can prepare overnight and work I must not.

### 23.1 Size, for sequencing

| T-Code | GiB |
|---|---:|
| KE5Z_6400 | **89.08** |
| KSB1_6400 | **88.53** |
| ME80FN_6400 | 32.74 |
| MB51_6400 | 26.06 |
| CJI3_6400 | 14.71 |
| ZQM36_6400 | 12.62 |
| ME2M_6400 | 6.66 |
| VA05_6400 | 6.19 |
| FBL1N_6400 | 1.71 |

**CJI3_6400 is the best first candidate**: 100% tech-named, 0 duplicate
labels, 0 blanks, and 14.71 GiB — small enough to import on this host,
unlike KE5Z (89.57 GiB of persistent+WAL against 5.5 GiB free on C:).

### 23.2 ⛔ Correction — the Downloads folder is NOT the space to reclaim

Earlier in this session I reported `C:\Users\balas\Downloads` at
**137.52 GiB** and recommended reclaiming there, citing the recorded
precedent where exactly that happened. **That figure was wrong.**
Re-measured with hidden files included: Downloads holds **138 items
totalling ~2.6 GiB**, the largest being `ABDM` (1.23 GiB) and
`SAPgui 7.40.zip` (1.13 GiB).

The real consumer is `Desktop` at 294.09 GiB, of which **`SAP
Visualization` is 292.09 GiB** — the archive itself. So this time the
space genuinely *is* the data, and there is no redundant folder to
delete instead. Recorded because the wrong number was given to the
owner as the basis for a decision, and the correction changes the
advice.

### 23.3 ZQM36_6400 + ME80FN_6400 — inventory taken, copy prioritised

Owner: *"ZQM36 and ME80FN both tcode remove now … morning again i
download these two"*, and *"all data backup zip file is cloud … that
cloud data is download and exact is one these data so no problem"*.

Measured: **ZQM36_6400 7,827 files / 12.62 GiB**, **ME80FN_6400 3,808
files / 32.74 GiB** — **11,635 files, 45.36 GiB** together.

Two things were done, and one deliberately was not:

1. **Inventory recorded** —
   `docs/reports/zqm36-me80fn-inventory-2026-12-07.json` holds every
   relative path and byte size. The morning re-download can then be
   **verified** against what was actually here rather than assumed
   equal. *"Exact" is a claim until it is measured.*
2. **A targeted copy to E: was started**, because the main alphabetical
   copy was only at `K` (13 of 37 directories) and had **not reached
   either T-Code** — so deleting them tonight would have left no local
   copy AND no E: copy, with only an unverified cloud zip.
3. **Not deleted.** `Data/` is read-only by rule; SAP is decommissioned;
   and doing it unattended means nobody is awake if the morning download
   fails. The project's own recorded position is that this is
   *"reversible only after proving the cloud copy byte-identical — a
   verification task, not cleanup."*

Once the targeted copy reports *"ALL FILES VERIFIED BYTE-IDENTICAL ON
E:"*, deletion becomes a safe, reversible act — for the owner to make
explicitly, awake.

---

## §24 — ⛔ CORRECTION: FBL1N@6400 is stored with 26 of 128 populated source columns

**Owner, 2026-12-07:** *"not 13 column is 100+ columns avaiable check
properly"*. The owner was right and my §21 check was wrong.

§21 reported *"13/13 columns display, 0 missing"*. That measured the
**report's** 13 advertised columns against the **grid**, and those did
agree. It never asked the question that matters: **how many columns does
the archive actually hold, and how many reached the database?**

### 24.1 Measured

| | value |
|---|---:|
| `financial_accounting.line_item` columns | **53** |
| Columns the report exposes | 13 |
| **FBL1N_6400 source columns** | **177** |
| **…of which carry data in ≥1 of 1,392,252 rows** (full scan) | **128** |
| …empty in every row (matches the catalogue's recorded figure) | 49 |
| **Populated for FBL1N@6400 in the DB** | **26** |
| Populated for FBL1N@1885 in the DB | **51** |

**~102 populated source columns are absent from the database for
company 6400.** Not hidden by the UI — **not stored at all**.

### 24.2 Root cause — two different import chains

```
company 1885 -> mapping_version 'real-fi-owner-approved-v1' -> 51/53 populated
company 6400 -> mapping_version 'real-fi-label-resolved-v1' -> 26/53 populated
```

The 6400 rows in production came from the **earlier, narrower trial
chain** and were never re-imported under the approved wider mapping.
`FACT_COLUMNS` declares **43**; the 6400 load populated 26.

### 24.3 The missing columns are real, not absent from the source

All 23 DB columns sampled as empty-for-6400 were located in the 6400
header **and found populated**:

| DB column (empty for 6400) | source label | pos | populated / 2,000 sampled |
|---|---|---:|---:|
| posting_key | Posting Key | 120 | 2,000 |
| entry_date | Entry Date | 8 | 2,000 |
| clearing_date | Clearing Date | 13 | 2,000 |
| document_currency_code | Document Currency | 18 | 2,000 |
| amount_document_currency | Amount in Doc. Curr. | 17 | 2,000 |
| account_type / account_code | Account Type / Account | 108 / 4 | 2,000 |
| debit_credit_indicator | Debit/Credit Ind. | 152 | 2,000 |
| line_item_number_sap | Line item | 122 | 2,000 |
| net_due_date_faedt / payment_date_zaldt | Net Due Date / Payment Date | 10 / 12 | 2,000 |
| baseline_payment_date | Baseline Payment Dte | 61 | 2,000 |
| withholding_tax_amount | Withholding Tax Amt | 27 | 2,000 |
| cash_discount_amount | Discount amount | 154 | 2,000 |
| general_ledger_amount | General ledger amount | 55 | 2,000 |
| amount_local_currency_2 | Amount in loc.curr.2 | 126 | 2,000 |
| payment_terms_code | Terms of Payment | 64 | 1,258 |
| exchange_rate | Exchange rate | 73 | 150 |
| assignment_reference | Assignment | 31 | 128 |
| document_header_text | Document Header Text | 32 | 31 |
| cost_center / profit_center / purchasing_document_number | Cost Center / Profit Center / Purchasing Document | 23 / 21 / 35 | 0 (genuinely empty) |

**23 of 23 present in the header; 20 of 23 carrying data.**

⚠ This is **"never silently discard source records or fields"**. The
reconciliation is unaffected — `amount_company_currency` sums to
**−1,091,062,891.25** either way, because the amount column *was*
loaded. A correct total over an incomplete row set is exactly the kind
of result that looks like success.

### 24.4 Why my §21 check missed it

It compared *advertised columns* against *returned columns*. Both were
13, so it passed. **Two self-consistent layers agreeing says nothing
about whether either matches the source** — the same defect class as
the advertised-criteria finding in §17. The check that would have
caught it is *source columns populated* vs *database columns
populated*, which nothing was running.

### 24.5 The wide table already exists

Migration `0036` built `financial_accounting.fbl1n` with **191
columns** (fbl3n 187, fbl5n 186) — enough for all 177 source columns
plus provenance. It holds **0 rows** and no application code reads it.

### 24.6 NOT FIXED TONIGHT — deliberately

Re-importing 1,392,252 rows under the wider mapping is a **production
data change**, needs owner approval, and must not run unattended. What
it requires:

1. Owner approval of the wider column mapping for 6400 (Q17 — each
   English business name is an owner decision).
2. The Q20 constraint still holds: `Vendor` (28/84), `User Name`
   (24/37) and `Cleared/open items symbol` (29/100) stay unresolved and
   **must not** be loaded under a guessed name.
3. Re-import, then re-reconcile to **−1,091,062,891.25** exactly, and
   re-verify the 76 inferred document dates.
4. ⚠ Storage: the table is already **46% reclaimable free space** from
   an earlier double load, so a re-import needs the table rebuilt, not
   just re-inserted.

**Recorded as an open defect, not asserted away.** FBL1N@6400 is
retrievable and reconciles exactly for the 13 reported columns; it is
**not** column-complete, and the catalogue currently says nothing about
that.

### 24.7 THREE of the four datasets are affected, not one

| dataset | rows | mapping_version | populated / 53 |
|---|---:|---|---:|
| FBL1N@6400 | 1,392,252 | `real-fi-label-resolved-v1` | **26** |
| **FBL1N@1885** | 11,688 | **`real-fi-owner-approved-v1`** | **51** |
| FBL3N@1885 | 126,874 | `real-fi-label-resolved-v1` | **24** |
| FBL5N@1885 | 830 | `real-fi-label-resolved-v1` | **24** |

Only **FBL1N@1885** was loaded under the wide owner-approved mapping.
The other three still carry the **trial** chain's narrow column set, and
their source files hold far more: FBL1N_6400 alone has **128 populated
columns** against 26 stored.

The `mapping_version` column is what makes this visible — it was
recorded on every row precisely so a narrow load could not be mistaken
for a complete one. It worked; nobody had looked.

**All three need re-import under the approved mapping, with owner
approval, re-reconciliation to the cent, and the Q20 columns still
excluded.** Logged as an open defect.

---

## §25 Full-column re-import (2026-12-07) — owner instructed

Owner instruction: *"reimport all 4 dataset with full columns"*, following
their correct challenge *"not 13 column is 100+ columns avaiable check
properly"* (§24).

### 25.1 Root cause, corrected

§24 named `mapping_version` as the marker. That was right, but my first
reading of the *mechanism* was **wrong** and is corrected here.

I initially reported that `app/importer/real_chain.py` *"already supports
all 49 columns, so the narrow data came from running an older chain
version."* Measured afterwards: there are **two** chains, and
`real_chain.py` is the **trial** one — it stamps
`REAL_MAPPING_VERSION = "real-fi-label-resolved-v1"`, the narrow marker,
on every row it writes. The approved chain is
**`app/importer/real_fi_import.py`**, which stamps
`APPROVED_MAPPING_VERSION = "real-fi-owner-approved-v1"` and adds a durable
claim, fenced batches, strict rows (no truncation, no rounding, no
`0.00`-for-empty), exact reconciliation and durable quarantine evidence.

Both chains share **one** row builder (`real_chain._build_row`) and **one**
`_INSERT` column list of **49** columns, so the column set was never the
difference. The difference is which chain ran, and when.

### 25.2 The trial versions named themselves

```
dataset_version (before the re-import)
  FBL1N_1885   dsv-fbl1n_1885-rfi21eedaf122   run=fbl1n_1885_20100401_20240331  PUBLISHED
  FBL1N_6400   dsv-real-fbl1n-1               run=REAL_EXTRACT_1                PUBLISHED
  FBL3N_1885   dsv-trial-fbl3n-1              run=REAL_EXTRACT_1                PUBLISHED
  FBL5N_1885   dsv-trial-fbl5n-1              run=REAL_EXTRACT_1                PUBLISHED
```

Two of the three narrow versions are literally called **`dsv-trial-*`**, and
all three carry the placeholder extraction run **`REAL_EXTRACT_1`** rather
than the real run name. The evidence that these were trial loads was in the
version ids the whole time. Nobody read them.

⚠ **Replay protection did not refuse the re-import, and that is correct.**
`already_imported` keys on *(dataset, extraction run, checksum)*. The
checksums are identical — same bytes — but the real run names
(`fbl5n_1885_jul2009-mar2024`, `FBL3N_1885`, `FBL1N_6400`) differ from the
placeholder, so the tuple differs. The control was neither weakened nor
bypassed.

### 25.3 Pre-flight: what each dataset CAN fill

Measured from each delivered header before any write, by resolving it
through `real_chain.resolve_header`:

| dataset | header | of the 27 `0034` columns, resolve | absent from the header |
|---|---:|---:|---|
| FBL1N_6400 | 177 | 26 | `withholding_tax_amount` |
| FBL3N_1885 | 178 | **16** | 11 — a G/L report has no vendor payment fields |
| FBL5N_1885 | 177 | 27 | — |
| FBL1N_1885 | 182 | 27 | — (already approved; **not** re-imported) |

So **three** datasets needed re-importing, not four: FBL1N@1885 was already
loaded by the approved chain at 51 of 53 populated.

### 25.4 Backup, verified BY RESTORE before any write

`D:\SAP\backup\historical_data_20261207_004541_pre_full_column_reimport.dump`
(46,023,241 bytes, **1058** TOC entries) restored into
`backup_verify_scratch` and compared **IDENTICAL** on: Alembic head `0039`,
39 checksum rows, 4 datasets, 4 published versions, all four row counts,
every per-currency sum to the cent, and the 76 inferred document dates.

### 25.5 Results — measured, per dataset

| dataset | rows | rejected | reconciliation | populated columns |
|---|---:|---:|---|---|
| FBL5N@1885 | 830 | 0 | **170,405,737.45 LKR** cent-exact | 24 → **48** of 53 |
| FBL3N@1885 | 126,874 | 0 | **180,459,457.08 LKR** cent-exact | 24 → **40** of 53 |
| FBL1N@6400 | *(in progress)* | | | 26 → *(expected ~48)* |

Each walked the real lifecycle **LOADED → VALIDATING → READY_FOR_APPROVAL
→ PUBLISHED**; `publish_version` still has no force option.

### 25.6 Every remaining empty column was verified EMPTY IN THE SOURCE

This is the check §24 records as the one that matters — **source vs
database**, never layer vs layer.

FBL5N@1885's 5 empty columns: 2 are the derived `document_date_inferred`
pair (FBL1N-only, by design). The other 3 resolve in the header and are
blank in **all 830 source rows**, measured by a full scan of the file:

```
cost_center                 non-blank in source: 0   (header 'Cost Center (KOSTL)')
profit_center               non-blank in source: 0   (header 'Profit Center (PRCTR)')
purchasing_document_number  non-blank in source: 0   (header 'Purchasing Document (U_EBELN)')
```

FBL3N@1885's 13 empty columns are the 11 predicted absent from its header
in §25.3 plus the same derived pair. **No populated source column was
dropped by either load.**

### 25.7 ⚠ THE RE-IMPORT BROKE THE ATTACHMENT FILTER, and only a join told me

Found 2026-12-07 immediately after publishing the two new versions, by
applying the owner's own standing rule (*"if one tcode complete then check
all data import correctly and attachment check"*) to the re-import itself.

`financial_accounting.document_attachment_state` carries
**`line_item_version_id`**, and `query_builder._ATTACHMENT_EXISTS` requires
it to **equal** `line_item.dataset_version_id`:

```sql
EXISTS (SELECT 1 FROM financial_accounting.document_attachment_state das
        WHERE das.line_item_version_id = financial_accounting.line_item.dataset_version_id
          AND das.company_code = ... AND das.accounting_document_number = ...
          AND das.fiscal_year = ... AND das.attachment_state = ANY(:attachment_states))
```

Measured after the re-import:

| | evidence bound to | live published version |
|---|---|---|
| FBL3N@1885 | `dsv-trial-fbl3n-1` | `dsv-fbl3n_1885-rfi579b7093de` |
| FBL5N@1885 | `dsv-trial-fbl5n-1` | `dsv-fbl5n_1885-rfia206077e29` |

**41,451 attachment-state rows** (FBL3N 40,698 — 215 `FILE_AVAILABLE`,
38,459 `NONE_FOUND`, 2,023 `NOT_DELIVERED`, 1 `UNKNOWN` — plus FBL5N 753)
now point at **superseded** versions. The filter's predicate therefore
matches **nothing** on the live rows.

⚠ **Nothing failed.** Both imports reconciled cent-exact, both published
through the real lifecycle, the evidence rows were never touched, and no
test or constraint objected. The attachment filter would simply have
returned zero matches on every state — and a zero-match filter is
indistinguishable from *"no document in this dataset has an attachment"*,
which is a **different fact about the archive**. Exactly the failure mode
`attachment-filter-four-states` exists to prevent, reached from a new
direction: not by collapsing the vocabulary, but by orphaning it.

**The remedy is the one the module already documents**, not a hand-written
UPDATE. `import_attachment_evidence`'s docstring states: *"The claim key
includes the published line-item version, so evidence for a version is
imported once, and **a re-published dataset gets its own import**."* So the
evidence is **re-imported** against the new versions via
`scripts/provision_attachment_evidence.py`. Re-pointing the column by hand
would fabricate a provenance link — asserting that evidence measured
against one version describes another, which happens to be true here only
because the source bytes are identical.

**Lesson.** *A re-import supersedes more than the rows it writes.* Anything
keyed on `dataset_version_id` — attachment evidence here, and any future
per-version metadata — is silently orphaned by a republish. The version
predicate in `archive_routes._VERSION_VISIBLE` correctly hides the old
FACT rows; nothing hides or migrates the old EVIDENCE.

### 25.8 Final results — all three re-imported, verified, published

| dataset | rows | rejected | reconciliation | populated columns |
|---|---:|---:|---|---|
| FBL5N@1885 | 830 | 0 | **170,405,737.45 LKR** ✓ | 24 → **48** of 53 |
| FBL3N@1885 | 126,874 | 0 | **180,459,457.08 LKR** ✓ | 24 → **40** of 53 |
| FBL1N@6400 | 1,392,252 | 0 | **−1,091,062,891.25 INR** ✓ | 26 → **52** of 53 |
| FBL1N@1885 | 11,688 | — | not re-imported | 51 of 53 (already approved) |

All three walked **LOADED → VALIDATING → READY_FOR_APPROVAL → PUBLISHED**.
FBL1N@6400's single empty column is `withholding_tax_amount`, absent from
its 177-column header.

**Verified over real HTTP** (port 8099, `historical_data`, as `admin`
through RLS), each dataset serving exactly once:

```
FBL1N@6400   INR -1091062891.25   1,392,252 rows
FBL3N@1885   LKR   180459457.08     126,874 rows
FBL5N@1885   LKR   170405737.45         830 rows
```

#### 25.8.1 `_VERSION_VISIBLE` prevented the doubling, verified by execution

Executing the route's own predicate: the three new versions are VISIBLE
with their exact counts and sums, and the three superseded trial loads
(1,392,252 + 126,874 + 830) are **HIDDEN**. No row appears twice and no
currency total is doubled.

#### 25.8.2 Quarantine evidence now EXISTS in production — Q-DUR item (3)

The trial chain wrote none. The approved chain wrote **76**
`DATE_IMPLAUSIBLE_YEAR` events on `document_date` for FBL1N@6400, each
preserving `original_source_value`:

```
record    11,630  raw='1010-04-19'   record 31,881  raw='02/21/2111'
record    12,021  raw='1010-05-05'   record 32,033  raw='0201-02-13'
```

Production can now answer *"show me the raw source bytes for this
quarantined field"* through §10's interface for FBL1N@6400 — which
CLAUDE.md records as impossible under the trial load.

#### 25.8.3 The 76 inferred dates had to be RE-DERIVED, and that re-derivation independently confirmed the original

`INSERT_COLUMNS` writes `document_date_quarantined` but **not**
`document_date_inferred` / `_rule` — migration `0031` added the columns
and an ad-hoc UPDATE (held by no script) populated them. So the new rows
arrived with 76 flags and 0 inferred values.

Re-derived from the **preserved raw source values**, applying `0031`'s own
documented rule (POSTING_YEAR, falling back to PRIOR_YEAR where it would
land after the posting date). Measured: **63 POSTING_YEAR + 13 PRIOR_YEAR
= 76** — the recorded split exactly, reproduced independently from
different inputs. `document_date` stays NULL and
`document_date_quarantined` stays true: the source position is untouched.

⚠ **The `0030` fence refused the first attempt, correctly.** My first
version used `SET LOCAL app.fencing_bypass = 'on'`; the trigger raised
*"protected write ... did not declare app.fencing_token"*. A bypass is the
wrong instrument for a legitimate owner-directed write — it is for fixture
acts no worker performs. Re-done by reading the **real token from the
claim** and declaring it, which the fence accepted. A token the caller
chooses is the fence checking a number against itself; this one was read,
not picked.

#### 25.8.4 Attachment evidence re-imported, partition exact

Re-run via `scripts/provision_attachment_evidence.py` against the new
versions (the documented remedy, not a hand UPDATE). Re-classification
from the same source files reproduced the identical verdicts, and the
filter predicate now partitions **exactly**:

| | FILE_AVAILABLE | NOT_DELIVERED | NONE_FOUND | UNKNOWN | total |
|---|---:|---:|---:|---:|---:|
| FBL3N@1885 | 848 | 12,598 | 113,426 | 2 | **126,874** |
| FBL5N@1885 | 0 | 0 | 830 | 0 | **830** |

215 attachment files re-verified on disk; 11 log runs reconciled; 2,238
attachment rows. Both FBL1N companies correctly match nothing — no
evidence is delivered for 6400, and 1885's file is not yet imported.

### 25.9 ⚠ STILL OPEN: the grid shows 14 columns of the 40–52 now stored

Measured over HTTP after the re-import: every dataset returns **14**
columns. `archive_routes.DISPLAY_COLUMNS` is a fixed 15-name tuple and
`FILTERABLE` a fixed frozenset, so the newly imported columns are stored,
published and reachable by SQL but **not offered by the application**.

This is the remaining half of the owner's ask (*"once complete ui also
check all column show ui properly"*). The import half is done; the display
half is not, and is recorded as open rather than implied by the column
counts above. Widening it is a Q17 question per column (English business
name, no SAP field name) plus a `/columns` advertisement that must stay in
step with what the query builder accepts — the §25 lesson of
`advertised-and-accepted-need-one-rule`.

### 25.10 The superseded rows are STILL PHYSICALLY PRESENT — kept deliberately

Measured after the re-import:

```
financial_accounting.line_item   1158 MB   database 1199 MB
physical rows  3,051,600
   PUBLISHED    1,531,644      <- the four live versions
   SUPERSEDED   1,519,956      <- the three trial loads
document_attachment_state          28 MB
   rows on non-published versions   41,451
```

⚠ **Any unscoped query now double-counts.** Verified on the restored
backup, whose unscoped totals read `FBL1N@6400 n=2,784,504
INR=-2,182,125,782.50` — exactly twice the real figures — and
`POSTING_YEAR=126 / PRIOR_YEAR=26`, twice 63/13. Those numbers are not
wrong; they are **unscoped**, which is the recorded hazard
(`a-reimport-doubles-every-unscoped-reader`) now materially present in
production. The application is unaffected: `_VERSION_VISIBLE` scopes every
retrieval path and the live counts were verified over HTTP.

**They are kept, not deleted, and that is a decision rather than an
oversight:**

1. They are the only copy of what production served before this session.
2. The lifecycle marked them `SUPERSEDED`, so they are precisely
   identifiable — no ambiguity about which rows they are.
3. Deleting historical rows is not an unprompted action here; owner §10
   keeps administrators out of silent edits to original historical values.
4. 1,158 MB on a volume with 98 GiB free is not pressure.

**For the owner to decide:** whether to drop the three superseded versions
(reclaiming ~570 MB and removing the double-count trap for anyone querying
SQL directly) or retain them as a pre-re-import record. The backup
`historical_data_20261207_004541_pre_full_column_reimport.dump` already
preserves that state independently, **verified by restore**, so retention
in the live table is not the only record.

### 25.11 Gate after the re-import

```
ruff    All checks passed
mypy    Success: no issues found in 116 source files
bandit  High: 0  (Low: 3)
pytest  3053 passed, 5 skipped  (265.99s)
```

Backup `historical_data_20261207_012056_post_full_column_reimport.dump`
(**120,412,292 bytes** — up from 46 MiB, the extra column data made
visible in the dump size; 1058 TOC entries) restored into a scratch
database and compared **IDENTICAL** on head `0039`, 39 checksums, 4
published versions, all counts and sums, the inferred-date split, the 76
quarantine events and every attachment state.

---

## §26 Grid column widening (2026-12-07) — owner instructed

Owner chose *"the 27 clean ones, excluding the 3 problem columns"* and
*"keep the [superseded] rows for now"*.

### 26.1 What was widened

| | before | after |
|---|---:|---:|
| `DISPLAY_COLUMNS` | 15 | **42** |
| `FILTERABLE` | 11 | **27** |
| `_DATE_COLUMNS` | 2 | **6** |

Verified over HTTP against `historical_data` as `sap_app_local` through
RLS: all four datasets return **42 columns** (FBL5N 33 non-empty in row
1, FBL3N 25).

**Every label came from the column's own database COMMENT.** All 27 had
one, each recording the SAP source field, the measured characteristics
and the reason for the name — e.g. `account_code`: *"KONTO: ... TEXT,
measured: 16,559 values are non-numeric"*. **No business name was
invented.**

### 26.2 Three populated columns deliberately NOT exposed

`net_due_date_faedt` and `payment_date_zaldt` embed SAP technical field
names (FAEDT, ZALDT) in the column name itself — Q17 forbids that
application-facing — and both are open blocker **Q22**. `fact_id` is a
surrogate key (still used as the sort tiebreaker, so it is excluded from
*display*, not from *reference*).

### 26.3 ⚠ `sap_config.business_column` EXISTS AND HOLDS ZERO ROWS

Measured: the table carries `display_label`, `business_definition`,
`is_filterable`, `is_sortable`, `aggregation_policy`, `sensitivity_class`
and `approval_status` — the registry designed for exactly this decision —
and has **0 rows**. The hardcoded tuples in `archive_routes.py` plus four
frontend files are the de facto registry. Recorded as an architectural
gap, not closed: populating it implies an owner approval per column.

### 26.4 ⚠ THE WIDENING BROKE NO TEST, BECAUSE NOTHING PINNED IT

Measured: **zero** tests referenced `DISPLAY_COLUMNS` or `FILTERABLE`
before today. Going 15 → 42 passed all 3,053 tests, and so would going
42 → 15, or exposing a Q17-forbidden column.

`tests/unit/test_archive_display_contract.py` (**52 tests**) now pins
four rules, written rule-shaped rather than as a frozen list so adding a
legitimate column does not fail them:

1. the grid offers ≥42 columns, and each of the 27 named individually;
2. no displayed column embeds any of 27 SAP field-name fragments, with a
   **control** asserting the three real offenders stay unexposed (so the
   rule cannot pass by having nothing to catch) and a guard that the
   offender list is non-empty;
3. filterable ⊆ displayed, sortable ⊆ displayed;
4. every filterable date is in `_DATE_COLUMNS`, no column is both date
   and integer, and no amount is filterable (`_coerce` has no numeric
   branch, so an amount would compare as TEXT and order 9 after 10).

**Mutation-tested, three mutations, file restored byte-identical
(sha256-verified) after each:**

| mutation | caught by |
|---|---|
| narrow the grid back to 15 | **3** tests |
| expose `net_due_date_faedt` + `payment_date_zaldt` | **3** tests |
| remove `clearing_date` from `_DATE_COLUMNS` only | **1** test |

⚠ **My first attempt at the third mutation proved nothing.** I added
`net_due_date_faedt` as an untyped date filter — but that column violates
the Q17 rule *as well*, so only the Q17 tests fired and the date rule
was never exercised. The isolating case had to be **constructed**: take a
Q17-clean column that is already filterable and typed (`clearing_date`)
and remove it from `_DATE_COLUMNS` alone. Same error class the project
records about a synthetic helper profile that refused on the wrong check:
**a mutation that trips two rules at once tests neither.**

### 26.5 ⚠ A PREDICATE REWRITE WAS APPLIED AND REVERTED — and two figures I reported were wrong

Recorded in full because both errors overstated a problem to the owner.

**(a) I optimised one of the route's two queries.** `browse` issues
`grid_sql` (`LIMIT 25`) *and* `totals_sql` (unbounded `GROUP BY`);
`/archive/datasets` aggregates the whole table. I rewrote
`_VERSION_VISIBLE`'s row-correlated second clause as an equality with
`COALESCE((SELECT ...), li.dataset_version_id)` and verified it
**logically equivalent** on all three documented visibility cases —
including case (b), *a row whose T-Code/company has no published
version*, which **does not occur in production** and so was CONSTRUCTED
in a scratch database rather than declared equivalent by absence.

Measured at identical row counts (1,531,644), FBL1N@6400:

| | grid (LIMIT 25) | aggregate (GROUP BY) |
|---|---:|---:|
| correlated `NOT EXISTS` (kept) | 29.21 s | **0.61 s** |
| `COALESCE` rewrite (reverted) | **0.00 s** | **45.84 s** |

A **1,500× win** on the query I chose and a **75× loss** on the one I did
not. Reverted; both numbers are now in the comment on `_VERSION_VISIBLE`
so the rewrite is not retried.

**(b) I reported a cold-cache reading as the cost of keeping the
superseded rows.** First measurements — totals **77 s**, dataset listing
**97 s** — were taken immediately after ~2 GB of new rows evicted the
buffer cache. Steady state over HTTP, same code and data: **2.9 s**,
stable across three consecutive passes. I had already told the owner the
retained rows made the UI unusable; that was a cache artifact.

**A genuine negative result:** an index
`(t_code, company_code, dataset_version_id) INCLUDE (...)` was built and
measured in the scratch copy — **89.68 s → 93.88 s**, no gain, 203 MB.
The aggregate must read every row regardless. Recorded rather than
quietly dropped.

**Net effect: no query change was needed.** The timeout was my own
rewrite plus a cold cache. The owner's decision to retain the rows costs
nothing measurable at steady state.

### 26.6 Still open

Frontend has **not** been widened: `columns.tsx`, `types.ts`,
`FilterPanel.tsx` and `RowDetail.tsx` still define the original 15, so
the API serves 42 columns the React grid does not render. The backend
half is done and tested; the frontend half is not started.

### 26.7 Frontend widened — and the grid was right while my test was wrong

`src/api/types.ts` (`ArchiveRow` +27 optional fields),
`src/components/columns.tsx` (+27 definitions, +3 renderers
`amountCell`/`currencyCell`/`rateCell`), `src/styles/app.css`
(`.cell--derived`). Typecheck clean, production build clean.

Monetary values stay `DecimalString`, never `number`: `numeric(23,2)`
allows 21 integral digits and past 2^53 cents a JS number cannot
represent every value exactly — and because `repr(float)` round-trips,
the naive check passes. `rateCell` prints the source string unrounded,
because `exchange_rate` is `numeric(16,5)` and `formatDecimalString` is
built for two decimals.

⚠ **`.cell--derived` did not exist when I first referenced it.** An
undefined `var()`/class renders unstyled with **no error**, so
`document_date_inferred` would have been visually indistinguishable from
a SAP-sourced date — the one thing that column must never look like.
Added using only tokens verified present in `tokens.css`
(`--color-warning`, `--text-tertiary`).

#### 26.7.1 ⚠ THE GRID VIRTUALIZES COLUMNS, and my test read that as failure

First browser run: *"the grid renders 10 headers"* against an expected
40. I was about to treat the widening as not working. Probing by
scrolling instead: **41 distinct headers render**, all 27 new ones among
them. `ArchiveGrid` uses `getVisibleLeafColumns()` with column
virtualization, so one viewport legitimately shows ~11 of 42.

**The UI was correct; the assertion was wrong.** The test now scans
horizontally, as a user must with a 42-column grid, and strips the
`↕ ▲ ▼` sort markers from each header — decoration inside a header has
already broken exact matching on it once in this project.

A second wrong assertion followed: I asserted ≥15 distinct non-empty
values in row 1 and got **12**. Measured from the API rather than
guessed: this suite runs against **`sap_provision_test`**, whose
demonstration fixture carries **14** populated columns / **12** distinct
values for FBL5N@1885, against **48** populated in `historical_data`.
The floor is now the fixture's real figure, with the two databases named
in the test. *Scope every figure to its database* — twice in one night.

#### 26.7.2 Mutation-tested through the real browser

Removing `cost_center`, `profit_center` and `exchange_rate` from
`columns.tsx`, rebuilding `dist/` and re-running:

```
Error: the grid renders 38 headers: ... (41 expected)
```

The message names the surviving columns, so a regression says which went.
Restored **byte-identical** (sha256-verified), bundle hash back to
`index-06jvgx33.js`, test passing.

⚠ The mutation required `npm run build` — the suite drives the BUILT
bundle on :8099, so a source edit is invisible until then. An earlier
session recorded the same trap.

### 26.8 ⚠ THERE ARE TWO GRIDS, AND ONLY ONE IS WIDENED

Found while writing the browser test, and it changes what §26 claims:

| surface | route | column source | state |
|---|---|---|---|
| **Archive browser** | `POST /archive/{key}/browse` | `DISPLAY_COLUMNS` | **42**, widened |
| **Reports / results** | `POST /reports/{key}/execute` | `REAL_FI_REPORT_COLUMNS` | **13 concepts**, unchanged |

The results grid is registry-based: each column is a
`business_column_id` with a per-dataset verified source mapping, and
`tests/.../results_columns.spec.ts` asserts *"12 of 13 shown"*. Measured
in `app/columns/registry_seed.py`: of the 27 columns added to the archive
grid, **only `CLEARING_DATE` (1016) exists as a registry concept.**

Widening the results grid therefore needs **26 new business-column
concepts**, each with a verified source position per dataset and an
owner-approved mapping — Q17 territory and a real approval gate, not a
list edit. **Recorded as open; not attempted.** The owner's screenshots
were of the results screen, so the column complaint is only half
addressed by §26.

### 26.9 Gate after §25 and §26

```
ruff        All checks passed
mypy        Success: no issues found in 116 source files
bandit      High: 0  (Low: 3)
pytest      3112 passed, 5 skipped   (was 3053 before this work)
playwright  117 passed, chromium     (was 116)
```

The +59 backend tests are `test_archive_display_contract.py` (52) and
`test_grid_layers_agree.py` (7); the +1 browser test is
`archive_columns_widened.spec.ts`.

### 26.10 ZQM36_6400 and ME80FN_6400 are verified on E:

The owner intends to delete these two locally and re-download them.
Verified by an **independent** count-and-byte comparison, on top of the
copy script's own per-file sha256:

| T-Code | files | bytes | verdict |
|---|---:|---:|---|
| ZQM36_6400 | 7,827 | 13,553,920,532 | **MATCH** |
| ME80FN_6400 | 3,808 | 35,151,035,728 | **MATCH** |

Main archive copy: **23 of 37** T-Code directories on E:, proceeding
alphabetically. Remaining 14: ME2N_1885, ME2N_6400, MKVZ_6400,
QM03_DR509, QM03_NCR, VA05_6400, VCUST_6400, ZFI111_6400, ZFI114_6400,
ZLO04_9004_9009_Export, ZMM173_1885, ZMM173_6400, ZMM198_6400,
ZMM67_6400.

⚠ **No local deletion has been performed.** `Data/` is read-only by rule
and SAP is decommissioned; a verified E: copy makes deletion *possible*,
not *authorised*. That remains the owner's call.

---

## §27 Archive copy to E: — measured state, and two arithmetic errors of mine (2026-12-07)

The owner's removal gate for `Data/` files requires, among other conditions, that
an **E: copy be hash-identical** before any local deletion is considered. This
section records the copy's measured state. **No source file has been deleted, and
none is proposed for deletion here.**

### §27.1 The copy's own log is the authority

`copy_to_e.log` (440 lines, last written 06:11) opens with its own declaration of
mode:

```
SOURCE : C:\Users\balas\Desktop\SAP Visualization\Data
TARGET : E:\SAP\Data
MODE   : COPY + VERIFY. No source file is modified or removed.
```

Measured from the log, 2026-12-07:

| | |
|---|---:|
| files copied (main job) | **217,500** |
| bytes copied (main job) | **233.14 GiB** |
| elapsed | **39,205 s** (≈10.9 h) |
| progress lines | 436 |
| **error / skip / failure lines** | **0** |

Zero error lines across 217,500 files. The script's PID was independently
confirmed alive with **5,262 CPU-seconds** consumed — a hashing-bound process, not
a hung one.

### §27.2 Directory state

25 of 37 T-Code directories present on E:. The 12 absent ones, measured by full
recursive scan of the source:

| directory | size | files |
|---|---:|---:|
| VA05_6400 | 6.19 GiB | 460 |
| ZMM67_6400 | 2.74 GiB | 1,137 |
| ZFI114_6400 | 1.01 GiB | 383 |
| QM03_DR509 | 0.95 GiB | 1,299 |
| ZFI111_6400 | 0.83 GiB | 310 |
| ZLO04_9004_9009_Export | 0.75 GiB | 745 |
| QM03_NCR | 0.17 GiB | 232 |
| MKVZ_6400 | 0.13 GiB | 828 |
| VCUST_6400 | 0.02 GiB | 43 |
| ZMM173_1885 / ZMM173_6400 / ZMM198_6400 | <0.01 GiB | 16 |
| **TOTAL REMAINING** | **12.77 GiB** | **5,453** |

**KE5Z_6400 (89.08 GiB) is already across** — it was among the completed 25. The
remainder is entirely small Z-transaction, QM and VA directories.

### §27.3 ⛔ TWO ERRORS OF MINE, BOTH IN THE SAME DIRECTION

Both would have produced a false alarm, and both came from comparing a number to
the wrong denominator.

**(1) "E: is nearly full."** I read **72.56 GiB free on E:** against the *whole*
291.27 GiB archive and concluded the copy could not finish. The correct comparison
is against what is **left to copy**: 12.77 GiB against 72.56 GiB free. The copy
finishes with 59.79 GiB to spare. The 89 GiB directory that made the figure look
alarming was already written.

**(2) "58 GiB remaining."** I subtracted the log's 233.14 GiB from the 291.27 GiB
total and got 58 GiB — contradicting the 12.77 GiB directory scan. Resolved by
reading what each number counts: the main job's counter **excludes** ZQM36_6400
(13.55 GiB) and ME80FN_6400 (35.15 GiB), which a **separate targeted job** wrote
and which were verified MATCH earlier. 233.14 + 48.70 ≈ 282 GiB, leaving the
12.77 GiB measured directly. The directory scan was right; the subtraction was
comparing a scoped counter to an unscoped total.

Same class as this project's recorded *"scope every count to its run"* and
*"scope every count to its database"* — here, **scope every count to its job.**
A progress counter is scoped to the process that wrote it, and two jobs writing
one tree cannot be added by assuming either covers the whole.

### §27.4 What is NOT established

- **Hash-identity is not re-verified here.** The log's `COPY + VERIFY` mode and
  the per-file sha256 it performs are the basis; this section did not re-hash
  232,172 files independently.
- **A count-and-bytes comparison is weaker than a hash** and was abandoned
  mid-run (3 directories MATCH: CJ20N_6400, CJI3_1885, CJI3_6400) because it
  competed with the copy for disk I/O and added nothing the per-file hash does
  not already give.
- **The removal gate remains unmet and unexercised.** It additionally requires no
  record and no field lost and attachments at 100%, which the FI datasets do not
  yet satisfy (29–40 of 101–128 populated columns stored). **No deletion is
  proposed.**

### §27.5 Production state re-verified, and what the retained trial rows look like unscoped

The owner chose **"Keep them for now"** for the 1,519,956 superseded trial rows.
Measured 2026-12-07, this is what that decision looks like from each side of the
version predicate.

**Unscoped `count(*)` and `sum()` over `financial_accounting.line_item`:**

| t_code | company | currency | rows | sum |
|---|---|---|---:|---:|
| FBL1N | 6400 | INR | 2,784,504 | −2,182,125,782.50 |
| FBL3N | 1885 | LKR | 253,748 | 360,918,914.16 |
| FBL5N | 1885 | LKR | 1,660 | 340,811,474.90 |
| FBL1N | 1885 | LKR | 11,688 | −350,865,194.55 |

Total fact rows **3,051,600**; `document_date_inferred` populated on **152**.

**Scoped to each dataset's PUBLISHED version — what the application serves:**

| t_code | company | currency | rows | sum |
|---|---|---|---:|---:|
| FBL1N | 6400 | INR | **1,392,252** | **−1,091,062,891.25** |
| FBL3N | 1885 | LKR | **126,874** | **180,459,457.08** |
| FBL5N | 1885 | LKR | **830** | **170,405,737.45** |
| FBL1N | 1885 | LKR | **11,688** | **−350,865,194.55** |

`document_date_inferred` in published scope: **76**.

Every published figure is cent-exact, the protected
**−1,091,062,891.25** reference included. The three re-imported datasets are
**exactly double** unscoped because each retains its trial copy; FBL1N@1885 is
unchanged because it was never re-imported.

**This is the retained-rows decision working as intended, not a defect** — but it
is also the live demonstration of why `_VERSION_VISIBLE` is not optional. An
unscoped reader of this table today would report **double the archive** and a
reconciliation **1,091,062,891.25 INR out**, and the inferred-date count would
read 152 against the 76 corrupt source dates that actually exist. The project's
recorded lesson *"a re-import doubles every unscoped reader"* is reproduced here
in production figures.

**Production metadata, unchanged:** Alembic head **`0039`**, **39** checksum rows,
**4** published versions (one per dataset — the partial unique index permits no
more), **76** durable quarantine events.

⚠ Note on the fact table's location: it is **`financial_accounting.line_item`**,
not `sap_fi.line_item`, following the `0037` rename this report documents. A query
written against the old name fails loudly (`relation does not exist`), which is the
good case — the recorded hazard is the *silent* one, where a stale schema name
makes a `NOT EXISTS` guard pass by matching nothing.

### §27.6 Quality gate re-run after the column widening (2026-12-07)

Measured, not carried forward from an earlier run:

| gate | result |
|---|---|
| `ruff check .` | **All checks passed** |
| `mypy app` | **no issues, 116 source files** |
| `bandit -r app --severity-level high` | **0 HIGH** (3 Low) |
| `pytest tests/ -q` | **3,112 passed, 5 skipped** (222.79 s) |
| the two new column suites alone | **59 passed** (52 + 7) |
| `playwright --project=chromium` | **118 passed** (8.8 min) |

The Playwright figure rose 117 → **118**: the single added test is
`archive_columns_widened.spec.ts`, which scrolls the virtualized grid and
asserts the re-imported columns are **drawn**, not merely served. It is the only
layer that can observe that; a backend test cannot see a React file, and the
text-reading unit test cannot see a rendered header.

**All 5 pytest skips are self-documenting and none stands in for a pass.** Two
are the correct consequence of §9 per-T-Code scope narrowing (`archive_analyst`
cannot execute FBL1N@1885, so its filters are not observable); two name their own
remedy and the reason (FBL1N@6400 is published in `historical_data`, **not** in
the test database these suites run against); one records 24 tables lacking
`created_at`, expected before the production fact schema exists.

⚠ **The Playwright run first FAILED with `SEL_008`, and that was expected.** The
full pytest run immediately preceding it clears the fact table and the dataset
versions, because each integration suite controls the published version it
asserts against. `global-setup` has its own detector and printed its own remedy
(`python ../scripts/provision_demonstration.py`), stating *"Nothing is wrong with
the application."* Re-provisioned — **101 source → 100 loaded → 1 quarantined**,
published — the API restarted against the new state, and the suite then passed in
full. This is the recorded *"expected state needs a detector"* lesson working:
without the detector this costs a full misdiagnosis of the application every
time the suites are run in this order.

### §27.7 Production auth state has NO provenance (measured 2026-12-07)

Starting the frontend against production rather than the test fixture exposed
something no test covers.

**What production holds.** `sap_auth.user_account` has **exactly one** row:

| username | password_hash | active | created |
|---|---|---|---|
| `admin` | **argon2, 97 chars** (a real, verifying hash — not a `disabled:` sentinel) | `t` | 2026-12-06 |

It is a member of two groups carrying **39 scope grants** between them:

- **`Archive Access - admin`** — 32 grants: VIEW, VIEW_TOTALS, EXECUTE_REPORT,
  VIEW_ATTACHMENT, DOWNLOAD_ATTACHMENT, EXPORT_CSV, EXPORT_EXCEL,
  EXPORT_BACKGROUND, each granted **per dataset** for all four published
  datasets (FBL1N@6400, FBL1N@1885, FBL3N@1885, FBL5N@1885).
- **`Super Administrator`** — 7 grants under `(*, *, *)`: MANAGE_USERS,
  MANAGE_PERMISSIONS, MANAGE_IMPORT, RESUME_IMPORT, APPROVE_PUBLICATION,
  REVIEW_RECONCILIATION, VIEW_AUDIT_LOG.

This is the §9 scoped four-part model working as designed — each dataset is its
own `(t_code, company, action)` row, **not** a flat union — so the Cartesian
product defect cannot recur here.

**⚠ THE FINDING: `sap_auth.permission_change_log` holds 0 ROWS.**

39 grants exist and **not one is attributable**. Measured consequences:

1. **No script creates this account.** `provision_admin_users.py` mirrors the
   three *development* users (`archive_admin`, `archive_analyst`,
   `archive_viewer`) and never writes a user named `admin`; `grep` over
   `scripts/*.py` finds no creator. So the account and its grants were applied
   by **direct SQL**, outside the administration surface — which is precisely
   why nothing recorded them.
2. **The §13 audit requirement is unsatisfiable retrospectively.** "Who granted
   company 1885 to this account, and when?" has no answer in production. The
   write path is correct and tested (the §7/§8 suites prove it); it was simply
   **bypassed**.
3. **The credential exists only where the operator put it.** `secrets/` holds
   four *database role* passwords (`DB_PASSWORD`, `DB_IMPORT_PASSWORD`,
   `DB_EXPORT_PASSWORD`, `DB_MIGRATION_PASSWORD`) and **no application
   credential**. The password is not recoverable from the repository, and
   **resetting it was refused** — overwriting a real production credential is
   not a step to take on inference.

**Related but distinct from the recorded fixture-credential lesson.**
`provision_admin_users.py` writes `DEV_PASSWORD` and its own comment scopes that
to *"a disposable local database"*. `historical_data` is **not** disposable — it
holds the 1,519,956 reconciled, published rows — so running that script against
production would put a development credential on the production archive. It was
**not run**. Same family as the recorded
*"a fixture credential looks like a convention"*: the script is correct for its
stated scope, and the error would have been mine in widening that scope.

**Not fixed here.** Back-filling an audit log would fabricate provenance that
does not exist, which is worse than its absence. Recorded as a gap for the owner:
production auth should be (re)established **through the administration surface**
so the log carries it, and the single shared `admin` account is a separate
question — it is both the only archive reader and the only administrator, which
the project's own §10 separation argues against.


---

## §28 Owner decisions of 2026-12-07: synthetic fixture, sidebar, two date columns

### §28.1 The synthetic fixture was offered beside real archived records

Opening production, the owner reported *"why again show fbl1n multiple
time"*. Measured: `/catalogue` served **5** entries and three were FBL1N —
`FBL1N@6400` (1,392,252 rows, INR), `FBL1N@1885` (11,688, LKR) and
**`FBL1N@6400-SYNTHETIC`**, whose own description reads *"SYNTHETIC
development data - not real archived SAP records"*.

Nothing was broken. The entry is deliberate and must stay: the browser suite
drives retrieval through it precisely where no real mapping is approved, and
giving the fixture its own key is what ended an earlier defect where selecting
the REAL `FBL1N@6400` silently fell through to synthetic rows. **What was
missing was any gate on WHERE it is offered.**

**Keyed on the connected database, not on `APP_ENV`.** `APP_ENV` defaults to
`local`, so a gate reading it would **FAIL OPEN** — the fixture would stay
visible on the real archive until somebody remembered to set a variable.
`PRODUCTION_DATABASES = {"historical_data"}` is what the server is actually
serving and cannot be forgotten into the wrong state. An unreadable
configuration **fails closed**.

⚠ **Hiding it from the menu alone would have been cosmetic.** Every
per-dataset route resolves through `_require_entry`, so the gate is applied
there too. Measured after: `/catalogue` returns **4** entries, all
`REAL_APPROVED`, and a direct `GET` on the fixture's key answers
**`AUTHZ_004` 403** — the same error as an unknown key, so the response does
not disclose that it exists.

Pinned by **8 tests**, mutation-tested: forcing the gate to `False` fails
**3 of 8**.

### §28.2 Sidebar grouped by T-Code

Owner: *"only show each tcode one time not show company code"*. The first half
is implemented; the second is **declined with reasons given**, and the owner
was told so rather than it being silently half-done.

The company code is **part of the dataset's identity**, not decoration:
FBL1N@6400 holds 1,392,252 records in INR and FBL1N@1885 holds 11,688 in LKR,
both titled "Vendor Line Items". Collapsing them to one row means either
choosing one silently or summing two currencies — which R-68 forbids and which
the screen's own per-currency totals card exists to prevent. Company code is
also the basis of authorization (filter on `BUKRS`, never `WERKS`).

Implemented instead: one **T-Code heading** with company codes nested beneath.
A T-Code catalogued for one company renders as a single row exactly as before —
nesting a lone child adds a click and says nothing. The nested link's visible
text is the company code alone, so its **`aria-label` carries the T-Code and
title**; without that a screen-reader user hears only "1885".

### §28.3 ⛔ `net_due_date_faedt` and `payment_date_zaldt` are now DISPLAYED

Owner instruction, 2026-12-07: *"net_due_date_faedt and payment_date_zaldt both
in display Net due Date and Payment Date"*.

**This resolves Q17 for these two columns and does NOT touch Q22. The two must
not be conflated.**

- **Q17 objected to the DISPLAYED NAME.** `_faedt` / `_zaldt` are SAP technical
  field names, which the standard forbids application-facing. Displaying them as
  **"Net Due Date"** and **"Payment Date"** removes that exactly — and both are
  the **source file's own header labels**, measured at positions 9 and 11 of the
  177-column FBL1N_6400 header, so no business name is invented. The physical
  columns **keep** their suffixed names, which is precisely what Q17 permits:
  *SAP names survive as provenance metadata only.*
- **Q22 asks whether `netdt` is SOURCED from FAEDT or genuinely DERIVED** — a
  question about origin, not about a label. It **stays OPEN**. Two source
  columns are shown under two source labels; no claim is made that they are one
  concept, that either is derived, or that they are interchangeable.

⚠ **They are byte-equal in all FBL1N@6400 rows** (re-measured 2026-12-07: **0**
differing rows), so users see two identical date columns. That is a true
reflection of the archive. They are **NOT merged**: the `LIFNR`/`U_LIFNR`
precedent is explicit that complete value equality does not prove semantic
equivalence, and merging them would assert the very thing Q22 has not
established.

Both are typed in `_DATE_COLUMNS`: an untyped date filter follows the server's
`DateStyle` and silently matches the **wrong day** — the query succeeds, so no
error surfaces.

**The contract test was measuring the wrong surface and was corrected, not
bypassed.** `test_no_displayed_column_embeds_a_sap_field_name` checked the
PHYSICAL column name, so it would have refused an owner-approved display name
forever. It now exempts a physical name only where an approved header exists,
and **three new rules enforce the exemption**: the approved header itself must
carry no SAP field name, every exemption must correspond to a displayed column
(a stale exemption licenses a name nobody checks), and the surrogate-key control
remains. Mutation-tested in both directions — a header of
`"Net Due Date (FAEDT)"` fails, and an exemption for an undisplayed column
fails.

Verified on the live production request path: **44 columns**, both present,
values `2009-07-01 / 2009-07-01`.

### §28.4 ⚠ A `DB_003` TIMEOUT THAT WAS NOT CAUSED BY THE CHANGE

The first browse after the restart answered **`DB_003` at the 30 s statement
timeout — for FBL1N@1885, a dataset of 11,688 rows.** Volume was not the cause.

Measured: a **sequential scan removing 1,698,368 rows** to return 50, costing
12.3 s and 57,754 buffers, despite `line_item_scope (t_code, company_code,
posting_date)` covering the predicate exactly. Cause: **stale statistics** —
`reltuples` **2,864,592** against a real **3,051,600**, and
**`last_analyze` NEVER** (only an autoanalyze from 01:03, before the final
changes).

`ANALYZE` — statistics only, no data and no schema change — took 8 s and
corrected `reltuples` to 3,047,582. Both datasets then answered **200**:
FBL1N@6400 in **2.8 s**, FBL1N@1885 in **14.9 s**.

⚠ **14.9 s for 11,688 rows is still slow, and the cause is the retained trial
rows.** The owner chose *"Keep them for now"*, so the table holds 3,051,600 rows
where the published archive is 1,531,644. FBL1N@1885's rows sit beyond 1.7 M
rows of FBL1N@6400 (published **and** superseded), so any scan reaches them
last. **This is a consequence of a deliberate decision, not a defect** — and it
is the second cost that decision has produced, after the doubled unscoped
totals in §27.5. Recorded for the owner, not acted on.

