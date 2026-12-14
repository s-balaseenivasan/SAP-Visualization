"""Each T-Code's DEFAULT column layout, from the client's own templates.

Owner, 2026-12-07: *"check Templates folders that each tcode layout
columns give ... use default for each tcode, remaining all field or layout
change user use column management"*. So a report opens showing the
template's columns, in the template's order; every other delivered column
is still returned and can be switched on in the Columns panel.

SOURCE
------
`Templates/VEPL_Bubka_VRP_SRP_GEP_Migration Templates.xlsx` (read-only),
one sheet per T-Code, the layout on row 3: FBL1N 27 labels, FBL3N 52,
FBL5N 15, no duplicate label within a sheet.

HOW EACH LABEL WAS RESOLVED (measured 2026-12-07)
-------------------------------------------------
Template label -> the delivered file's own header label -> that position's
SAP technical name (the file's `LABEL_AND_TECH` header, or `Columns.xlsx`
for FBL1N_6400, which is `POSITION_VERIFIED`) -> the table column whose
COMMENT records that SAP field. Never by position across files, never by
fuzzy text. 94 labels, every one placed; three needed evidence beyond the
label:

* FBL1N "User Name" is delivered TWICE (`U_USNAM`, `U_SNAME`). `U_USNAM`
  is populated in every row and `U_SNAME` in none (FBL1N_6400 and
  FBL1N_1885 alike, CLAUDE.md Q20 record), so the template's single
  "User Name" is `user_name_usnam`.
* FBL3N "Item" is delivered TWICE. `item_item` (delivered position 38)
  sits between Purchasing Document (37) and Line Item ID (39) exactly as in
  the template, and is populated in exactly the 42,735 rows that carry a
  purchasing document; `item_posn2` (`POSN2`, position 149) is empty in
  all 126,874 rows. So "Item" is `item_item`.
* "Company Code" is `BUKRS`, stored in the spine column `company_code`.

Entries are PHYSICAL column names of `financial_accounting.<table>`
(revision 0036), the stable identity: a label is ambiguous and two of the
columns above carry no usable technical name.

A layout entry the report withholds (FBL1N `account`: on FBL1N `KONTO`
IS the vendor number, Q20) stays listed - the template asks for it - and
is simply not shown; the field set's `omitted` already says why.
"""
from __future__ import annotations

from typing import Final

__all__ = ["TEMPLATE_LAYOUT", "TEMPLATE_SOURCE"]

TEMPLATE_SOURCE: Final = (
    "Templates/VEPL_Bubka_VRP_SRP_GEP_Migration Templates.xlsx, "
    "sheet per T-Code, row 3"
)

#: Table -> physical columns, in template order.
TEMPLATE_LAYOUT: Final[dict[str, tuple[str, ...]]] = {
    "fbl1n": (
        "company_code", "accounting_document_number", "general_ledger_account_number", "account_number",
        "group_account_number", "document_type_code", "reference_document_number", "entry_date",
        "document_date", "net_due_date", "posting_date", "payment_date",
        "clearing_date", "posting_period", "fiscal_year", "fiscal_year_month",
        "document_currency_amount", "document_currency_code",
        "local_currency_amount", "local_currency_code", "profit_center_code",
        "clearing_document_number", "cost_center", "entered_by_username",
        "invoice_reference_document_number", "withholding_tax_base_amount",
        "withholding_tax_amount",
    ),
    "fbl3n": (
        "accounting_document_number", "document_date", "posting_date", "cost_center",
        "plant_code", "company_code", "entered_by_username", "document_type_code",
        "posting_key", "second_local_currency_amount", "local_currency_code",
        "second_local_currency_code", "third_local_currency_code", "local_currency_amount",
        "clearing_document_number", "clearing_date", "line_item_text", "invoice_reference_document_number",
        "reference_document_number", "document_header_text", "general_ledger_account_number",
        "reference_key_one", "reference_key_two", "reference_key_three",
        "vendor_code", "offsetting_account_number", "offsetting_account_type_code",
        "trading_partner_company_id", "tax_code", "fiscal_year_month",
        "withholding_tax_amount", "withholding_tax_base_amount", "wbs_element_code",
        "withholding_tax_exempt_amount", "line_item_quantity", "profit_center_code",
        "posting_period", "purchasing_document_number", "purchasing_document_item_number",
        "line_item_identification_code", "general_ledger_amount", "general_ledger_currency_code",
        "fiscal_year", "document_currency_code", "document_status_code", "customer_code",
        "assignment_number", "third_local_currency_amount", "document_currency_amount",
        "account_number", "house_bank_account_id", "account_type_code",
    ),
    "fbl5n": (
        "account_number", "accounting_document_number", "document_type_code", "assignment_number",
        "document_date", "posting_date", "local_currency_code",
        "local_currency_amount", "reference_document_number", "tax_code",
        "clearing_document_number", "line_item_text", "profit_center_code", "document_currency_amount",
        "document_currency_code",
    ),
}
