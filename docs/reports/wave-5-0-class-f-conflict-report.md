# Class F — Conflict Investigation Report

**Date:** 2026-12-04
**Decision 3:** all 25 conflicting fields stay **PENDING** until
resolved by evidence. Each was investigated individually.

A "conflict" here means: the same SAP technical field carries labels across
datasets that do not reconcile as an abbreviation, expansion or synonym.
Labels that merely truncate one another were filtered out first — an earlier
pass reported 212 conflicts, of which all but 25 were ALV truncations
or the field name itself being used as a header.

---

## 1. Conflict reasons

| Reason | Fields |
|---|---|
| Different labels, equivalent verified meaning | 17 |
| Different date semantics | 2 |
| Technical field identity ambiguity | 2 |
| Different document universes | 1 |
| Different identifier semantics | 1 |
| Different currency basis | 1 |
| Different quantity/unit basis | 1 |

**Resolvable internally: 19** · **Require hold or escalation: 6**

Decision 3: *"Ask the Extraction Team only for questions that cannot be
reliably resolved internally."* Of the 6 held fields, only
`ICO_AUGP` and `SYM_AUGP` need the Extraction Team — and they are already
Q20. The rest are internal reviews.

---

## 2. `EBELN` — resolved by measured evidence

Decision 3 asked specifically about the relationship between purchasing
document identifiers and purchase order identifiers, and directed that
`purchasing_document_number` be considered as the general concept.

**The evidence supports that.** `BSTYP` (purchasing document category) is
present as a **separate column**, so the document category is carried
independently of the identifier. Measured in `ME2N_6400` over all
1,198,981 rows:

| `BSTYP` value | Rows | SAP meaning |
|---|---|---|
| `F` | 1,173,726 | Purchase order |
| `L` | 25,255 | Scheduling agreement |

**25,255 rows are not purchase orders.** Naming `EBELN`
`purchase_order_number` would mislabel them. `BSART` (document type) carries
12+ distinct values (`ZG` 499,131, `ZUB` 480,489, `ZIN` 52,855, …),
confirming that type and category are modelled separately from the
identifier.

Label distribution across the 11 datasets:

| Label | Datasets |
|---|---|
| purchasing document | 6 — `CJI3_1885`, `FBL1N_6400`, `FBL3N_1885`, `KE5Z_6400`, `ME2K_6400`, `ME2N_6400` |
| purchasing doc | 1 — `KSB1_1885` |
| purchase order | 1 — `MB51_1885` |
| purch doc | 1 — `ME2J_1885` |

`MB51_1885` is the single dataset labelling it 'Purchase Order'. It has
**no purchasing-document category column** ('Stock Category' at position 93
is unrelated), so its narrower label cannot be verified as narrower in
content — it is an ALV label choice, not evidence of a distinct concept.

**Recommendation:** adopt **`purchasing_document_number`** as the general
canonical concept for `EBELN`. Do **not** create a separate
`purchase_order_number` concept unless a dataset is found whose `EBELN` is
verified to contain category `F` only. Creating both now would duplicate a
business concept without evidence, which Decision 3 forbids.

**Consequential correction:** `EBELP` was proposed in the Wave 5.0
catalogue as `purchase_order_item`. It is the item of the *purchasing
document*, so the batch-1 table now proposes
**`purchasing_document_item`**. Both names validate clean.

`EBELN` itself stays **PENDING** the owner's ruling on this recommendation.

---

## 3. Per-field investigation

| SAP field | Reason | Evidence and finding | Action | Also |
|---|---|---|---|---|
| `ANLN2` | Different labels, equivalent verified meaning | 'sno' is an ALV truncation of 'subnumber'. Asset subnumber in all 6 datasets. | Resolve internally - consolidate to one concept | — |
| `AUFPL` | Different labels, equivalent verified meaning | 'Opertn task list no'/'Plan no f oper'/'Routing number for operations' all name the routing number for operations. | Resolve internally - consolidate to one concept | — |
| `AWTYP` | Different labels, equivalent verified meaning | 'Ref transactn' is a truncation of 'Reference transact(ion)'. | Resolve internally - consolidate to one concept | — |
| `BEDNR` | Different labels, equivalent verified meaning | 'TrackingNo' is a truncation of 'Req tracking number'. | Resolve internally - consolidate to one concept | — |
| `BUZEI` | Different identifier semantics | 'Posting row' (KSB1/COEP) vs 'Line item' (FI). Needs confirmation that the CO posting row is the same line-item identity as the FI line item. | Internal review of CO vs FI line identity | — |
| `CESSION_KZ` | Different labels, equivalent verified meaning | 'AR pledg' truncates 'Accts rble pled.ind.'. ALSO always-empty (Class E). | Resolve internally - consolidate to one concept | Class E |
| `CPUDT` | Different date semantics | 'Created on' vs 'Entry date'. UNRESOLVED under Q23 - U_CPUDT coexists and the U_ prefix is proven unreliable. | HOLD - Q23 / insufficient label evidence | — |
| `CPUTM` | Different labels, equivalent verified meaning | 'Entered at' vs 'Time of entry' - same entry timestamp component. | Resolve internally - consolidate to one concept | — |
| `DTWS1` | Different labels, equivalent verified meaning | 'IK1' is an ALV code for 'Instruction 1'. | Resolve internally - consolidate to one concept | — |
| `EBELN` | Different document universes | RESOLVED BY EVIDENCE: BSTYP carries 2 categories in ME2N_6400 (F=1,173,726 purchase order, L=25,255 scheduling agreement). EBELN is the GENERAL purchasing document identifier. MB51_1885 has no category column, so its 'Purchase Order' label is unverifiable as narrower. | Resolve internally - use general concept | — |
| `ETEN2` | Different labels, equivalent verified meaning | 'SLNo' truncates 'Schedule line number'. | Resolve internally - consolidate to one concept | — |
| `EXLIN` | Different labels, equivalent verified meaning | 'ConfItemNo' truncates 'Configurable item number'. | Resolve internally - consolidate to one concept | Class E |
| `ICO_AUGP` | Technical field identity ambiguity | Q20 column AND always-empty in all 1,392,252 rows (full-file verified). PENDING. | HOLD - Q20, Extraction Team | Class E, Q20 |
| `MADAT` | Different date semantics | 'Date' (FBL3N) vs 'Last dunned' (FBL1N/FBL5N). FBL3N's bare 'Date' is uninformative. ALSO always-empty in FBL1N (Class E). | HOLD - Q23 / insufficient label evidence | Class E |
| `PEINH` | Different quantity/unit basis | 'Per' vs 'Price unit' - price unit denominator. Quantity/price basis must be stated explicitly, so confirm before naming. | HOLD - identify unit basis first | — |
| `PYAMT` | Different currency basis | 'Amt in payment currency' vs 'PC amount'. Both indicate a payment-currency amount, but the currency basis column must be identified before naming. | HOLD - identify currency basis column first | — |
| `RECNNR` | Different labels, equivalent verified meaning | 'Contr no' truncates 'Contract number'. | Resolve internally - consolidate to one concept | Class E |
| `SUBMI` | Different labels, equivalent verified meaning | 'Coll no' truncates 'Collective number'. | Resolve internally - consolidate to one concept | — |
| `SYM_AUGP` | Technical field identity ambiguity | Q20 column AND always-empty in all 1,392,252 rows (full-file verified). PENDING. | HOLD - Q20, Extraction Team | Class E, Q20 |
| `U_LZBKZ` | Different labels, equivalent verified meaning | 'CBnkIn' vs 'SCB indicator' - state central bank indicator. | Resolve internally - consolidate to one concept | — |
| `U_PERNR` | Different labels, equivalent verified meaning | 'Pers no' truncates 'Personnel number'. | Resolve internally - consolidate to one concept | — |
| `U_STBLG` | Different labels, equivalent verified meaning | 'Reversal' vs 'Reversed with' - reversal document reference. | Resolve internally - consolidate to one concept | — |
| `VETEN` | Different labels, equivalent verified meaning | 'SLNo' truncates 'Schedule line number'. | Resolve internally - consolidate to one concept | — |
| `VPROZ` | Different labels, equivalent verified meaning | 'Distribution' vs 'Percent' - distribution percentage. | Resolve internally - consolidate to one concept | — |
| `ZFBDT` | Different labels, equivalent verified meaning | 'Bline date' truncates 'Baseline payment dte'. | Resolve internally - consolidate to one concept | — |

---

## 4. Remaining confirmation questions

### Internal (no Extraction Team needed)

1. **`BUZEI`** — is the CO 'posting row' (KSB1_1885 / COEP) the same
   line-item identity as the FI 'line item' (FBL1N / FBL3N / FBL5N / MB51)?
   Affects line-item identity, so it must be settled before a composite
   primary key is chosen.
2. **`PEINH`** — confirm the price-unit denominator basis before naming;
   quantity and price basis must be explicit.
3. **`PYAMT`** — identify the currency basis column for the payment-currency
   amount before naming. An amount must never be named without its basis.
4. **`MADAT`** — FBL3N_1885 labels it bare 'Date'; FBL1N/FBL5N label it
   'Last Dunned'. Also always-empty in FBL1N_6400, so FBL1N gives no
   corroborating data.
5. **17 label-equivalence fields** — consolidate each to one concept after
   a grouped human review of the ALV truncations.

### Requires the Extraction Team

6. **`ICO_AUGP`, `SYM_AUGP`** — both empty in all 1,392,252 FBL1N_6400
   rows and both Q20 columns. Covered by the Q20 question set; no separate
   request needed.

### Held under an existing blocker

7. **`CPUDT`** — 'Created on' (CJI3_1885, KSB1_1885) vs 'Entry date'
   (KE5Z_6400). **Unresolved under Q23**, which asks whether `CPUDT` and
   `U_CPUDT` are the same field. The `U_` prefix is proven unreliable, so
   this cannot be settled by naming convention. Stays open.

---

## 5. What stays pending

All 23 fields remain `PENDING`. No business alias is activated for any of
them. `EBELN` carries a recommendation, not an approval.
