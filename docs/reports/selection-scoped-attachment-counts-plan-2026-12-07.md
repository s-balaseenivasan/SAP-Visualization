# Selection-scoped attachment counts — analysis before building

**Written 2026-12-07.** Owner-visible defect reported from production; the fix is a
backend query change plus a component change, both mine. This records what the code
already establishes, and the one thing that must be **measured** before anything is
built. Nothing here is a result — no query in this document has been run.

## 1. The defect, as the owner saw it

Production, FBL1N@1885, posting year 2019, filter **"With attachment · 286"** →
**empty grid**.

**Zero rows is the correct answer.** All 286 `FILE_AVAILABLE` documents were posted
between 2022-03-18 and 2024-03-25; none of the 1,065 rows in 2019 has one. (Measured
by peer session 1c, who reported it.)

So the archive is telling the truth and the screen is not. `286` sits next to an
empty grid, which does not merely look like a promise — it reads as a
**contradiction**, and the obvious conclusion for a user is that the filter is
broken.

## 2. Why the number is unscoped

`app/api/v1/retrieval_routes.py::_attachment_summary` is one aggregate:

```sql
SELECT attachment_state, evidence_basis, evidence_scope, count(*)
  FROM financial_accounting.document_attachment_state
 WHERE line_item_version_id = %(v)s
 GROUP BY 1, 2, 3
```

Scoped to the **published version** and nothing else. It never references the
request's date range, fiscal filter or column filters, so every count is per dataset
by construction. The function's docstring is already careful about the one scope it
does respect — it runs on the request's own cursor **after** the session scope, so
the counts are documents this user may see — which makes the missing selection scope
the more conspicuous gap.

`unit: "documents"` is also correct and must survive any change: attachments belong
to the accounting document, so a document with 40 line items counts **once**.

## 3. The cost hazard is already measured, and it is in this exact join

`_plan_for_attachment_filter` records a measurement from 2026-12-06 that applies
directly:

> Measured on FBL3N@1885 (126,874 line items), as `sap_app` under the 1885 scope:
> the planner estimates **ONE** outer row from `financial_accounting.line_item` —
> the row-security predicate
> `company_code = ANY(string_to_array(current_setting(...)))` **cannot be
> estimated** — so it chooses a nested loop and probes the evidence index 126,874
> times: **~800 ms**, against **149 ms** with a hash join over the same rows.
> Rewriting `EXISTS` as `IN (...)` produced the identical plan, so the shape of the
> predicate was not the cause; **the estimate is.**

The join is a four-column correlated key
(`line_item_version_id`, `company_code`, `accounting_document_number`,
`fiscal_year`). A selection-scoped count needs that same join, driven from the
user's filtered set.

**Therefore the naive implementation is known-bad before measuring**: four `EXISTS`
counts, one per state, each paying that cost, on every selection change. That is the
shape to avoid, not to benchmark.

## 4. The formulation to measure

One pass, not four — `GROUP BY` the state instead of counting each separately:

```sql
SELECT das.attachment_state, count(DISTINCT (das.company_code,
                                            das.accounting_document_number,
                                            das.fiscal_year))
  FROM financial_accounting.document_attachment_state das
  JOIN <selection> li
    ON das.line_item_version_id = li.dataset_version_id
   AND das.company_code          = li.company_code
   AND das.accounting_document_number = li.<document_column>
   AND das.fiscal_year           = li.fiscal_year
 GROUP BY 1
```

Two properties that matter:

- **`count(DISTINCT document key)`, never `count(*)`** — the join multiplies by line
  items, so `count(*)` would report line items while the API says `documents`. A
  document with 40 line items must still count once. This is the defect most likely
  to pass a casual review, because the number would look plausible and be wrong by a
  factor nobody can predict.
- **`<selection>` is the request's own predicate**, reusing the existing query
  builder rather than a second hand-written copy. Two self-consistent routes
  disagreeing is invisible to both — the measured lesson behind
  *"advertised and accepted need one rule"*.

`_plan_for_attachment_filter`'s `enable_nestloop=off` (transaction-local, already
proven and already applied when an attachment filter is in force) is the existing
remedy for the bad estimate, and would presumably need to extend to this count. That
is an assumption to test, not to assert.

## 5. What must be measured before building

| Question | Why it decides the design |
|---|---|
| Cost of the single `GROUP BY` on FBL3N@1885 (126,874 rows) and FBL1N@6400 (1,392,252) | If it approaches the 800 ms figure, a per-selection count is not shippable as a synchronous part of the request |
| Whether `enable_nestloop=off` is needed, and whether it helps here | The existing hint was measured for the *filter*, not for an aggregate; assuming it transfers is exactly the error this project keeps recording |
| Cost on the **unfiltered** path | Retrieval currently pays nothing for these counts beyond one small aggregate. Making every retrieval slower to fix a label would be a bad trade |
| Whether the count changes on every keystroke or only on execute | The menu opens against an already-executed selection, so it may need **no** extra round trip per change — this may be far cheaper than feared |

⚠ **Measurement must not be taken from a cold cache.** This project has already
recorded a cold-cache reading that faked a 77 s cost which was really 2.9 s. Warm the
cache, repeat, and report the distribution rather than one number.

## 6. Interim state — kept either way

Peer session 1c has added a line to the empty state saying the menu's counts are per
dataset, and made the "No records match" message sticky to the visible width (it
rendered at x=4,218px in an 8,300px table, off-screen; after a 3,000px sideways
scroll Chromium and WebKit left it at x=-2,144px while Firefox kept it in view —
fixed with
`.data-table tr.data-table__empty td { overflow: visible; position: static; }`, with
a geometry test that fails against the old build on all three browsers).

**Both are worth keeping even after the counts become selection-scoped.** A count
that states its own basis is honest in a way a bare number is not, and the empty
state still needs to be legible.

## 7. Status

**Not built. Not measured.** Blocked on `sap_provision_test` being quiet — a
concurrent backend run re-provisions the fixture and invalidates any reading taken
underneath it, which already cost 1c 17 phantom e2e failures today.
