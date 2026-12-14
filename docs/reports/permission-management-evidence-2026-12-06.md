# Permission management evidence (owner §7 and §8)

**Date:** 2026-12-06
**Scope:** §7 "Complete Frontend Permission Management" and the §8 Permission
Management UI requirements.
**Status:** Implemented and verified, with the measured exceptions recorded in §7
below. No real SAP mapping was activated and no import was executed.

---

## 1. The owner's acceptance example, measured

§7 states the acceptance table directly. Verified over real HTTP against real
PostgreSQL, and again in a real browser through the grid (`e2e/tests/admin_permissions.spec.ts`
→ *"the owner's section 7 example is expressible and resolves exactly"*):

| Scope | Resolved actions |
|---|---|
| company **6400** FBL1N | `EXPORT_EXCEL`, `VIEW` |
| company **1885** FBL1N | `VIEW` |
| company **1885** ME2N | *(none — no access)* |

Resolution is read from `GET /admin/users/{id}/effective-permissions`, i.e. what
the server resolves for a real member, not what the checkboxes were set to.
Checking a box proves a checkbox works; the resolution is the requirement.

**Declarative revoke** verified in the same suite: unchecking
`6400/FBL1N/EXPORT_EXCEL` and saving reports `1 revoked`, and the grant is gone.
An additive endpoint could not express the owner's example at all.

---

## 2. Overlapping groups are deterministic

§7 requires *"deterministic behavior for overlapping permission groups."*

Measured: two groups on the **same scope** — A granting `VIEW` + `VIEW_TOTALS`,
B granting `VIEW` + `EXPORT_EXCEL` — resolve to the union
`['EXPORT_EXCEL', 'VIEW', 'VIEW_TOTALS']`, and assigning them to a second user in
the **opposite order** gives an identical result.

Order-independence is structural, not incidental: the stored model has **no deny
grant**, so resolution is a pure union and there is no rule whose precedence
could matter. That is why the UI presents no third checkbox state — a cell
meaning "deny" could not be honoured.

---

## 3. Default-deny

`_require_admin` is called on **every** one of the 21 admin routes, and the
authority is resolved from the database on each request, never from the session.
A viewer is refused on the route, the nav link is absent, and reaching
`#/admin/permissions` directly renders a refusal with **no grid at all** (asserted,
not merely empty).

Grants are read from `sap_auth.group_scope_grant`, where one row is
`(source_system, company_code, t_code, action)` and `'*'` is an **explicit
sentinel, never NULL** — a nullable wildcard reads as "unset" and is easy to
create by omission.

---

## 4. Privilege self-escalation is refused on both routes

| Route | Result | Audited as |
|---|---|---|
| Add self to a group | **403 AUTHZ_001**, 0 members written | `GROUP_ASSIGN REFUSED` |
| Change grants of a group you belong to | **403 AUTHZ_001**, grants unchanged | `GRANT_REPLACE REFUSED` |

Both are **mutation-tested**: with both guards disabled, both browser tests fail;
restored, both pass. The refused attempts leave no write — verified by reading the
state back, not by inspecting the exception.

Measured ordering note: on `Super Administrator` the **self-escalation guard
answers before** the system-group check (403 AUTHZ_001, not 409 DB_007). System-group
protection is therefore tested on `Data Administrator`, or it would go untested
behind the earlier refusal.

---

## 5. System groups, and why clone is allowed

`Permissions`, `Rename` and `Deactivate` are **disabled** for a system group in the
UI and refused server-side (409 `DB_007`). A system group grants the
administrative actions that reach this very screen, so stripping them would lock
every administrator out with no in-application recovery.

`Clone` stays **enabled**: the copy is an ordinary, editable group
(`is_system=false`) and the protected original is untouched. Verified in the
browser, including that the original kept its protection afterwards.

---

## 6. No delete, anywhere

Enforced in three independent places:

1. **No route exists** — asserted on the HTTP surface (`test_app_surface.py`).
2. **`sap_app` holds no DELETE** on `permission_group` or `group_scope_grant`.
3. **The UI offers none** — asserted by scanning every button for `/delete/i` and
   `/remove/i`.

`group_scope_grant_group_id_fkey` is `ON DELETE CASCADE`, so deleting a group
would destroy every grant row that explains past access. Retirement is
**deactivation**, which removes authority immediately (`is_active` is in the
resolver's JOIN) while keeping the audit trail readable. A deactivated row stays
visible and dimmed, offering `Reactivate`.

---

## 7. Defects found by executing — and what they cost

### 7.1 The matrix could not express the owner's own example

**The §7 acceptance case was unreachable through the completed screen.**

`GET /admin/scope-vocabulary` serves each T-Code with the companies the archive
**holds** for it — measured: `FBL1N → ['6400']`. The first version of the matrix
drew its company rows from that field, so the cell for **company 1885 FBL1N
`VIEW`** did not exist. The screen looked finished, typechecked, built, and could
not express the one example the requirement spells out.

Fixed by drawing rows from the vocabulary's **full company list** and *marking*
uncatalogued pairs (`no data`) rather than omitting them. Omitting also hid an
existing grant for such a pair inside the editor used to revoke it.

**Mutation-tested:** reinstating the defect fails 2 of 20 browser tests,
including the owner's example and its dedicated regression pin.

### 7.2 A 405 was served as a retryable 500

**Pre-existing, and not part of §7** — found while probing a route.

Measured: `GET` on the POST-only `/admin/users/{id}/groups` answered
**`500 GEN_500` with `retryable: true`** — a client mistake reported as a server
fault, telling the caller to retry a request that can never succeed. Cause:
`405` was absent from the status map in `app/errors/handlers.py::_http`, so
`.get(..., INTERNAL_ERROR)` swallowed every status but the four listed. **404 was
mapped**, which is why the gap survived — a missing route behaved correctly while
a wrong method did not.

Now `400`, `405` → `SEL_001` and `409` → `DB_007`. After the fix, measured on the
real request path: **400 / `SEL_001` / `retryable: false`**.

This **does** change the wire status from 405 to 400, because status comes from the
category's spec and `AppError` has no status override. Deliberate and recorded:
400 is accurate about whose fault it is and does not ask for a retry, whereas 500
was wrong on both counts. A status override on `AppError` would be the fuller
fix, but it alters the shared error contract for every route and belongs in its
own change.

Three tests pin it, including a control that an unmapped **server** status is
still `GEN_500`. **Mutation-tested:** removing the `405` entry fails 2 of 3; the
control keeps passing.

### 7.3 A misleading error message

`describe()` mapped every `AUTHZ_001` to *"cannot change the grants of a group
they belong to"* — a confident, specific explanation of a refusal that was
actually about adding yourself to a group.

Measured: the problem document carries **no reason at all**
(`title/detail/code/instance` only), because the server deliberately does not leak
which rule fired. So the client genuinely cannot distinguish the cases, and the
message now names the possibilities instead of asserting one.

### 7.4 Test pollution that impersonated the RLS leak

**The most expensive finding, and none of it was a code defect.**

An earlier version of the §7 example added **`archive_viewer`** to a probe group
granting company 1885. Two of those runs **failed before cleanup**, leaving the
grant live. Three unrelated backend tests then failed — including the
**777.00 INR unauthorized-record regression** — with the symptom:

```
a 6400-only user saw companies {'1885', '6400'}
```

That is character-for-character the signature of the RLS leak this project had
already fixed. **RLS was working perfectly; it was honouring a grant a test
really did create.**

Fixes, in order of durability:
- every §7 test now creates **its own subject user**, so a failed run cannot widen
  a shared account's scope;
- a **containment test** asserts `archive_viewer` holds no company-1885 grant,
  which would have caught the original pollution immediately, and which also
  catches residue from a previous failed run;
- the probe memberships were removed and the probe accounts **deactivated, never
  deleted** (§6 forbids hard-deleting a historical identity).

The containment test's **first version was itself too broad**: it also covered
`archive_analyst`, which legitimately holds company 1885 for FBL3N/FBL5N from
`scripts/provision_admin_users.py`, and so flagged intended configuration as
pollution. Narrowed to the one account whose scope the backend suites actually
constrain. *A check keyed on something broader than the rule it enforces* is the
same error class this project has recorded twice before.

### 7.5 Pagination wearing the costume of a broken control

After the §7 suite created 45 probe accounts, the user table passed its 25-row
page size and newly created users landed on **page 2**. The §6 **deactivation
regression pin** then failed with `element(s) not found` — reading as a broken
admin control.

The UI was correct (pagination exists and works). The tests had assumed a new row
appears on the first page, which held only while the table was small. Four
assertions now locate the row by **server-side search**, so they are
page-independent however many accounts exist.

### 7.6 A stale bundle hides a frontend fix

Playwright serves `frontend/dist`, so a `.tsx` edit is invisible to the browser
tests until `npm run build`. One §7 failure was entirely this: the corrected error
message existed in source and not in the bundle under test.

---

## 8. Measured gates

| Gate | Result |
|---|---|
| `ruff check .` | All checks passed |
| `mypy app` | no issues, **108 source files** |
| `bandit -r app --severity-level high` | **0 HIGH severity** (2 LOW; 2 under *confidence*, which is a pass) |
| `pytest tests/ --cov=app` | **2,758 passed, 1 skipped, 90.85%** |
| Playwright chromium | **75/75 passed** |
| Alembic head | **0029** |
| `verify --db sap_provision_test` | **PASS** (0 errors, 1 pre-existing `SECURITY_DEFINER` advisory) |
| `verify --db sap_drift_test` | **FAIL, 8 errors** — required; deliberate drift fixture |

The browser total breaks down as 10 smoke + 22 browser journey + 8 §16 evidence +
14 §6 user administration + **20 §7 permission administration** + 1 (count check).

---

## 9. What is NOT claimed

- **No real SAP mapping was activated and no import was executed.** §15 stops
  before that, and this work did not approach it.
- **`sap_bench` was not touched.** No permission work reads or writes it.
- **No migration was added for §7.** `sap_auth.group_scope_grant` already existed
  (migration `0023`); head is unchanged at `0029`.
- **ESLint still does not run** in `frontend-react` (`npm run lint` →
  *"'eslint' is not recognized"*). Pre-existing, not introduced, and no dependency
  was added to paper over it.
- **Coverage is 90.85%, not a quality improvement over 93.27%.** The denominator
  moved with modules added. §14 still asks for this to be separated properly.
- The `sap_staging` `created_at` skip is unchanged and pre-existing.
