"""One fact table per T-Code: sap_fi.fbl1n, fbl3n, fbl5n.

Revision ID: 0036
Revises: 0035

Reversibility: REVERSIBLE while empty. The downgrade REFUSES if any of
the three tables holds rows - they would hold archived financial records
from a decommissioned SAP system, and no script reloads them. Empty,
the tables and their policies, triggers and grants drop cleanly.

Large-table impact: NONE on existing tables. Three NEW tables are
created empty. `sap_fi.line_item` (1,519,956 rows) is NOT altered,
re-indexed or rewritten by this revision.

WHY ONE TABLE PER T-CODE (owner instruction 2026-12-06)
--------------------------------------------------------
Owner: *"each tcode seperate like FBL1N,FBL3N,FBL5N like each one
seperate table for that"* and *"FBL1N the create FBL1N that data only
its arount 100+ colums not more no link each each Tcode now if FBL1N
use then filter inside FBL1N so why is need hole table"*.

So each table holds ONLY its own T-Code's delivered columns, and
nothing joins across T-Codes. `docs/reports/single-vs-separate-table-
comparison-2026-12-06.md` measured both layouts and recommended the
single table; the owner chose per-T-Code, and the three objections that
report raised are answered HERE rather than left implicit:

1. `CREATE TABLE AS` copies no RLS, no FORCE, no policies, no triggers
   and no CHECKs - which is how a company-1885 record and its 777.00
   INR once reached a 6400-only user. These tables are created by
   explicit DDL and every one is given ENABLE + FORCE row-level
   security, the same company/source predicate as `sap_fi.line_item`,
   and a fencing trigger, IN THIS REVISION. Protection is not inherited
   and not optional.
2. Per-T-Code constraint drift: the three tables share ONE helper in
   this file, so a change applies to all three or to none.
3. `sap_fi.line_item` is NOT dropped or superseded by this revision. It
   keeps the three published datasets and its reconciliation.

WHY THE COLUMN COUNTS ARE WHAT THEY ARE
---------------------------------------
Measured by `app/columns/discovery.py::discover_layout` on the delivered
files, 2026-12-06:

  * FBL1N_6400  177 columns (LABEL_ONLY)
  * FBL1N_1885  182 columns (LABEL_AND_TECH)
  * FBL3N_1885  178 columns (LABEL_ONLY)
  * FBL5N_1885  177 columns (LABEL_AND_TECH)

`sap_fi.fbl1n` holds the UNION of its two companies, resolved by SAP
TECHNICAL NAME rather than by label. A column present for one company
and absent for the other is NULL for the other; dropping either side's
columns would be silent field loss, which this project forbids.

FIVE columns are ONE SAP field delivered under two different labels,
and merging them is the point of resolving by technical name:

    XARCH       'Document archived'  / 'Archived'
    U_NAME1     'Name 1'             / 'Name'
    U_EMPFB     'Payee/er'           / 'Payee'
    CDIS_BELNR  'Related Inv. Is Customer-Disputed'
                                     / 'Inv. Customer-Disp.'
    QBSHB       'Withholding Tax Amt'/ 'Withholding Tax Amnt'

Four of those five are empty in every row of both companies, so nothing
is at stake in them. `QBSHB` is NOT: it carries 1,392,252 rows in 6400
and 11,688 in 1885. Left split it would be one SAP field in two
half-NULL columns, and a report summing "the" withholding tax would
have to know which company it was looking at to pick the right one.
Merged, `withholding_tax_amount` is numeric(23,2) with 1,403,940
populated rows.

Matching on the technical name is EVIDENCE; matching on label
similarity would be a guess, and 'Amt' vs 'Amnt' is exactly the kind of
near-identical wording that makes a guess look safe. Measured after the
merge: no technical name maps to more than one column in any of the
three tables. Result: 181 / 177 / 176 business columns.

PostgreSQL's limit is 1,600 columns per table; the widest table here is
187, so there is ample headroom.

HOW DUPLICATE LABELS ARE NAMED - AND WHAT WAS NOT DONE
-------------------------------------------------------
19 duplicate-label groups across the four deliverables. Every one is
resolved to distinct SAP technical names, from two INDEPENDENT sources:
the `Label (TECH)` header itself for the LABEL_AND_TECH deliverables,
and `Data/<ds>/Columns.xlsx` for the LABEL_ONLY ones. Both maps are
`POSITION_VERIFIED` (177/177 and 178/178) AND independently corroborated
by the map's own `Lines filled` against populations measured from the
files (177/177 and 178/178 agreeing, 0 disagreeing).

The three labels that occur in more than one dataset carry the SAME
technical pair in each - and for FBL1N_6400 that came from the xlsx
while for 1885/FBL5N it came from the delivered header. Two sources,
same answer:

    vendor                    -> LIFNR / U_LIFNR
    user_name                 -> U_USNAM / U_SNAME
    cleared/open items symbol -> ICO_AUGP / SYM_AUGP

An earlier draft of this work named duplicates `vendor_p027`,
`vendor_p083`, `user_name_p023` and so on. That is FORBIDDEN:
`app.standards.naming.FORBIDDEN_COLUMN_PATTERNS` bans `_p\\d+$` because
a positional suffix "encodes the source CSV column number rather than
the field's meaning (R-11)". Running all 714 derived names through
`app/columns/validation.py::validate_canonical_name` returned 44
violations; after resolving the duplicates by technical name it returns
0. The owner caught this before any table existed.

The suffixed form follows the precedent `0034` established for
`net_due_date_faedt` / `payment_date_zaldt`: a technical suffix FLAGS an
unresolved pair rather than naming a business concept. Q17 reserves
technical names for provenance, and an unresolved mapping IS provenance.

⚠ Q20 IS NOT RESOLVED BY THIS REVISION. `vendor_lifnr` and
`vendor_u_lifnr` are now IDENTIFIED from two independent sources; that
is not semantics. 1,390,355 agreeing rows still do not prove
equivalence, and whether these are one field duplicated or two vendor
roles remains the Extraction Team's call. No business alias is created
and neither column may be presented to a user as "the" vendor.

WHY ALMOST EVERYTHING IS TEXT - MEASURED, NOT DEFAULTED
--------------------------------------------------------
66 columns profile as integer-shaped yet are stored TEXT, because a
leading zero in an SAP code is DATA. Measured over the full population:

  * `text_id`           11,197 of 11,197 values carry a leading zero
  * `transaction_type` 664,658 of 664,675
  * `posting_key`       11,970 of 1,392,252 (max length 2, so '02')
  * `ftyp` / `tty`      38,879 / 38,910 of ~39,150

Typing those integer turns '02' into 2 and drops the pad, which
CLAUDE.md already records as a silent-corruption defect ("lifnr is
stored unpadded; a zero-padded query returns 0 rows").

Dates and amounts ARE typed. The SCALE of every numeric column is
measured, not chosen: the decimal places were counted over the full
population of all four deliverables, after stripping SAP's trailing
minus and thousands separators, with ZERO unparseable values. Exactly
three kinds of column carry more than two decimals:

  * exchange rates        5 (`eff_exchange_rate`, `exchange_rate`,
                             `exch_rate_kurse`, `exch_rate_u_kursf`)
  * discount percentages  3 (`discount_percent_1/2`, `disc_1/2`)
  * `quantity`            3

Every monetary amount carries exactly 2, so amounts are
`numeric(23,2)`, which is the application standard. An earlier draft
typed ALL numerics `numeric(23,5)` by applying the exchange rate's
precision to everything; `test_standards_conformance.py` caught it, and
the fix was to measure per column rather than to relax the rule.

TWO MORE DEFECTS THE CONFORMANCE RULES CAUGHT
---------------------------------------------
`test_business_date_columns_use_date_not_text` flagged five `%_date`
columns typed text. Both causes were real:

* `value_date`, `mandate`, `tax_reporting_date` and `rep_date` are
  EMPTY in every delivered row, so text was an ABSENCE OF EVIDENCE, not
  a measurement. They are typed `date` because the concept is a date -
  FBL3N's own `value_date` carries 110,756 real ones - and text would
  re-admit the three source date formats the ingestion boundary exists
  to eliminate.
* `arrears_after_net_due_date` IS NOT A DATE. Measured over the full
  population it holds a signed DAY COUNT: '-32,368', '44,509', '1566'.
  The delivered label is misleading, so the column is named
  `arrears_after_net_due_days` for what it actually holds, with the SAP
  field kept in its COMMENT as provenance.

Three amount columns (`amount_in_loc_crcy_3`, `pc_amount`,
`amount_eur`) were text for the same absence-of-evidence reason and are
now `numeric(23,2)`: leaving a monetary column as text would admit a
non-numeric value into it.

The same rule then caught TWO NAMING defects, in opposite directions,
because its SQL is `LIKE '%_date'` - which matches any name ending in
"date". That is the "standard enforced by name matching" trap CLAUDE.md
already records, so both columns are RENAMED rather than the rule
relaxed:

* **false positive.** `mandate` is SAP field `PROPMANO`, a SEPA mandate
  REFERENCE - an identifier, not a date. `MNDID` already holds
  `mandate_reference` in the same rows, so `PROPMANO` cannot take that
  name either. It becomes `mandate_propmano`: both fields are empty in
  every delivered row of all four datasets, so nothing distinguishes
  them and inventing a business distinction would be fabricating SAP
  semantics.
* **false negative.** `fbl3n.date` is SAP field `MADAT`, a genuine
  date, and `_date$` did not match it because the name is bare `date` -
  which is also a reserved-word lookalike. It becomes
  `mandate_date_madat`, typed `date`.

Both suffixes follow `0034`'s convention: a technical suffix flags a
field whose business name is NOT established, rather than asserting
one.

Seven FBL1N columns were WIDENED to text because the two companies
disagree, and in every case company 6400 holds alphanumeric values that
an integer column would REJECT: `cost_center` 'INSOLOM112',
`trading_partner` '7092CP', `order_number` '0424481IN', `zzkostl`
'INSOLSTR03'. `exchange_rate` is text because 10 measured values carry
SAP's indirect-quotation form '/1.84802', where the leading slash is
the quotation DIRECTION - coercing it would drop the slash or reject
the row.

THE FIVE BLANK FBL1N_6400 HEADERS ARE NAMED
-------------------------------------------
Positions 162-166 have EMPTY headers in the delivered file; CLAUDE.md
records them as blank and unidentified. `Columns.xlsx` names them
ZZVBUND, ZZKOSTL, ZZAUFNR, ZZPROJK, ZZPRCTR - the custom `ZZ*` fields.
They are stored under those names on the owner's ruling to "use the
header label name" where the header IS a technical name. They are
provenance-named, not business-named, and carry a COMMENT saying so.

NO DATA IS LOADED BY THIS REVISION
----------------------------------
The tables are created EMPTY. Importing the archive into them is a
separate, separately-verified step: a migration that both changes the
schema and loads 1.5M financial records could not be reviewed as either
one. `sap_fi.line_item` keeps serving the three published datasets
until a loaded, reconciled per-T-Code table is approved to replace it.
"""

from __future__ import annotations

from alembic import op

revision = "0036"
down_revision = "0035"
branch_labels = None
depends_on = None

#: The same predicate `sap_fi.line_item` and `0035` use. Company scope
#: and source scope, read from the session variables that
#: `app/db/session.py::apply_session_scope` sets. Never a per-query
#: WHERE clause: a WHERE can be forgotten on one path, a policy cannot.
_SCOPE = """
    company_code = ANY (
        string_to_array(current_setting('app.company_codes', true), ',')
    )
    AND source_system = ANY (
        string_to_array(current_setting('app.source_systems', true), ',')
    )
"""

#: (column, sql type, SAP technical name(s), measured populated rows).
#: Generated from the measured plan; the technical name is recorded as a
#: COLUMN COMMENT for provenance (Q17) and is never the column name.
FBL1N_COLUMNS: list[tuple[str, str, str, int]] = [
        ('row_no', 'text', '-', 11688),
        ('document_number', 'text', 'BELNR', 1403940),
        ('cleared_open_items_symbol_icon', 'text', 'ICO_AUGP', 11688),
        ('g_l_account', 'text', 'HKONT', 1403940),
        ('assignment', 'text', 'ZUONR', 797743),
        ('account', 'text', 'KONTO', 1403940),
        ('group_account_number', 'text', 'U_ALTKT', 706592),
        ('document_type', 'text', 'BLART', 1403940),
        ('document_date', 'date', 'BLDAT', 1403940),
        ('reference', 'text', 'XBLNR', 1118214),
        ('special_g_l_ind', 'text', 'UMSKZ', 107472),
        ('entry_date', 'date', 'U_CPUDT', 1403940),
        ('net_due_date_symbol', 'text', 'ICO_DUE', 471),
        ('amount_in_local_currency', 'numeric(23,2)', 'DMSHB', 1403940),
        ('net_due_date', 'date', 'FAEDT', 1403940),
        ('local_currency', 'text', 'HWAER', 1403940),
        ('posting_date', 'date', 'BUDAT', 1403940),
        ('clearing_document', 'text', 'AUGBL', 1391803),
        ('payment_date', 'date', 'ZALDT', 1403940),
        ('text', 'text', 'SGTXT', 970924),
        ('clearing_date', 'date', 'AUGDT', 1391803),
        ('asset', 'text', 'ANLN1', 0),
        ('posting_period', 'text', 'MONAT', 1403940),
        ('amount_in_doc_curr', 'numeric(23,2)', 'WRSHB', 1403940),
        ('fiscal_year', 'text', 'GJAHR', 1403940),
        ('document_currency', 'text', 'WAERS', 1403940),
        ('year_month', 'text', 'JAMON', 1403940),
        ('asset_subnumber', 'text', 'ANLN2', 369),
        ('order_number', 'text', 'AUFNR', 646),
        ('posting_key', 'text', 'BSCHL', 1403940),
        ('doc_status', 'text', 'BSTAT', 28),
        ('profit_center', 'text', 'PRCTR', 387209),
        ('cost_center', 'text', 'KOSTL', 2565),
        ('line_item', 'text', 'BUZEI', 1403940),
        ('user_name_usnam', 'text', 'U_USNAM', 1403940),
        ('valuated_amount', 'numeric(23,2)', 'BWWRT', 1403940),
        ('invoice_reference', 'text', 'REBZG', 1403940),
        ('valuated_amt_loc_curr_2', 'numeric(23,2)', 'BWWR2', 1403940),
        ('withhldg_tax_base_amount', 'numeric(23,2)', 'QSSHB', 1403940),
        ('valuated_amt_loc_curr_3', 'numeric(23,2)', 'BWWR3', 1392252),
        ('withholding_tax_amount', 'numeric(23,2)', 'QBSHB', 1403940),
        ('amount_in_loc_curr_2', 'numeric(23,2)', 'DMBE2', 1403940),
        ('vendor_lifnr', 'text', 'LIFNR', 1390355),
        ('local_currency_2', 'text', 'HWAE2', 1403940),
        ('amt_in_loc_curr_3', 'numeric(23,2)', 'DMBE3', 1392252),
        ('local_currency_3', 'text', 'HWAE3', 0),
        ('purchasing_document', 'text', 'EBELN', 10187),
        ('document_header_text', 'text', 'U_BKTXT', 462420),
        ('item', 'text', 'EBELP', 1392258),
        ('reference_key', 'text', 'U_AWKEY', 1403940),
        ('schedule_line_number', 'numeric(23,2)', 'ETEN2', 1392252),
        ('transaction_type', 'text', 'U_BEWAR', 670373),
        ('branch_account', 'text', 'FILKD', 0),
        ('wbs_element', 'text', 'PROJK', 11993),
        ('user_name_sname', 'text', 'U_SNAME', 0),
        ('business_area', 'text', 'GSBER', 520),
        ('negative_posting', 'text', 'XNEGP', 0),
        ('trading_partner', 'text', 'VBUND', 68436),
        ('account_type', 'text', 'KOART', 1403940),
        ('fixed', 'text', 'ZBFIX', 1),
        ('payment_block', 'text', 'ZLSPR', 229609),
        ('pmnt_card_line_item', 'numeric(23,2)', 'RFZEI', 1392252),
        ('dunning_area', 'text', 'MABER', 0),
        ('settlement_run', 'text', 'CCBTC', 0),
        ('last_dunned', 'text', 'MADAT', 0),
        ('credit_control_area', 'text', 'KKBER', 1392252),
        ('dunning_block', 'text', 'MANSP', 0),
        ('reference_key_3', 'text', 'XREF3', 12715),
        ('dunning_level', 'numeric(23,2)', 'MANST', 1392252),
        ('instruction_1', 'numeric(23,2)', 'DTWS1', 1392252),
        ('instruction_2', 'numeric(23,2)', 'DTWS2', 1392252),
        ('dunning_key', 'text', 'MSCHL', 0),
        ('instruction_3', 'numeric(23,2)', 'DTWS3', 1392252),
        ('tax_code', 'text', 'MWSKZ', 685952),
        ('instruction_4', 'numeric(23,2)', 'DTWS4', 1392252),
        ('sales_document_item', 'numeric(23,2)', 'POSN2', 1392252),
        ('hedged_amount', 'numeric(23,2)', 'ABSBT', 1392252),
        ('credit_control_area_currency', 'text', 'KKBWR', 1392252),
        ('payment_sent', 'text', 'XPYPR', 0),
        ('w_tax_exempt_amount', 'numeric(23,2)', 'QSFBT', 1403940),
        ('payment_reference', 'text', 'KIDNO', 11791),
        ('business_place', 'text', 'BUPLA', 857722),
        ('general_ledger_amount', 'numeric(23,2)', 'PSWBT', 1403940),
        ('collective_invoice', 'numeric(23,2)', 'SAMNR', 1392252),
        ('discount_percent_1', 'numeric(23,3)', 'ZBD1P', 1403940),
        ('debit_credit_ind', 'text', 'SHKZG', 1403940),
        ('days_1', 'text', 'ZBD1T', 1403940),
        ('discount_base_amount', 'numeric(23,2)', 'SKFBT', 1403940),
        ('discount_percent_2', 'numeric(23,3)', 'ZBD2P', 1403940),
        ('discount_amount', 'numeric(23,2)', 'WSKTO', 1403940),
        ('days_2', 'numeric(23,2)', 'ZBD2T', 1403940),
        ('cash_disc_amt_lc', 'numeric(23,2)', 'SKNTO', 1403940),
        ('days_net', 'numeric(23,2)', 'ZBD3T', 1403940),
        ('sp_g_l_trans_type', 'text', 'UMSKS', 107472),
        ('baseline_payment_dte', 'date', 'ZFBDT', 1403940),
        ('pmt_meth_supplement', 'text', 'UZAWE', 0),
        ('int_calc_numerator', 'numeric(23,2)', 'ZINSZ', 1403940),
        ('value_date', 'date', 'VALUT', 0),
        ('payment_method', 'text', 'ZLSCH', 186999),
        ('sales_document', 'text', 'VBEL2', 0),
        ('terms_of_payment', 'text', 'ZTERM', 901263),
        ('billing_document', 'text', 'VBELN', 10804),
        ('reference_key_1', 'text', 'XREF1', 1101),
        ('flow_type', 'text', 'VBEWA', 0),
        ('reference_key_2', 'text', 'XREF2', 180),
        ('document_archived', 'text', 'XARCH', 0),
        ('contract_number', 'text', 'VERTN', 0),
        ('reason_code', 'text', 'RSTGR', 0),
        ('contract_type', 'text', 'VERTT', 0),
        ('current_cash_disc_amount', 'numeric(23,2)', 'ASKTO', 1403940),
        ('arrears_for_discount_1', 'text', 'VERZ1', 1403940),
        ('eff_exchange_rate', 'numeric(23,5)', 'KURSE', 1403326),
        ('arrears_after_net_due_days', 'text', 'VERZN', 1403940),
        ('follow_on_doc_type', 'text', 'REBZT', 48414),
        ('plant', 'text', 'WERKS', 0),
        ('general_ledger_currency', 'text', 'PSWSL', 1403940),
        ('bill_exchange_usage', 'text', 'WVERW', 0),
        ('exchange_rate', 'text', 'U_KURSF', 633415),
        ('parked_by', 'text', 'U_PPNAM', 8640),
        ('disputed_item', 'text', 'XSTRP', 0),
        ('posting_day', 'text', 'U_PSOBT', 0),
        ('actual_posting', 'text', 'U_PSOZL', 0),
        ('reversed_with', 'text', 'U_STBLG', 31470),
        ('year', 'text', 'U_STJAH', 31470),
        ('transaction_code', 'text', 'U_TCODE', 1335282),
        ('reversal_indicator', 'text', 'U_XREVERSAL', 31470),
        ('name_1', 'text', 'U_NAME1', 0),
        ('functional_area', 'text', 'U_FKBER', 0),
        ('customer', 'text', 'U_KUNNR', 13585),
        ('vendor_u_lifnr', 'text', 'U_LIFNR', 1390355),
        ('alternative_account_no', 'text', 'U_LOKKT', 0),
        ('material', 'text', 'U_MATNR', 0),
        ('section_code', 'text', 'SECCO', 570919),
        ('pmnt_currency', 'text', 'PYCUR', 6),
        ('amt_in_payment_currency', 'numeric(23,2)', 'PYAMT', 1392252),
        ('payment_order', 'text', 'PYORD', 0),
        ('texts_exist', 'text', 'XTEXT', 11197),
        ('text_id', 'text', 'TDID', 11197),
        ('due_net', 'text', 'XDUEN', 825507),
        ('cash_disc_1_due', 'text', 'XDUE1', 825510),
        ('reverse_clearing', 'text', 'XRAGL', 31442),
        ('accts_rble_pled_ind', 'text', 'CESSION_KZ', 0),
        ('line_item_id', 'text', 'BUZID', 0),
        ('clearing_fiscal_year', 'text', 'AUGGJ', 1391803),
        ('clearing_item', 'numeric(23,2)', 'AGZEI', 1403940),
        ('cleared_open_items_symbol_code', 'text', 'SYM_AUGP', 11688),
        ('discount_1_due_date_symbol', 'text', 'ICO_DUE1', 471),
        ('sort_key', 'text', 'SORT', 1403940),
        ('direct_debit_pre_notification', 'text', 'X_DD_PRENOTIF', 0),
        ('offsett_account_type', 'text', 'GKART', 1394408),
        ('offsetting_acct_no', 'text', 'GKONT', 1403912),
        ('mca_run_id', 'numeric(23,2)', 'RUNID', 1392252),
        ('mandate_reference', 'text', 'MNDID', 0),
        ('case_id', 'text', 'EXT_KEY', 0),
        ('processor', 'text', 'PROCESSOR', 0),
        ('text_for_priority', 'text', 'PRIORITY_TEXT', 0),
        ('status', 'text', 'STAT_ORDERNO_TEXT', 0),
        ('mandate_propmano', 'text', 'PROPMANO', 0),
        ('name_of_offsetting_account', 'text', 'ZZGKONT_LTXT', 1394036),
        ('zzvbund', 'text', 'ZZVBUND', 61503),
        ('zzkostl', 'text', 'ZZKOSTL', 351357),
        ('zzaufnr', 'text', 'ZZAUFNR', 14990),
        ('zzprojk', 'text', 'ZZPROJK', 237710),
        ('zzprctr', 'text', 'ZZPRCTR', 865951),
        ('amount_in_euros', 'numeric(23,2)', 'ZZDMBE_EUR', 1392252),
        ('currency_eur', 'text', 'ZZHWAE_EUR', 0),
        ('wbs_settlement_rule', 'text', 'ZZPS_PSP_PNR', 0),
        ('unique_identifier', 'text', 'ZZUUID', 0),
        ('reference_transact', 'text', 'U_AWTYP', 1403940),
        ('payee_er', 'text', 'U_EMPFB', 0),
        ('related_inv_is_customer_disputed', 'text', 'CDIS_BELNR', 0),
        ('tax_reporting_date', 'date', 'U_VATDATE', 0),
        ('house_bank', 'text', 'U_HBKID', 178009),
        ('scb_indicator', 'text', 'U_LZBKZ', 306579),
        ('base_unit_of_measure', 'text', 'U_MEINS', 0),
        ('quantity', 'numeric(23,3)', 'U_MENGE', 1392252),
        ('personnel_number', 'numeric(23,2)', 'U_PERNR', 1392252),
        ('source_file', 'text', '-', 11688),
        ('duplicate_status', 'text', '-', 11688),
        ('duplicate_group', 'text', '-', 213),
        ('checks', 'text', '-', 11688),
]

FBL3N_COLUMNS: list[tuple[str, str, str, int]] = [
        ('document_number', 'text', 'BELNR', 126874),
        ('document_date', 'date', 'BLDAT', 126874),
        ('posting_date', 'date', 'BUDAT', 126874),
        ('cost_center', 'text', 'KOSTL', 38994),
        ('plant', 'text', 'WERKS', 63835),
        ('user_name', 'text', 'USNAM', 126874),
        ('document_type', 'text', 'BLART', 126874),
        ('posting_key', 'text', 'BSCHL', 126874),
        ('amount_in_loc_crcy_2', 'numeric(23,2)', 'DMBE2', 126874),
        ('local_currency', 'text', 'HWAER', 126874),
        ('local_currency_2', 'text', 'HWAE2', 126874),
        ('local_currency_3', 'text', 'HWAE3', 0),
        ('amount_in_local_currency', 'numeric(23,2)', 'DMSHB', 126874),
        ('clearing_document', 'text', 'AUGBL', 35578),
        ('clearing_date', 'date', 'AUGDT', 35578),
        ('text', 'text', 'SGTXT', 45271),
        ('invoice_reference', 'text', 'REBZG', 126874),
        ('reference', 'text', 'XBLNR', 90235),
        ('document_header_text', 'text', 'BKTXT', 57002),
        ('g_l_account', 'text', 'HKONT', 126874),
        ('reference_key_1', 'text', 'XREF1', 0),
        ('reference_key_2', 'text', 'XREF2', 0),
        ('reference_key_3', 'text', 'XREF3', 28216),
        ('supplier', 'text', 'LIFNR', 24098),
        ('offsetting_account', 'text', 'GKONT', 126807),
        ('offsetting_acct_type', 'text', 'GKART', 115349),
        ('trading_partner_no', 'text', 'VBUND', 27618),
        ('tax_code', 'text', 'MWSKZ', 18897),
        ('year_month', 'text', 'JAMON', 126874),
        ('withholding_tax_amt', 'numeric(23,2)', 'QBSHB', 126874),
        ('withhldg_tax_base_amount', 'numeric(23,2)', 'QSSHB', 126874),
        ('wbs_element', 'text', 'PROJK', 14751),
        ('w_tax_exempt_amount', 'numeric(23,2)', 'QSFBT', 126874),
        ('quantity', 'text', 'MENGE', 64075),
        ('profit_center', 'text', 'PRCTR', 78693),
        ('posting_period', 'text', 'MONAT', 126874),
        ('purchasing_document', 'text', 'EBELN', 42735),
        ('item_item', 'text', 'Item', 42735),
        ('line_item_id', 'text', 'BUZID', 65441),
        ('general_ledger_amount', 'numeric(23,2)', 'PSWBT', 126874),
        ('general_ledger_currency', 'text', 'PSWSL', 126874),
        ('fiscal_year', 'text', 'GJAHR', 126874),
        ('document_currency', 'text', 'WAERS', 126874),
        ('document_status', 'text', 'BSTAT', 66),
        ('customer', 'text', 'KUNNR', 13),
        ('assignment', 'text', 'ZUONR', 37630),
        ('amount_in_loc_crcy_3', 'numeric(23,2)', 'DMBE3', 0),
        ('amount_in_doc_curr', 'numeric(23,2)', 'WRSHB', 126874),
        ('account', 'text', 'KONTO', 126874),
        ('account_id', 'text', 'HKTID', 0),
        ('account_type', 'text', 'KOART', 126874),
        ('asset', 'text', 'U_ANLN1', 583),
        ('itm_buzei', 'text', 'BUZEI', 126874),
        ('column_9', 'text', 'ZZAUFNR', 20309),
        ('column_10_zzvbund', 'text', 'ZZVBUND', 21499),
        ('ar_pledg', 'text', 'CESSION_KZ', 0),
        ('act', 'text', 'U_PSOZL', 0),
        ('alt_acct', 'text', 'U_LOKKT', 609),
        ('amount_eur', 'numeric(23,2)', 'ZZDMBE_EUR', 0),
        ('pc_amount', 'numeric(23,2)', 'PYAMT', 0),
        ('arrear', 'text', 'VERZN', 126874),
        ('arrers', 'text', 'VERZ1', 126874),
        ('bun', 'text', 'U_MEINS', 64075),
        ('bline_date', 'date', 'ZFBDT', 13),
        ('usage', 'text', 'WVERW', 0),
        ('bill_doc', 'text', 'VBELN', 0),
        ('branch', 'text', 'FILKD', 0),
        ('busa', 'text', 'GSBER', 24408),
        ('bp', 'text', 'BUPLA', 0),
        ('case_id', 'text', 'EXT_KEY', 0),
        ('disc_lc', 'numeric(23,2)', 'SKNTO', 126874),
        ('cash_disc_1_due', 'text', 'XDUE1', 0),
        ('stat_code', 'text', 'SYM_AUGP', 0),
        ('stat_icon', 'text', 'ICO_AUGP', 0),
        ('year_auggj', 'text', 'AUGGJ', 35578),
        ('clgi', 'numeric(23,2)', 'AGZEI', 126874),
        ('coll_inv', 'text', 'SAMNR', 0),
        ('contract', 'text', 'VERTN', 0),
        ('cont_type', 'text', 'VERTT', 0),
        ('ccar', 'text', 'KKBER', 0),
        ('cca_curr', 'text', 'KKBWR', 0),
        ('curr_eur', 'text', 'ZZHWAE_EUR', 0),
        ('curr_disc', 'numeric(23,2)', 'ASKTO', 126874),
        ('day1', 'numeric(23,2)', 'ZBD1T', 126874),
        ('day2', 'numeric(23,2)', 'ZBD2T', 126874),
        ('net', 'numeric(23,2)', 'ZBD3T', 126874),
        ('d_c', 'text', 'SHKZG', 126874),
        ('dd_pre_not', 'text', 'X_DD_PRENOTIF', 0),
        ('dd_icon_1', 'text', 'ICO_DUE1', 0),
        ('discount', 'numeric(23,2)', 'WSKTO', 126874),
        ('disc_base', 'numeric(23,2)', 'SKFBT', 126874),
        ('disc_1', 'numeric(23,3)', 'ZBD1P', 126874),
        ('disc_2', 'numeric(23,3)', 'ZBD2P', 126874),
        ('d', 'text', 'XSTRP', 0),
        ('ar', 'text', 'XARCH', 0),
        ('due_net', 'text', 'XDUEN', 0),
        ('area', 'text', 'MABER', 0),
        ('block', 'text', 'MANSP', 0),
        ('dunn_key', 'text', 'MSCHL', 0),
        ('dun', 'text', 'MANST', 0),
        ('exch_rate_kurse', 'numeric(23,5)', 'KURSE', 116901),
        ('entry_date', 'date', 'U_CPUDT', 126874),
        ('exch_rate_u_kursf', 'numeric(23,5)', 'U_KURSF', 36439),
        ('fixed', 'text', 'ZBFIX', 0),
        ('ftyp', 'text', 'VBEWA', 39146),
        ('type', 'text', 'REBZT', 0),
        ('fa', 'text', 'U_FKBER', 46887),
        ('group_acct', 'text', 'U_ALTKT', 77693),
        ('hedged_amt', 'text', 'ABSBT', 0),
        ('house_bk', 'text', 'U_HBKID', 2),
        ('ik1', 'text', 'DTWS1', 0),
        ('dtws2', 'text', 'DTWS2', 0),
        ('dtws3', 'text', 'DTWS3', 0),
        ('dtws4', 'text', 'DTWS4', 0),
        ('int_calc', 'numeric(23,2)', 'ZINSZ', 126874),
        ('mandate_date_madat', 'date', 'MADAT', 0),
        ('mandate_propmano', 'text', 'PROPMANO', 0),
        ('mand_ref', 'text', 'MNDID', 0),
        ('material', 'text', 'U_MATNR', 47749),
        ('mca_run_id', 'text', 'RUNID', 0),
        ('name', 'text', 'U_NAME1', 0),
        ('offset_account_name', 'text', 'ZZGKONT_LTXT', 115294),
        ('np', 'text', 'XNEGP', 0),
        ('net_due_dt', 'date', 'FAEDT', 13),
        ('dd_icon', 'text', 'ICO_DUE', 0),
        ('order_number', 'text', 'AUFNR', 13611),
        ('parked_by', 'text', 'U_PPNAM', 3574),
        ('payer', 'text', 'U_EMPFB', 0),
        ('pbk', 'text', 'ZLSPR', 0),
        ('pmnt_date', 'date', 'ZALDT', 13),
        ('pm', 'text', 'ZLSCH', 0),
        ('pymt_order', 'text', 'PYORD', 0),
        ('paymt_ref', 'text', 'KIDNO', 0),
        ('ps', 'text', 'XPYPR', 0),
        ('pers_no', 'text', 'U_PERNR', 0),
        ('itm_rfzei', 'text', 'RFZEI', 0),
        ('pcurr', 'text', 'PYCUR', 0),
        ('pmtmthsu', 'text', 'UZAWE', 0),
        ('postng_day', 'text', 'U_PSOBT', 0),
        ('processor', 'text', 'PROCESSOR', 0),
        ('rcd', 'text', 'RSTGR', 0),
        ('reference_key', 'text', 'U_AWKEY', 126874),
        ('ref_tran', 'text', 'U_AWTYP', 126874),
        ('cust_disputed', 'text', 'CDIS_BELNR', 0),
        ('reversal_u_xreversal', 'text', 'U_XREVERSAL', 15224),
        ('reverse_clearing', 'text', 'XRAGL', 31),
        ('reversal_u_stblg', 'text', 'U_STBLG', 15224),
        ('sales_doc', 'text', 'VBEL2', 0),
        ('item_posn2', 'text', 'POSN2', 0),
        ('cbnkin', 'text', 'U_LZBKZ', 0),
        ('slno', 'text', 'ETEN2', 0),
        ('sect_code', 'text', 'SECCO', 0),
        ('settlement', 'text', 'CCBTC', 0),
        ('sort', 'text', 'SORT', 126874),
        ('spg_l', 'text', 'UMSKS', 0),
        ('sg', 'text', 'UMSKZ', 0),
        ('status', 'text', 'STAT_ORDERNO_TEXT', 0),
        ('sno', 'text', 'U_ANLN2', 583),
        ('rep_date', 'date', 'U_VATDATE', 0),
        ('payt', 'text', 'ZTERM', 0),
        ('priority', 'text', 'PRIORITY_TEXT', 0),
        ('id', 'text', 'TDID', 942),
        ('texts', 'text', 'XTEXT', 942),
        ('tcode', 'text', 'U_TCODE', 125456),
        ('tty', 'text', 'U_BEWAR', 39177),
        ('uuid', 'text', 'ZZUUID', 0),
        ('user_id', 'text', 'U_SNAME', 0),
        ('val_amnt', 'numeric(23,2)', 'BWWRT', 126874),
        ('val_amt_3', 'text', 'BWWR3', 0),
        ('val_amt_2', 'numeric(23,2)', 'BWWR2', 126874),
        ('value_date', 'date', 'VALUT', 110756),
        ('vendor', 'text', 'LIFNR (SAP)', 0),
        ('wbssettrul', 'text', 'ZZPS_PSP_PNR', 0),
        ('year_u_stjah', 'text', 'U_STJAH', 15224),
        ('column_8_zzprojk', 'text', 'ZZPROJK', 5655),
        ('column_10_zzkostl', 'text', 'ZZKOSTL', 8700),
        ('column_8_zzprctr', 'text', 'ZZPRCTR', 31653),
]

FBL5N_COLUMNS: list[tuple[str, str, str, int]] = [
        ('cleared_open_items_symbol_icon', 'text', 'ICO_AUGP', 0),
        ('assignment', 'text', 'ZUONR', 504),
        ('document_number', 'text', 'BELNR', 830),
        ('document_type', 'text', 'BLART', 830),
        ('document_date', 'date', 'BLDAT', 830),
        ('special_g_l_ind', 'text', 'UMSKZ', 13),
        ('net_due_date_symbol', 'text', 'ICO_DUE', 0),
        ('amount_in_local_currency', 'numeric(23,2)', 'DMSHB', 830),
        ('local_currency', 'text', 'HWAER', 830),
        ('clearing_document', 'text', 'AUGBL', 774),
        ('text', 'text', 'SGTXT', 760),
        ('asset', 'text', 'ANLN1', 0),
        ('asset_subnumber', 'text', 'ANLN2', 0),
        ('order_number', 'text', 'AUFNR', 0),
        ('clearing_date', 'date', 'AUGDT', 774),
        ('posting_key', 'text', 'BSCHL', 830),
        ('doc_status', 'text', 'BSTAT', 0),
        ('posting_date', 'date', 'BUDAT', 830),
        ('line_item', 'text', 'BUZEI', 830),
        ('valuated_amount', 'numeric(23,2)', 'BWWRT', 830),
        ('valuated_amt_loc_curr_2', 'numeric(23,2)', 'BWWR2', 830),
        ('valuated_amt_loc_curr_3', 'numeric(23,2)', 'BWWR3', 830),
        ('amount_in_loc_curr_2', 'numeric(23,2)', 'DMBE2', 830),
        ('local_currency_2', 'text', 'HWAE2', 830),
        ('amt_in_loc_curr_3', 'numeric(23,2)', 'DMBE3', 830),
        ('local_currency_3', 'text', 'HWAE3', 0),
        ('schedule_line_number', 'numeric(23,2)', 'ETEN2', 830),
        ('net_due_date', 'date', 'FAEDT', 830),
        ('branch_account', 'text', 'FILKD', 0),
        ('fiscal_year', 'text', 'GJAHR', 830),
        ('business_area', 'text', 'GSBER', 0),
        ('year_month', 'text', 'JAMON', 830),
        ('account_type', 'text', 'KOART', 830),
        ('account', 'text', 'KONTO', 830),
        ('cost_center', 'text', 'KOSTL', 0),
        ('dunning_area', 'text', 'MABER', 0),
        ('last_dunned', 'text', 'MADAT', 0),
        ('dunning_block', 'text', 'MANSP', 0),
        ('dunning_level', 'numeric(23,2)', 'MANST', 830),
        ('posting_period', 'text', 'MONAT', 830),
        ('dunning_key', 'text', 'MSCHL', 0),
        ('tax_code', 'text', 'MWSKZ', 12),
        ('sales_document_item', 'numeric(23,2)', 'POSN2', 830),
        ('profit_center', 'text', 'PRCTR', 0),
        ('withholding_tax_amnt', 'numeric(23,2)', 'QBSHB', 830),
        ('w_tax_exempt_amount', 'numeric(23,2)', 'QSFBT', 830),
        ('withhldg_tax_base_amount', 'numeric(23,2)', 'QSSHB', 830),
        ('invoice_reference', 'text', 'REBZG', 830),
        ('collective_invoice', 'numeric(23,2)', 'SAMNR', 830),
        ('debit_credit_ind', 'text', 'SHKZG', 830),
        ('discount_base_amount', 'numeric(23,2)', 'SKFBT', 830),
        ('discount_amount', 'numeric(23,2)', 'WSKTO', 830),
        ('cash_disc_amt_lc', 'numeric(23,2)', 'SKNTO', 830),
        ('sp_g_l_trans_type', 'text', 'UMSKS', 13),
        ('pmt_meth_supplement', 'text', 'UZAWE', 0),
        ('value_date', 'date', 'VALUT', 0),
        ('sales_document', 'text', 'VBEL2', 0),
        ('billing_document', 'text', 'VBELN', 0),
        ('flow_type', 'text', 'VBEWA', 0),
        ('trading_partner', 'text', 'VBUND', 65),
        ('contract_number', 'text', 'VERTN', 0),
        ('contract_type', 'text', 'VERTT', 0),
        ('arrears_for_discount_1', 'text', 'VERZ1', 830),
        ('arrears_after_net_due_days', 'text', 'VERZN', 830),
        ('plant', 'text', 'WERKS', 0),
        ('amount_in_doc_curr', 'numeric(23,2)', 'WRSHB', 830),
        ('document_currency', 'text', 'WAERS', 830),
        ('bill_exchange_usage', 'text', 'WVERW', 0),
        ('reference', 'text', 'XBLNR', 766),
        ('payment_date', 'date', 'ZALDT', 830),
        ('discount_percent_1', 'numeric(23,2)', 'ZBD1P', 830),
        ('days_1', 'text', 'ZBD1T', 830),
        ('disputed_item', 'text', 'XSTRP', 0),
        ('discount_percent_2', 'numeric(23,2)', 'ZBD2P', 830),
        ('days_2', 'numeric(23,2)', 'ZBD2T', 830),
        ('days_net', 'numeric(23,2)', 'ZBD3T', 830),
        ('baseline_payment_dte', 'date', 'ZFBDT', 830),
        ('int_calc_numerator', 'numeric(23,2)', 'ZINSZ', 830),
        ('payment_method', 'text', 'ZLSCH', 0),
        ('payment_block', 'text', 'ZLSPR', 0),
        ('terms_of_payment', 'text', 'ZTERM', 416),
        ('reference_key_1', 'text', 'XREF1', 0),
        ('reference_key_2', 'text', 'XREF2', 0),
        ('document_archived', 'text', 'XARCH', 0),
        ('reason_code', 'text', 'RSTGR', 0),
        ('current_cash_disc_amount', 'numeric(23,2)', 'ASKTO', 830),
        ('eff_exchange_rate', 'numeric(23,5)', 'KURSE', 830),
        ('follow_on_doc_type', 'text', 'REBZT', 41),
        ('general_ledger_currency', 'text', 'PSWSL', 830),
        ('general_ledger_amount', 'numeric(23,2)', 'PSWBT', 830),
        ('g_l_account', 'text', 'HKONT', 830),
        ('negative_posting', 'text', 'XNEGP', 0),
        ('fixed', 'text', 'ZBFIX', 0),
        ('pmnt_card_line_item', 'numeric(23,2)', 'RFZEI', 830),
        ('settlement_run', 'text', 'CCBTC', 0),
        ('credit_control_area', 'text', 'KKBER', 0),
        ('reference_key_3', 'text', 'XREF3', 478),
        ('instruction_1', 'numeric(23,2)', 'DTWS1', 830),
        ('instruction_2', 'numeric(23,2)', 'DTWS2', 830),
        ('instruction_3', 'numeric(23,2)', 'DTWS3', 830),
        ('offsett_account_type', 'text', 'GKART', 808),
        ('instruction_4', 'numeric(23,2)', 'DTWS4', 830),
        ('hedged_amount', 'numeric(23,2)', 'ABSBT', 830),
        ('credit_control_area_currency', 'text', 'KKBWR', 0),
        ('wbs_element', 'text', 'PROJK', 0),
        ('payment_sent', 'text', 'XPYPR', 0),
        ('payment_reference', 'text', 'KIDNO', 0),
        ('business_place', 'text', 'BUPLA', 0),
        ('direct_debit_pre_notification', 'text', 'X_DD_PRENOTIF', 0),
        ('section_code', 'text', 'SECCO', 0),
        ('pmnt_currency', 'text', 'PYCUR', 0),
        ('amt_in_payment_currency', 'numeric(23,2)', 'PYAMT', 830),
        ('payment_order', 'text', 'PYORD', 0),
        ('texts_exist', 'text', 'XTEXT', 374),
        ('offsetting_acct_no', 'text', 'GKONT', 830),
        ('text_id', 'text', 'TDID', 374),
        ('due_net', 'text', 'XDUEN', 519),
        ('cash_disc_1_due', 'text', 'XDUE1', 519),
        ('reverse_clearing', 'text', 'XRAGL', 0),
        ('accts_rble_pled_ind', 'text', 'CESSION_KZ', 0),
        ('cleared_open_items_symbol_code', 'text', 'SYM_AUGP', 0),
        ('discount_1_due_date_symbol', 'text', 'ICO_DUE1', 0),
        ('sort_key', 'text', 'SORT', 830),
        ('line_item_id', 'text', 'BUZID', 0),
        ('clearing_fiscal_year', 'text', 'AUGGJ', 774),
        ('clearing_item', 'numeric(23,2)', 'AGZEI', 830),
        ('mca_run_id', 'numeric(23,2)', 'RUNID', 830),
        ('mandate_reference', 'text', 'MNDID', 0),
        ('case_id', 'text', 'EXT_KEY', 0),
        ('processor', 'text', 'PROCESSOR', 0),
        ('text_for_priority', 'text', 'PRIORITY_TEXT', 0),
        ('status', 'text', 'STAT_ORDERNO_TEXT', 0),
        ('related_inv_is_customer_disputed', 'text', 'CDIS_BELNR', 0),
        ('mandate_propmano', 'text', 'PROPMANO', 0),
        ('name_of_offsetting_account', 'text', 'ZZGKONT_LTXT', 808),
        ('zzvbund', 'text', 'ZZVBUND', 49),
        ('zzkostl', 'text', 'ZZKOSTL', 95),
        ('zzaufnr', 'text', 'ZZAUFNR', 0),
        ('zzprojk', 'text', 'ZZPROJK', 317),
        ('zzprctr', 'text', 'ZZPRCTR', 413),
        ('amount_in_euros', 'numeric(23,2)', 'ZZDMBE_EUR', 830),
        ('currency_eur', 'text', 'ZZHWAE_EUR', 0),
        ('wbs_settlement_rule', 'text', 'ZZPS_PSP_PNR', 0),
        ('unique_identifier', 'text', 'ZZUUID', 0),
        ('vendor_lifnr', 'text', 'LIFNR', 0),
        ('reference_key', 'text', 'U_AWKEY', 830),
        ('reference_transact', 'text', 'U_AWTYP', 830),
        ('document_header_text', 'text', 'U_BKTXT', 654),
        ('entry_date', 'date', 'U_CPUDT', 830),
        ('exchange_rate', 'numeric(23,5)', 'U_KURSF', 57),
        ('parked_by', 'text', 'U_PPNAM', 14),
        ('posting_day', 'text', 'U_PSOBT', 0),
        ('actual_posting', 'text', 'U_PSOZL', 0),
        ('user_name_sname', 'text', 'U_SNAME', 0),
        ('reversed_with', 'text', 'U_STBLG', 68),
        ('year', 'text', 'U_STJAH', 68),
        ('transaction_code', 'text', 'U_TCODE', 830),
        ('user_name_usnam', 'text', 'U_USNAM', 830),
        ('tax_reporting_date', 'date', 'U_VATDATE', 0),
        ('reversal_indicator', 'text', 'U_XREVERSAL', 68),
        ('name_1', 'text', 'U_NAME1', 0),
        ('group_account_number', 'text', 'U_ALTKT', 565),
        ('transaction_type', 'text', 'U_BEWAR', 538),
        ('purchasing_document', 'text', 'U_EBELN', 0),
        ('item', 'numeric(23,2)', 'U_EBELP', 830),
        ('payee_er', 'text', 'U_EMPFB', 0),
        ('functional_area', 'text', 'U_FKBER', 0),
        ('house_bank', 'text', 'U_HBKID', 0),
        ('customer', 'text', 'U_KUNNR', 830),
        ('vendor_u_lifnr', 'text', 'U_LIFNR', 0),
        ('alternative_account_no', 'text', 'U_LOKKT', 0),
        ('scb_indicator', 'text', 'U_LZBKZ', 0),
        ('material', 'text', 'U_MATNR', 0),
        ('base_unit_of_measure', 'text', 'U_MEINS', 0),
        ('quantity', 'numeric(23,2)', 'U_MENGE', 830),
        ('personnel_number', 'numeric(23,2)', 'U_PERNR', 830),
]


_TABLES: dict[str, list[tuple[str, str, str, int]]] = {
    "fbl1n": FBL1N_COLUMNS,
    "fbl3n": FBL3N_COLUMNS,
    "fbl5n": FBL5N_COLUMNS,
}

#: Columns every table carries regardless of T-Code: the identity the RLS
#: policy filters on, and the provenance that makes a row traceable to the
#: import that produced it. `company_code` and `source_system` are NOT
#: NULL because a NULL in either would be invisible to the policy
#: predicate - an unscoped row, which is the defect this project already
#: measured once.
#:
#: `company_code` here IS the delivered BUKRS column, not a second copy
#: of it. Measured 2026-12-06: each of the four deliverables carries
#: exactly ONE distinct company code in every row, equal to the company
#: its dataset declares (6400 x 1,392,252; 1885 x 126,874 / 11,688 /
#: 830). Storing it twice would allow the policy column and the business
#: column to disagree, and CLAUDE.md records that authorization must
#: resolve on BUKRS and never on a lookalike.
_SPINE = """
    fact_id               bigserial PRIMARY KEY,
    t_code                varchar(16)  NOT NULL,
    source_system         varchar(32)  NOT NULL,
    company_code          varchar(8)   NOT NULL,
    dataset_version_id    varchar(64),
    import_run_id         varchar(64),
    source_file_id        varchar(128),
    mapping_version       varchar(32),
    source_record_number  bigint,
    created_at            timestamptz  NOT NULL DEFAULT now()
"""


def _create(table: str, cols: list[tuple[str, str, str, int]]) -> None:
    qualified = f"sap_fi.{table}"
    body = ",\n".join(f"    {name} {sqltype}" for name, sqltype, _t, _p in cols)
    op.execute(f"CREATE TABLE {qualified} (\n{_SPINE},\n{body}\n)")

    # The T-Code is fixed per table, so a row of the wrong T-Code cannot
    # be stored. This is the constraint that makes "no link between
    # T-Codes" structural rather than a convention.
    op.execute(
        f"ALTER TABLE {qualified} ADD CONSTRAINT {table}_t_code_fixed "
        f"CHECK (t_code = '{table.upper()}')"
    )

    op.execute(f"ALTER TABLE {qualified} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {qualified} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {table}_company_scope ON {qualified} "
        f"FOR SELECT USING ({_SCOPE})"
    )
    op.execute(
        f"CREATE POLICY {table}_insert_scope ON {qualified} "
        f"FOR INSERT WITH CHECK ({_SCOPE})"
    )
    op.execute(f"GRANT SELECT ON {qualified} TO sap_app, sap_reporting")
    op.execute(f"GRANT SELECT, INSERT ON {qualified} TO sap_worker")
    op.execute(
        f"GRANT USAGE, SELECT ON SEQUENCE sap_fi.{table}_fact_id_seq "
        f"TO sap_worker"
    )
    op.execute(
        f"CREATE TRIGGER trg_fence_{table} BEFORE INSERT OR UPDATE "
        f"ON {qualified} FOR EACH ROW EXECUTE FUNCTION "
        f"sap_config.assert_import_fence('import_run_id', 'column')"
    )

    # Scope first in every index: the policy predicate is evaluated on
    # every read, so the leading columns match how the table is queried.
    op.execute(
        f"CREATE INDEX ix_{table}_scope ON {qualified} "
        f"(company_code, source_system)"
    )
    op.execute(
        f"CREATE INDEX ix_{table}_run ON {qualified} (import_run_id)"
    )
    op.execute(
        f"CREATE INDEX ix_{table}_version ON {qualified} "
        f"(dataset_version_id)"
    )

    op.execute(
        f"COMMENT ON TABLE {qualified} IS "
        f"'Archived {table.upper()} line items, one table per T-Code "
        f"(owner 2026-12-06). Read-only historical data; no join to any "
        f"other T-Code. {len(cols)} delivered business columns, measured "
        f"from the delivered headers. Created EMPTY by revision 0036.'"
    )
    for name, _sqltype, tech, populated in cols:
        note = (
            f"SAP field {tech}. " if tech != "-" else
            "SAP field not identified in this dataset column map. "
        )
        body = (
            f"{note}Measured populated rows at import planning: "
            f"{populated:,}. SOURCED from the delivered extract."
        )
        # Escape for a SQL string literal. An apostrophe in a comment
        # ("this dataset's column map") ended the literal and produced
        # `syntax error at or near "s"`; doubling it is the fix, and it
        # holds for any future comment text.
        literal = body.replace("'", "''")
        op.execute(f"COMMENT ON COLUMN {qualified}.{name} IS '{literal}'")


def upgrade() -> None:
    for table, cols in _TABLES.items():
        _create(table, cols)


def downgrade() -> None:
    # REFUSE rather than discard archived financial records: no script
    # reloads them, and the SAP system they came from is decommissioned.
    # Static SQL, no interpolation - the table names are fixed here.
    op.execute(
        """
        DO $$
        DECLARE n bigint;
        BEGIN
            SELECT (SELECT count(*) FROM sap_fi.fbl1n)
                 + (SELECT count(*) FROM sap_fi.fbl3n)
                 + (SELECT count(*) FROM sap_fi.fbl5n)
              INTO n;
            IF n > 0 THEN
                RAISE EXCEPTION
                    'refusing to drop the per-T-Code fact tables: they hold '
                    '% rows of archived SAP records, which no script can '
                    'reload. Remove them deliberately first.',
                    n USING ERRCODE = 'restrict_violation';
            END IF;
        END $$;
        """
    )
    op.execute("DROP TABLE IF EXISTS sap_fi.fbl5n")
    op.execute("DROP TABLE IF EXISTS sap_fi.fbl3n")
    op.execute("DROP TABLE IF EXISTS sap_fi.fbl1n")
