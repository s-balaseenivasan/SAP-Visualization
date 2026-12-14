"""Verify QM03 NCR_DETAILS notification rows against QM03_NCR/QM03_NCR_details/1_Data/CSV/QM03_NCR_all_fields.csv.
Read-only. Source is label-only; map is by label and given by source POSITION because two labels repeat
('Costs: Currency Key' at 98/106, 'Costs: Invoiced to' at 101/103)."""
import csv, re, sys, json, collections
D = sys.argv[1]
src = list(csv.reader(open(f"{D}/QM03_NCR/QM03_NCR_details/1_Data/CSV/QM03_NCR_all_fields.csv", encoding="utf-8-sig")))
H, R = src[0], src[1:]
pkg = {r["notification_number"]: r for r in csv.DictReader(open(f"{D}/QM03/data/qm03_notification.csv", encoding="utf-8-sig")) if r["source_dataset"] == "NCR_DETAILS"}
ix = {}
for i, h in enumerate(H):
    ix.setdefault(h, i)
MAP = {  # package column -> source position
 "notification_type": ix["Notification Type"], "production_type": ix["NC (V_TEXTO1)"], "notification_version": ix["NC (V_TEXTO2)"],
 "system_status": ix["Status"], "material_number": ix["Basic Info: Material"], "material_description": ix["Basic Info: Material (MATKTX)"],
 "machine_model": ix["Basic Info: Machine size"], "affected_quantity": ix["Basic Info: Quantity"], "unit_of_measure": ix["Basic Info: Unit of Measure"],
 "serial_number": ix["Basic Info: Serial Number"], "general_component_level1_code": ix["Basic Info: General component level 1"],
 "general_component_level1_desc": ix["Basic Info: General component level 1 (DESCR)"], "general_component_level2_code": ix["Basic Info: General component level 2"],
 "general_component_level2_desc": ix["Basic Info: General component level 2 (DESCR)"], "severity_code": ix["Basic Info: Severity"],
 "severity_description": ix["Basic Info: Severity (DESCR)"], "subtype_code": ix["Basic Info: Subtype"], "subtype_description": ix["Basic Info: Subtype (DESCR)"],
 "vendor_account_number": ix["Basic Info: Vendor"], "vendor_name": ix["Basic Info: Vendor (NAME1)"], "esn_code": ix["Basic Info: ESN CODE"],
 "step_process_group": ix["Basic Info: Step Process"], "step_process_code": ix["Basic Info: Coding"], "step_process_description": ix["Basic Info: Step Process (KURZTEXT)"],
 "plant_code": ix["Basic Info: Plant"], "plant_name": ix["Basic Info: Plant (MAWERKTX)"], "detected_by_role": ix["Aditional Info: Detected by"],
 "shift_team_code": ix["Aditional Info: Shift / Team"], "project_definition_code": ix["Basic Info: Windfarm"], "windfarm_description": ix["Basic Info: Windfarm (ZZPOST1)"],
 "functional_location_code": ix["Basic Info: FunctLocation"], "functional_location_desc": ix["Basic Info: FunctLocation (PLTXT)"],
 "defect_count_header": 72, "defect_total_header": 73, "action_word_label": ix["Defects / Actions / Actions: FESWORTPK"],
 "action_code_group": ix["Defects / Actions / Actions: Code Group - Problem"], "action_problem_code": ix["Defects / Actions / Actions: Problem or Damage Code"],
 "action_problem_text": ix["Defects / Actions / Actions: TXTCDFE"], "action_count_header": 79, "action_total_header": 80,
 "g4_notification_number": ix["Aditional Info: G4 Notification Number"], "eight_d_number": ix["Aditional Info: 8D No"],
 "eight_d_proposal_number": ix["Aditional Info: 8D Proposal"], "eight_d_proposal_text": ix["Aditional Info: 8D Proposal (QMTXT)"],
 "purchasing_item_number": ix["Aditional Info: Item"], "nonconformity_rate_code": ix["Aditional Info: Nonconformity Rate"],
 "nonconformity_rate_desc": ix["Aditional Info: Nonconformity Rate (ZZNON_CONF_DESC)"], "final_decision_code": ix["Decision - Workflow: Final Decision"],
 "final_decision_text": ix["Decision - Workflow: Final Decision (V_DICTCAL)"], "cost_order_number": 92, "cost_order_description": 93,
 "cost_type_level1_code": 94, "cost_type_level2_code": 95, "cost_type_description": 96, "defect_cost_amount": 97, "defect_cost_currency": 98,
 "repairing_hours": 99, "nocash_cost_amount": 105, "nocash_cost_currency": 106,
}
def iso(v):
    m = re.fullmatch(r"(\d\d)\.(\d\d)\.(\d{4})", v.strip()); return f"{m[3]}-{m[2]}-{m[1]}" if m else None
def same(a, b):
    if a == b: return "EQ"
    if "".join(a.split()) == "".join(b.split()): return "WS"
    if iso(a) == b: return "DATE_ISO"
    try:
        if float(a.replace(",", "")) == float(b): return "NUM"
    except ValueError: pass
    if a.strip().lstrip("0") == b.lstrip("0") and a.strip(): return "LEADING_ZEROS"
    if a.strip().upper() in ("X", "1") and b == "true": return "BOOL"
    return None
diff = collections.Counter(); acc = collections.Counter(); ex = collections.defaultdict(list)
for r in R:
    p = pkg[r[0].lstrip("0")]
    for col, i in MAP.items():
        s = same(r[i], p[col])
        if s is None:
            diff[col] += 1
            if len(ex[col]) < 4: ex[col].append((r[0], r[i][:70], p[col][:70]))
        elif s != "EQ": acc[f"{col}:{s}"] += 1
used = set(MAP.values()) | {0}
unmapped = {f"{i}:{H[i]}": sum(1 for r in R if r[i].strip()) for i in range(len(H)) if i not in used}
unmapped = {k: v for k, v in unmapped.items() if v}
filled_pkg_unmapped = {c: sum(1 for p in pkg.values() if p[c]) for c in next(iter(pkg.values())) if c not in MAP and c not in ("id", "created_at", "notification_number", "source_dataset")}
print(json.dumps({"src_rows": len(R), "pkg_rows": len(pkg), "differences": diff, "accepted": acc, "examples": ex,
                  "source_columns_unmapped_populated": unmapped,
                  "package_columns_not_from_this_file_populated": {k: v for k, v in filled_pkg_unmapped.items() if v}}, indent=1, ensure_ascii=False))
