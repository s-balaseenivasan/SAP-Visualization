"""ZQM36 related-object attachment census, re-derived independently. Read-only.
Objects in the traceability trees (package): vendors, materials, purchase orders, production orders.
SAP link reads delivered with the extraction (_sap_raw/attachments/*.json): GOS SRGBTBREL per object type, ArchiveLink
TOA01, DMS DRAD. Every linked tree object must appear in attachment_mapping.csv / attachment_audit.csv."""
import csv, glob, json, os, sys, collections
SRC, PKG = sys.argv[1], sys.argv[2]
objs = collections.defaultdict(set)
for f in sorted(glob.glob(f"{PKG}/data/yearly/*.csv")):
    with open(f, encoding="utf-8-sig", newline="") as fh:
        for p in csv.DictReader(fh):
            if p["vendor_number"]: objs["vendor"].add(p["vendor_number"].lstrip("0"))
            if p["component_material_number"]: objs["material"].add(p["component_material_number"])
            if p["final_material_number"]: objs["material"].add(p["final_material_number"])
            if p["purchasing_document_number"]: objs["po"].add(p["purchasing_document_number"].lstrip("0"))
            if p["receiving_order_number"]: objs["order"].add(p["receiving_order_number"].lstrip("0"))
print({k: len(v) for k, v in objs.items()})
R = f"{SRC}/_sap_raw/attachments"
def rows(name):
    p = f"{R}/{name}.json"
    if not os.path.exists(p): return []
    d = json.load(open(p, encoding="utf-8")); return [dict(zip(d["names"], r)) for r in d["rows"]]
linked = collections.defaultdict(set)
for t in ("LFA1", "LFB1", "LFM1"):
    for r in rows(f"SRGBTBREL_{t}"):
        v = r["INSTID_A"][:10].lstrip("0")
        if v in objs["vendor"]: linked[("vendor", t, r["RELTYPE"])].add(v)
for t in ("BUS1001006", "BUS1001", "BUS1001001", "BUS1001007", "MARA"):
    for r in rows(f"SRGBTBREL_{t}"):
        m = r["INSTID_A"].strip()
        if m in objs["material"]: linked[("material", t, r["RELTYPE"])].add(m)
for r in rows("SRGBTBREL_BUS2012"):
    v = r["INSTID_A"].lstrip("0")
    if v in objs["po"]: linked[("po", "GOS", r["RELTYPE"])].add(v)
for r in rows("TOA01_BUS2012"):
    v = r["OBJECT_ID"].lstrip("0")
    if v in objs["po"]: linked[("po", "TOA01", r["AR_OBJECT"])].add(v)
for t in ("BUS2005", "B_BUS2005"):
    for r in rows(f"SRGBTBREL_{t}"):
        v = r["INSTID_A"].lstrip("0")
        if v in objs["order"]: linked[("order", t, r["RELTYPE"])].add(v)
for r in rows("DRAD_ALL"):
    linked[("dms", r.get("DOKOB", ""), "DRAD")].add(r.get("OBJKY", "").strip())
print({"|".join(k): len(v) for k, v in linked.items()})
M = list(csv.DictReader(open(f"{SRC}/attachment_mapping.csv", encoding="utf-8-sig")))
mapped = collections.defaultdict(set)
for m in M:
    lab = {"vendor": "vendor", "material": "material", "purchase order": "po", "material (DMS document)": "dms"}[m["Object"]]
    mapped[lab].add(m["Object key"].lstrip("0") if lab in ("vendor", "po") else m["Object key"].strip())
for (kind, src, rel), keys in sorted(linked.items()):
    if kind == "dms": continue
    miss = keys - mapped[kind]
    print(kind, src, rel, "linked", len(keys), "in mapping", len(keys & mapped[kind]), "MISSING", len(miss), sorted(miss)[:8])
