# §9 — Permission management acceptance evidence

**Date measured:** 2026-12-06
**Scope:** §9's thirteen-step real-browser permission-management acceptance, and the two
authorization defects it exposed on the live request path.
**Prohibitions honoured:** no mocked API responses are used as acceptance evidence — all
thirteen steps drive a real Chromium browser against a real FastAPI server and a real
PostgreSQL database. The original **777.00 INR unauthorized-record regression is preserved**,
as step 4.

---

## 1. Summary

§9 was written to certify that permission management works. It did something more useful
first: it **failed**, and the failure was in the application, not the test.

Two defects were found by executing the acceptance, both on paths that no unit test could
reach:

| # | Defect | Status |
|---|---|---|
| 1 | Company scope was **not narrowed to the T-Code being queried** — `archive_analyst`, granted company 1885 only for FBL3N/FBL5N, was served a company-1885 **FBL1N** record and its 777.00 INR | **FIXED** |
| 2 | `archive_routes.py::browse` had **no application authorization at all** — any authenticated user could enumerate any T-Code of any company | **FIXED** |

After the fix all thirteen steps pass, and step 4 is **mutation-verified**: reinstating the
leak makes it fail.

---

## 2. Defect 1 — company scope was not narrowed per T-Code

### 2.1 What was measured

`archive_analyst`'s grants, as stored:

| source | company | t_code | actions |
|---|---|---|---|
| SAP-ECC | 6400 | FBL1N | VIEW, EXPORT_EXCEL, EXPORT_CSV, VIEW_TOTALS, EXECUTE_REPORT |
| SAP-ECC | 6400 | KE5Z  | (same) |
| SAP-ECC | 1885 | FBL3N | (same) |
| SAP-ECC | 1885 | FBL5N | (same) |

`1885 / FBL1N` is **deliberately absent**. Measured on the real request path **before** the fix,
a FBL1N retrieval as `archive_analyst` returned:

```
rows served            : 95          (should be 94)
companies in the grid  : ['1885', '6400']   (should be ['6400'])
document 0000000118    : PRESENT     (company 1885)
INR total              : 18,169.10   (should be 17,392.10)
```

The difference, **777.00 INR**, is the same unauthorized record this project had already
fixed once at the RLS layer — surfacing again through a different mechanism.

### 2.2 Root cause

`authorization.py::scope_for` built the PostgreSQL session scope from the account's **flat
union** of company codes, with no reference to the T-Code being queried:

```python
SessionScope(company_codes=user.company_codes, source_systems=user.source_systems)
```

`user.company_codes` was `('1885', '6400')` — correct as a union, wrong as a scope for FBL1N.
Upstream, `pg_store._scope` had projected the stored four-part grant rows into three
independent sets, so the pairing information was discarded before authorization ever saw it.
The RLS policy then faithfully enforced exactly what it was told: company ∈ {1885, 6400}.

This is the **Cartesian product defect** CLAUDE.md already records — but §7 had wired the
scoped model into the **admin read path only**. The deferral noted in `pg_store.py` was never
discharged for the retrieval path, and the live consequence had never been demonstrated.

Quantified: **3 phantom combinations**, all on `archive_analyst`:

| phantom combination | why it was not noticed |
|---|---|
| 1885 / FBL1N | **the live leak** — FBL1N holds 1885 data |
| 6400 / FBL3N | harmless **only because FBL3N holds no 6400 data** |
| 6400 / FBL5N | harmless **only because FBL5N holds no 6400 data** |

Two of three were invisible because of what the archive happens to contain.
**Protection by absence of data is not protection.**

### 2.3 The fix

`EffectivePermissions.allows` — the paired, default-deny resolver written for §7 — is now wired
into the request path:

- `app/auth/models.py` — `UserAccount` carries `scope_grants: tuple[ScopeGrant, ...]`, the
  un-flattened grants. Empty means *not resolved from the scoped model*, which
  `authorization.py` treats as **no scoped access**, so an account built without it fails
  closed.
- `app/auth/pg_store.py` — `_scope` returns the grant tuples alongside the flat sets instead of
  discarding them. An unrecognised `action` string is **skipped, never coerced** — an `Action`
  is not fabricated to make a row load.
- `app/auth/authorization.py` — new `companies_for_tcode`, `authorize_dataset`,
  `authorize_action` and `scope_for_dataset`. `scope_for_dataset` **raises** rather than
  returning an empty scope: an empty company list in a session variable reads to PostgreSQL as
  "no restriction expressed", not as "deny".
- `app/api/v1/retrieval_routes.py` — `_require_entry` adds the `(company, t_code)` **pair**
  check after the two single-dimension checks; both `scope_for` call sites became
  `scope_for_dataset(auth.user, entry.t_code)`.
- `app/auth/store.py` — the dev store now builds explicit `(company, t_code)` pairs rather than
  three independent tuples, so the in-memory and database stores express the same model.

`scope_for` is **retained** for the genuinely cross-T-Code archive listing, where a union is the
correct scope.

### 2.4 Verified after the fix

Same user, same request:

```
rows served            : 97
companies in the grid  : ['6400']
document 0000000118    : ABSENT
INR total              : 17,392.10   over 94 rows
```

All three of the analyst's legitimate datasets (FBL1N@6400, FBL3N@1885, FBL5N@1885) still
return data. The fix removes phantom combinations; it does not narrow real grants.

### 2.5 Mutation test — the acceptance could not originally fail

**The most important measurement in §9.** With the leak deliberately reinstated, **all thirteen
steps still passed.**

Step 4 was running as `archive_viewer`, who holds a **single** company. Narrowing a
single-company union changes nothing, so the step could not observe the defect it existed to
pin. Re-pointed at `archive_analyst`, step 4 now **fails with the leak present** and passes
against the fixed stack.

An acceptance test that cannot fail certifies nothing. This one was within one account of
being exactly that.

---

## 3. Defect 2 — the archive listing had no authorization

Measured: `app/api/v1/archive_routes.py::browse` contained **zero** authorization calls. The
RLS policy on both fact tables filters **`company_code` and `source_system` only — `t_code` is
not in the predicate**, so the database could not supply the missing check either.

`KSB1@1885` as a 6400-only user previously returned **200 with 0 rows** — indistinguishable
from an empty dataset, and a disclosure of which T-Codes exist. It now returns **`AUTHZ_004`
403**.

`browse` now calls `authorize_tcode` and `authorize_dataset` and uses `scope_for_dataset`.
**No source-system check was added**: the archive module names no source system, and inventing
a constant to satisfy the shape of a check would be a check in name only — the project's own
recorded rule.

---

## 4. The thirteen acceptance steps

All run in real Chromium against the real stack. Page objects in `e2e/pages/` are the selector
authority; six of the thirteen steps initially failed because I had invented selectors
(`getByRole('button', /FBL1N/)`, `#start-date`) instead of reading them.

| # | Step | Asserts |
|---|---|---|
| 1 | A viewer signs in and reaches only what they are granted | landing shows granted T-Codes; no admin navigation |
| 2 | The viewer executes the report they are granted | grid renders with rows |
| 3 | Every row served to the viewer is company 6400 | `ResultsPage.columnValues('Company Code')` is a one-element set |
| 4 | **THE 777.00 INR REGRESSION** | document `0000000118` absent; INR total is `17,392.10`, **not** `18,169.10`; 94 rows |
| 5 | The viewer cannot export, and is told why | refusal in `role="status"`, naming `AUTHZ_005` |
| 6 | The analyst CAN export the same dataset | real file download |
| 7 | A viewer is refused a T-Code they do not hold | 403, not an empty grid |
| 8 | A viewer cannot reach any administrative route | every admin route refused |
| 9 | An administrator cannot escalate their own privilege | self-grant refused |
| 10 | An administrator cannot delegate authority they do not hold | refused |
| 11 | The last administrator cannot be deactivated | trigger-enforced refusal |
| 12 | A deactivated account cannot sign in | sign-in refused after deactivation |
| 13 | Every permission change is written to the audit log | all changes attributed; actor is `archive_admin` |

Step 3 initially read the **wrong table** — a bare `thead th` matched the totals strip and
returned `Set {"2019"}`. Step 5 asserted the wrong ARIA role. Step 13 required a backend fix,
below.

---

## 5. Audit-log gap found by step 13

`GET /admin/audit` could not be filtered by group. `grant_store.change_history` **did not
SELECT `subject_group_id`**, although the column exists, is populated and is written on every
group grant change — so filtering returned `[]` and step 13 could not verify attribution.

Fixed: `change_history` now selects and filters `subject_group_id`, and the route accepts a
`group_id` query parameter. Three integration tests pin it
(`TestTheAuditLogAttributesChangesToTheirGroup`).

The data was never lost — only unreadable. The write path was correct throughout.

---

## 6. Test pollution that impersonated the security defect

Documented because the diagnosis cost real time and will recur.

A §7 browser test added `archive_viewer` to a probe group granting company **1885**. Two runs
failed before cleanup, leaving the grant live. Three unrelated backend tests then failed —
**including the 777.00 INR regression** — with *"a 6400-only user saw companies {'1885',
'6400'}"*, character-for-character the signature of the RLS leak this project had already
fixed.

**RLS was working perfectly. It was honouring a grant a test really did create.**

Every §7 test now creates its own subject user, and a containment test asserts `archive_viewer`
holds no 1885 grant. That containment test's **own first version was too broad** — it also
covered `archive_analyst`, which legitimately holds 1885 for FBL3N/FBL5N, so it flagged intended
configuration as pollution.

---

## 7. Measured gates

Run 2026-12-06, after the authorization fix:

| Gate | Result |
|---|---|
| `ruff check .` | **All checks passed** |
| `mypy app` | **no issues, 108 source files** |
| `bandit -r app --severity-level high` | **0 HIGH** (2 LOW) |
| `pytest tests/ -q --cov=app` | **2,768 passed, 1 skipped, 90.77%** |
| Playwright chromium | **88 passed** |
| §9 acceptance | **13 of 13** |
| Alembic head | `0029` |
| `verify --db sap_provision_test` | **PASS** (0 errors, 1 pre-existing `SECURITY_DEFINER` advisory) |
| `verify --db sap_drift_test` | **FAIL, 8 errors** — required; deliberate drift fixture |

New tests added by this work: **7** unit tests (`TestCompanyScopeIsNarrowedPerTCode`), **3**
audit-log integration tests, **13** §9 acceptance steps.

Four backend tests failed immediately after the fix and were corrected **without loosening
any assertion**: three compared a correctly-scoped API against **unscoped** database queries
(the queries gained the company predicate), and one negative control asserted the defect
(it now provisions a user with explicit `1885/FBL1N` grants, so it proves the control can
still pass for the right reason).

---

## 8. What is NOT claimed

- **No migration was added.** The storage (`sap_auth.group_scope_grant`, migration `0023`) and
  the resolver (`EffectivePermissions`) already existed. This work connected them to the
  request path.
- **The flat `user_*_grant` tables remain in place and still work.** An unmigrated account
  keeps today's access; `scope_grants` empty means no scoped access, not open access.
- **No T-Code other than FBL1N, FBL3N, FBL5N, KE5Z and KSB1 was exercised.** The fix is
  general, the measurement is not.
- **No real archive data was imported.** All figures are from the synthetic fixture
  (`sap_synthetic.fbl1n_line_item_synthetic`); `sap_bench` was not touched.
- **Nothing was committed, pushed or deployed.** A git repository exists on branch `master`
  with **no commits**; §3 forbids the initial commit without explicit approval.
