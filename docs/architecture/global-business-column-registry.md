# Global Business Column Registry — Data Model and Architecture (Phase 1)

**Status:** **Phase 1 deliverable — approved architecture, schema created in disposable test
databases only.** No production database has been touched. `sap_bench` is unchanged and
`PROTECTED`.

Authorised by the owner's *"Approve Phases 1–4 with Final Architecture Decisions"* (2026-12-04).
Supersedes the single-table sketch in `column-matching-engine-plan.md` §5.1, for the reasons in
§1.

---

## 1. Why the proposed single-table design was rejected

§3 of the authorisation required inspecting the single-table design *before* creating schema. It
**fails all five stated requirements**:

| Requirement | Single table | Why it fails |
|---|---|---|
| A business concept defined **once**, referenced by all mappings | **FAIL** | keyed `(dataset_id, column_position)`, so the definition repeats per mapping. `Material` spans **11 datasets** → 11 copies. Divergence becomes invisible. Directly violates *"Do not duplicate business definitions across individual T-Codes."* |
| **Stable identifier independent of display label** | **FAIL** | there was no identity column; the *name* was the key, so a rename breaks every downstream reference |
| Approval **and version history** | **FAIL** | one row holds one status; overwriting destroys history |
| **Source schema versions** | **FAIL** | position-keyed mappings assume one immutable layout per dataset, so a changed layout would *silently reuse positional mappings* — explicitly forbidden |
| Multiple source mappings per concept | **FAIL** | expressible only by duplicating the definition |

**Decision: a normalised four-table model**, one *logical* registry across four *physical*
tables — permitted by *"One logical registry does not require one physical database table."*

---

## 2. Entity-relationship diagram

```
                    ┌──────────────────────────────────────────┐
                    │  business_column                         │   THE GLOBAL CONCEPT
                    │  ────────────────────────────────────────│   defined ONCE
                    │  business_column_id   uuid   PK   <──────┼── stable identity,
                    │  canonical_name       text   UK           │   independent of label
                    │  display_label        text                │
                    │  business_definition  text                │
                    │  semantic_domain      enum                │
                    │  native_data_type     text                │
                    │  identifier_semantics enum                │
                    │  currency_basis       enum                │
                    │  quantity_basis       enum                │
                    │  is_filterable        bool                │
                    │  is_sortable          bool                │
                    │  aggregation_policy   enum                │
                    │  sensitivity_class    enum                │
                    │  approval_status      enum                │
                    │  definition_version   int                 │
                    │  superseded_by        uuid  FK self       │
                    └───────────────┬──────────────────────────┘
                                    │ 1
                                    │
                                    │ N        referenced by VERIFIED mappings only
                    ┌───────────────┴──────────────────────────┐
                    │  source_column_mapping                   │   THE MAPPING
                    │  ────────────────────────────────────────│
                    │  mapping_id            uuid  PK          │
                    │  source_schema_version_id uuid FK ───────┼──┐
                    │  column_position       int               │  │
                    │  original_header       text              │  │  identity =
                    │  sap_field_name        text NULL         │  │  (schema version,
                    │  source_format         text              │  │   position)
                    │  business_column_id    uuid FK NULL      │  │
                    │  candidate_business_column_id uuid FK    │  │
                    │  matched_by_rule       char(1)           │  │
                    │  matching_evidence     jsonb             │  │
                    │  mapping_confidence    enum              │  │
                    │  mapping_status        enum              │  │
                    │  approval_reference    text NULL         │  │
                    │  mapping_version       int               │  │
                    │  UNIQUE (source_schema_version_id,       │  │
                    │          column_position)                │  │
                    └───────────────┬──────────────────────────┘  │
                                    │ 1                            │
                                    │ N                            │ N
                    ┌───────────────┴──────────────────────────┐  │
                    │  mapping_history                         │  │   APPEND-ONLY AUDIT
                    │  ────────────────────────────────────────│  │
                    │  history_id       bigint PK              │  │
                    │  mapping_id       uuid  FK               │  │
                    │  from_status / to_status  enum           │  │
                    │  business_column_id_before / _after      │  │
                    │  approval_reference  text                │  │
                    │  changed_by       text                   │  │
                    │  changed_at       timestamptz            │  │
                    │  (no UPDATE, no DELETE — trigger-enforced)│ │
                    └──────────────────────────────────────────┘  │
                                                                   │ 1
                    ┌──────────────────────────────────────────┐  │
                    │  source_schema_version              <────┼──┘   THE LAYOUT
                    │  ────────────────────────────────────────│
                    │  source_schema_version_id uuid PK        │
                    │  t_code            text                  │
                    │  dataset_id        text                  │
                    │  version_no        int                   │
                    │  header_convention enum                  │
                    │  column_count      int                   │
                    │  header_fingerprint text  (sha256)       │  a changed layout
                    │  source_file_path  text                  │  changes the fingerprint
                    │  extraction_run_id text                  │  => a NEW version row
                    │  first_seen_at     timestamptz           │
                    │  UNIQUE (t_code, dataset_id, version_no) │
                    │  UNIQUE (header_fingerprint)             │
                    └──────────────────────────────────────────┘
```

**Reading the key relationships**

- `business_column` **1 : N** `source_column_mapping` — one English business concept, many
  verified source fields. This is how `GJAHR` and `RYEAR` both resolve to `fiscal_year` **without
  duplicating the definition**.
- `source_schema_version` **1 : N** `source_column_mapping` — mappings belong to a *layout*, not
  to a dataset. A re-extraction with reordered columns produces a **new** version row, so old
  positional mappings are never silently reused.
- `source_column_mapping` **1 : N** `mapping_history` — append-only; every status transition is
  retained.

---

## 3. Ownership

| Table | Owner | Who may write | Who may read |
|---|---|---|---|
| `business_column` | `sap_migration` | approver role only | `sap_app`, `sap_reporting`, `sap_worker` |
| `source_schema_version` | `sap_migration` | `sap_worker` (discovery INSERT only) | all |
| `source_column_mapping` | `sap_migration` | `sap_worker` **except** `mapping_status`/`approval_reference`/`business_column_id` | all |
| `mapping_history` | `sap_migration` | trigger only (INSERT); **no** UPDATE/DELETE to anyone | all |

The registry lives in **`sap_config`**, alongside the existing configuration tables, because it is
configuration metadata and inherits that schema's established grants and RLS posture.

---

## 4. Q26 — selection configuration architecture (**APPROVED DIRECTION, implementation deferred**)

**Approved:** `tcode_selection_config` will reference **stable `business_column_id` values**, not
copies of canonical names.

```
  tcode_selection_config
      business_date_column_id      uuid  FK -> business_column(business_column_id)
      fiscal_year_column_id        uuid  FK -> business_column(business_column_id)
      posting_period_column_id     uuid  FK -> business_column(business_column_id)
```

The registry then resolves, per `(dataset, business_column_id)`:

| Resolved | From |
|---|---|
| approved canonical business name | `business_column.canonical_name` |
| dataset-specific **physical** column | `source_column_mapping` for that dataset's current schema version |
| display label | `business_column.display_label` |
| data type | `business_column.native_data_type` |
| selection capabilities | `is_filterable`, `is_sortable`, `aggregation_policy` |

**Explicitly honouring *"Do not simply replace every occurrence of `budat` with
`posting_date`"*:** the three config columns become **references**, so dataset-specific semantics
survive. FBL1N's business date and ME2N's business date point at **different**
`business_column_id` values — `posting_date` and `purchase_order_date` respectively — rather than
being flattened into one name. A blind textual substitution would have mislabelled every ME2N
record.

**Not authorised now, and not done:** the `tcode_selection_config` migration and query-builder
integration are **Phase 5**. No change has been made to that table or to
`app/selection/query_builder.py`.

---

## 5. Q27 — purchase order date (**NAMING DECISION APPROVED; SOURCE MAPPING SEPARATE**)

**Naming decision (approved, recorded independently of any source mapping):** the canonical
English business name for the purchase-order date concept is **`purchase_order_date`**.

**Source mapping of `ME2N.BEDAT` → `purchase_order_date`: `PENDING` verification.** Per the
owner's instruction to *"record the naming decision separately from source mapping approval"*,
these are two different records in two different tables:

| Record | Table | Status |
|---|---|---|
| the concept `purchase_order_date` exists and is named | `business_column` | **APPROVED** |
| `ME2N_6400` column *n* **is** `purchase_order_date` | `source_column_mapping` | **PENDING** |

Why the mapping stays pending: ME2N_6400's header is **label-only** (measured — no SAP technical
field name anywhere in its 83 columns). `bedat` is known from
`app/selection/registry.py`/`docs/selection-engine.md`, not from the extract header. That is
sufficient evidence to *name the concept*, not to certify which physical column carries it.

**Distinct date concepts retained — never merged:**

| Canonical name | Concept |
|---|---|
| `posting_date` | the date the document posts to the ledger; drives fiscal period and partitioning |
| `document_date` | the date on the document itself |
| `purchase_order_date` | the date the purchase order was raised |
| `entry_date` | when the record was entered into SAP |
| `clearing_date` | when the item was cleared (`NULL` = open item) |
| `net_due_date` | payment due date |
| `delivery_date` | scheduled/actual delivery |

Each is a separate `business_column` row. **They are not merged merely because all are dates.**
A reusable date-range selection component takes a `business_column_id` parameter, so one UI
component serves all seven without collapsing their semantics.

---

## 6. Structural naming enforcement (§6)

The owner is right that `CHECK (business_column_name <> sap_field_name)` is insufficient — it
only catches a name *identical* to its own SAP field, not `BUKRS` used as a name for a different
column. Enforcement is therefore split by what each layer can actually check:

### 6.1 Database constraints — single-row, context-free rules

| Rule | Mechanism |
|---|---|
| snake_case canonical identifiers | `CHECK (canonical_name ~ '^[a-z][a-z0-9_]*$')` |
| PostgreSQL identifier length | `CHECK (length(canonical_name) <= 63)` |
| **Case-normalised uniqueness** | `UNIQUE (lower(canonical_name))` — expression index, so `Posting_Date` cannot coexist with `posting_date` |
| US spelling | `CHECK (canonical_name !~ 'centre')` |
| no positional names | `CHECK (canonical_name !~ '_p[0-9]+$')` |
| approval needs a reference | `CHECK (mapping_status <> 'APPROVED' OR approval_reference IS NOT NULL)` |
| approved needs a concept | `CHECK (mapping_status <> 'APPROVED' OR business_column_id IS NOT NULL)` |
| confidence gate | `CHECK (mapping_status <> 'APPROVED' OR mapping_confidence IN ('verified','high'))` |
| source identity | `UNIQUE (source_schema_version_id, column_position)` |
| layout integrity | `UNIQUE (header_fingerprint)` |

### 6.2 Application validation — cross-table and contextual rules

In **one** module, `app/columns/validation.py`, so there are no competing validators:

| Rule | Why it cannot be a `CHECK` |
|---|---|
| **SAP technical-name rejection** | needs a blocklist of ~380 measured SAP field names; a subquery is not allowed in `CHECK` |
| **Reserved database identifiers** | needs the PostgreSQL keyword list |
| **Ambiguous/duplicate mappings** | needs to see sibling rows of the same schema version |
| **Semantic collision** | needs to compare across concepts |
| Lifecycle transition legality | needs the prior status |

**Reuse, not re-declaration:** `app/standards/naming.py` already owns `_SNAKE`,
`FORBIDDEN_COLUMN_PATTERNS` and `_pNNN` rejection. The registry validator **imports** them. One
standard, one validator.

---

## 7. Approval and security (§7)

The matching engine **proposes**; it cannot approve. Enforced at three levels, because an
application check alone is bypassable by anyone holding the role.

### 7.1 The default-privilege problem, found by inspection

Migration `0001` sets, for every `sap_config` table:

```sql
ALTER DEFAULT PRIVILEGES FOR ROLE sap_migration IN SCHEMA sap_config
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO sap_worker;
```

The matching service runs as **`sap_worker`**. So by default it would hold `UPDATE` on
`source_column_mapping` and could set `mapping_status='APPROVED'` directly — **exactly the bypass
§7 forbids** (*"An approval reference alone is insufficient if an unauthorized runtime role can
directly modify the mapping status"*).

**This is not hypothetical; it is the inherited default.** The migration must therefore explicitly:

1. `REVOKE UPDATE, DELETE ON source_column_mapping FROM sap_worker;`
2. `GRANT UPDATE (candidate_business_column_id, matching_evidence, mapping_confidence, matched_by_rule) ON source_column_mapping TO sap_worker;` — **column-level**, deliberately excluding `mapping_status`, `approval_reference` and `business_column_id`
3. create a distinct `sap_registry_approver` role holding the approval grant
4. `REVOKE INSERT, UPDATE, DELETE ON mapping_history FROM PUBLIC, sap_worker, sap_app, sap_reporting` — written only by trigger

### 7.2 Controlled state transitions

A trigger enforces the lifecycle; the application cannot route around it:

```
   (new) ──> PROVISIONAL ──> APPROVED ──> SUPERSEDED
         └─> PENDING ──────┘    │
         └─> REJECTED           └──> REJECTED   (never silently overwritten)
```

- `APPROVED` → any status requires a new `mapping_version` and writes `mapping_history`.
- `PENDING`/`REJECTED` can **never** be read as production-eligible — enforced by the view in §8.
- Every transition writes `mapping_history`; the trigger is the only writer.

---

## 8. Production eligibility (§8, §12)

A single view is the only production-eligible source, so "eligible" cannot be re-derived
inconsistently per module:

```sql
CREATE VIEW sap_config.v_production_column_mapping AS
SELECT m.*, b.canonical_name, b.display_label
FROM   sap_config.source_column_mapping m
JOIN   sap_config.business_column b USING (business_column_id)
WHERE  m.mapping_status = 'APPROVED'
  AND  b.approval_status = 'APPROVED';
```

`PENDING`, `PROVISIONAL` and `REJECTED` mappings are structurally absent. Q20/Q22/Q23 columns are
`PENDING`, so they cannot reach a production column, a report or an export.

**Report completeness (§8):** if a dataset's required field is unresolved, the dataset is marked
**BLOCKED** in the Phase 4 report rather than the field being silently omitted.

---

## 9. Performance posture (§14)

| Constraint | Compliance |
|---|---|
| registry is metadata, not a fact store | it holds **one row per source column** (2,312 instances measured), never per fact row |
| **no per-cell EAV** for SAP facts | facts stay in **native typed PostgreSQL columns**; the registry never stores a fact value |
| **no registry join per returned fact row** | mappings resolve **once**, before query execution — the query builder receives physical column names and emits ordinary typed SQL |
| version-aware caching | cache keyed by `(dataset_id, schema_version_id, max(definition_version))`; invalidated when an approved definition changes |
| existing architecture preserved | calendar-year partitioning, composite fiscal keys, keyset pagination, fail-closed RLS all unchanged |

---

## 10. What Phase 1 does not decide

| ID | Still open |
|---|---|
| **Q20** | which duplicate-labelled FBL1N column is which — Extraction Team |
| **Q22** | is `netdt` sourced from `FAEDT`, or derived? |
| **Q23** | is `CPUDT` the same field as `U_CPUDT`? |
| **R-46** | seven `Z*` transactions — **no `Z*` data exists under `Data/`** |
| **R-48** | fiscal semantics unprofiled for 6 of 8 datasets |
| **B9/B10** | concurrency and export benchmarks — **not run** |
| pip-audit | ✅ executed 2026-12-05: 42 packages, 0 vulnerabilities (`docs/reports/pip-audit-2026-12-05.md`) |

---

## Change log

| Date | Change |
|---|---|
| 2026-12-04 | Created as the Phase 1 deliverable. **Rejected the single-table design** against all five §3 requirements; adopted a normalised four-table model. Records the **Q26 approved direction** (stable IDs, implementation deferred to Phase 5) and the **Q27 naming decision** (`purchase_order_date`, source mapping held `PENDING`). Documents the **inherited `sap_worker` UPDATE default privilege** as the concrete §7 bypass requiring explicit REVOKE. |
