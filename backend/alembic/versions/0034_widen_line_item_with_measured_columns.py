"""Add 27 MEASURED source columns to the real FI fact table.

Reversibility: REVERSIBLE. `downgrade()` drops exactly the 27 columns
`upgrade()` adds, each with `IF EXISTS`, and touches nothing else. Every
column is nullable with no default, so a downgrade loses only data this
revision made storable in the first place - no pre-existing value and no
constraint is affected. ⚠ A downgrade DOES discard archived source
values that were loaded into these columns, so re-importing is the only
way back; that is inherent to dropping a column, not a defect here.

Large-table impact: LOW, and measured rather than assumed. `ADD COLUMN`
with no DEFAULT and no NOT NULL is metadata-only in PostgreSQL 11+, so
none of the 27 rewrites the heap. No index is created: these are
retrieval/display columns, and an unused index on a 1.5M-row table costs
write throughput and storage for nothing. Existing rows read NULL until
re-imported, which is honest - NULL here means "not loaded under the
mapping in force when this row was written", and `mapping_version` on
every row says which mapping that was.

WHY
---
Measured 2026-12-06, prompted by the observation that FBL5N showed only
13 columns while its source has 177: `_SHARED` mapped the 13 labels
verified present in ALL datasets, so every dataset was capped at the
lowest common denominator. For FBL5N_1885 that left **89 of 177 columns
populated-but-unimported** - including the document-currency amount, the
document currency, net due date and the withholding-tax fields.

Per-dataset counts of columns that are uniquely labelled AND populated:

    FBL1N_6400   117 of 177   (400,000 rows scanned)
    FBL1N_1885    96 of 182   (all 11,688 rows)
    FBL3N_1885    89 of 178   (all 126,874 rows)
    FBL5N_1885   101 of 177   (all 830 rows)
    common to all four: 20      union across four: 193

Adding all 193 was REFUSED: ~180 of them would need an English business
name invented without owner approval, against Q17 and the standing rule
never to invent SAP business semantics. These 27 were selected because
each one satisfies all four conditions - 24 chosen on their own
merit, plus THREE currency companions (`document_currency_code`,
`local_currency_2_code`, `general_ledger_currency_code`) that are not
optional: R-68 and `DatabaseTotals` both refuse an amount with no
currency basis, so an amount column without its companion would be
unaggregatable by design:

1. its label resolves to **exactly one** technical field in every
   dataset that carries it - no Q20-style collapse (`Vendor` and
   `User name` FAIL this and are excluded);
2. it is populated in real rows, measured over the full population
   (FBL1N_6400 capped at 200,000-400,000 rows, the rest complete);
3. its English name is a direct, uncontroversial rendering of the SAP
   field's own meaning - not a new business concept;
4. its SQL type is DERIVED from the measured value shape.

TYPES COME FROM THE DATA, NOT FROM THE FIELD NAME
-------------------------------------------------
Four columns look numeric and are **text**, measured:

* `Profit Center` holds `SERV08` beside `18851050` (32,759 non-numeric);
* `Cost Center` holds 25 non-numeric values;
* `Account` holds 16,559;
* `Assignment` holds `na`, `NA`, `FRA 90821` (62,669 non-numeric).

Typing any of them numeric would reject real archived values. They are
also identifiers, where leading zeros are significant: this project has
already measured that a zero-padded identifier queried unpadded returns
0 rows, so the stored form must match the source byte for byte.

`Line item` and `Posting Key` are likewise CODES, not quantities
(`BUZEI` max length 3, `BSCHL` exactly 2), so they are text too.

Amounts are `numeric(23,2)` to match `amount_company_currency`, except
the two exchange rates, which carry 5 decimal places in the source
(`68.85950`) and would be silently rounded by a 2-decimal type.

Q22 IS STILL OPEN, AND THE NAMES SAY SO
---------------------------------------
`net_due_date_faedt` and `payment_date_zaldt` carry the technical field
as a SUFFIX on the owner's explicit instruction to load both columns and
their values while Q22 remains unresolved. The suffix is the point: the
data dictionary calls `netdt` *"derived"* while these headers say
`FAEDT`, and the two columns are byte-equal in all 1,392,252 FBL1N@6400
rows - which is EVIDENCE, not equivalence. The `LIFNR`/`U_LIFNR`
precedent is explicit that complete value equality does not prove
semantic equivalence.

Naming them plainly `net_due_date`/`payment_date` would assert exactly
the equivalence Q22 has not established. The suffixed form is
deliberately temporary: when Q22 is answered, a later revision can
rename them, and until then no report can cite an unproven concept by
accident. This is the one place in the schema where a technical name
appears, and it appears to FLAG an open question rather than to name a
business concept (Q17 reserves technical names for provenance; an
unresolved mapping is provenance).
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: (column, type, comment). Order is the display order the report uses.
_COLUMNS: tuple[tuple[str, str, str], ...] = (
    # --- money, each with its own currency basis (R-68) -------------
    (
        "amount_document_currency", "numeric(23,2)",
        "WRSHB: the amount in the DOCUMENT currency. NEVER "
        "interchangeable with amount_company_currency - measured, "
        "sum(wrshb) = 19,346,592,115.61 against sum(dmshb) = "
        "-1,091,062,891.25 over the same 1,392,252 rows. Spans 15 "
        "document currencies, so any aggregate MUST group by "
        "document_currency_code.",
    ),
    (
        "document_currency_code", "varchar(3)",
        "WAERS: the currency of amount_document_currency. An amount "
        "with no currency basis is not a financial figure.",
    ),
    (
        "amount_local_currency_2", "numeric(23,2)",
        "DMBE2: the amount in the second local (group) currency. A "
        "THIRD financial meaning, not a copy of either other amount.",
    ),
    (
        "local_currency_2_code", "varchar(3)",
        "HWAE2: the currency of amount_local_currency_2.",
    ),
    (
        "general_ledger_amount", "numeric(23,2)",
        "PSWBT: the general-ledger amount.",
    ),
    (
        "general_ledger_currency_code", "varchar(3)",
        "PSWSL: the currency of general_ledger_amount.",
    ),
    (
        "withholding_tax_amount", "numeric(23,2)",
        "QBSHB: withholding tax amount, in the company currency.",
    ),
    (
        "withholding_tax_base_amount", "numeric(23,2)",
        "QSSHB: the base amount withholding tax was computed on.",
    ),
    (
        "cash_discount_amount", "numeric(23,2)",
        "SKNTO: cash discount amount in the company's local currency.",
    ),
    # --- exchange rates: 5 decimals in the source -------------------
    (
        "exchange_rate", "numeric(16,5)",
        "U_KURSF: the document's exchange rate. numeric(16,5) because "
        "the source carries FIVE decimal places (measured: 68.85950); "
        "a 2-decimal type would round every rate silently.",
    ),
    (
        "effective_exchange_rate", "numeric(16,5)",
        "KURSE: the effective exchange rate. Distinct from "
        "exchange_rate (U_KURSF) - both are present and populated.",
    ),
    # --- dates ------------------------------------------------------
    (
        "entry_date", "date",
        "U_CPUDT: the date the document was ENTERED, which is not the "
        "posting date and not the document date. ⚠ Q23 is open on "
        "whether CPUDT and U_CPUDT are the same field; the U_ prefix is "
        "PROVEN not to be a reliable artefact, so no equivalence is "
        "asserted. Populated in every measured row.",
    ),
    (
        "clearing_date", "date",
        "AUGDT: the date the item was cleared. NULL for an open item.",
    ),
    (
        "baseline_payment_date", "date",
        "ZFBDT: the baseline date payment terms are calculated from.",
    ),
    (
        "net_due_date_faedt", "date",
        "FAEDT as delivered. ⚠ THE SUFFIX IS DELIBERATE AND Q22 IS "
        "OPEN: the data dictionary describes netdt as DERIVED while "
        "these headers name FAEDT, and FAEDT and ZALDT are byte-equal "
        "in all 1,392,252 FBL1N@6400 rows - evidence, NOT equivalence "
        "(the LIFNR/U_LIFNR precedent). Do not rename to net_due_date, "
        "and do not treat as interchangeable with payment_date_zaldt, "
        "until Q22 is answered.",
    ),
    (
        "payment_date_zaldt", "date",
        "ZALDT as delivered. ⚠ Suffixed for the same reason as "
        "net_due_date_faedt: Payment Date is ABSENT from the data "
        "dictionary entirely and needs a registry decision (Q22). "
        "Byte-equal to FAEDT in all 1,392,252 FBL1N@6400 rows, which "
        "does not make them one concept.",
    ),
    # --- identifiers and codes: TEXT, leading zeros preserved -------
    (
        "debit_credit_indicator", "varchar(1)",
        "SHKZG: S = debit, H = credit. The sign convention behind the "
        "amount; do not derive it from the amount's sign.",
    ),
    (
        "line_item_number_sap", "varchar(6)",
        "BUZEI: the line item number WITHIN its document. ⚠ Suffixed "
        "_sap because `line_item_number` is in BLOCKED_CONCEPTS: FBL3N "
        "carries 'Item' twice and FBL5N separates BUZEI from BUZID, so "
        "a single cross-dataset line_item_number is not proven. Text, "
        "not integer: it is a code, and leading zeros are significant.",
    ),
    (
        "posting_key", "varchar(2)",
        "BSCHL: the SAP posting key (two-character code, e.g. 21, 31, "
        "37). Text because it is a code, not a quantity.",
    ),
    (
        "account_type", "varchar(1)",
        "KOART: K = vendor, D = customer, S = G/L. Note this records "
        "the account TYPE only and is not a vendor identity - Q20 "
        "leaves vendor unresolvable and no vendor column is exposed.",
    ),
    (
        "account_code", "varchar(20)",
        "KONTO: the account the item is posted against. TEXT, measured: "
        "16,559 values are non-numeric, and leading zeros are "
        "significant - a zero-padded identifier queried unpadded "
        "returns 0 rows.",
    ),
    (
        "cost_center", "varchar(20)",
        "KOSTL, the owner-prescribed English name (Q17). TEXT, "
        "measured: 25 values are non-numeric. US spelling, per the "
        "approved standard.",
    ),
    (
        "profit_center", "varchar(20)",
        "PRCTR. TEXT, measured: 32,759 values are NON-NUMERIC "
        "('SERV08' beside '18851050'), so a numeric type would reject "
        "real archived values.",
    ),
    (
        "purchasing_document_number", "varchar(20)",
        "EBELN. Named purchasing_document_number, NOT purchase_order: "
        "measured in ME2N_6400, BSTYP carries F (purchase order, "
        "1,173,726) AND L (scheduling agreement, 25,255), so 25,255 "
        "rows are not purchase orders.",
    ),
    (
        "assignment_reference", "varchar(32)",
        "ZUONR, the SAP assignment/allocation field. TEXT, measured: "
        "62,669 non-numeric values including 'na', 'NA' and "
        "'FRA 90821'.",
    ),
    (
        "document_header_text", "varchar(64)",
        "U_BKTXT: free text on the document HEADER, distinct from "
        "line_item_text (SGTXT) which belongs to the line item.",
    ),
    (
        "payment_terms_code", "varchar(8)",
        "ZTERM: the terms-of-payment key (e.g. Z000, Z003).",
    ),
)


def upgrade() -> None:
    adds = ",\n          ".join(
        f"ADD COLUMN IF NOT EXISTS {name} {sql_type}"
        for name, sql_type, _ in _COLUMNS
    )
    op.execute(f"ALTER TABLE sap_fi.line_item\n          {adds}")
    for name, _, comment in _COLUMNS:
        op.execute(
            "COMMENT ON COLUMN sap_fi.line_item."
            + name
            + " IS "
            + _literal(comment)
        )


def downgrade() -> None:
    drops = ",\n          ".join(
        f"DROP COLUMN IF EXISTS {name}" for name, _, _ in _COLUMNS
    )
    op.execute(f"ALTER TABLE sap_fi.line_item\n          {drops}")


def _literal(text: str) -> str:
    """Single-quote a SQL string literal, doubling embedded quotes."""
    return "'" + text.replace("'", "''") + "'"
