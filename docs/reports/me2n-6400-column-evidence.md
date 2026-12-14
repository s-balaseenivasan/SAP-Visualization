# ME2N_6400 — Column Evidence Record (Q27 source mapping)

**Date:** 2026-12-05 · **Process:** `docs/architecture/standards.md`
§ *Column verification*. Read-only; no source file modified.

Produced in response to the owner's §9 instruction: *"Do not mark ME2N
date semantics resolved solely because the configuration uses an English
registry ID. Retain Q27 where business semantics remain unresolved."*

That caution was warranted. A4 converted the selection configuration from
`business_date_field="bedat"` to `business_date_column_id=PURCHASE_ORDER_DATE`,
which removed an SAP technical name from the configuration. **It proved
nothing about which physical column that concept binds to.** This record
establishes the source mapping by file evidence, and explains why the
*semantics* are still PENDING.

---

## 1. Files consulted

| File | Content | Contribution |
|---|---|---|
| `Data/ME2N_6400/ME2N_6400_2009-07-01_2024-03-31.csv` | 1,198,981 rows × **83 columns** | the delivered population |
| `Data/ME2N_6400/Columns.xlsx` (sheet `Columns`) | 83 map entries: `#`, `Heading`, `SAP field`, `Template column`, `Lines filled`, `Lines empty` | the technical names |
| `Data/KE5Z_6400/.../work/columns.tsv` | KE5Z column map | independent `DOCNR` evidence (§4) |
| `Data/KE5Z_1885/.../all_lines.csv` | 97 columns | a delivered `Document Number` column at position 12 |

---

## 2. Layout verification — `POSITION_VERIFIED`

Computed through `app/columns/layout_validation.py`:

| Measure | Result |
|---|---|
| Delivered columns | **83** |
| Map entries | **83** |
| Positions agreeing | **83 / 83** |
| Header convention | **`LABEL_ONLY`** (0 headers carry an inline technical name) |
| **Verdict** | **`POSITION_VERIFIED`** |
| Positional transfer licensed | **yes** |
| Issues | `DUPLICATE_HEADERS` |

**This is the opposite of FBL1N_6400**, whose map against a cross-company
extract agreed at 1/177 (`INCOMPATIBLE`). Here the map genuinely describes
the deliverable, so positional resolution is sound. The contrast is the
reason the verification procedure requires computing the verdict rather
than assuming either outcome.

### 2.1 ME2N has 14 duplicate-label groups — far more than FBL1N's 3

`release_indicator` (1, 43) · `item` (4, 32) ·
`po_history_release_documentation` (8, 41) · **`document_date` (9, 30)** ·
`material` (12, 33) · `item_category` (16, 44, **45**) ·
`order_quantity` (20, 34) · `quantity_in_sku` (22, 47) ·
`stockkeeping_unit` (23, 48) · `currency` (25, 40) ·
`still_to_be_invoiced_qty` (26, 36) · `still_to_be_invoiced_val` (27, 38) ·
`still_to_be_delivered_qty` (28, 35) ·
`still_to_be_delivered_value` (29, 37)

Note `item_category` appears **three** times. None of these is a Q20-style
blocker *here*, because verified position disambiguates them — which is
precisely the distinction pinned by
`test_a_shared_label_cannot_resolve_to_a_single_field`: duplicate labels
are harmless under `POSITION_VERIFIED` and unresolvable without it.

---

## 3. The two `Document Date` columns

| # | Position | Label | SAP field | Template column | Lines filled |
|---|---|---|---|---|---|
| 1 | **9** | `Document Date` | **`BLDAT`** | yes | 1,198,981 |
| 2 | **30** | `Document Date` | **`BEDAT`** | *(blank)* | 1,198,981 |

Both resolve `authoritative_position_verified`.

### 3.1 Measured over the complete population

| Measure | Position 9 (`BLDAT`) | Position 30 (`BEDAT`) |
|---|---|---|
| Rows | 1,198,981 | 1,198,981 |
| Empty | **0** | **0** |
| Both populated and **EQUAL** | **1,198,981** | |
| Both populated and differing | **0** | |

**`BLDAT` and `BEDAT` are equal in every one of 1,198,981 rows.**

---

## 4. Why Q27 stays PENDING despite complete equality

This is the `LIFNR`/`U_LIFNR` pattern again, and the same rule applies:
**complete value equality does not prove semantic equivalence.**

In SAP these are distinct fields — `BLDAT` is the document date and
`BEDAT` the purchasing document date. They coincide in this population
because purchase orders were created on their document date. A dataset
where a PO was back-dated or entered later would separate them, and that
possibility is not excluded by 1.2 M agreeing rows.

So:

| Aspect of Q27 | State |
|---|---|
| Canonical **name** `purchase_order_date` | **APPROVED** (owner) |
| **Source mapping** to a physical column | **RESOLVED BY EVIDENCE: position 30 = `BEDAT`**, `POSITION_VERIFIED` |
| **Business semantics** — is `BEDAT` the purchase-order date for *this* archive, and is it distinct from `BLDAT` here? | **PENDING** |

**Consequence held in place:** `purchase_order_date` exists as a registry
concept but **no real ME2N column is bound to it**, and it must never
collapse into `document_date`. Enforced by
`TestQ27PurchaseOrderDateStaysUnbound`.

---

## 5. Correction to the registry seed — `document_number` was unsafe

Reviewing the 21 seed concepts under §9 found a defect **I introduced**.

The seed had one concept `document_number` with
`EXPECTED_SAP_FIELDS = ("BELNR", "DOCNR")`. That is wrong, and the
project's own analysis already said so:

> `Document Number` | `BELNR` (FI), `DOCNR` (EC-PCA) | different document
> universes and number ranges; **one `document_number` alias would imply
> they are joinable**
> — `docs/architecture/column-matching-engine-plan.md` §2.1

Verified from the files rather than taken on trust:

* `Data/KE5Z_6400/.../work/columns.tsv` line 11: `10 | DOCNR | Document Number`
* The delivered `KE5Z_1885` CSV carries `Document Number` at position 12.
* FBL1N_6400 labels `BELNR` `Document Number` at position 2.

So three delivered artefacts use one label for two document universes.

**Corrected:**

| Concept id | Canonical name | SAP field |
|---|---|---|
| 1006 | `accounting_document_number` | `BELNR` only |
| 1021 | `profit_center_document_number` | `DOCNR` only |

The bare name `document_number` is now **forbidden** by
`test_no_bare_document_number_concept_exists`, and
`test_each_document_concept_names_exactly_one_sap_field` prevents either
from quietly re-absorbing the other.

`fiscal_year` legitimately spans `GJAHR` and `RYEAR` because that
equivalence *is* verified — the difference is evidence, not convenience.

---

## 6. Standing rule this reinforces

**An English registry ID in a configuration proves only that the
configuration stops naming SAP fields. It proves nothing about the
mapping underneath.** A4 was a structural change; source mappings still
require layout-verified evidence and owner approval, per dataset.
