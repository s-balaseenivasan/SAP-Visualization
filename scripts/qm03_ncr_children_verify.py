"""Verify QM03 NCR_DETAILS child tables against QM03_NCR/QM03_NCR_details/1_Data/CSV/*.csv. Read-only.
Pairing key: (notification_number, row number). Label maps are explicit; every populated source column must be mapped."""
import csv, re, sys, json, collections
D = sys.argv[1]
B = f"{D}/QM03_NCR/QM03_NCR_details/1_Data/CSV/"
WF = {"Row": "workflow_row_number", "End Date": "workflow_end_date", "Changed by": "changed_by_user", "Created by": "created_by_user",
      "Created on": "created_on_date", "Petitioner": "petitioner_name", "Start Date": "workflow_start_date", "Data changed": "changed_on_date",
      "Assigned Resp": "assigned_responsible_name", "Task Assigned": "task_assigned_text", "Function Destin": "destination_function",
      "Hora Modificación": "changed_at_time", "Time of entry": "created_at_time", "Hora Creación": "created_at_time"}
JOBS = [
 ("QM03_NCR_Defects.csv", "qm03_defect", "defect_row_number", lambda p: p["source_dataset"] == "NCR_DETAILS",
  {"Row": "defect_row_number", "No.": "defect_item_number", "Text": "long_text_summary", "Assembly": "assembly_material", "Changed by": "changed_by_user",
   "Changed on": "changed_on_date", "Code group": "code_group_code", "Created by": "created_by_user", "Created on": "created_on_date",
   "Defect type": "defect_code", "Code group (2)": "secondary_code_group_code", "Item long text": "long_text_summary", "ObjectPartCode": "object_part_code",
   "Defect type (2)": "defect_description", "DefectValuation": "defect_valuation", "Number of defects": "defect_count", "ObjectPartCode (2)": "object_part_text"}),
 ("QM03_NCR_Actions_tasks.csv", "qm03_action_task", "action_row_number", lambda p: p["source_dataset"] == "NCR_DETAILS",
  {"Row": "action_row_number", "No.": "task_item_number", "List name": "responsible_list_name", "Task code": "task_code", "Task text": "task_text",
   "Changed by": "changed_by_user", "Changed on": "changed_on_date", "Code group": "task_code_group", "Created by": "created_by_user",
   "Created on": "created_on_date", "Responsible": "responsible_partner", "Task Status": "task_status_code", "Planned finish": "planned_finish_date",
   "Task code text": "task_code_text", "Task long text": None, "Task processor": "task_processor_text", "Completion Date": "actual_completion_date"}),
 ("QM03_NCR_Partners.csv", "qm03_partner", "partner_row_number", lambda p: p["source_dataset"] == "NCR_DETAILS",
  {"Row": "partner_row_number", "Name": "partner_full_name", "Funct": "partner_function_name", "Partner": "partner_identifier"}),
 ("QM03_NCR_Decision_workflow.csv", "qm03_workflow_log", "workflow_row_number", lambda p: p["workflow_section"] == "DECISION_WORKFLOW", WF),
 ("QM03_NCR_Responsible_Add_Info.csv", "qm03_workflow_log", "workflow_row_number", lambda p: p["workflow_section"] == "ADDITIONAL_INFO", WF),
]
LB = re.compile(r"\s*[\r\n]+\s*")
def iso(v):
    m = re.fullmatch(r"(\d\d)\.(\d\d)\.(\d{4})", v.strip()); return f"{m[3]}-{m[2]}-{m[1]}" if m else None
def same(a, b):
    if a == b: return "EQ"
    if "".join(a.split()) == "".join(b.split()): return "WS"
    if ("\n" in a or "\r" in a) and "".join(LB.sub(" | ", a).split()) == "".join(b.split()): return "LINE_BREAKS_AS_PIPE"
    if iso(a) == b: return "DATE_ISO"
    try:
        if float(a.replace(",", "")) == float(b): return "NUM"
    except ValueError: pass
    return None
out = {}
for f, t, rowcol, flt, m in JOBS:
    s = list(csv.reader(open(B + f, encoding="utf-8-sig"))); H, R = s[0], s[1:]
    P = [p for p in csv.DictReader(open(f"{D}/QM03/data/{t}.csv", encoding="utf-8-sig")) if flt(p)]
    pk = collections.Counter((p["notification_number"], p[rowcol]) for p in P)
    pmap = {(p["notification_number"], p[rowcol]): p for p in P}
    res = {"src_rows": len(R), "pkg_rows": len(P), "dup_pkg_keys": sum(1 for v in pk.values() if v > 1), "unpaired_src": 0,
           "differences": collections.Counter(), "accepted": collections.Counter(), "examples": collections.defaultdict(list), "unmapped_populated": {}}
    skeys = set()
    for r in R:
        k = (r[0].lstrip("0"), r[1]); skeys.add(k)
        p = pmap.get(k)
        if p is None: res["unpaired_src"] += 1; continue
        for i, h in enumerate(H[1:], 1):
            col = m.get(h, "?")
            if col == "?" or col is None:
                if r[i].strip(): res["unmapped_populated"][h] = res["unmapped_populated"].get(h, 0) + 1
                continue
            v = same(r[i], p[col])
            if v is None and not r[i].strip() and h in ("Text", "Item long text"): v = "EMPTY_ALT"  # two labels share one column
            if v is None:
                res["differences"][col] += 1
                if len(res["examples"][col]) < 3: res["examples"][col].append((k, r[i][:60], p[col][:60]))
            elif v != "EQ": res["accepted"][f"{col}:{v}"] += 1
    res["unpaired_pkg"] = len(set(pmap) - skeys)
    out[f] = res
print(json.dumps(out, indent=1, ensure_ascii=False))
