# Regression Test Catalogue

One row per defect that was found **by executing something**, with the test
that now prevents it. A defect without a test in this table is not
contained, whatever the fix notes say.

Measured gate at the latest run (2026-12-04): **969 passed, 1 skipped,
93.37% branch coverage**, ruff clean, mypy clean (40 source files), bandit
0 HIGH.

---

## 1. Wave 5.0 / Phase 5 defects

| Risk | Defect | How it was found | Test(s) | File |
|---|---|---|---|---|
| **R-67** | Authoritative column maps do not always describe the delivered extracts, and a map describes one extraction RUN: KSB1_6400's two runs carry the same 139 columns with only 57/139 in the same position; FBL1N_6400 vs FBL1N_1885 agree at 1/177. ⚠ *Corrected 2026-12-07:* the earlier example "KSB1_1885 agrees at 36/130 (27.7%)" does not reproduce. Re-measured per run, KSB1_1885 is POSITION_VERIFIED 132/132 and 130/130 | Measuring map-vs-header agreement per dataset instead of assuming it | `test_shifted_layout_is_not_position_verified`, `test_shifted_layout_still_resolves_by_unique_heading`, `test_positional_transfer_would_have_given_the_wrong_field` | `tests/unit/test_layout_validation.py` |
| **R-67** | ME2M_6400 (615 entries) has a map but no delivered extract (re-measured 2026-12-07). *Corrected:* ME2K_1885 (733) was listed here too, but now has its extract and agrees 733/733 | Joining map keys against the measured extract inventory | `test_map_without_extract_is_metadata_only`, `test_metadata_only_resolves_nothing` | `tests/unit/test_layout_validation.py` |
| **R-67** | A layout change could silently reuse old positional mappings | Reasoning about the fingerprint's purpose, then asserting it | `test_changed_header_changes_the_fingerprint`, `test_fingerprint_is_carried_into_the_verdict` | `tests/unit/test_layout_validation.py` |
| **R-68 A** | Header/field join corruption — field `KOKRS` paired with header `COEP-PAFBTR` | A `COEP-<FIELD>` header disagreeing with its own recorded field | `test_resolution_never_returns_a_field_from_another_position`, `test_map_entry_binds_heading_to_its_own_field`, `test_provenance_is_always_reported` | `tests/unit/test_layout_validation.py` |
| **R-68 B** | Reconciliation run against `wrshb` instead of `dmshb` | The sum not matching the protected reference | `test_running_against_wrshb_raises`, `test_the_refusal_names_the_mismatched_basis`, `test_every_bench_amount_field_except_the_reference_is_refused` | `tests/unit/test_reconciliation_spec.py` |
| **R-68 B** | An amount could be recorded without its currency basis | Writing the spec and finding the field was optional | `test_currency_field_is_required`, `test_amount_and_currency_must_differ` | `tests/unit/test_reconciliation_spec.py` |
| **R-68 B** | A single aggregate across 15 currencies would be meaningless | Measuring `WAERS` distinct values (15) vs `HWAER` (1) | `test_multiple_currencies_require_a_breakdown`, `test_rmb_and_cny_count_as_two_codes_before_normalisation` | `tests/unit/test_reconciliation_spec.py` |
| **new** | `SAP_TECHNICAL_FIELD_NAMES` is stored lowercase, so an `.upper()` comparison in the resolver matched **nothing** — a lowercase `bukrs` API filter would have bypassed the Q17 check | A test asserting the *refusal reason*, not just that it raised | `test_sap_technical_field_name_is_rejected_on_public_filter` (10 case variants) | `tests/unit/test_registry_resolution.py` |
| **new** | `mwskz` (a batch-1 field) was absent from the SAP-name blocklist | Auditing the blocklist against the batch-1 field list | `test_sap_technical_field_name_is_rejected_on_public_filter`, blocklist audit | `tests/unit/test_registry_resolution.py` |
| **new** | A currency basis column requested explicitly **and** pulled in implicitly appeared twice in the SELECT — a duplicated export header | Running the dedupe test in one column order | `test_basis_column_is_not_duplicated` (both orders), `test_repeated_request_for_one_column_is_deduped` | `tests/unit/test_query_builder.py` |
| **new** | A test asserted `... is None` as a bare expression, asserting nothing (ruff B015) | `ruff` on the new test file | fixed to `assert assert_amount_field_matches(...) is None` | `tests/unit/test_reconciliation_spec.py` |

## 2. Controls that must fail in both directions

A control tested in one direction only has been wrong before in this
project (R-59). These assert both.

| Control | Passes when | Fails when |
|---|---|---|
| Layout verdict licence | `POSITION_VERIFIED` permits positional transfer | the other three verdicts refuse it (`test_transfer_permissions_per_verdict`) |
| Mapping approval | `APPROVED` resolves | `PROVISIONAL` / `PENDING` / `REJECTED` refuse (`test_unapproved_mapping_is_refused`) |
| Exclusion vs pending | `MAPPING_EXCLUDED` is distinguishable | from `MAPPING_NOT_APPROVED` (`test_excluded_mapping_is_refused_distinctly`) |
| Dataset authorization | a mapped dataset resolves | a valid id for an **unmapped** dataset refuses (`test_valid_id_does_not_authorize_an_unmapped_dataset`) |
| Q17 name blocking | an English business name resolves | a SAP technical name refuses, any case (`test_a_business_name_that_is_not_a_sap_field_still_resolves`) |
| Report completeness | a satisfiable query is `is_complete` | a blocked column makes it incomplete **and** is listed in `omitted` (`test_approved_and_blocked_together_account_for_every_mapping`) |
| Fiscal gating | enabled datasets accept a fiscal range | gated datasets refuse (`test_fiscal_selection_is_gated_off_by_default`) |
| Reconciliation field | `dmshb` passes | `wrshb` and `amt_lc2` raise |
| Stale-worker takeover (§10.9) | a **lapsed** lease transfers ownership, token `1 → 2` | a **live** lease is refused — *"no stale claim to take over"*, token stays `1` (`test_9b_a_live_lease_is_never_stolen`) |
| Worker crash-path drift (§10) | the worker's in-transaction body matches `CopyLoader.load_batch` step for step | removing any step makes it fail — mutation-tested (`test_the_crash_path_performs_the_same_steps_in_order`) |

## 2B. §10 — process-level recovery

Driven by **real OS processes that are killed**, not by raised exceptions: an
exception unwinds the stack, runs `finally`, closes cursors and lets psycopg
terminate gracefully, so PostgreSQL rolls back politely. `sys.exit` has the
same defect. Suite: `backend/tests/integration/test_process_recovery_db.py`
(23 tests). Evidence: `docs/reports/process-recovery-evidence-2026-12-05.md`.

| § | Scenario | Measured final state |
|---|---|---|
| 10.1 | kill **before COPY** | claim survives; `fact_rows=0`, checkpoint `0` |
| 10.2 | kill **during COPY** | `fact_rows=0`; staging visible to another session: **0 rows** |
| 10.3 | kill **after COPY, before commit** | `fact_rows=0`, checkpoint `0` |
| 10.4 | kill **during quarantine persistence** | 20 rows, checkpoint 21 — ⚠ measured 2026-12-05 when **no quarantine table existed**. Storage now exists (`sap_config.import_quarantine_event`, 7,278 rows) and **committed evidence survives a kill** (§11 below); whether a **resumed** run's reconciliation still undercounts is **not re-measured** |
| 10.5 | kill **before checkpoint commit** | `fact_rows=0`, checkpoint `0` — proves the transfer and the checkpoint share one transaction |
| 10.6 | kill **after commit, before ack** | 20 rows, `state=LOADED`, **`acknowledged=false`** |
| 10.7 | **connection loss** | backend `idle in transaction`, then **gone** (measured both sides) |
| 10.8 | **restart** | resumes from the durable checkpoint, in logical records |
| 10.9 | **takeover** | token `1 → 2`, owner changes, run completes |
| 10.10 | **resume** | 21 accounted for, 20 loaded, acknowledged |

Resume correctness is asserted by **result equality** with an undisturbed run —
the ordered key list and per-currency totals — because a resume that skipped
record 7 and double-loaded record 11 would still count 20.

## 2C. §11 — complete fencing, re-verified

Suite: `backend/tests/integration/test_section_11_fencing_db.py` (18 tests).
Migration: `0030`. Evidence:
`docs/reports/section-11-fencing-evidence-2026-12-06.md`.

Mutation method matters here. With `0030`'s triggers merely **DISABLED**, the
41 existing recovery and fencing tests all **passed** — none detected the loss.
And the new suite's own `fencing_disabled()` `finally` block re-enabled them
mid-run, faking a 17-of-18 pass. The real result came from **DROPPING** them:
**4 of 5 refusal tests failed**.

| Protected write (owner §8) | Passes | Fails |
|---|---|---|
| Staging (`sap_staging.stg_*`, per-run) | correct token accepted | undeclared and wrong token refused (`23001`) |
| Target table + source provenance | correct token accepted | undeclared and wrong token refused |
| Quarantine persistence | correct token accepted | undeclared refused |
| Checkpoint | correct token accepted | undeclared refused — and this alone is **not** proof (§11) |
| Import counters | correct token accepted | undeclared refused |
| Reconciliation results | correct token accepted | undeclared refused |
| Lifecycle transition | an administrator's publish with **no token** succeeds | a stale worker **rebinding** a version to its run is refused |
| Publication request | same | same |
| Fencing token direction | a monotonic **increment** on a lapsed lease (takeover) | a **decrement** is refused outright |

| Control | Passes | Fails |
|---|---|---|
| In-flight takeover (§9) | takeover **succeeds** once the batch is gone | a takeover against an **open** batch **blocks**: `55P03` lock timeout — the race cannot interleave |
| Live lease | a lapsed lease transfers | a **live** lease is never stolen |
| Held batch killed | — | commits **0** rows (counted on a separate connection) |
| Committed quarantine evidence | survives a **killed** process, read on a separate connection | — |
| Durable counters | never exceed the rows that committed (an **inequality against committed fact**, per §7) | — |
| Mutation harness | the mutation disables the fence, and is restored **even when the body raises** | — |
| Blast radius | `0026`'s four triggers are **untouched** by the mutation | — |
| Suite hygiene | every fencing trigger is enabled after this suite (ordered last by name) | — |

⚠ **DELETE is not fenced.** Measured from `tgtype` on all ten triggers:
`INS=true, UPD=true, DEL=false`. Role privilege is the only control there
(`sap_worker` holds no DELETE on the claim table, `dataset_version` or
`dataset_version_history`).

## 2A. R-72 / R-73 — `LABEL_ONLY` extracts and cross-extract transfer

`tests/unit/test_layout_validation.py::TestLabelOnlyExtractWithDuplicateLabels`
(5 tests, synthetic fixtures carrying the measured shape).

| Guarantee | Test |
|---|---|
| Duplicate labels in a `LABEL_ONLY` layout are detected | `test_duplicate_labels_are_detected_in_a_label_only_layout` |
| A duplicated label **with** verified positions still resolves correctly — each column keeps its own field | `test_a_shared_label_cannot_resolve_to_a_single_field` |
| A duplicated label **without** verified positions returns `None`, never one of the two candidates | `test_shared_label_is_refused_when_only_label_transfer_is_allowed` |
| Cross-extract positional transfer within one T-Code is refused; labels may still be used | `test_cross_extract_transfer_of_the_same_tcode_is_refused` |
| Blank headers surface as an issue, never silently discarded | `test_blank_headers_are_reported_not_dropped` |

**The distinction the tests pin down:** duplicate labels are harmless when
the layout is `POSITION_VERIFIED` — position disambiguates them. They are
unresolvable only when positional verification is absent. FBL1N_6400 is the
second case, which is why Q20 existed.

**Verified against the real extracts (2026-12-05, read-only, no file
modified).** Offering the FBL1N_1885 layout as a map for the FBL1N_6400
extract, the validator independently measured:

| Measure | Result |
|---|---|
| FBL1N_6400 convention / columns | `LABEL_ONLY` / 177 |
| FBL1N_1885 convention / columns | `LABEL_AND_TECH` / 182 |
| Duplicate labels found in 6400 | `user_name` (24, 37) · `vendor` (28, 84) · `cleared_open_items_symbol` (29, 100) |
| Duplicate labels found in 1885 | none (technical names present) |
| Positions agreeing | **1 / 177** |
| Verdict | **`INCOMPATIBLE`** |
| All six Q20 positions resolve to | `(None, 'layout_incompatible')` |

The R-67 containment therefore holds on real data, not only on fixtures.

⚠ **Still true, and NOT contradicted by §2D — read the scope.** Every
figure above is about offering **FBL1N_1885's layout as a map for the
FBL1N_6400 extract**: that transfer agrees at **1 / 177** and stays
`INCOMPATIBLE`, so cross-extract positional transfer remains forbidden.

What changed on 2026-12-06 is a **different** map. FBL1N_6400's own
`Data/FBL1N_6400/Columns.xlsx` is `POSITION_VERIFIED` at **177 / 177**,
independently corroborated by the map's own `Lines filled` against
populations measured from the file (**177 / 177**, 0 disagreeing). So
the 6400 duplicates resolve from **its own** map — `vendor` →
`LIFNR`/`U_LIFNR`, `user_name` → `U_USNAM`/`U_SNAME`,
`cleared/open items symbol` → `ICO_AUGP`/`SYM_AUGP` — which is exactly
the first case this section describes, now reached legitimately. The
five **blank** headers at 162-166 are named too: the `ZZ*` custom
fields.

That is **identification, not semantics**: Q20 stays open and no
business alias is created. See
`docs/reports/fi-duplicate-label-resolution-2026-12-06.md`.

## 2D. `0036` — per-T-Code fact tables, protected by construction

`tests/integration/test_per_tcode_tables_db.py` (44 tests, real
PostgreSQL). The suite exists because the per-T-Code layout gives up the
protection a single table has for free: measured in
`docs/reports/single-vs-separate-table-comparison-2026-12-06.md`,
`CREATE TABLE AS` copies **no** RLS, no FORCE, no policies, no triggers
and no CHECKs, and all three probe tables came out
`relrowsecurity=false` — the exact condition that once served a
company-1885 record and its **777.00 INR** to a 6400-only user.

| Guarantee | Mutation that proves the test can fail | Tests failing |
|---|---|---|
| RLS is enabled **and forced** on all three tables | `ALTER TABLE … NO FORCE ROW LEVEL SECURITY` | **1** |
| The company/source policy really filters for a non-bypassing role | `DROP POLICY fbl1n_company_scope` | **2** |
| The fencing trigger is present, enabled, and refuses an undeclared or wrong token | `DISABLE TRIGGER trg_fence_fbl1n` | **3** |
| A foreign T-Code cannot be stored (this is what makes *"no link between T-Codes"* structural) | `DROP CONSTRAINT fbl1n_t_code_fixed` | **1** |
| One SAP field is never stored in two columns | re-add the split `withholding_tax_amnt` | **3** |

Scope enforcement is measured as `sap_app`, and the test **asserts
`rolbypassrls = false` before measuring** — otherwise it would pass
whether the policy worked or not:

| session scope | rows | companies |
|---|---|---|
| `6400` | 1 | `6400` |
| `1885` | 1 | `1885` |
| `6400,1885` | 2 | both |
| `9999` | **0** | — |
| `6400` + wrong source system | **0** | — |

Every refusal is attributable to the control under test: each probe row
is otherwise complete and valid, because *a refusal not attributable to
the control is not evidence for the control*.

**Two further guarantees, each a defect found by executing:**

| Guarantee | Why it is pinned |
|---|---|
| No column name carries a positional suffix (`_p27`) | An earlier draft named duplicates `vendor_p027`/`vendor_p083`. R-11 forbids it, and the project's own `validate_canonical_name` returned **44 violations** on 714 names my ad-hoc regex had passed |
| Both members of the `LIFNR`/`U_LIFNR` pair exist separately, and no bare `vendor` column does | A bare `vendor` would assert the equivalence **Q20 has not established** |

**What a passing run does NOT prove:** anything about loaded archive
data. `0036` creates the tables **empty**, and a test asserts they hold
no row the suite did not create.

## 2E. The `migration_checksum` rebuild — the guard still works

`0036` was applied, then corrected four times as the conformance suite
and the database exposed real defects, so its recorded hash went stale
and `test_every_recorded_checksum_matches_its_file` failed. On the
owner's instruction (2026-12-06) the **table** was dropped and rebuilt
from the final files by `0007`'s own
`CREATE TABLE IF NOT EXISTS` plus `env.py`'s recorder — **no row
altered or deleted**, the remedy CLAUDE.md records for `0030`.

A rebuilt table that could no longer catch an edit would be worse than
the stale row, so the guard was **mutation-tested, not assumed**: adding
**one comment line** to the applied revision `0032` made the test fail
immediately; a byte-for-byte restore (file and recorded sha256 both
`49b05647a7da2308…`) returned it to passing.

| Measure | Before | After |
|---|---|---|
| recorded rows | 36 | **36** |
| hashes matching their file | 35 | **36** |
| hashes stale | 1 (`0036`) | **0** |
| rows identical to the snapshot | — | **35** |
| rows added / removed | — | **0 / 0** |

**Standing rule this encodes:** a downgrade to the revision that owns a
table is NOT a safe way to re-run its DDL. Reaching `0007` would have
executed every `downgrade()` from `0035` down, against a database
holding **1,659,448 real archive rows** — *"disposable database is not
disposable data"*. The before-snapshot and the exact SQL are kept at
`docs/reports/checksum-table-before-rebuild-2026-12-06.txt` and
`docs/reports/rebuild_checksums-2026-12-06.sql`.

## 2F. `0037` — renaming six empty schemas, and the prefix defect it exposed

Owner instruction 2026-12-06: *"Database Schema name proper meaningful
name"*. Six SAP module codes renamed to English business names
(`sap_co`→`controlling`, `sap_mm`→`materials_management`,
`sap_aa`→`asset_accounting`, `sap_pca`→`profit_center_accounting`,
`sap_ps`→`project_system`, `sap_qm`→`quality_management`). All six held
**0 objects**, measured in both databases. `sap_fi` is deferred: 267
references and the published fact table.

**The rename exposed a live security defect.**
`app/db/migration_safety.py` selected schemas by `nspname LIKE 'sap\_%'`
in **five** queries — the inventory, insecure views, partitions with
direct grants, runtime-owned relations and `SECURITY DEFINER` functions.
After a rename that pattern stops matching, so `verify` would have
reported **PASS while inspecting none of the six**. Same class as the
cluster-wide `REVOKE` defect already catalogued: *a name pattern is not a
membership test* — it failed there by matching too much, here by
matching too little.

| Mutation | Must fail |
|---|---|
| Create one table in `sap_co`, then `upgrade head` | the migration **refuses** with `restrict_violation` and head stays `0036` — the "it was empty" justification is checked, not trusted |
| Restore `LIKE 'sap\_%'` in `migration_safety.py` | `verify --db sap_drift_test` drops from **13** errors back to 8; the five checks silently skip six schemas |
| Rewrite `test_exactly_the_expected_schemas_exist` to filter `nspname IN (<expected>)` | the *unexpected* half of the equality can never fire — an unplanned schema becomes undetectable |
| Omit the re-declared default privileges | new tables in a renamed schema get no grants for `sap_app`/`sap_reporting`/`sap_worker` |

⚠ **The drift fixture now reports 13 errors, not 8. That is the fix
working**, not a regression: `verify` detects drift in schemas it used to
skip. Do not "restore" the lower number.

⚠ `downgrade 0036` then `upgrade head` was executed, not assumed — the
rename is reversible in both directions.

Evidence: `docs/reports/schema-rename-0037-evidence-2026-12-06.md`.

## 3. Standing rules these tests encode

- **Never `pytest.raises(Exception)`** — assert the specific type. `ruff`'s
  `B017` enforces it; one use remains, for `FrozenInstanceError`, whose
  concrete type varies by Python version and is annotated as such.
- **Assert the refusal reason, not just that it raised.** The lowercase
  blocklist defect was invisible to a test that only checked for an
  exception — the wrong refusal was being returned.
- **Test both orders of an order-dependent operation.** The duplicate
  column defect only appeared in one ordering.
- **Zero affected rows is not proof a row-level control works.** A trigger
  on an empty table never fires; test with rows present.
- **Read the delivered file's own header first.** The deliverable is the
  authority on itself; a mapping file is a *claim about* it. Measured:
  `FBL1N_1885/work/columns.tsv` describes 177 columns, its deliverable has
  182 — transferring those positions produced
  `LIFNR pos 148 -> 'Unique Identifier (ZZUUID)'` before it was caught.
- **Compare column counts before anything else.** It is the cheapest
  falsification and it caught both cross-extract traps.
- **Resolve across files by label or technical name, never by position.**
  Positional agreement between the two FBL1N extracts is **1 of 177**.
- **Corroborate a code column against the thing it describes.** `SYM_AUGP`
  (`E`/`U`) was settled by checking it against `AUGBL` (clearing document
  present/absent) with **0 exceptions** — not against its own label.
- **A `# type: ignore` is a review flag** — one was hiding a crash.
- **An exception is not a crash, and `sys.exit` is not either.** Both unwind
  the stack and close the connection gracefully. Kill a real process.
- **Never assert business-key uniqueness.** It failed on a clean run: the
  fixture carries two deliberate `SAME_KEY_OTHER_VALUES` pairs (18 distinct
  keys among 20 rows), and migration `0021` removed that constraint on purpose.
- **A test that observes an external effect must confirm the effect exists
  first.** The connection-loss test held before `psycopg.connect`, so nothing
  was observable and the test could not demonstrate loss either way.
- **A test matching a function's whole source can match its import block.**
  The crash-path drift check reported `transfer` first because `transfer_sql`
  is *named* in a local import before the body runs.
- **`mypy app` does not check `tests/`.** A Protocol mismatch survived several
  waves because only the integration suite wired the two sides together.
- **Coverage does not follow subprocesses.** A module executed 18 times
  reported 13%. Add in-process tests; never exclude the module.
- **A self-cleaning fixture undoes an external mutation.** Disabling a
  trigger from outside the suite was reversed by the suite's own `finally`,
  producing a reassuring pass. Mutate by **removing** the control, and prove
  the harness itself.
- **A blocked race is a stronger result than a refused write.** The takeover
  test could not reproduce the race; `lock_timeout` showed why (`55P03`), and
  the stronger property was asserted instead of weakening the test.
- **A bound must exclude its own limit.** An inclusive `MAX_PLAUSIBLE_YEAR =
  2100` let the single typing slip that landed exactly on it load as a valid
  business date. The gap surfaced only because 76 source defects produced 75
  updates. Pin **both** directions: the bad value is excluded *and* the
  legitimate range is still admitted.
- **Assert "this module uses the shared constant" against code with comments
  stripped.** The first version of that test failed on its own comment, which
  mentioned the value it was forbidding.
- **Two plausible repair rules with no in-row discriminator means no repair.**
  Encode the rejected outcome as a CHECK constraint
  (`line_item_inferred_date_not_after_posting`) so the reason the repair was
  refused is enforced, not just documented.
- **Scope a count to its database as well as to its run.** A recorded
  quarantine-evidence figure was the *test* database's; production held 0.
- **A declaration-only migration is impossible here.**
  `test_no_checksum_row_was_removed` asserts `checksum_rows == revision_files`,
  so a successor carrying another revision's declarations must be applied,
  recorded, and do genuine work of its own.

- **`planned` work is catalogued, never written as a passing test.**

## 4. Not yet executed

| Item | State |
|---|---|
| `pip-audit` dependency CVE scan | ✅ **ran 2026-12-05**: 42 packages (14 declared, 28 transitive), 0 known vulnerabilities (`docs/reports/pip-audit-2026-12-05.md`). Declared Python dependencies only; re-run rather than cite |
| Remote CI (GitHub Actions) | **never executed remotely** — no claim may be made |
| B9 / B10 concurrency and export benchmarks | not run; final sizing blocked |
| Full-file value-class pass for 40 of the 80 Class E fields | not run; those remain ineligible for permanent exclusion |
