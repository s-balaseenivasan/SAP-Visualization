# UI Reference Review

**Source** `UI Refer/` — 4 mockups + 1 requirements spreadsheet
**Reviewed** 2026-12-04
**Status** Reviewed against the brief, the measured data, and the Phase 0 benchmarks

---

## 1. What was supplied

| File | Screen |
|---|---|
| `Vayona Energy Sustainable Login Interface.png` | Login |
| `Vayona Energy SAP Command Center.png` | Landing / SAP Logon-style home |
| `VAYONA Energy SAP Input Display Interface.png` | Selection screen (MM03) |
| `Expanded Material Input Results Table.png` | Results grid (MM03) |
| `SAP Visualization Report.xlsx` | T-Code requirements tracker — see `tcode-requirements.md` |

Brand identity is now established: **Vayona Energy** — navy `#0A1F5C`-family wordmark with a
blue→green gradient "O", tagline *Clean Energy · Renewables · Sustainability*, wind-energy
imagery, navy sidebar with blue→green gradient accents.

---

## 2. The headline issue: the mockups depict a *live* SAP system

Every one of the four mockups shows a connected, transactional SAP environment:

| Evidence | Where |
|---|---|
| "**Connected to SAP**" status with green dot | Command Center |
| "System: **PRD – Production**", "Client: 100 – Vayona Energy" | Command Center |
| "**VAYONA-PRD · Client 900**" | Selection screen, Results |
| "Run **any** SAP transaction directly" | Command Center |
| "Display material master data **from the SAP system**" | Selection screen |
| Status bar `PRD │ 900 │ VAY_ENG_01 │ INS` | Selection screen |
| **Write transactions** as primary quick actions | Command Center |
| Workflow counters: Approvals 12, Worklist 28, Pending Tasks 16, Exceptions 3 | Command Center |

The featured transactions are **create/change**, not display:

| T-Code | Function | Type |
|---|---|---|
| MM01 | Create Material | **Write** |
| MM02 | Change Material | **Write** |
| ME21N | Create Purchase Order | **Write** |
| FB60 | Enter Vendor Invoice | **Write** |
| MDG | Master Data Governance | **Write** |
| MM03, XD03, MD04 | Display | Read |

The brief states the opposite, three times:

> *"…without requiring connectivity to the original SAP system."*
> *"This is a **read-only** historical data application, **not a replacement SAP ERP system**."*
> *"Historical transaction data must be read-only for normal users."*

And the measured data agrees with the brief, not the mockups: **none of MM01, MM02, MM03, ME21N,
FB60, XD03, MD04 or MDG exists in the 143.6 GB of extracted data.** The archive contains only
display/report transactions — FBL1N, FBL3N, FBL5N, KE5Z, KSB1, CJI3, MB51, ME2N/M/K/J, QM03 —
and the requirements spreadsheet confirms that same read-only set.

**This is a decision for the user, not an error to silently correct** (recorded as **Q13**).
Three readings are possible:

| Reading | Implication |
|---|---|
| **A — Mockups are illustrative only** (most likely) | MM01/MM03 were placeholder examples; the real T-Codes are the archived ones. *Visual design is adopted; the live-SAP framing is dropped.* |
| **B — A live-SAP companion is genuinely wanted** | Massive scope change: SAP connectivity, write transactions, workflow, authorisation against SAP itself. Not costed, not in the brief, not supported by the data. |
| **C — Two products sharing a design system** | Archive platform now; live SAP portal later. Design system is built to serve both. |

**✅ CONFIRMED BY THE USER: reading A — illustrative only.** The platform is the read-only
historical archive described in the brief. Keep the visual language and the SAP GUI interaction
patterns; remove the "Connected to SAP / PRD / Run any transaction" framing; replace the
write-transaction examples (MM01, MM02, ME21N, FB60, MDG) with the real archived T-Codes; replace
the Approvals / Worklist / Pending Tasks counters with archive-relevant tiles (Data Coverage,
Recent Transactions, Saved Variants). **No change to architecture, benchmarks or the data model.
R-43 closed.**

### 2.1 Related: SAP trademark usage

The SAP logo appears in four places, plus the wording "Enterprise SAP Access" and "SAP Logon 900".
Using SAP's marks in a third-party application carries trademark exposure, and "SAP Logon" is a
product name. Not my call to make, but it should go past whoever owns brand/legal risk before
launch. Recorded as **R-45**. A neutral framing ("Vayona Historical Data Access", with the T-Code
convention retained) achieves the same user familiarity without the exposure.

---

## 3. What the mockups get right — adopt these

The SAP GUI fidelity is genuinely good and maps directly onto the brief's Stage 5/6 requirements:

| Mockup element | Brief requirement | Verdict |
|---|---|---|
| T-Code command field with history dropdown | §19 "T-Code command input" | ✅ Adopt |
| **SAP Easy Access menu tree** (Logistics ▸ MM ▸ Material Master ▸ Display) | §19 "Available SAP modules" | ✅ Adopt |
| **Execute (F8) / Back (F3) / Exit (Shift+F3) / Cancel (F12)** | §17 keyboard shortcuts | ✅ Adopt — exactly as specified |
| **Variant** dropdown | §17 "Saved selection variants" | ✅ Adopt |
| **From / To range pairs** | §17 "From and To ranges" | ✅ Adopt |
| **F4 search-help magnifiers** on every key field | §17 "Search help dialogs" | ✅ Adopt |
| **Wildcard** input (`WTG-*`) | §17 "Wildcard matching" | ✅ Adopt |
| Collapsible **"Additional Selection"** with checkboxes | §17 include/exclude | ✅ Adopt |
| SAP status bar `PRD │ 900 │ user │ INS` | §18 "Clear transaction context" | ✅ Adopt (re-labelled per §2) |
| System / Client context selector | §19 "Source system selection" | ✅ Adopt — maps to source-system + company-code context |
| Favorites, Recent T-Codes, "Manage Favorites" | §19 | ✅ Adopt |
| Collapsible Selection Criteria on the results screen | §19 | ✅ Adopt |
| Breadcrumb `SAP Easy Access / MM03 – Display Material` | §18 navigation | ✅ Adopt |
| Transaction header band with title + description | §19 | ✅ Adopt |
| Sortable columns, row selection, hyperlink drill-down | §19 output grid | ✅ Adopt |
| Excel / download / print / layout / settings toolbar | §19, §28 | ✅ Adopt |
| Language selector | *Not in brief* | ⚠ New requirement — see §5 |

---

## 4. Where the mockups will not survive contact with the real data

The results grid was mocked with **128 records across 8 columns**. The real datasets are
**122 million records across 69–615 columns**. Six changes are required.

### 4.1 Pagination — offset paging must go

The mockup shows `Page 1 of 13 │ ‹ 1 2 3 … 13 › │ Rows per page: 10`.

At real scale that becomes "Page 1 of **882,304**" for CJI3, or **8,172,343** pages for KE5Z. And
I measured the cost directly (`benchmark-results.md` §6.1):

| Method | Warm |
|---|---:|
| `OFFSET 20000 LIMIT 100` | 21.2 ms |
| Keyset / cursor | **0.60 ms** |

**35× slower, and OFFSET degrades linearly with depth** while keyset stays flat. ADR-016 forbids
deep OFFSET paging.

**Required change:** infinite-scroll / virtualised scrolling over a cursor, with
First / Previous / Next / Last and "jump to key" (e.g. jump to document number) instead of
"jump to page N". Display "Showing 1–100 of 1,392,252" rather than page counts.

### 4.2 Rows per page: 10 → virtualised

Ten rows in a full-height enterprise grid wastes the screen, and the brief is explicit: *"The data
table must occupy the maximum available screen area… Avoid unnecessary dashboard cards or empty
whitespace."* Replace with row virtualisation filling the viewport (typically 40–80 visible rows).

### 4.3 Column handling — the biggest gap

The mockup shows 8 columns with no horizontal scroll, no pinning, no visibility manager. Reality:

| Dataset | Columns |
|---|---:|
| ME2M_6400 | **615** |
| MB51_1885 | 217 |
| FBL1N_1885 | 182 |
| FBL1N_6400 | 177 |
| KE5Z_6400 | 98 |

**Required:** column virtualisation, column chooser, pinned leading key columns, horizontal
scroll, saved layouts. Confirmed feasible — B6 measured 615 typed columns at 24 kB TOAST.

### 4.4 No totals row — and totals are not optional

The brief requires subtotals and grand totals over the **complete authorised filtered dataset,
not the loaded page**. The mockup has neither.

This is also where the currency findings bite. FBL1N_6400 carries **15 document currencies** and
up to **7 amount/currency pairs per row**. A single "Total" column would be meaningless.

**Required:** per-currency subtotal rows, keyed by `(amount column, currency)`, computed
server-side over the full filtered set. Measured cost: **5.0 ms** for a filtered per-currency
total (`benchmark-results.md` §6.2) — affordable on every execution.

### 4.5 No attachment indicator — **confirmed in scope**

The brief requires attachment indicators in the grid. The data has **718,771 attachment documents**
with five distinct states (delivered / linked-not-fetched / exists-but-not-delivered / no-link /
not-checked) — of which only **365 files were actually delivered**.

**Confirmed in scope by the user.** An attachment status column must distinguish "no attachment"
from "attachment exists in SAP but was not delivered" — rendering the latter as blank would be
misleading. Five-state indicator per ADR-008.

### 4.6 Status pills assume a vocabulary we do not have

The mockup shows uniform green "Active" pills. Our equivalent is open/cleared status, which is
**SAP ALV icon markup** (`@5B\QCleared@`) in 100% of FBL1N_1885 rows, and blank-but-cleared in
FBL1N_6400. Status must be derived and validated against reconciliation, never assumed.

---

## 5. Login screen — one security decision

The mockup offers **both** local email/username + password (with Remember me, Forgot password,
show/hide toggle) **and** "Continue with Microsoft Entra ID (SSO)".

The brief specifies Entra ID SSO only. Supporting local credentials adds password storage and
hashing, reset flows, lockout and throttling, password policy, and MFA — a materially larger
attack surface for an application holding confidential financial data, and it bypasses the
organisation's central identity controls.

**Recommendation: Entra ID SSO only** (recorded as **Q14**). If local accounts are genuinely
needed — for external auditors without tenant accounts, say — scope them as a narrow, explicitly
justified exception with MFA enforced, rather than as a co-equal path.

Also noted: a **language selector** appears top-right. Internationalisation is not in the brief
and has wide implications (translated T-Code metadata, column labels, date/number formatting per
locale, export encoding). Recorded as **Q15** — needed, or decorative?

---

## 6. Internal inconsistencies in the mockups

Minor, but they need settling before build:

| # | Inconsistency |
|---|---|
| 1 | SAP client is **100** in the Command Center, **900** in the other two screens |
| 2 | User role is "**Super User**" in one screen, "**SAP User**" in another |
| 3 | Command Center nav (Home / SAP Logon / T-Code Launcher / Favorites / Recent / Worklists / Approvals / Reports / Master Data / Administration) does not match the Selection-screen nav (SAP Easy Access / Favorites / SAP Menu tree) |
| 4 | The Results mockup has visible text-rendering artefacts (`AVOAN-APD`, `SESSMN EKRRGT`) — AI-generation noise, not design intent |
| 5 | Results banner shows business context ("Tata Renewables … 20± MW, 558 Wind Turbines") not present elsewhere |

---

## 7. Proposed screen inventory, reconciled

| Screen | Base | Changes from mockup |
|---|---|---|
| **Login** | Adopt as-is visually | Entra ID SSO only (pending Q14); confirm language selector (Q15) |
| **Landing** | Adopt layout | Replace live-SAP framing; real T-Codes in Quick Access; replace Approvals/Worklists/Tasks with **Data Coverage**, **Recent Transactions**, **Saved Variants**; System Context becomes source-system + company-code scope |
| **Selection screen** | **Adopt almost unchanged** | Add multi-value "multiple selection" dialog (include/exclude lists + ranges) per §17; show data-coverage note for the chosen T-Code |
| **Results grid** | Substantial rework | Cursor pagination, row+column virtualisation, column chooser/pinning, per-currency totals, attachment indicator, full-height layout |
| **Document detail** | Not mocked | New — header, line items, original SAP fields, attachments, lineage |
| **Attachment viewer** | Not mocked | New — PDF/MSG preview, five-state status |
| **Admin portal** | Not mocked | New — per brief §19 |

Four of seven required screens are not yet designed.

---

## 8. Impact on Phase 0 conclusions

| Area | Impact |
|---|---|
| Architecture (Option A) | **None.** Nothing here changes the data or query model. |
| Benchmarks | **None.** B1–B8 stand. |
| Phase 7 scope | **Increased** — 4 screens undesigned; grid needs substantial rework from the mockup |
| ADR-005 (TanStack) | **Reinforced.** 615-column virtualisation, column chooser and keyset pagination are all custom work regardless of library; the mockup's grid is not a drop-in |
| ADR-016 (keyset pagination) | **Reinforced** — mockup's offset paging would fail at scale |
| Wave 0.3 (business requirements) | **Now completable** — the spreadsheet supplies the selection-screen specs (`tcode-requirements.md`) |
| Q7 (future T-Codes) | **Answered concretely** — 13 further T-Codes named, 7 of them custom `Z*` |

---

## 9. Decisions required

| # | Question | Status |
|---|---|---|
| ~~Q13~~ | Live-SAP elements illustrative or in scope? | ✅ **ANSWERED — illustrative only.** Build the read-only archive. Visual design and SAP GUI patterns adopted; "Connected to SAP"/PRD framing and write transactions removed; real archived T-Codes substituted. **R-43 closed.** |
| ~~Q14~~ | Entra ID SSO only, or also local credentials? | ✅ **ANSWERED — both paths, co-equal.** See §10. |
| ~~Q15~~ | Is the language selector a real i18n requirement? | ✅ **ANSWERED — out of scope.** Single language (English). **Remove the selector** from the login screen rather than ship a non-functional control |
| **Q16** | SAP logo and "SAP Logon" wording — cleared by brand/legal? | Open — default: neutral Vayona branding, retain T-Code conventions |
| **Q17** | Correct SAP client — 100 or 900? | Open — confirm before the source-system registry is seeded |

---

## 10. Authentication: both paths confirmed (Q14 answered)

**Decision: local username/password AND Microsoft Entra ID SSO, as co-equal options**, per the
mockup.

I recommended SSO-only on attack-surface grounds; the decision is both. Recorded as **ADR-018**,
and Phase 5 scope grows accordingly. Because this application holds confidential financial data
(vendor names, amounts, bank details, `PERNR`), the local path needs to be built properly rather
than minimally:

| Requirement | Standard |
|---|---|
| Password hashing | Argon2id (or bcrypt cost ≥ 12) — never fast hashes |
| Password policy | Length-first (min 12), screened against breached-password lists |
| **MFA** | **Required for local accounts** — they bypass tenant conditional access |
| Rate limiting / lockout | Per-account and per-IP throttling with exponential backoff |
| Credential reset | Signed, single-use, short-expiry tokens; no secrets in email bodies |
| Session management | Rotate session ID on login, idle + absolute timeout, secure/HttpOnly/SameSite cookies |
| "Remember me" | Separate long-lived token with its own revocation, never a persisted password |
| Enumeration resistance | Identical responses and timing for unknown vs known accounts |
| Audit | Login, logout, failure, lockout, reset, MFA enrolment — all logged (brief §27) |
| Admin visibility | Local accounts listed separately in the admin portal with last-login and MFA status |

**Carried as a documented risk (R-47):** local credentials bypass the organisation's central
identity controls — conditional access, device compliance, centralised revocation on leaver
events. The mitigations above reduce but do not remove that. Worth revisiting if the only real
need is external auditors, for whom Entra ID B2B guest access would give SSO without local
passwords.

Login screen is otherwise adopted as designed, with SSO presented as the primary path.
