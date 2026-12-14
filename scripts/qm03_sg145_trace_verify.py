"""Verify Data/QM03/data/qm03_sg145_po_trace.csv cell by cell against the 54 VRP exports
Data/QM03_NCR/SR_QM_PO_TRACE_SG145/1_Manual_exports/VRP/*.xlsx. Read-only.
Pairing: (source_file, source_row_number = 1-based data row). Map: by header label at its position
(the last three headers are blank; positions 45-47 are the ALV trailing columns named in the catalog)."""
import csv, datetime, glob, json, os, sys, collections
import openpyxl

D = sys.argv[1]
VRP = f"{D}/QM03_NCR/SR_QM_PO_TRACE_SG145/1_Manual_exports/VRP"
LABELS = ['Reserve', 'Material', 'Material Description', 'Serial Number', 'Batch', 'Receiving Plant Code', 'Receiving Plant Name',
          'Receiving Prod.Order', 'Receiv.Plnt.Mat.Doc', 'Receiv.Plnt.Mat.Doc.Item', 'WBS Element', 'WBS Description', 'Mat.Doc.Quantity',
          'Mat.Doc.Unit of Entry', 'Consumed Posting Date', 'Supplying Plant Code', 'Supplying Plant Name', 'Supplying Prod.Order',
          'Supl.Plnt.Mat.Doc', 'Supl.Plnt.Mat.Doc.Item', 'Equipment', 'Functional Location', 'Purchase order', 'Pur.Ord.Item', 'Supplier',
          'Vendor Name', 'Pur.Ord.Quantity', 'Pur.Ord.Unit of Measure', 'Pur.Doc.Date', 'Mat.Doc SLOC', 'Status', 'Trace Type',
          'Mat.Doc Mov Type', 'Procurement Type', 'Installed Base', 'Cntry/Reg of Origin', 'Commodity Code', 'Component Delete Indicator',
          'Vendor Batch no', 'Expiry date SLED', 'Operation assignment', 'Superior Ibase', 'Order Type', 'Material Document',
          'Material Doc.Item', '', '', '']
COLS = ['bom_level_number', 'material_number', 'material_description', 'serial_number', 'batch_number', 'receiving_plant_code',
        'receiving_plant_name', 'receiving_production_order', 'receiving_material_document', 'receiving_material_doc_item', 'wbs_element_code',
        'wbs_description', 'material_doc_quantity', 'material_doc_unit', 'consumed_posting_date', 'supplying_plant_code', 'supplying_plant_name',
        'supplying_production_order', 'supplying_material_document', 'supplying_material_doc_item', 'equipment_number', None,
        'purchase_order_number', 'purchase_order_item', 'vendor_account_number', 'vendor_name', 'purchase_order_quantity', 'purchase_order_unit',
        'purchasing_document_date', 'material_doc_storage_loc', 'trace_status_text', 'trace_type_text', 'movement_type_code',
        'procurement_type_code', 'installed_base_number', 'country_of_origin_code', 'commodity_code', 'component_deleted_flag', None, None,
        'operation_assignment_code', 'superior_ibase_number', 'order_type_code', None, 'material_doc_item_ref', 'selection_marker',
        'selected_root_order', 'tree_node_expanded_flag']


def norm(v):
    if v is None: return ""
    if isinstance(v, datetime.datetime): return v.date().isoformat()
    if isinstance(v, float): return repr(v)
    return str(v)


def same(a, b):
    if a == b: return "EQ"
    if "".join(a.split()) == "".join(b.split()): return "WS"
    try:
        if float(a) == float(b): return "NUM"
    except ValueError: pass
    if a.lower() in ("x", "true") and b == "true" or a.lower() in ("", "false") and b == "false": return "BOOL"
    return None


pkg = csv.DictReader(open(f"{D}/QM03/data/qm03_sg145_po_trace.csv", encoding="utf-8-sig"))
diff = collections.Counter(); acc = collections.Counter(); ex = collections.defaultdict(list)
unmapped = collections.Counter(); hdr_bad = []; n_src = 0; order_bad = 0; seq_bad = 0; root_bad = 0; summ_bad = 0; files = 0
pending = None; last_seq = 0
for f in sorted(glob.glob(f"{VRP}/*.xlsx")):
    files += 1; name = os.path.basename(f)
    ws = openpyxl.load_workbook(f, read_only=True, data_only=True)["Sheet1"]
    it = ws.iter_rows(values_only=True)
    h = [norm(x) for x in next(it)]
    if h[:48] != LABELS or any(x for x in h[48:]): hdr_bad.append((name, h))
    root = ""
    for k, row in enumerate(it, 1):
        row = [norm(x) for x in row] + [""] * (48 - len(row))
        if not any(row): continue
        n_src += 1
        p = next(pkg)
        if p["source_file"] != name or p["source_row_number"] != str(k): order_bad += 1; continue
        if int(p["trace_row_seq"]) != last_seq + 1: seq_bad += 1
        last_seq = int(p["trace_row_seq"])
        if row[0] == "1": root = row[7] or row[17] or row[3]
        summary = row[0] == "" and row[1] == ""
        if (p["is_summary_row_flag"] == "true") != summary: summ_bad += 1
        for i in range(48):
            col = COLS[i]
            if col is None:
                if row[i].strip(): unmapped[LABELS[i] or f"blank@{i}"] += 1
                continue
            s = same(row[i], p[col])
            if s is None:
                diff[col] += 1
                if len(ex[col]) < 3: ex[col].append((name, k, row[i][:50], p[col][:50]))
            elif s != "EQ": acc[f"{col}:{s}"] += 1
        if len(row) > 48 and any(row[48:]): unmapped["beyond_48"] += 1
rest = sum(1 for _ in pkg)
print(json.dumps({"files": files, "src_rows": n_src, "pkg_rows_unconsumed": rest, "header_mismatch": hdr_bad[:3], "order_mismatch": order_bad,
                  "trace_row_seq_gaps": seq_bad, "summary_flag_mismatch": summ_bad, "differences": diff, "accepted": acc, "examples": ex,
                  "unmapped_populated": unmapped}, indent=1, ensure_ascii=False, default=str))
