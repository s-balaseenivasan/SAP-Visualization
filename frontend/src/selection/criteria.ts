import { ALL_VALUES, type ClipboardDelimiter } from './multipleValues';

/**
 * Selection criteria, defined PER T-CODE, in one place.
 *
 * Each T-Code lists the criteria its selection screen offers, in order. The
 * screen renders whatever is listed here and nothing else, so giving a T-Code
 * a different screen is an edit to this file, never to `Selection.tsx`.
 *
 * WHAT A CRITERION MAY NAME
 * -------------------------
 * `field` is the ENGLISH BUSINESS column the report's execute contract
 * projects (Q17) - the same name the grid header and the export carry. No SAP
 * technical name belongs here. The server is the real control: a filter on a
 * column the report does not project is REFUSED (`SEL_001`), never ignored,
 * so a criterion listed here for a column that is not available cannot
 * silently return an unfiltered page.
 *
 * WHAT IS DELIBERATELY ABSENT
 * ---------------------------
 * - Vendor (FBL1N): Q20 is unresolved - `LIFNR`/`U_LIFNR` are still with the
 *   Extraction Team and no production surface may expose the vendor pair.
 * - Customer (FBL5N): FBL3N/FBL5N were owner-approved 2026-12-06 for the
 *   shared FI columns only; no customer column is mapped.
 * - Fiscal criteria that require profiling are offered only when the dataset
 *   enables fiscal semantics (R-48).
 *
 * THE POSTING DATE IS THE BASE RANGE
 * ----------------------------------
 * Date-based reports require a base range entered by the user.
 * QM03 uses an exact NC number lookup. Other criteria apply as server-side
 * filters and combine with AND.
 */

export type CriterionKind =
  /** One company code from those the user is granted for this T-Code. */
  | "company"
  /** Several exact values, entered in a popup (G/L 1, G/L 2, ...). */
  | "multi-text"
  /** Several four-digit years for an integer year column. */
  | "multi-year"
  /** From/to dates on the base range - the posting date (mode A). */
  | "base-date-range"
  /** Optional from/to dates applied as a server filter. */
  | "date-range"
  /** Tick one or more values from a fixed list, or from the values present
   *  in the published data (`valuesFromServer`). */
  | "pick-list";

/** One fixed choice of a `pick-list`. `value` is what the server receives. */
export interface PickOption {
  value: string;
  label: string;
  summaryLabel?: string;
  count?: number;
}

export interface CriterionDef {
  /** Stable id; also the root of the inputs' DOM ids. */
  id: string;
  kind: CriterionKind;
  label: string;
  required?: boolean;
  clipboardDelimiters?: readonly ClipboardDelimiter[];
  inputMode?: "text" | "numeric";
  maxValues?: number;
  maxValueLength?: number;
  summaryLabel?: string;
  /** Business column the criterion filters, where it filters one. */
  field?: string;
  /** Short label for one value in the multiple-value popup, e.g. "G/L". */
  itemLabel?: string;
  /** Hint shown under the field. */
  hint?: string;
  /** For `multi-text`: what a single value may look like. */
  pattern?: RegExp;
  patternMessage?: string;
  /** Requires the dataset's fiscal semantics to be verified (R-48). */
  needsFiscal?: boolean;
  /** Filter operator for text criteria. */
  operator?: "in" | "leading_code_in" | "contains_any";
  /** For `pick-list`: fixed choices. */
  options?: readonly PickOption[];
  /** For `pick-list`: the choices are the values present in the published
   *  data, fetched from the server for this report. */
  valuesFromServer?: boolean;
  /** For `pick-list`: a search box narrows the list, and only the first
   *  matches are drawn. For lists too long to scroll (ME2J's 8,977 WBS
   *  elements). Ticked values stay ticked whatever the search shows. */
  searchable?: boolean;
}

/** The server accepts up to this many values per list filter. */
export const MAX_MULTI_VALUES = 1000;

export function criterionValueError(def: CriterionDef, value: string): string | undefined {
  if (value === ALL_VALUES) return undefined;
  if (def.kind === "multi-year" && !/^\d{4}$/.test(value)) return "Enter a four-digit year.";
  if (def.pattern && !def.pattern.test(value)) return def.patternMessage ?? "Enter a valid value.";
  if (def.maxValueLength !== undefined && value.length > def.maxValueLength) {
    return `Enter at most ${def.maxValueLength} characters.`;
  }
  return undefined;
}

/** The company-code field's id, shared with the selection screen, which
 *  validates the typed code against it. */
export const COMPANY_ID = "sel-company";

const COMPANY: CriterionDef = {
  id: COMPANY_ID,
  kind: "company",
  label: "Company code",
  field: "company_code",
};

const GL_ACCOUNT: CriterionDef = {
  id: "sel-gl",
  kind: "multi-text",
  label: "G/L account",
  field: "gl_account_code",
  itemLabel: "G/L",
  // SAKNR is CHAR(10) in SAP. Measured in the archive: every stored value is
  // 8 characters, and FBL3N carries alphanumeric codes such as `L7780711`,
  // so letters are allowed and nothing is zero-padded.
  pattern: /^[A-Za-z0-9]{1,10}$/,
  patternMessage: "A G/L account is 1 to 10 letters or digits.",
  hint: "Matched exactly, as stored (e.g. 40000000). Use + for more accounts.",
};

const FISCAL_YEAR: CriterionDef = {
  id: "sel-fy",
  kind: "multi-year",
  label: "Fiscal year",
  field: "fiscal_year",
  itemLabel: "Year",
  needsFiscal: true,
  hint: "Four-digit fiscal year. Use + for more years.",
};

const POSTING_DATE: CriterionDef = {
  id: "sel-posting",
  kind: "base-date-range",
  label: "Posting date",
  field: "posting_date",
};

const DOCUMENT_DATE: CriterionDef = {
  id: "sel-doc",
  kind: "date-range",
  label: "Document date",
  field: "document_date",
  hint: "Optional. Leave either end empty for an open range.",
};

const COST_ELEMENT_ACCOUNT: CriterionDef = {
  id: "sel-gl",
  kind: "multi-text",
  label: "G/L account (cost element)",
  field: "cost_element_code",
  itemLabel: "Cost element",
  hint: "Matches the cost element recorded on the line. Use + for more values.",
};

const STORED_FISCAL_YEAR: CriterionDef = { ...FISCAL_YEAR, needsFiscal: false };

const MATERIAL: CriterionDef = {
  id: "sel-material",
  kind: "multi-text",
  label: "Material code",
  field: "material_code",
  itemLabel: "Material",
  pattern: /^.{1,18}$/,
  patternMessage: "A material code is 1 to 18 characters.",
  hint: "Matched exactly, as stored (e.g. GP133992). Use + for more materials.",
};

const exact = (id: string, label: string, field: string): CriterionDef => ({
  id: `sel-${id}`, kind: "multi-text", label, field,
  clipboardDelimiters: ["newline", "tab"],
});

const CO_PLANT: CriterionDef = {
  id: "sel-plant", kind: "multi-text", label: "Plant code", field: "plant_code",
};

const OPTIONAL_WBS: CriterionDef = {
  id: "sel-wbs", kind: "multi-text", label: "WBS element", field: "wbs_element_code",
  hint: "Optional. Enter the WBS element as shown in the report.",
};

// --- ME2K: Purchasing Documents by Cost Center (materials_management.me2k, rev. 0067)
// Date only: ME2K has no fiscal year or period column. The base range is the
// purchase order date (`Document Date`), populated in every row of both
// companies. Since 2026-12-09 ME2K's criteria are ME2N's (owner): the vendor
// cell is "code  name", so the supplier code matches its FIRST word exactly.

const PURCHASE_ORDER_DATE: CriterionDef = {
  id: "sel-po-date",
  kind: "base-date-range",
  label: "Purchase order date",
  field: "purchase_order_date",
};

// --- ME2N: Purchasing Documents (materials_management.me2n, rev. 0066) ----
// Owner 2026-12-09: company code, supplier code, PO date from/to, PO status
// (multi-select), material code (optional), plant (multi), PO group (multi).
// The base range is the purchase order date, populated in every row of both
// companies.
//
// Supplier: the delivered cell is code AND name in one value
// (`501134     Siemens Gamesa ...`), measured with a numeric leading code in
// all 1,207,681 populated rows - 6-7 digits for a vendor, 4 for a supplying
// plant. So the code is matched against the cell's FIRST word exactly
// (`leading_code_in`): `5011` does not match `501134`.
//
// PO status is DERIVED (owner's choice): no status column exists in ME2N.
// The server holds the definitions; these keys are all it accepts.

const SUPPLIER_CODE: CriterionDef = {
  id: "sel-supplier",
  kind: "multi-text",
  label: "Supplier code",
  field: "vendor_or_supplying_plant",
  operator: "leading_code_in",
  itemLabel: "Supplier",
  pattern: /^[0-9]{1,10}$/,
  patternMessage: "A supplier code is 1 to 10 digits, without the name.",
  hint: "Vendor (e.g. 501134) or supplying plant (e.g. 6404), matched exactly. Use + for more.",
};

const PO_STATUS: CriterionDef = {
  id: "sel-po-status",
  kind: "pick-list",
  label: "PO status",
  field: "purchase_order_status",
  options: [
    {
      value: "open_for_delivery",
      label: "Open for delivery (quantity still to deliver)",
      summaryLabel: "Open for delivery",
    },
    {
      value: "open_for_invoice",
      label: "Open for invoice (quantity still to invoice)",
      summaryLabel: "Open for invoice",
    },
    { value: "closed", label: "Closed (nothing left to deliver or invoice)", summaryLabel: "Closed" },
  ],
  hint: "Derived from the open quantities. Tick none for every status; a line can be open for both.",
};

const PO_PLANT: CriterionDef = {
  id: "sel-plant",
  kind: "pick-list",
  label: "Plant code",
  field: "plant_code",
  valuesFromServer: true,
  hint: "Plants present in this company's data. Tick none for every plant.",
};

const PO_GROUP: CriterionDef = {
  id: "sel-po-group",
  kind: "pick-list",
  label: "PO group",
  field: "purchasing_group_code",
  valuesFromServer: true,
  hint: "Purchasing groups present in this company's data. Tick none for every group.",
};

const PRODUCTION_ORDER: CriterionDef = {
  id: "sel-production-order",
  kind: "multi-text",
  label: "Production Order (MO Number)",
  field: "order_number",
  itemLabel: "MO number",
  required: true,
  clipboardDelimiters: ["newline", "tab", "comma"],
  inputMode: "numeric",
  maxValueLength: 12,
  summaryLabel: "MO numbers",
  pattern: /^[0-9]{1,12}$/,
  patternMessage: "A production order number is 1 to 12 digits.",
  hint: "Enter an MO number or use multiple selection.",
};

/** The criteria each T-Code's selection screen offers, in screen order. */
export const SELECTION_CRITERIA: Readonly<
  Record<string, readonly CriterionDef[]>
> = {
  COOIS: [PRODUCTION_ORDER],
  ZQM36: [{ ...PRODUCTION_ORDER, field: "top_order_number" }],
  FBL1N: [COMPANY, GL_ACCOUNT, FISCAL_YEAR, POSTING_DATE, DOCUMENT_DATE],
  FBL3N: [COMPANY, GL_ACCOUNT, FISCAL_YEAR, POSTING_DATE, DOCUMENT_DATE],
  FBL5N: [COMPANY, GL_ACCOUNT, FISCAL_YEAR, POSTING_DATE, DOCUMENT_DATE],
  KE5Z: [COMPANY, GL_ACCOUNT, STORED_FISCAL_YEAR, POSTING_DATE, DOCUMENT_DATE],
  KSB1: [
    COMPANY, COST_ELEMENT_ACCOUNT, STORED_FISCAL_YEAR, POSTING_DATE, DOCUMENT_DATE, CO_PLANT,
    { id: "sel-cost-center", kind: "multi-text", label: "Cost center", field: "cost_center" },
  ],
  CJI3: [
    COMPANY, COST_ELEMENT_ACCOUNT, STORED_FISCAL_YEAR, POSTING_DATE, DOCUMENT_DATE, CO_PLANT,
    OPTIONAL_WBS,
    exact("po", "PO", "purchasing_document_number"),
    exact("wo", "WO", "order_number"),
  ],
  QM03: [{
    ...exact("nc-number", "NC Number", "notification_number"),
    required: true,
    inputMode: "numeric",
    maxValueLength: 20,
    summaryLabel: "NC numbers",
    pattern: /^[0-9]{1,20}$/,
    patternMessage: "An NC number is 1 to 20 digits.",
  }],
  VCUST: [
    exact("customer", "Customer", "customer_account_number"),
    { ...exact("customer-name", "Name", "customer_name"), operator: "contains_any" },
  ],
  MB51: [
    COMPANY,
    {
      id: "sel-plant",
      kind: "multi-text",
      label: "Plant",
      field: "plant_code",
      itemLabel: "Plant",
    },
    {
      id: "sel-storage-location",
      kind: "multi-text",
      label: "Storage location",
      field: "storage_location_code",
      itemLabel: "Storage location",
    },
    POSTING_DATE,
    {
      id: "sel-movement-type",
      kind: "multi-text",
      label: "Movement type",
      field: "movement_type_code",
      itemLabel: "Movement type",
    },
    {
      id: "sel-material-document-year",
      kind: "multi-year",
      label: "Material document year",
      field: "material_document_year",
      itemLabel: "Year",
    },
    DOCUMENT_DATE,
    {
      id: "sel-material",
      kind: "multi-text",
      label: "Material",
      field: "material_code",
      itemLabel: "Material",
    },
  ],
  ZFI111: [exact("invoice", "Invoice number", "invoice_number")],
  ZFI114: [
    {
      id: "sel-posting",
      kind: "date-range",
      label: "Posting date",
      field: "goods_issue_posting_date",
      hint: "Optional. Leave either end empty for an open range.",
    },
    exact("delivery-challan", "Delivery challan number", "delivery_challan_number"),
    exact("po", "Purchasing document number", "purchasing_document_number"),
  ],
  ZLO04: [
    exact("info-record", "Purchasing info record number", "purchasing_info_record_number"),
    exact("purchasing-org", "Purchasing organization code", "purchasing_organization_code"),
  ],
  ZMM198: [exact("storage-location", "Storage location", "storage_location_code")],
  ZMM67: [
    {
      ...POSTING_DATE,
      kind: "date-range",
      hint: "Optional. Archive coverage: 30-07-2009 to 31-03-2024 · format DD-MM-YYYY. Leave either end empty for an open range.",
    },
    {
      ...exact("plant", "Plant", "plant_code"),
      itemLabel: "Plant",
      inputMode: "numeric",
      maxValueLength: 4,
      pattern: /^[0-9]{4}$/,
      patternMessage: "A plant code is 4 digits (e.g. 6400).",
      hint: "Optional. 4-digit plant code (e.g. 6400). Use + for more plants.",
    },
    {
      ...exact("material", "Material", "material_code"),
      itemLabel: "Material",
      maxValueLength: 18,
      pattern: /^[^a-z]{1,18}$/,
      patternMessage: "Enter material code in uppercase (1 to 18 characters, no lowercase).",
      hint: "Optional. Matched exactly in uppercase, as stored (e.g. GP585001). Use + for more materials.",
    },
    {
      ...exact("material-doc", "Material document number", "material_document_number"),
      itemLabel: "Material document",
      inputMode: "numeric",
      maxValueLength: 10,
      pattern: /^[0-9]{10}$/,
      patternMessage: "A material document number is 10 digits.",
      hint: "Optional. 10-digit material document number (e.g. 4905847568). Use + for more.",
    },
    {
      ...exact("delivery-note", "Delivery note", "delivery_note_number"),
      itemLabel: "Delivery note",
      maxValueLength: 16,
      hint: "Optional. Matched exactly as stored, including leading zeros and case (e.g. 0043323203). Use + for more.",
    },
    {
      ...exact("production-order", "Production order number", "production_order_number"),
      itemLabel: "Production order",
      maxValueLength: 11,
      pattern: /^[A-Z0-9]{6,11}$/,
      patternMessage: "A production order number is 6 to 11 uppercase letters or digits (e.g. 106024109 or 0410388IN).",
      hint: "Optional. Production order (PO) matched exactly, including leading zeros (e.g. 106024109). Use + for more.",
    },
    {
      ...exact("serial", "Serial number", "serial_number"),
      itemLabel: "Serial number",
      maxValueLength: 18,
      pattern: /^[^a-z]{1,18}$/,
      patternMessage: "Enter serial number in uppercase (1 to 18 characters, no lowercase).",
      hint: "Optional. Matched exactly as stored, including leading zeros (e.g. 0001/11). Use + for more.",
    },
  ],
  ZMM173: [
    COMPANY,
    exact("plant", "Plant", "plant_code"),
    exact("purchasing-org", "Purchasing organization", "purchasing_organization_code"),
  ],
  ME80FN: [
    exact("plant", "Plant", "plant_code"),
    exact("po", "PO number", "purchasing_document_number"),
    exact("supplier", "Supplier code", "vendor_code"),
    exact("material", "Material", "material_code"),
    exact("document-status", "Document status", "document_status_code"),
  ],
  // Owner 2026-12-09: ME2K gets the same criteria as ME2N. Measured: the
  // vendor cell is "code  name" here too, and the material (EMATN) is named
  // in 19,061 of 626,621 6400 items and in none of 1885's 3,705.
  ME2K: [
    COMPANY,
    SUPPLIER_CODE,
    PURCHASE_ORDER_DATE,
    PO_STATUS,
    {
      ...MATERIAL,
      hint: "Optional. Matched exactly, as stored. Most ME2K items name no material.",
    },
    PO_PLANT,
    PO_GROUP,
  ],
  // Owner 2026-12-09: company code, supplier code, PO date from/to, PO status
  // (multi-select), material code (optional), plant (multi), WBS element
  // (multi, optional), PO group (multi). Measured in production: every vendor
  // cell is "code  name"; the material is named in 7,713 of 372,099 6400 rows
  // and in none of 1885's 2,066; 8,977 WBS elements in 6400, 33 in 1885.
  ME2J: [
    COMPANY,
    SUPPLIER_CODE,
    PURCHASE_ORDER_DATE,
    PO_STATUS,
    {
      ...MATERIAL,
      hint: "Optional. Matched exactly, as stored. Most ME2J items name no material.",
    },
    PO_PLANT,
    {
      id: "sel-wbs",
      kind: "pick-list",
      label: "WBS element",
      field: "wbs_element_code",
      valuesFromServer: true,
      searchable: true,
      hint: "Optional. WBS elements present in this company's data; type to search. Tick none for every WBS element.",
    },
    PO_GROUP,
  ],
  // Owner 2026-12-09: company code, supplier code, PO date from/to, PO status
  // (multi-select), material code (optional), plant (multi), PO group (multi).
  // The supplier is the leading code of SAP's "Vendor/suppl. plant" cell, as
  // for ME2N/ME2K/ME2J.
  ME2M: [
    COMPANY,
    SUPPLIER_CODE,
    PURCHASE_ORDER_DATE,
    PO_STATUS,
    {
      ...MATERIAL,
      hint: "Optional. Matched exactly, as stored. Use + for more materials.",
    },
    PO_PLANT,
    PO_GROUP,
  ],
  // Owner 2026-12-09: plant, purchasing organization, company code, supplier,
  // account group. MKVZ is supplier master data: no date, so no base range.
  // Measured over all 11,712 rows: every supplier code is 4-7 digits, stored
  // without leading zeros. Plant is DERIVED (revision 0077, LFA1-WERKS): only the
  // 122 suppliers that represent a plant carry one.
  MKVZ: [
    COMPANY,
    {
      id: "sel-plant",
      kind: "pick-list",
      label: "Plant",
      field: "plant_code",
      valuesFromServer: true,
      searchable: true,
      hint: "Optional. Only suppliers that represent a plant (internal plant-suppliers) have one. Tick none for every supplier.",
    },
    {
      id: "sel-purchasing-org",
      kind: "pick-list",
      label: "Purchasing organization",
      field: "purchasing_organization_code",
      valuesFromServer: true,
      hint: "Tick none for every purchasing organization.",
    },
    {
      id: "sel-supplier",
      kind: "multi-text",
      label: "Supplier",
      field: "vendor_code",
      itemLabel: "Supplier",
      pattern: /^[0-9]{1,10}$/,
      patternMessage: "A supplier code is 1 to 10 digits.",
      hint: "Matched exactly, without leading zeros (e.g. 219630). Use + for more suppliers.",
    },
    {
      id: "sel-account-group",
      kind: "pick-list",
      label: "Account group",
      field: "vendor_account_group_code",
      valuesFromServer: true,
      hint: "Tick none for every account group.",
    },
  ],
  // VA05 (owner 2026-12-09): sales order number and customer number. No date was
  // asked for, so no base range. Measured over all 343,173 rows: every sales order
  // number is 8 digits, every customer code 6-7 digits, none with a leading zero.
  VA05: [
    COMPANY,
    {
      id: "sel-sales-order",
      kind: "multi-text",
      label: "Sales order number",
      field: "sales_document_number",
      itemLabel: "Sales order",
      pattern: /^[0-9]{1,10}$/,
      patternMessage: "A sales order number is 1 to 10 digits.",
      hint: "Optional. Matched exactly (e.g. 21000486). Use + for more sales orders.",
    },
    {
      id: "sel-customer",
      kind: "multi-text",
      label: "Customer number",
      field: "customer_code",
      itemLabel: "Customer",
      pattern: /^[0-9]{1,10}$/,
      patternMessage: "A customer number is 1 to 10 digits.",
      hint: "Optional. Matched exactly, without leading zeros (e.g. 100005). Use + for more customers.",
    },
  ],
  ME2N: [
    COMPANY,
    SUPPLIER_CODE,
    PURCHASE_ORDER_DATE,
    PO_STATUS,
    {
      ...MATERIAL,
      hint: "Optional. Matched exactly, as stored. Use + for more materials.",
    },
    PO_PLANT,
    PO_GROUP,
  ],
};

/** A T-Code with no definition yet gets the company and the base range only:
 *  the two things every dataset's selection contract is known to support. */
const FALLBACK: readonly CriterionDef[] = [COMPANY, POSTING_DATE];

export function criteriaFor(tCode: string, company?: string): readonly CriterionDef[] {
  const criteria = SELECTION_CRITERIA[tCode] ?? FALLBACK;
  // The published 1885 extracts for these two reports have no Material codes.
  if (company === '1885' && (tCode === 'ME2J' || tCode === 'ME2K')) {
    return criteria.filter((definition) => definition.field !== 'material_code');
  }
  return criteria;
}
