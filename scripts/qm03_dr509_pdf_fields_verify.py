"""Verify DR509 notification columns against QM03_DR509/QM03_6400_DR509_NCR_all_PDF_fields.csv (GEP screen read).
Read-only. Map is by label (the PDF CSV is label-only), stated explicitly below."""
import csv, re, sys, json, collections
D = sys.argv[1]
src = list(csv.reader(open(f"{D}/QM03_DR509/QM03_6400_DR509_NCR_all_PDF_fields.csv", encoding="utf-8-sig")))
H, rows = src[0], src[1:]
pkg = {r["notification_number"]: r for r in csv.DictReader(open(f"{D}/QM03/data/qm03_notification.csv", encoding="utf-8-sig")) if r["source_dataset"] == "DR509"}
def iso(v):
    m = re.fullmatch(r"(\d\d)\.(\d\d)\.(\d{4})", v); return f"{m[3]}-{m[2]}-{m[1]}" if m else v
yn = lambda v: {"YES": "true", "NO": "false"}.get(v.strip().upper(), v)
MAP = {0:"notification_type",1:"notification_version",2:"production_type",3:"workflow_flag_text",5:"created_by_user",
 6:("created_on_date",iso),7:"system_status",8:"material_number",9:"material_description",11:"machine_model",12:"vendor_name",
 13:"affected_quantity",14:"unit_of_measure",15:"serial_number",17:"general_component_level1_desc",18:"general_component_level2_desc",
 19:"final_product_code",20:"final_product_desc",21:"plant_code",22:"plant_name",23:"material_storage_location",24:"material_warehouse_name",
 25:("step_process_group+code",None),26:"step_process_description",27:"detected_by_role",28:"windfarm_description",29:"functional_location_code",
 32:"severity_code",33:"severity_description",34:"defect_count_header",35:"defect_summary_text",36:"fault_item1_long_text",
 37:"nc_responsible_text",38:"final_assessment_text",39:"final_decision_text",40:"decision_by_user",41:("decision_date",iso),
 42:"decision_comments",43:"action_count_header",44:"containment_summary_text",45:("has_attached_data_flag",yn),50:"finished_product_order",
 51:"activities_summary_text",52:("author_username",lambda v:v.split(" ")[0] if v else v),53:"department_responsible_text",
 54:("has_cost_flag",yn),55:"cost_order_number",56:"planned_cost_amount",58:"actual_cost_amount",59:"invoiced_to_text",
 60:"cost_order_description",61:"cost_type_description",62:"cost_comments",63:("completion_date",iso),64:"gep_screen_read_flag",65:"open_points_note"}
LB = re.compile(r"\s*[\r\n]+\s*")
PIPES = re.compile(r"\|{2,}")
def same(a, b):
    if a == b: return "EQ"
    if "".join(a.split()) == "".join(b.split()): return "WS"
    x = "".join(LB.sub(" | ", a.strip()).split()); y = "".join(b.split())
    if ("\n" in a or "\r" in a) and (x == y or ("||" not in x and x == PIPES.sub("|", y))): return "LINE_BREAKS_AS_PIPE"
    try:
        if float(a.replace(",", "")) == float(b): return "NUM"
    except ValueError: pass
    return None
diff=collections.Counter(); acc=collections.Counter(); ex=collections.defaultdict(list); unm=collections.Counter()
missing=0
for r in rows:
    p=pkg.get(r[4])
    if p is None: missing+=1; continue
    for i,v in enumerate(r):
        if i==4: continue
        m=MAP.get(i)
        if m is None:
            if v.strip(): unm[H[i]]+=1
            continue
        if isinstance(m,tuple) and m[0]=="step_process_group+code": col,got=m[0],(p["step_process_group"]+" "+p["step_process_code"]).strip()
        elif isinstance(m,tuple): col,got=m[0],p[m[0]]; v=m[1](v)
        else: col,got=m,p[m]
        s=same(v,got)
        if s is None:
            diff[col]+=1
            if len(ex[col])<4: ex[col].append((r[4],v[:80],got[:80]))
        elif s!="EQ": acc[(col,s)]+=1
print(json.dumps({"src_rows":len(rows),"pkg_rows":len(pkg),"src_not_in_pkg":missing,
 "pkg_not_in_src":len(set(pkg)-{r[4] for r in rows}),"differences":diff,"accepted":{f"{a}:{b}":n for (a,b),n in acc.items()},
 "examples":ex,"unmapped_populated":unm},indent=1,ensure_ascii=False))
