"""Rebuild financial_accounting.fbl1n / fbl3n / fbl5n from the VERIFIED package dictionaries.

Revision ID: 0061
Revises: 0060

Reversibility: REVERSIBLE while empty. Both directions REFUSE if any of the
three tables holds a row: they would hold archived financial records from a
decommissioned SAP system, and no script reloads them. The downgrade
re-creates the 0036 tables exactly as 0040 left them (same columns, types,
comments, policies, trigger, indexes and grants), using 0036's own column
lists so there is one definition of the old shape, not two.

Large-table impact: NONE. All three tables are EMPTY (the 2026-12-09 rebuild
of historical_data loaded nothing). No other table is altered.

WHY REBUILD (owner 2026-12-09: "each tcode create new import and import properly")
-------------------------------------------------------------------------------
The old FI import chains are deleted. The verification session has cleared
the processed packages `Data/FBL1N`, `Data/FBL3N` and `Data/FBL5N`, comparing
them cell by cell against their sources. Those packages, not the raw
deliverables, are what is imported now. The 0036 tables could not hold them
properly. Measured 2026-12-09 against the live catalog:

* Every package column pairs with a 0036 column by SAP technical name
  (FBL1N 176/176, FBL3N 175 + EBELP/U_LIFNR in two unnamed columns,
  FBL5N 176/176). But 0036's names came from the deliverable labels and
  disagree ACROSS T-Codes: one SAP field EBELP is `item` in FBL1N/FBL5N
  and `item_item` in FBL3N, and DTWS1 is `instruction_1` in FBL1N but
  `ik1` in FBL3N. The package uses ONE English name per SAP field across
  all three T-Codes, which is the application standard (Q17).
* Types: 0036 stored integer item numbers as numeric(23,2) and some dates
  (MADAT) as text, because the raw deliverables could not be typed
  safely. The package is typed, and the full population was profiled
  against the package's declared types on 2026-12-09. The result was
  0 values that violate their type over 1,403,940 + 126,874 + 830 rows.
  Integer columns hold 0 values with a leading zero, so integer typing
  loses nothing that the package carries. Each numeric magnitude fits
  its precision.
* The package carries EVIDENCE the 0036 tables have no column for: the
  raw currency code behind RMB->CNY (Q19), the verbatim indirect exchange
  rate behind `1/X`, the raw value of every anomalous date, and
  data-quality notes. Without these columns the importer would have to
  drop them, and silent field loss is forbidden.

TYPES
-----
The package dictionary's type is used as-is, with ONE exception: monetary
amounts (package numeric(15,2) / numeric(13,2)) are numeric(23,2), the
application standard. Widening is lossless. The non-monetary numerics keep
their measured scale: rates numeric(12,5), percentages numeric(6,3),
quantity numeric(15,3).

WHAT IS NOT A COLUMN
--------------------
* Package `company_code` (BUKRS) IS the spine `company_code`, which the
  RLS policy filters on. It is never stored twice (0036's rule).
* Package `id` is a per-FILE row counter. Both FBL1N files restart at 1,
  so it identifies nothing. The row's identity is
  `source_file_name` + `source_row_number`, which ARE stored.
* Package `created_at` is replaced by the spine's own `created_at`.

The populated counts in the column comments were measured over the full
verified files on 2026-12-09.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Final

from alembic import op

revision = "0061"
down_revision = "0060"
branch_labels = None
depends_on = None

SCHEMA: Final = "financial_accounting"

_SCOPE: Final = """
    company_code = ANY (
        string_to_array(current_setting('app.company_codes', true), ',')
    )
    AND source_system = ANY (
        string_to_array(current_setting('app.source_systems', true), ',')
    )
"""

_SPINE: Final = """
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

#: Evidence columns: package provenance, NOT SAP data. Each comment says so,
#: and none starts with "SAP field", so the read path never mistakes one for
#: a business column.
EVIDENCE_COMMENT: Final[dict[str, str]] = {
    "source_company_code": "PACKAGE EVIDENCE, not SAP data: the company code as delivered, before normalisation.",
    "source_file_name": "PACKAGE EVIDENCE, not SAP data: the delivered extract file this row came from.",
    "source_row_number": "PACKAGE EVIDENCE, not SAP data: the row number inside source_file_name.",
    "source_duplicate_status": "PACKAGE EVIDENCE, not SAP data: the extraction tool duplicate classification (UNIQUE / POSSIBLE_DUPLICATE_POSTING). Nothing was deleted on it.",
    "source_duplicate_group": "PACKAGE EVIDENCE, not SAP data: the extraction tool duplicate group id.",
    "source_check_status": "PACKAGE EVIDENCE, not SAP data: the extraction tool row check status.",
    "source_document_currency_code": "PACKAGE EVIDENCE, not SAP data: the document currency code as delivered, when it was normalised (RMB -> CNY, Q19).",
    "source_general_ledger_currency_code": "PACKAGE EVIDENCE, not SAP data: the G/L currency code as delivered, when it was normalised (RMB -> CNY, Q19).",
    "source_exchange_rate_raw": "PACKAGE EVIDENCE, not SAP data: the verbatim SAP indirect quotation (/X) behind document_exchange_rate = 1/X.",
    "anomalous_date_fields_json": "PACKAGE EVIDENCE, not SAP data: the verbatim source value of every anomalous date cell in this row, keyed by SAP field, whether the typed column was set NULL or year-corrected.",
    "data_quality_notes": "PACKAGE EVIDENCE, not SAP data: the package data-quality note for this row.",
    "sap_source_table_code": "PACKAGE EVIDENCE: the SAP table the line came from (BSID open / BSAD cleared), as recorded by the extraction.",
}

FBL1N_COLUMNS: Final[list[tuple[str, str, str, str, int]]] = [
    ('accounting_document_number', 'varchar(10)', 'BELNR', 'Document Number', 1403940),
    ('general_ledger_account_number', 'varchar(10)', 'HKONT', 'G/L Account', 1403940),
    ('account_number', 'varchar(10)', 'KONTO', 'Account', 1403940),
    ('group_account_number', 'varchar(10)', 'U_ALTKT', 'Group Account Number', 706592),
    ('document_type_code', 'varchar(2)', 'BLART', 'Document Type', 1403940),
    ('reference_document_number', 'varchar(32)', 'XBLNR', 'Reference', 1118214),
    ('entry_date', 'date', 'U_CPUDT', 'Entry Date', 1403940),
    ('document_date', 'date', 'BLDAT', 'Document Date', 1403933),
    ('net_due_date', 'date', 'FAEDT', 'Net Due Date / Net due date', 1401897),
    ('posting_date', 'date', 'BUDAT', 'Posting Date', 1403940),
    ('payment_date', 'date', 'ZALDT', 'Payment Date / Payment date', 1401897),
    ('clearing_date', 'date', 'AUGDT', 'Clearing Date / Clearing date', 1391803),
    ('posting_period', 'smallint', 'MONAT', 'Posting Period', 1403940),
    ('fiscal_year', 'smallint', 'GJAHR', 'Fiscal Year', 1403940),
    ('fiscal_year_month', 'varchar(7)', 'JAMON', 'Year/Month / Year/month', 1403940),
    ('document_currency_amount', 'numeric(23,2)', 'WRSHB', 'Amount in Doc. Curr. / Amount in doc. curr.', 1403940),
    ('document_currency_code', 'varchar(3)', 'WAERS', 'Document Currency / Document currency', 1403940),
    ('local_currency_amount', 'numeric(23,2)', 'DMSHB', 'Amount in Local Currency / Amount in local currency', 1403940),
    ('local_currency_code', 'varchar(3)', 'HWAER', 'Local Currency', 1403940),
    ('profit_center_code', 'varchar(10)', 'PRCTR', 'Profit Center', 387209),
    ('clearing_document_number', 'varchar(10)', 'AUGBL', 'Clearing Document', 1391803),
    ('cost_center_code', 'varchar(10)', 'KOSTL', 'Cost Center', 2565),
    ('entered_by_username', 'varchar(12)', 'U_USNAM', 'User Name / User name', 1403940),
    ('invoice_reference_document_number', 'varchar(10)', 'REBZG', 'Invoice Reference / Invoice reference', 1403940),
    ('withholding_tax_base_amount', 'numeric(23,2)', 'QSSHB', 'Withhldg Tax Base Amount / Withhldg tax base amount', 1403940),
    ('withholding_tax_amount', 'numeric(23,2)', 'QBSHB', 'Withholding Tax Amt / Withholding tax amnt', 1403940),
    ('vendor_account_number', 'varchar(10)', 'LIFNR', 'Vendor', 1390355),
    ('cleared_open_item_status_icon', 'varchar(20)', 'ICO_AUGP', 'Cleared/open items symbol', 11688),
    ('line_item_text', 'varchar(64)', 'SGTXT', 'Text', 970924),
    ('assignment_number', 'varchar(24)', 'ZUONR', 'Assignment', 797743),
    ('document_header_text', 'varchar(32)', 'U_BKTXT', 'Document Header Text', 462420),
    ('object_reference_key', 'varchar(24)', 'U_AWKEY', 'Reference Key', 1403940),
    ('transaction_type_code', 'varchar(4)', 'U_BEWAR', 'Transaction Type', 670373),
    ('purchasing_document_number', 'varchar(10)', 'EBELN', 'Purchasing Document', 10187),
    ('wbs_element_code', 'varchar(24)', 'PROJK', 'WBS element', 11993),
    ('secondary_username', 'varchar(12)', 'U_SNAME', 'User Name', 0),
    ('negative_posting_indicator', 'varchar(4)', 'XNEGP', 'Negative posting', 0),
    ('trading_partner_company_id', 'varchar(6)', 'VBUND', 'Trading Partner', 68436),
    ('payment_terms_fixed_indicator', 'varchar(2)', 'ZBFIX', 'Fixed', 1),
    ('payment_block_key', 'varchar(2)', 'ZLSPR', 'Payment Block', 229609),
    ('payment_card_item_number', 'integer', 'RFZEI', 'Pmnt card line item', 1392252),
    ('payment_card_settlement_run', 'varchar(16)', 'CCBTC', 'Settlement run', 0),
    ('credit_control_area_code', 'varchar(4)', 'KKBER', 'Credit Control Area', 1392252),
    ('reference_key_three', 'varchar(20)', 'XREF3', 'Reference Key 3', 12715),
    ('instruction_key_one', 'integer', 'DTWS1', 'Instruction 1', 1392252),
    ('instruction_key_two', 'integer', 'DTWS2', 'Instruction 2', 1392252),
    ('instruction_key_three', 'integer', 'DTWS3', 'Instruction 3', 1392252),
    ('instruction_key_four', 'integer', 'DTWS4', 'Instruction 4', 1392252),
    ('hedged_amount', 'numeric(23,2)', 'ABSBT', 'Hedged amount', 1392252),
    ('credit_control_area_currency_code', 'varchar(3)', 'KKBWR', 'Credit control area currency', 1392252),
    ('payment_sent_indicator', 'varchar(4)', 'XPYPR', 'Payment sent', 0),
    ('payment_reference', 'varchar(32)', 'KIDNO', 'Payment reference', 11791),
    ('business_place_code', 'varchar(4)', 'BUPLA', 'Business Place', 857722),
    ('general_ledger_amount', 'numeric(23,2)', 'PSWBT', 'General ledger amount', 1403940),
    ('cash_discount_percent_one', 'numeric(6,3)', 'ZBD1P', 'Discount Percent 1', 1403940),
    ('cash_discount_days_one', 'smallint', 'ZBD1T', 'Days 1', 1403940),
    ('cash_discount_percent_two', 'numeric(6,3)', 'ZBD2P', 'Discount Percent 2', 1403940),
    ('cash_discount_days_two', 'smallint', 'ZBD2T', 'Days 2', 1403940),
    ('net_payment_terms_days', 'smallint', 'ZBD3T', 'Days net', 1403940),
    ('baseline_payment_date', 'date', 'ZFBDT', 'Baseline Payment Dte', 1401897),
    ('interest_calculation_numerator', 'numeric(23,2)', 'ZINSZ', 'Int.calc.numerator', 1403940),
    ('payment_method_code', 'varchar(2)', 'ZLSCH', 'Payment Method', 186999),
    ('payment_terms_key', 'varchar(4)', 'ZTERM', 'Terms of Payment', 901263),
    ('reference_key_one', 'varchar(16)', 'XREF1', 'Reference Key 1', 1101),
    ('reference_key_two', 'varchar(16)', 'XREF2', 'Reference Key 2', 180),
    ('document_archived_indicator', 'varchar(4)', 'XARCH', 'Document archived / Archived', 0),
    ('payment_reason_code', 'varchar(4)', 'RSTGR', 'Reason code', 0),
    ('current_cash_discount_amount', 'numeric(23,2)', 'ASKTO', 'Current cash disc. amount', 1403940),
    ('effective_exchange_rate', 'numeric(12,5)', 'KURSE', 'Eff.exchange rate', 1403326),
    ('follow_on_document_type', 'varchar(2)', 'REBZT', 'Follow-on doc.type', 48414),
    ('general_ledger_currency_code', 'varchar(3)', 'PSWSL', 'General ledger currency', 1403940),
    ('document_exchange_rate', 'numeric(12,5)', 'U_KURSF', 'Exchange rate', 633415),
    ('parked_by_username', 'varchar(12)', 'U_PPNAM', 'Parked by', 8640),
    ('posting_day', 'varchar(16)', 'U_PSOBT', 'Posting Day', 0),
    ('actual_posting_indicator', 'varchar(8)', 'U_PSOZL', 'Actual posting', 0),
    ('reversal_document_number', 'varchar(10)', 'U_STBLG', 'Reversed with', 31470),
    ('reversal_fiscal_year', 'smallint', 'U_STJAH', 'Year', 31470),
    ('sap_transaction_code', 'varchar(12)', 'U_TCODE', 'Transaction Code', 1335282),
    ('reversal_status_indicator', 'varchar(2)', 'U_XREVERSAL', 'Reversal Indicator', 31470),
    ('vendor_display_name', 'varchar(64)', 'U_NAME1', 'Name 1 / Name', 0),
    ('functional_area_code', 'varchar(16)', 'U_FKBER', 'Functional Area', 0),
    ('customer_account_number', 'varchar(10)', 'U_KUNNR', 'Customer', 13585),
    ('line_item_vendor_account_number', 'varchar(10)', 'U_LIFNR', 'Vendor', 1390355),
    ('alternative_gl_account_number', 'varchar(10)', 'U_LOKKT', 'Alternative Account No.', 0),
    ('material_number', 'varchar(18)', 'U_MATNR', 'Material', 0),
    ('section_code', 'varchar(4)', 'SECCO', 'Section Code', 570919),
    ('payment_currency_code', 'varchar(3)', 'PYCUR', 'Pmnt currency', 6),
    ('payment_currency_amount', 'numeric(23,2)', 'PYAMT', 'Amt in payment currency', 1392252),
    ('payment_order_number', 'varchar(16)', 'PYORD', 'Payment order', 0),
    ('texts_exist_indicator', 'varchar(2)', 'XTEXT', 'Texts exist', 11197),
    ('text_id_code', 'varchar(4)', 'TDID', 'Text ID', 11197),
    ('due_net_indicator', 'varchar(2)', 'XDUEN', 'Due net', 825507),
    ('cash_discount_one_due_indicator', 'varchar(2)', 'XDUE1', 'Cash disc.1 due', 825510),
    ('reverse_clearing_indicator', 'varchar(2)', 'XRAGL', 'Reverse clearing', 31442),
    ('accounts_receivable_pledge_indicator', 'varchar(4)', 'CESSION_KZ', 'Accts rble pled.ind.', 0),
    ('line_item_identification_code', 'varchar(4)', 'BUZID', 'Line item ID', 0),
    ('clearing_fiscal_year', 'smallint', 'AUGGJ', 'Clearing Fiscal Year', 1391803),
    ('clearing_item_number', 'integer', 'AGZEI', 'Clearing item', 1403940),
    ('cleared_open_item_symbol_code', 'varchar(4)', 'SYM_AUGP', 'Cleared/open items symbol', 11688),
    ('net_due_date_status_icon', 'varchar(20)', 'ICO_DUE', 'Net due date symbol', 471),
    ('discount_one_due_date_icon', 'varchar(20)', 'ICO_DUE1', 'Discount 1 due date symbol', 471),
    ('sort_key', 'varchar(4)', 'SORT', 'Sort key', 1403940),
    ('purchasing_document_item_number', 'integer', 'EBELP', 'Item', 1392258),
    ('purchasing_schedule_line_number', 'integer', 'ETEN2', 'Schedule Line Number', 1392252),
    ('branch_account_number', 'varchar(10)', 'FILKD', 'Branch account', 0),
    ('business_area_code', 'varchar(4)', 'GSBER', 'Business Area', 520),
    ('account_type_code', 'varchar(1)', 'KOART', 'Account Type', 1403940),
    ('dunning_area_code', 'varchar(4)', 'MABER', 'Dunning Area', 0),
    ('last_dunned_date', 'date', 'MADAT', 'Last Dunned', 0),
    ('dunning_block_code', 'varchar(2)', 'MANSP', 'Dunning Block', 0),
    ('dunning_level', 'smallint', 'MANST', 'Dunning Level', 1392252),
    ('dunning_key', 'varchar(2)', 'MSCHL', 'Dunning Key', 0),
    ('tax_code', 'varchar(2)', 'MWSKZ', 'Tax code', 685952),
    ('third_local_currency_code', 'varchar(3)', 'HWAE3', 'Local currency 3', 0),
    ('asset_main_number', 'varchar(12)', 'ANLN1', 'Asset', 0),
    ('asset_subnumber', 'varchar(4)', 'ANLN2', 'Asset Subnumber', 369),
    ('internal_order_number', 'varchar(12)', 'AUFNR', 'Order', 646),
    ('direct_debit_prenotification_indicator', 'varchar(4)', 'X_DD_PRENOTIF', 'Direct Debit Pre-notification', 0),
    ('posting_key', 'varchar(2)', 'BSCHL', 'Posting Key', 1403940),
    ('document_status_code', 'varchar(2)', 'BSTAT', 'Doc.status', 28),
    ('line_item_number', 'integer', 'BUZEI', 'Line item', 1403940),
    ('valuated_local_currency_amount', 'numeric(23,2)', 'BWWRT', 'Valuated amount', 1403940),
    ('valuated_second_local_currency_amount', 'numeric(23,2)', 'BWWR2', 'Valuated amt loc.curr.2', 1403940),
    ('valuated_third_local_currency_amount', 'numeric(23,2)', 'BWWR3', 'Valuated amt loc. curr. 3', 1392252),
    ('second_local_currency_amount', 'numeric(23,2)', 'DMBE2', 'Amount in loc.curr.2', 1403940),
    ('second_local_currency_code', 'varchar(3)', 'HWAE2', 'Local currency 2', 1403940),
    ('third_local_currency_amount', 'numeric(23,2)', 'DMBE3', 'Amt in loc.curr. 3', 1392252),
    ('sales_document_item_number', 'integer', 'POSN2', 'Sales Document Item', 1392252),
    ('special_gl_transaction_type_code', 'varchar(2)', 'UMSKS', 'Sp.G/L trans.type', 107472),
    ('special_gl_indicator', 'varchar(2)', 'UMSKZ', 'Special G/L ind.', 107472),
    ('payment_method_supplement', 'varchar(4)', 'UZAWE', 'Pmt meth. supplement', 0),
    ('value_date', 'date', 'VALUT', 'Value Date', 0),
    ('sales_document_number', 'varchar(10)', 'VBEL2', 'Sales Document', 0),
    ('billing_document_number', 'varchar(10)', 'VBELN', 'Billing Document', 10804),
    ('flow_type_code', 'varchar(4)', 'VBEWA', 'Flow Type', 0),
    ('contract_number', 'varchar(16)', 'VERTN', 'Contract Number', 0),
    ('contract_type_code', 'varchar(4)', 'VERTT', 'Contract Type', 0),
    ('arrears_days_discount_one', 'integer', 'VERZ1', 'Arrears for discount 1', 1403940),
    ('arrears_days_after_net_due', 'integer', 'VERZN', 'Arrears after net due date', 1403940),
    ('plant_code', 'varchar(4)', 'WERKS', 'Plant', 0),
    ('bill_of_exchange_usage_code', 'varchar(2)', 'WVERW', 'Bill/Exchange Usage', 0),
    ('dispute_case_external_key', 'varchar(32)', 'EXT_KEY', 'Case ID', 0),
    ('disputed_item_indicator', 'varchar(4)', 'XSTRP', 'Disputed item', 0),
    ('mca_run_id', 'integer', 'RUNID', 'MCA Run ID', 1392252),
    ('case_processor_username', 'varchar(16)', 'PROCESSOR', 'Processor', 0),
    ('sepa_mandate_reference', 'varchar(35)', 'MNDID', 'Mandate Reference', 0),
    ('dispute_priority_description', 'varchar(64)', 'PRIORITY_TEXT', 'Text for Priority', 0),
    ('mandate_identifier', 'varchar(35)', 'PROPMANO', 'Mandate', 0),
    ('dispute_status_description', 'varchar(64)', 'STAT_ORDERNO_TEXT', 'Status', 0),
    ('collective_invoice_number', 'integer', 'SAMNR', 'Collective invoice', 1392252),
    ('debit_credit_indicator', 'varchar(1)', 'SHKZG', 'Debit/Credit Ind.', 1403940),
    ('cash_discount_base_amount', 'numeric(23,2)', 'SKFBT', 'Discount base amount', 1403940),
    ('cash_discount_document_amount', 'numeric(23,2)', 'WSKTO', 'Discount amount', 1403940),
    ('cash_discount_local_amount', 'numeric(23,2)', 'SKNTO', 'Cash disc. amt LC', 1403940),
    ('withholding_tax_exempt_amount', 'numeric(23,2)', 'QSFBT', 'W/tax exempt amount', 1403940),
    ('offsetting_account_type_code', 'varchar(1)', 'GKART', 'Offsett.account type', 1394408),
    ('offsetting_account_number', 'varchar(10)', 'GKONT', 'Offsetting acct no.', 1403912),
    ('payee_payer_account_number', 'varchar(10)', 'U_EMPFB', 'Payee/er / Payee', 0),
    ('disputed_related_invoice_number', 'varchar(10)', 'CDIS_BELNR', 'Related Inv. Is Customer-Disputed / Inv. Customer-Disp.', 0),
    ('offsetting_account_long_name', 'varchar(64)', 'ZZGKONT_LTXT', 'Name of offsetting account', 1394036),
    ('custom_trading_partner_company_id', 'varchar(6)', 'ZZVBUND', 'ZZVBUND', 61503),
    ('custom_cost_center_code', 'varchar(10)', 'ZZKOSTL', 'ZZKOSTL', 351357),
    ('custom_internal_order_number', 'varchar(12)', 'ZZAUFNR', 'ZZAUFNR', 14990),
    ('custom_wbs_element_code', 'varchar(24)', 'ZZPROJK', 'ZZPROJK', 237710),
    ('custom_profit_center_code', 'varchar(10)', 'ZZPRCTR', 'ZZPRCTR', 865951),
    ('custom_euro_amount', 'numeric(23,2)', 'ZZDMBE_EUR', 'Amount in euros', 1392252),
    ('custom_euro_currency_code', 'varchar(3)', 'ZZHWAE_EUR', 'Currency EUR', 0),
    ('wbs_settlement_rule_number', 'varchar(16)', 'ZZPS_PSP_PNR', 'WBS Settlement Rule', 0),
    ('custom_unique_identifier', 'varchar(36)', 'ZZUUID', 'Unique Identifier', 0),
    ('reference_transaction_code', 'varchar(5)', 'U_AWTYP', 'Reference Transact.', 1403940),
    ('tax_reporting_date', 'date', 'U_VATDATE', 'Tax Reporting Date', 0),
    ('house_bank_id', 'varchar(5)', 'U_HBKID', 'House Bank', 178009),
    ('state_central_bank_indicator', 'varchar(3)', 'U_LZBKZ', 'SCB Indicator', 306579),
    ('base_unit_of_measure_code', 'varchar(4)', 'U_MEINS', 'Base Unit of Measure', 0),
    ('line_item_quantity', 'numeric(15,3)', 'U_MENGE', 'Quantity', 1392252),
    ('personnel_number', 'integer', 'U_PERNR', 'Personnel Number', 1392252),
    ('source_company_code', 'varchar(4)', '-', '', 1403940),
    ('source_file_name', 'varchar(128)', '-', '', 1403940),
    ('source_row_number', 'integer', '-', '', 1403940),
    ('source_duplicate_status', 'varchar(32)', '-', '', 1403940),
    ('source_duplicate_group', 'varchar(16)', '-', '', 213),
    ('source_check_status', 'varchar(16)', '-', '', 1403940),
    ('source_document_currency_code', 'varchar(3)', '-', '', 479),
    ('source_general_ledger_currency_code', 'varchar(3)', '-', '', 496),
    ('source_exchange_rate_raw', 'varchar(16)', '-', '', 10),
    ('anomalous_date_fields_json', 'text', '-', '', 2128),
    ('data_quality_notes', 'varchar(256)', '-', '', 2670),
]


FBL3N_COLUMNS: Final[list[tuple[str, str, str, str, int]]] = [
    ('accounting_document_number', 'varchar(10)', 'BELNR', 'Document Number', 126874),
    ('document_date', 'date', 'BLDAT', 'Document Date', 126874),
    ('posting_date', 'date', 'BUDAT', 'Posting Date', 126874),
    ('cost_center_code', 'varchar(10)', 'KOSTL', 'Cost Center', 38994),
    ('plant_code', 'varchar(4)', 'WERKS', 'Plant', 63835),
    ('entered_by_username', 'varchar(12)', 'USNAM', 'User Name', 126874),
    ('document_type_code', 'varchar(2)', 'BLART', 'Document Type', 126874),
    ('posting_key', 'varchar(2)', 'BSCHL', 'Posting Key', 126874),
    ('second_local_currency_amount', 'numeric(23,2)', 'DMBE2', 'Amount in Loc.Crcy 2', 126874),
    ('local_currency_code', 'varchar(3)', 'HWAER', 'Local Currency', 126874),
    ('second_local_currency_code', 'varchar(3)', 'HWAE2', 'Local currency 2', 126874),
    ('third_local_currency_code', 'varchar(3)', 'HWAE3', 'Local currency 3', 0),
    ('local_currency_amount', 'numeric(23,2)', 'DMSHB', 'Amount in Local Currency', 126874),
    ('clearing_document_number', 'varchar(10)', 'AUGBL', 'Clearing Document', 35578),
    ('clearing_date', 'date', 'AUGDT', 'Clearing Date', 35578),
    ('line_item_text', 'varchar(64)', 'SGTXT', 'Text', 45271),
    ('invoice_reference_document_number', 'varchar(10)', 'REBZG', 'Invoice Reference', 126874),
    ('reference_document_number', 'varchar(32)', 'XBLNR', 'Reference', 90235),
    ('document_header_text', 'varchar(32)', 'BKTXT', 'Document Header Text', 57002),
    ('general_ledger_account_number', 'varchar(10)', 'HKONT', 'G/L Account', 126874),
    ('reference_key_one', 'varchar(16)', 'XREF1', 'Reference Key 1', 0),
    ('reference_key_two', 'varchar(16)', 'XREF2', 'Reference Key 2', 0),
    ('reference_key_three', 'varchar(20)', 'XREF3', 'Reference Key 3', 28216),
    ('vendor_account_number', 'varchar(10)', 'LIFNR', 'Supplier', 24098),
    ('offsetting_account_number', 'varchar(10)', 'GKONT', 'Offsetting Account', 126807),
    ('offsetting_account_type_code', 'varchar(1)', 'GKART', 'Offsetting Acct Type', 115349),
    ('trading_partner_company_id', 'varchar(6)', 'VBUND', 'Trading Partner No.', 27618),
    ('tax_code', 'varchar(2)', 'MWSKZ', 'Tax Code', 18897),
    ('fiscal_year_month', 'varchar(7)', 'JAMON', 'Year/Month', 126874),
    ('withholding_tax_amount', 'numeric(23,2)', 'QBSHB', 'Withholding Tax Amt', 126874),
    ('withholding_tax_base_amount', 'numeric(23,2)', 'QSSHB', 'Withhldg Tax Base Amount', 126874),
    ('wbs_element_code', 'varchar(24)', 'PROJK', 'WBS Element', 14751),
    ('withholding_tax_exempt_amount', 'numeric(23,2)', 'QSFBT', 'W/Tax Exempt Amount', 126874),
    ('line_item_quantity', 'numeric(15,3)', 'MENGE', 'Quantity', 64075),
    ('profit_center_code', 'varchar(10)', 'PRCTR', 'Profit Center', 78693),
    ('posting_period', 'smallint', 'MONAT', 'Posting Period', 126874),
    ('purchasing_document_number', 'varchar(10)', 'EBELN', 'Purchasing Document', 42735),
    ('purchasing_document_item_number', 'integer', 'EBELP', 'Item', 42735),
    ('line_item_identification_code', 'varchar(4)', 'BUZID', 'Line Item ID', 65441),
    ('general_ledger_amount', 'numeric(23,2)', 'PSWBT', 'General Ledger Amount', 126874),
    ('general_ledger_currency_code', 'varchar(3)', 'PSWSL', 'General Ledger Currency', 126874),
    ('fiscal_year', 'smallint', 'GJAHR', 'Fiscal Year', 126874),
    ('document_currency_code', 'varchar(3)', 'WAERS', 'Document Currency', 126874),
    ('document_status_code', 'varchar(2)', 'BSTAT', 'Document Status', 66),
    ('customer_account_number', 'varchar(10)', 'KUNNR', 'Customer', 13),
    ('assignment_number', 'varchar(24)', 'ZUONR', 'Assignment', 37630),
    ('third_local_currency_amount', 'numeric(23,2)', 'DMBE3', 'Amount in Loc.Crcy 3', 0),
    ('document_currency_amount', 'numeric(23,2)', 'WRSHB', 'Amount in Doc. Curr.', 126874),
    ('account_number', 'varchar(10)', 'KONTO', 'Account', 126874),
    ('house_bank_account_id', 'varchar(5)', 'HKTID', 'Account ID', 0),
    ('account_type_code', 'varchar(1)', 'KOART', 'Account type', 126874),
    ('asset_main_number', 'varchar(12)', 'U_ANLN1', 'Asset', 583),
    ('line_item_number', 'integer', 'BUZEI', 'Itm', 126874),
    ('custom_internal_order_number', 'varchar(12)', 'ZZAUFNR', 'Column 9', 20309),
    ('custom_trading_partner_company_id', 'varchar(8)', 'ZZVBUND', 'Column 10', 21499),
    ('accounts_receivable_pledge_indicator', 'varchar(4)', 'CESSION_KZ', 'AR pledg.', 0),
    ('actual_posting_indicator', 'varchar(8)', 'U_PSOZL', 'Act', 0),
    ('alternative_gl_account_number', 'varchar(10)', 'U_LOKKT', 'Alt. Acct', 609),
    ('custom_euro_amount', 'numeric(23,2)', 'ZZDMBE_EUR', 'Amount EUR', 0),
    ('payment_currency_amount', 'numeric(23,2)', 'PYAMT', 'PC amount', 0),
    ('arrears_days_after_net_due', 'integer', 'VERZN', 'Arrear', 126874),
    ('arrears_days_discount_one', 'integer', 'VERZ1', 'Arrers', 126874),
    ('base_unit_of_measure_code', 'varchar(4)', 'U_MEINS', 'BUn', 64075),
    ('baseline_payment_date', 'date', 'ZFBDT', 'Bline Date', 13),
    ('bill_of_exchange_usage_code', 'varchar(2)', 'WVERW', 'Usage', 0),
    ('billing_document_number', 'varchar(10)', 'VBELN', 'Bill.Doc.', 0),
    ('branch_account_number', 'varchar(10)', 'FILKD', 'Branch', 0),
    ('business_area_code', 'varchar(4)', 'GSBER', 'BusA', 24408),
    ('business_place_code', 'varchar(4)', 'BUPLA', 'BP', 0),
    ('dispute_case_external_key', 'varchar(32)', 'EXT_KEY', 'Case ID', 0),
    ('cash_discount_local_amount', 'numeric(23,2)', 'SKNTO', 'Disc. LC', 126874),
    ('cash_discount_one_due_indicator', 'varchar(2)', 'XDUE1', 'Cash disc.1 due', 0),
    ('cleared_open_item_symbol_code', 'varchar(4)', 'SYM_AUGP', 'Stat', 0),
    ('cleared_open_item_status_icon', 'varchar(20)', 'ICO_AUGP', 'Stat', 0),
    ('clearing_fiscal_year', 'smallint', 'AUGGJ', 'Year', 35578),
    ('clearing_item_number', 'integer', 'AGZEI', 'ClgI', 126874),
    ('collective_invoice_number', 'integer', 'SAMNR', 'Coll.inv', 0),
    ('contract_number', 'varchar(16)', 'VERTN', 'Contract', 0),
    ('contract_type_code', 'varchar(4)', 'VERTT', 'Cont.Type', 0),
    ('credit_control_area_code', 'varchar(4)', 'KKBER', 'CCAr', 0),
    ('credit_control_area_currency_code', 'varchar(3)', 'KKBWR', 'CCA curr', 0),
    ('custom_euro_currency_code', 'varchar(3)', 'ZZHWAE_EUR', 'Curr. EUR', 0),
    ('current_cash_discount_amount', 'numeric(23,2)', 'ASKTO', 'Curr.disc.', 126874),
    ('cash_discount_days_one', 'smallint', 'ZBD1T', 'Day1', 126874),
    ('cash_discount_days_two', 'smallint', 'ZBD2T', 'Day2', 126874),
    ('net_payment_terms_days', 'smallint', 'ZBD3T', 'Net', 126874),
    ('debit_credit_indicator', 'varchar(1)', 'SHKZG', 'D/C', 126874),
    ('direct_debit_prenotification_indicator', 'varchar(4)', 'X_DD_PRENOTIF', 'DD Pre-Not', 0),
    ('discount_one_due_date_icon', 'varchar(20)', 'ICO_DUE1', 'DD', 0),
    ('cash_discount_document_amount', 'numeric(23,2)', 'WSKTO', 'Discount', 126874),
    ('cash_discount_base_amount', 'numeric(23,2)', 'SKFBT', 'Disc.base', 126874),
    ('cash_discount_percent_one', 'numeric(6,3)', 'ZBD1P', 'Disc.1', 126874),
    ('cash_discount_percent_two', 'numeric(6,3)', 'ZBD2P', 'Disc.2', 126874),
    ('disputed_item_indicator', 'varchar(4)', 'XSTRP', 'D', 0),
    ('document_archived_indicator', 'varchar(4)', 'XARCH', 'Ar', 0),
    ('due_net_indicator', 'varchar(2)', 'XDUEN', 'Due net', 0),
    ('dunning_area_code', 'varchar(4)', 'MABER', 'Area', 0),
    ('dunning_block_code', 'varchar(2)', 'MANSP', 'Block', 0),
    ('dunning_key', 'varchar(2)', 'MSCHL', 'Dunn.Key', 0),
    ('dunning_level', 'smallint', 'MANST', 'Dun', 0),
    ('effective_exchange_rate', 'numeric(12,5)', 'KURSE', 'Exch.rate', 116901),
    ('entry_date', 'date', 'U_CPUDT', 'Entry Date', 126874),
    ('document_exchange_rate', 'numeric(12,5)', 'U_KURSF', 'Exch.rate', 36439),
    ('payment_terms_fixed_indicator', 'varchar(2)', 'ZBFIX', 'Fixed', 0),
    ('flow_type_code', 'varchar(4)', 'VBEWA', 'FTyp', 39146),
    ('follow_on_document_type', 'varchar(2)', 'REBZT', 'Type', 0),
    ('functional_area_code', 'varchar(16)', 'U_FKBER', 'FA', 46887),
    ('group_account_number', 'varchar(10)', 'U_ALTKT', 'Group Acct', 77693),
    ('hedged_amount', 'numeric(23,2)', 'ABSBT', 'Hedged amt', 0),
    ('house_bank_id', 'varchar(5)', 'U_HBKID', 'House Bk', 2),
    ('instruction_key_one', 'integer', 'DTWS1', 'IK1', 0),
    ('instruction_key_two', 'integer', 'DTWS2', '2', 0),
    ('instruction_key_three', 'integer', 'DTWS3', '3', 0),
    ('instruction_key_four', 'integer', 'DTWS4', '4', 0),
    ('interest_calculation_numerator', 'numeric(23,2)', 'ZINSZ', 'Int.calc.', 126874),
    ('last_dunned_date', 'date', 'MADAT', 'Date', 0),
    ('mandate_identifier', 'varchar(35)', 'PROPMANO', 'Mandate', 0),
    ('sepa_mandate_reference', 'varchar(35)', 'MNDID', 'Mand.Ref.', 0),
    ('material_number', 'varchar(18)', 'U_MATNR', 'Material', 47749),
    ('mca_run_id', 'integer', 'RUNID', 'MCA Run ID', 0),
    ('vendor_display_name', 'varchar(64)', 'U_NAME1', 'Name', 0),
    ('offsetting_account_long_name', 'varchar(64)', 'ZZGKONT_LTXT', 'Offset. account name', 115294),
    ('negative_posting_indicator', 'varchar(4)', 'XNEGP', 'NP', 0),
    ('net_due_date', 'date', 'FAEDT', 'Net due dt', 13),
    ('net_due_date_status_icon', 'varchar(20)', 'ICO_DUE', 'DD', 0),
    ('internal_order_number', 'varchar(12)', 'AUFNR', 'Order', 13611),
    ('parked_by_username', 'varchar(12)', 'U_PPNAM', 'Parked by', 3574),
    ('payee_payer_account_number', 'varchar(10)', 'U_EMPFB', 'Payer', 0),
    ('payment_block_key', 'varchar(2)', 'ZLSPR', 'PBk', 0),
    ('payment_date', 'date', 'ZALDT', 'Pmnt date', 13),
    ('payment_method_code', 'varchar(2)', 'ZLSCH', 'PM', 0),
    ('payment_order_number', 'varchar(16)', 'PYORD', 'Pymt.order', 0),
    ('payment_reference', 'varchar(32)', 'KIDNO', 'Paymt ref.', 0),
    ('payment_sent_indicator', 'varchar(4)', 'XPYPR', 'PS', 0),
    ('personnel_number', 'integer', 'U_PERNR', 'Pers.No.', 0),
    ('payment_card_item_number', 'integer', 'RFZEI', 'Itm', 0),
    ('payment_currency_code', 'varchar(3)', 'PYCUR', 'Pcurr', 0),
    ('payment_method_supplement', 'varchar(4)', 'UZAWE', 'PmtMthSu', 0),
    ('posting_day', 'varchar(16)', 'U_PSOBT', 'Postng Day', 0),
    ('case_processor_username', 'varchar(16)', 'PROCESSOR', 'Processor', 0),
    ('payment_reason_code', 'varchar(4)', 'RSTGR', 'RCd', 0),
    ('object_reference_key', 'varchar(24)', 'U_AWKEY', 'Reference Key', 126874),
    ('reference_transaction_code', 'varchar(5)', 'U_AWTYP', 'Ref. Tran.', 126874),
    ('disputed_related_invoice_number', 'varchar(10)', 'CDIS_BELNR', 'Cust.-Disputed', 0),
    ('reversal_status_indicator', 'varchar(2)', 'U_XREVERSAL', 'Reversal', 15224),
    ('reverse_clearing_indicator', 'varchar(2)', 'XRAGL', 'Reverse clearing', 31),
    ('reversal_document_number', 'varchar(10)', 'U_STBLG', 'Reversal', 15224),
    ('sales_document_number', 'varchar(10)', 'VBEL2', 'Sales Doc.', 0),
    ('sales_document_item_number', 'integer', 'POSN2', 'Item', 0),
    ('state_central_bank_indicator', 'varchar(3)', 'U_LZBKZ', 'CBnkIn', 0),
    ('purchasing_schedule_line_number', 'integer', 'ETEN2', 'SLNo', 0),
    ('section_code', 'varchar(4)', 'SECCO', 'Sect. Code', 0),
    ('payment_card_settlement_run', 'varchar(16)', 'CCBTC', 'Settlement', 0),
    ('sort_key', 'varchar(4)', 'SORT', 'Sort.', 126874),
    ('special_gl_transaction_type_code', 'varchar(2)', 'UMSKS', 'SpG/L', 0),
    ('special_gl_indicator', 'varchar(2)', 'UMSKZ', 'SG', 0),
    ('dispute_status_description', 'varchar(64)', 'STAT_ORDERNO_TEXT', 'Status', 0),
    ('asset_subnumber', 'varchar(4)', 'U_ANLN2', 'SNo.', 583),
    ('tax_reporting_date', 'date', 'U_VATDATE', 'Rep. Date', 0),
    ('payment_terms_key', 'varchar(4)', 'ZTERM', 'PayT', 0),
    ('dispute_priority_description', 'varchar(64)', 'PRIORITY_TEXT', 'Priority', 0),
    ('text_id_code', 'varchar(4)', 'TDID', 'ID', 942),
    ('texts_exist_indicator', 'varchar(2)', 'XTEXT', 'Texts', 942),
    ('sap_transaction_code', 'varchar(12)', 'U_TCODE', 'TCode', 125456),
    ('transaction_type_code', 'varchar(4)', 'U_BEWAR', 'TTy', 39177),
    ('custom_unique_identifier', 'varchar(36)', 'ZZUUID', 'UUID', 0),
    ('secondary_username', 'varchar(12)', 'U_SNAME', 'User', 0),
    ('valuated_local_currency_amount', 'numeric(23,2)', 'BWWRT', 'Val. amnt', 126874),
    ('valuated_third_local_currency_amount', 'numeric(23,2)', 'BWWR3', 'Val.amt 3', 0),
    ('valuated_second_local_currency_amount', 'numeric(23,2)', 'BWWR2', 'Val.amt 2', 126874),
    ('value_date', 'date', 'VALUT', 'Value Date', 110756),
    ('line_item_vendor_account_number', 'varchar(10)', 'U_LIFNR', 'Vendor', 0),
    ('wbs_settlement_rule_number', 'varchar(16)', 'ZZPS_PSP_PNR', 'WBSSettRul', 0),
    ('reversal_fiscal_year', 'smallint', 'U_STJAH', 'Year', 15224),
    ('custom_wbs_element_code', 'varchar(24)', 'ZZPROJK', 'Column 8', 5655),
    ('custom_cost_center_code', 'varchar(10)', 'ZZKOSTL', 'Column 10', 8700),
    ('custom_profit_center_code', 'varchar(10)', 'ZZPRCTR', 'Column 8', 31653),
    ('source_file_name', 'varchar(128)', '-', '', 126874),
    ('source_row_number', 'integer', '-', '', 126874),
    ('source_document_currency_code', 'varchar(3)', '-', '', 0),
    ('source_general_ledger_currency_code', 'varchar(3)', '-', '', 0),
    ('source_exchange_rate_raw', 'varchar(16)', '-', '', 0),
    ('anomalous_date_fields_json', 'text', '-', '', 10),
    ('data_quality_notes', 'varchar(256)', '-', '', 10),
]


FBL5N_COLUMNS: Final[list[tuple[str, str, str, str, int]]] = [
    ('cleared_open_item_status_icon', 'varchar(20)', 'ICO_AUGP', 'Cleared/open items symbol (ICO_AUGP)', 0),
    ('assignment_number', 'varchar(24)', 'ZUONR', 'Assignment (ZUONR)', 504),
    ('accounting_document_number', 'varchar(10)', 'BELNR', 'Document Number (BELNR)', 830),
    ('document_type_code', 'varchar(2)', 'BLART', 'Document Type (BLART)', 830),
    ('document_date', 'date', 'BLDAT', 'Document Date (BLDAT)', 830),
    ('special_gl_indicator', 'varchar(2)', 'UMSKZ', 'Special G/L ind. (UMSKZ)', 13),
    ('net_due_date_status_icon', 'varchar(20)', 'ICO_DUE', 'Net due date symbol (ICO_DUE)', 0),
    ('local_currency_amount', 'numeric(23,2)', 'DMSHB', 'Amount in local currency (DMSHB)', 830),
    ('local_currency_code', 'varchar(3)', 'HWAER', 'Local Currency (HWAER)', 830),
    ('clearing_document_number', 'varchar(10)', 'AUGBL', 'Clearing Document (AUGBL)', 774),
    ('line_item_text', 'varchar(64)', 'SGTXT', 'Text (SGTXT)', 760),
    ('asset_main_number', 'varchar(12)', 'ANLN1', 'Asset (ANLN1)', 0),
    ('asset_subnumber', 'varchar(4)', 'ANLN2', 'Asset Subnumber (ANLN2)', 0),
    ('internal_order_number', 'varchar(12)', 'AUFNR', 'Order (AUFNR)', 0),
    ('clearing_date', 'date', 'AUGDT', 'Clearing date (AUGDT)', 774),
    ('posting_key', 'varchar(2)', 'BSCHL', 'Posting Key (BSCHL)', 830),
    ('document_status_code', 'varchar(2)', 'BSTAT', 'Doc.status (BSTAT)', 0),
    ('posting_date', 'date', 'BUDAT', 'Posting Date (BUDAT)', 830),
    ('line_item_number', 'integer', 'BUZEI', 'Line item (BUZEI)', 830),
    ('valuated_local_currency_amount', 'numeric(23,2)', 'BWWRT', 'Valuated amount (BWWRT)', 830),
    ('valuated_second_local_currency_amount', 'numeric(23,2)', 'BWWR2', 'Valuated amt loc.curr.2 (BWWR2)', 830),
    ('valuated_third_local_currency_amount', 'numeric(23,2)', 'BWWR3', 'Valuated amt loc. curr. 3 (BWWR3)', 830),
    ('second_local_currency_amount', 'numeric(23,2)', 'DMBE2', 'Amount in loc.curr.2 (DMBE2)', 830),
    ('second_local_currency_code', 'varchar(3)', 'HWAE2', 'Local currency 2 (HWAE2)', 830),
    ('third_local_currency_amount', 'numeric(23,2)', 'DMBE3', 'Amt in loc.curr. 3 (DMBE3)', 830),
    ('third_local_currency_code', 'varchar(3)', 'HWAE3', 'Local currency 3 (HWAE3)', 0),
    ('purchasing_schedule_line_number', 'integer', 'ETEN2', 'Schedule Line Number (ETEN2)', 830),
    ('net_due_date', 'date', 'FAEDT', 'Net due date (FAEDT)', 830),
    ('branch_account_number', 'varchar(10)', 'FILKD', 'Branch account (FILKD)', 0),
    ('fiscal_year', 'smallint', 'GJAHR', 'Fiscal Year (GJAHR)', 830),
    ('business_area_code', 'varchar(4)', 'GSBER', 'Business Area (GSBER)', 0),
    ('fiscal_year_month', 'varchar(7)', 'JAMON', 'Year/month (JAMON)', 830),
    ('account_type_code', 'varchar(1)', 'KOART', 'Account Type (KOART)', 830),
    ('account_number', 'varchar(10)', 'KONTO', 'Account (KONTO)', 830),
    ('cost_center_code', 'varchar(10)', 'KOSTL', 'Cost Center (KOSTL)', 0),
    ('dunning_area_code', 'varchar(4)', 'MABER', 'Dunning Area (MABER)', 0),
    ('last_dunned_date', 'date', 'MADAT', 'Last Dunned (MADAT)', 0),
    ('dunning_block_code', 'varchar(2)', 'MANSP', 'Dunning Block (MANSP)', 0),
    ('dunning_level', 'smallint', 'MANST', 'Dunning Level (MANST)', 830),
    ('posting_period', 'smallint', 'MONAT', 'Posting Period (MONAT)', 830),
    ('dunning_key', 'varchar(2)', 'MSCHL', 'Dunning Key (MSCHL)', 0),
    ('tax_code', 'varchar(2)', 'MWSKZ', 'Tax code (MWSKZ)', 12),
    ('sales_document_item_number', 'integer', 'POSN2', 'Sales Document Item (POSN2)', 830),
    ('profit_center_code', 'varchar(10)', 'PRCTR', 'Profit Center (PRCTR)', 0),
    ('withholding_tax_amount', 'numeric(23,2)', 'QBSHB', 'Withholding tax amnt (QBSHB)', 830),
    ('withholding_tax_exempt_amount', 'numeric(23,2)', 'QSFBT', 'W/tax exempt amount (QSFBT)', 830),
    ('withholding_tax_base_amount', 'numeric(23,2)', 'QSSHB', 'Withhldg tax base amount (QSSHB)', 830),
    ('invoice_reference_document_number', 'varchar(10)', 'REBZG', 'Invoice reference (REBZG)', 830),
    ('collective_invoice_number', 'integer', 'SAMNR', 'Collective invoice (SAMNR)', 830),
    ('debit_credit_indicator', 'varchar(1)', 'SHKZG', 'Debit/Credit Ind. (SHKZG)', 830),
    ('cash_discount_base_amount', 'numeric(23,2)', 'SKFBT', 'Discount base amount (SKFBT)', 830),
    ('cash_discount_document_amount', 'numeric(23,2)', 'WSKTO', 'Discount amount (WSKTO)', 830),
    ('cash_discount_local_amount', 'numeric(23,2)', 'SKNTO', 'Cash disc. amt LC (SKNTO)', 830),
    ('special_gl_transaction_type_code', 'varchar(2)', 'UMSKS', 'Sp.G/L trans.type (UMSKS)', 13),
    ('payment_method_supplement', 'varchar(4)', 'UZAWE', 'Pmt meth. supplement (UZAWE)', 0),
    ('value_date', 'date', 'VALUT', 'Value Date (VALUT)', 0),
    ('sales_document_number', 'varchar(10)', 'VBEL2', 'Sales Document (VBEL2)', 0),
    ('billing_document_number', 'varchar(10)', 'VBELN', 'Billing Document (VBELN)', 0),
    ('flow_type_code', 'varchar(4)', 'VBEWA', 'Flow Type (VBEWA)', 0),
    ('trading_partner_company_id', 'varchar(6)', 'VBUND', 'Trading Partner (VBUND)', 65),
    ('contract_number', 'varchar(16)', 'VERTN', 'Contract Number (VERTN)', 0),
    ('contract_type_code', 'varchar(4)', 'VERTT', 'Contract Type (VERTT)', 0),
    ('arrears_days_discount_one', 'integer', 'VERZ1', 'Arrears for discount 1 (VERZ1)', 830),
    ('arrears_days_after_net_due', 'integer', 'VERZN', 'Arrears after net due date (VERZN)', 830),
    ('plant_code', 'varchar(4)', 'WERKS', 'Plant (WERKS)', 0),
    ('document_currency_amount', 'numeric(23,2)', 'WRSHB', 'Amount in doc. curr. (WRSHB)', 830),
    ('document_currency_code', 'varchar(3)', 'WAERS', 'Document currency (WAERS)', 830),
    ('bill_of_exchange_usage_code', 'varchar(2)', 'WVERW', 'Bill/Exchange Usage (WVERW)', 0),
    ('reference_document_number', 'varchar(32)', 'XBLNR', 'Reference (XBLNR)', 766),
    ('payment_date', 'date', 'ZALDT', 'Payment date (ZALDT)', 830),
    ('cash_discount_percent_one', 'numeric(6,3)', 'ZBD1P', 'Discount Percent 1 (ZBD1P)', 830),
    ('cash_discount_days_one', 'smallint', 'ZBD1T', 'Days 1 (ZBD1T)', 830),
    ('disputed_item_indicator', 'varchar(4)', 'XSTRP', 'Disputed item (XSTRP)', 0),
    ('cash_discount_percent_two', 'numeric(6,3)', 'ZBD2P', 'Discount Percent 2 (ZBD2P)', 830),
    ('cash_discount_days_two', 'smallint', 'ZBD2T', 'Days 2 (ZBD2T)', 830),
    ('net_payment_terms_days', 'smallint', 'ZBD3T', 'Days net (ZBD3T)', 830),
    ('baseline_payment_date', 'date', 'ZFBDT', 'Baseline Payment Dte (ZFBDT)', 830),
    ('interest_calculation_numerator', 'numeric(23,2)', 'ZINSZ', 'Int.calc.numerator (ZINSZ)', 830),
    ('payment_method_code', 'varchar(2)', 'ZLSCH', 'Payment Method (ZLSCH)', 0),
    ('payment_block_key', 'varchar(2)', 'ZLSPR', 'Payment Block (ZLSPR)', 0),
    ('payment_terms_key', 'varchar(4)', 'ZTERM', 'Terms of Payment (ZTERM)', 416),
    ('reference_key_one', 'varchar(16)', 'XREF1', 'Reference Key 1 (XREF1)', 0),
    ('reference_key_two', 'varchar(16)', 'XREF2', 'Reference Key 2 (XREF2)', 0),
    ('document_archived_indicator', 'varchar(4)', 'XARCH', 'Document archived (XARCH)', 0),
    ('payment_reason_code', 'varchar(4)', 'RSTGR', 'Reason code (RSTGR)', 0),
    ('current_cash_discount_amount', 'numeric(23,2)', 'ASKTO', 'Current cash disc. amount (ASKTO)', 830),
    ('effective_exchange_rate', 'numeric(12,5)', 'KURSE', 'Eff.exchange rate (KURSE)', 830),
    ('follow_on_document_type', 'varchar(2)', 'REBZT', 'Follow-on doc.type (REBZT)', 41),
    ('general_ledger_currency_code', 'varchar(3)', 'PSWSL', 'General ledger currency (PSWSL)', 830),
    ('general_ledger_amount', 'numeric(23,2)', 'PSWBT', 'General ledger amount (PSWBT)', 830),
    ('general_ledger_account_number', 'varchar(10)', 'HKONT', 'G/L Account (HKONT)', 830),
    ('negative_posting_indicator', 'varchar(4)', 'XNEGP', 'Negative posting (XNEGP)', 0),
    ('payment_terms_fixed_indicator', 'varchar(2)', 'ZBFIX', 'Fixed (ZBFIX)', 0),
    ('payment_card_item_number', 'integer', 'RFZEI', 'Pmnt card line item (RFZEI)', 830),
    ('payment_card_settlement_run', 'varchar(16)', 'CCBTC', 'Settlement run (CCBTC)', 0),
    ('credit_control_area_code', 'varchar(4)', 'KKBER', 'Credit Control Area (KKBER)', 0),
    ('reference_key_three', 'varchar(20)', 'XREF3', 'Reference Key 3 (XREF3)', 478),
    ('instruction_key_one', 'integer', 'DTWS1', 'Instruction 1 (DTWS1)', 830),
    ('instruction_key_two', 'integer', 'DTWS2', 'Instruction 2 (DTWS2)', 830),
    ('instruction_key_three', 'integer', 'DTWS3', 'Instruction 3 (DTWS3)', 830),
    ('offsetting_account_type_code', 'varchar(1)', 'GKART', 'Offsett.account type (GKART)', 808),
    ('instruction_key_four', 'integer', 'DTWS4', 'Instruction 4 (DTWS4)', 830),
    ('hedged_amount', 'numeric(23,2)', 'ABSBT', 'Hedged amount (ABSBT)', 830),
    ('credit_control_area_currency_code', 'varchar(3)', 'KKBWR', 'Credit control area currency (KKBWR)', 0),
    ('wbs_element_code', 'varchar(24)', 'PROJK', 'WBS element (PROJK)', 0),
    ('payment_sent_indicator', 'varchar(4)', 'XPYPR', 'Payment sent (XPYPR)', 0),
    ('payment_reference', 'varchar(32)', 'KIDNO', 'Payment reference (KIDNO)', 0),
    ('business_place_code', 'varchar(4)', 'BUPLA', 'Business Place (BUPLA)', 0),
    ('direct_debit_prenotification_indicator', 'varchar(4)', 'X_DD_PRENOTIF', 'Direct Debit Pre-notification (X_DD_PRENOTIF)', 0),
    ('section_code', 'varchar(4)', 'SECCO', 'Section Code (SECCO)', 0),
    ('payment_currency_code', 'varchar(3)', 'PYCUR', 'Pmnt currency (PYCUR)', 0),
    ('payment_currency_amount', 'numeric(23,2)', 'PYAMT', 'Amt in payment currency (PYAMT)', 830),
    ('payment_order_number', 'varchar(16)', 'PYORD', 'Payment order (PYORD)', 0),
    ('texts_exist_indicator', 'varchar(2)', 'XTEXT', 'Texts exist (XTEXT)', 374),
    ('offsetting_account_number', 'varchar(10)', 'GKONT', 'Offsetting acct no. (GKONT)', 830),
    ('text_id_code', 'varchar(4)', 'TDID', 'Text ID (TDID)', 374),
    ('due_net_indicator', 'varchar(2)', 'XDUEN', 'Due net (XDUEN)', 519),
    ('cash_discount_one_due_indicator', 'varchar(2)', 'XDUE1', 'Cash disc.1 due (XDUE1)', 519),
    ('reverse_clearing_indicator', 'varchar(2)', 'XRAGL', 'Reverse clearing (XRAGL)', 0),
    ('accounts_receivable_pledge_indicator', 'varchar(4)', 'CESSION_KZ', 'Accts rble pled.ind. (CESSION_KZ)', 0),
    ('cleared_open_item_symbol_code', 'varchar(4)', 'SYM_AUGP', 'Cleared/open items symbol (SYM_AUGP)', 0),
    ('discount_one_due_date_icon', 'varchar(20)', 'ICO_DUE1', 'Discount 1 due date symbol (ICO_DUE1)', 0),
    ('sort_key', 'varchar(4)', 'SORT', 'Sort key (SORT)', 830),
    ('line_item_identification_code', 'varchar(4)', 'BUZID', 'Line item ID (BUZID)', 0),
    ('clearing_fiscal_year', 'smallint', 'AUGGJ', 'Clearing Fiscal Year (AUGGJ)', 774),
    ('clearing_item_number', 'integer', 'AGZEI', 'Clearing item (AGZEI)', 830),
    ('mca_run_id', 'integer', 'RUNID', 'MCA Run ID (RUNID)', 830),
    ('sepa_mandate_reference', 'varchar(35)', 'MNDID', 'Mandate Reference (MNDID)', 0),
    ('dispute_case_external_key', 'varchar(32)', 'EXT_KEY', 'Case ID (EXT_KEY)', 0),
    ('case_processor_username', 'varchar(16)', 'PROCESSOR', 'Processor (PROCESSOR)', 0),
    ('dispute_priority_description', 'varchar(64)', 'PRIORITY_TEXT', 'Text for Priority (PRIORITY_TEXT)', 0),
    ('dispute_status_description', 'varchar(64)', 'STAT_ORDERNO_TEXT', 'Status (STAT_ORDERNO_TEXT)', 0),
    ('disputed_related_invoice_number', 'varchar(10)', 'CDIS_BELNR', 'Related Inv. Is Customer-Disputed (CDIS_BELNR)', 0),
    ('mandate_identifier', 'varchar(35)', 'PROPMANO', 'Mandate (PROPMANO)', 0),
    ('offsetting_account_long_name', 'varchar(64)', 'ZZGKONT_LTXT', 'Name of offsetting account (ZZGKONT_LTXT)', 808),
    ('custom_trading_partner_company_id', 'varchar(6)', 'ZZVBUND', 'ZZVBUND (ZZVBUND)', 49),
    ('custom_cost_center_code', 'varchar(10)', 'ZZKOSTL', 'ZZKOSTL (ZZKOSTL)', 95),
    ('custom_internal_order_number', 'varchar(12)', 'ZZAUFNR', 'ZZAUFNR (ZZAUFNR)', 0),
    ('custom_wbs_element_code', 'varchar(24)', 'ZZPROJK', 'ZZPROJK (ZZPROJK)', 317),
    ('custom_profit_center_code', 'varchar(10)', 'ZZPRCTR', 'ZZPRCTR (ZZPRCTR)', 413),
    ('custom_euro_amount', 'numeric(23,2)', 'ZZDMBE_EUR', 'Amount in euros (ZZDMBE_EUR)', 830),
    ('custom_euro_currency_code', 'varchar(3)', 'ZZHWAE_EUR', 'Currency EUR (ZZHWAE_EUR)', 0),
    ('wbs_settlement_rule_number', 'varchar(16)', 'ZZPS_PSP_PNR', 'WBS Settlement Rule (ZZPS_PSP_PNR)', 0),
    ('custom_unique_identifier', 'varchar(36)', 'ZZUUID', 'Unique Identifier (ZZUUID)', 0),
    ('vendor_account_number', 'varchar(10)', 'LIFNR', 'Vendor (LIFNR)', 0),
    ('object_reference_key', 'varchar(24)', 'U_AWKEY', 'Reference Key (U_AWKEY)', 830),
    ('reference_transaction_code', 'varchar(5)', 'U_AWTYP', 'Reference Transact. (U_AWTYP)', 830),
    ('document_header_text', 'varchar(32)', 'U_BKTXT', 'Document Header Text (U_BKTXT)', 654),
    ('entry_date', 'date', 'U_CPUDT', 'Entry Date (U_CPUDT)', 830),
    ('document_exchange_rate', 'numeric(12,5)', 'U_KURSF', 'Exchange rate (U_KURSF)', 57),
    ('parked_by_username', 'varchar(12)', 'U_PPNAM', 'Parked by (U_PPNAM)', 14),
    ('posting_day', 'varchar(16)', 'U_PSOBT', 'Posting Day (U_PSOBT)', 0),
    ('actual_posting_indicator', 'varchar(8)', 'U_PSOZL', 'Actual posting (U_PSOZL)', 0),
    ('secondary_username', 'varchar(12)', 'U_SNAME', 'User Name (U_SNAME)', 0),
    ('reversal_document_number', 'varchar(10)', 'U_STBLG', 'Reversed with (U_STBLG)', 68),
    ('reversal_fiscal_year', 'smallint', 'U_STJAH', 'Year (U_STJAH)', 68),
    ('sap_transaction_code', 'varchar(12)', 'U_TCODE', 'Transaction Code (U_TCODE)', 830),
    ('entered_by_username', 'varchar(12)', 'U_USNAM', 'User name (U_USNAM)', 830),
    ('tax_reporting_date', 'date', 'U_VATDATE', 'Tax Reporting Date (U_VATDATE)', 0),
    ('reversal_status_indicator', 'varchar(2)', 'U_XREVERSAL', 'Reversal Indicator (U_XREVERSAL)', 68),
    ('customer_display_name', 'varchar(64)', 'U_NAME1', 'Name 1 (U_NAME1)', 0),
    ('group_account_number', 'varchar(10)', 'U_ALTKT', 'Group Account Number (U_ALTKT)', 565),
    ('transaction_type_code', 'varchar(4)', 'U_BEWAR', 'Transaction Type (U_BEWAR)', 538),
    ('purchasing_document_number', 'varchar(10)', 'U_EBELN', 'Purchasing Document (U_EBELN)', 0),
    ('purchasing_document_item_number', 'integer', 'U_EBELP', 'Item (U_EBELP)', 830),
    ('payee_payer_account_number', 'varchar(10)', 'U_EMPFB', 'Payee/er (U_EMPFB)', 0),
    ('functional_area_code', 'varchar(16)', 'U_FKBER', 'Functional Area (U_FKBER)', 0),
    ('house_bank_id', 'varchar(5)', 'U_HBKID', 'House Bank (U_HBKID)', 0),
    ('customer_account_number', 'varchar(10)', 'U_KUNNR', 'Customer (U_KUNNR)', 830),
    ('line_item_vendor_account_number', 'varchar(10)', 'U_LIFNR', 'Vendor (U_LIFNR)', 0),
    ('alternative_gl_account_number', 'varchar(10)', 'U_LOKKT', 'Alternative Account No. (U_LOKKT)', 0),
    ('state_central_bank_indicator', 'varchar(3)', 'U_LZBKZ', 'SCB Indicator (U_LZBKZ)', 0),
    ('material_number', 'varchar(18)', 'U_MATNR', 'Material (U_MATNR)', 0),
    ('base_unit_of_measure_code', 'varchar(4)', 'U_MEINS', 'Base Unit of Measure (U_MEINS)', 0),
    ('line_item_quantity', 'numeric(15,3)', 'U_MENGE', 'Quantity (U_MENGE)', 830),
    ('personnel_number', 'integer', 'U_PERNR', 'Personnel Number (U_PERNR)', 830),
    ('sap_source_table_code', 'varchar(8)', '-', '', 830),
    ('source_file_name', 'varchar(128)', '-', '', 830),
    ('source_row_number', 'integer', '-', '', 830),
    ('source_document_currency_code', 'varchar(3)', '-', '', 0),
    ('source_general_ledger_currency_code', 'varchar(3)', '-', '', 0),
    ('data_quality_notes', 'varchar(256)', '-', '', 0),
]


_TABLES: Final[dict[str, list[tuple[str, str, str, str, int]]]] = {
    "fbl1n": FBL1N_COLUMNS,
    "fbl3n": FBL3N_COLUMNS,
    "fbl5n": FBL5N_COLUMNS,
}


def _refuse_if_any_rows() -> None:
    """Static SQL: the three table names are fixed here."""
    op.execute(
        """
        DO $$
        DECLARE n bigint;
        BEGIN
            SELECT (SELECT count(*) FROM financial_accounting.fbl1n)
                 + (SELECT count(*) FROM financial_accounting.fbl3n)
                 + (SELECT count(*) FROM financial_accounting.fbl5n)
              INTO n;
            IF n > 0 THEN
                RAISE EXCEPTION
                    'refusing to rebuild the per-T-Code FI tables: they hold '
                    '% rows of archived SAP records, which no script can '
                    'reload.', n USING ERRCODE = 'restrict_violation';
            END IF;
        END $$;
        """
    )


def _literal(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _protect(table: str, comment: str) -> None:
    """RLS, policies, trigger, grants and scope indexes. Shared by both directions."""
    q = f"{SCHEMA}.{table}"
    op.execute(
        f"ALTER TABLE {q} ADD CONSTRAINT {table}_t_code_fixed "
        f"CHECK (t_code = '{table.upper()}')"
    )
    op.execute(f"ALTER TABLE {q} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {q} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY {table}_company_scope ON {q} FOR SELECT USING ({_SCOPE})")
    op.execute(f"CREATE POLICY {table}_insert_scope ON {q} FOR INSERT WITH CHECK ({_SCOPE})")
    op.execute(f"GRANT SELECT ON {q} TO sap_app, sap_reporting")
    op.execute(f"GRANT SELECT, INSERT ON {q} TO sap_worker")
    op.execute(f"GRANT USAGE, SELECT ON SEQUENCE {SCHEMA}.{table}_fact_id_seq TO sap_worker")
    op.execute(
        f"CREATE TRIGGER trg_fence_{table} BEFORE INSERT OR UPDATE ON {q} "
        f"FOR EACH ROW EXECUTE FUNCTION "
        f"sap_config.assert_import_fence('import_run_id', 'column')"
    )
    op.execute(f"CREATE INDEX ix_{table}_scope ON {q} (company_code, source_system)")
    op.execute(f"CREATE INDEX ix_{table}_run ON {q} (import_run_id)")
    op.execute(f"CREATE INDEX ix_{table}_version ON {q} (dataset_version_id)")
    op.execute(f"CREATE INDEX ix_{table}_posting ON {q} (company_code, posting_date)")
    op.execute(f"COMMENT ON TABLE {q} IS {_literal(comment)}")


def upgrade() -> None:
    _refuse_if_any_rows()
    for table, cols in _TABLES.items():
        q = f"{SCHEMA}.{table}"
        op.execute(f"DROP TABLE {q}")
        body = ",\n".join(f"    {name} {sqltype}" for name, sqltype, _t, _h, _p in cols)
        op.execute(f"CREATE TABLE {q} (\n{_SPINE},\n{body}\n)")
        business = sum(1 for c in cols if c[2] != "-")
        _protect(
            table,
            f"Archived {table.upper()} line items, one typed table per T-Code. Built by "
            f"revision 0061 from the verified package dictionary Data/{table.upper()}/"
            f"metadata/{table}_columns.csv: {business} SAP business columns plus "
            f"{len(cols) - business} package evidence columns. Read-only historical data.",
        )
        op.execute(
            f"CREATE INDEX ix_{table}_document ON {q} "
            f"(company_code, accounting_document_number, fiscal_year)"
        )
        op.execute(
            f"CREATE INDEX ix_{table}_fiscal ON {q} (company_code, fiscal_year, posting_period)"
        )
        op.execute(
            f"COMMENT ON COLUMN {q}.company_code IS "
            f"{_literal('SAP field BUKRS. Company Code. The RLS policy filters on it.')}"
        )
        for name, _sqltype, tech, heading, populated in cols:
            if tech == "-":
                text = f"{EVIDENCE_COMMENT[name]} Populated rows in the verified package: {populated:,}."
            else:
                text = (
                    f"SAP field {tech}. {heading}. Populated rows in the verified "
                    f"package: {populated:,}."
                )
            op.execute(f"COMMENT ON COLUMN {q}.{name} IS {_literal(text)}")


def _revision_0036() -> ModuleType:
    """0036's own module, so the old column lists have ONE definition."""
    path = Path(__file__).with_name("0036_per_tcode_fact_tables.py")
    spec = importlib.util.spec_from_file_location("_rev_0036", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def downgrade() -> None:
    _refuse_if_any_rows()
    old = _revision_0036()
    for table, cols in old._TABLES.items():
        q = f"{SCHEMA}.{table}"
        op.execute(f"DROP TABLE {q}")
        body = ",\n".join(f"    {name} {sqltype}" for name, sqltype, _t, _p in cols)
        op.execute(f"CREATE TABLE {q} (\n{old._SPINE},\n{body}\n)")
        _protect(
            table,
            f"Archived {table.upper()} line items, one table per T-Code "
            f"(owner 2026-12-06). Read-only historical data; no join to any "
            f"other T-Code. {len(cols)} delivered business columns, measured "
            f"from the delivered headers. Created EMPTY by revision 0036.",
        )
        # 0040: fiscal columns integer, plus the document and fiscal indexes.
        for column in ("fiscal_year", "posting_period"):
            op.execute(f"ALTER TABLE {q} ALTER COLUMN {column} TYPE integer USING {column}::integer")
        op.execute(f"CREATE INDEX ix_{table}_document ON {q} (company_code, document_number, fiscal_year)")
        op.execute(f"CREATE INDEX ix_{table}_fiscal ON {q} (company_code, fiscal_year, posting_period)")
        for name, _sqltype, tech, populated in cols:
            note = (
                f"SAP field {tech}. " if tech != "-" else
                "SAP field not identified in this dataset column map. "
            )
            text = (
                f"{note}Measured populated rows at import planning: "
                f"{populated:,}. SOURCED from the delivered extract."
            )
            op.execute(f"COMMENT ON COLUMN {q}.{name} IS {_literal(text)}")
