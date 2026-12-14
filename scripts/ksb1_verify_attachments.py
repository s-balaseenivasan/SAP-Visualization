"""Independent attachment check: original KSB1 mappings + payloads vs Data/KSB1 package."""
import csv
import hashlib
import json
import os
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

csv.field_size_limit(1 << 30)
DATA = Path(r"c:\Users\balas\Desktop\SAP Visualization\Data")
#: Where the ORIGINAL KSB1_1885 / KSB1_6400 extracts live. Defaults to Data/; set
#: KSB1_ORIGINALS_ROOT (e.g. D:/SAP/Data) to verify against an off-disk copy.
ORIG = Path(os.environ.get("KSB1_ORIGINALS_ROOT", str(DATA)))
PKG = DATA / "KSB1"
RUNS = [
    ("KSB1_1885", "Jul2009-Mar2019", ORIG / "KSB1_1885/Jul2009-Mar2019"),
    ("KSB1_1885", "Apr2019-Mar2024", ORIG / "KSB1_1885"),
    ("KSB1_6400", "Jul2009-Mar2019", ORIG / "KSB1_6400/Jul2009-Mar2019"),
    ("KSB1_6400", "Apr2019-Mar2024", ORIG / "KSB1_6400"),
]


def sha(p: str) -> tuple[str, str | None, int]:
    h = hashlib.sha256()
    try:
        with open(p, "rb") as fh:
            for b in iter(lambda: fh.read(1 << 20), b""):
                h.update(b)
        return p, h.hexdigest(), os.path.getsize(p)
    except OSError:
        return p, None, -1


def main() -> None:
    out = {}
    # 1. original mapping rows
    orig_rows = []
    for ds, run, d in RUNS:
        for r in csv.DictReader(open(d / "attachment_mapping.csv", encoding="utf-8-sig", newline="")):
            rel = (r.get("Attachment file") or "").strip()
            orig_rows.append(dict(ds=ds, run=run, base=str(d), rel=rel, status=r["Status"].strip(),
                                  sha=(r.get("SHA256") or "").strip().lower(), bytes=r.get("Bytes", ""),
                                  objtype=r["SAP object type"], entry=r["Entry"],
                                  objid=(r.get("SAP object id") or r.get("Object key") or "").strip()))
    oc = Counter((r["ds"], r["run"], r["status"]) for r in orig_rows)
    out["original_rows"] = len(orig_rows)
    out["original_by_status"] = {"|".join(k): v for k, v in sorted(oc.items())}

    # 2. package metadata rows
    pkg_rows = list(csv.DictReader(open(PKG / "metadata/ksb1_attachment_metadata.csv", encoding="utf-8-sig", newline="")))
    pc = Counter((r["dataset_id"], r["extraction_run_id"], r["attachment_status"]) for r in pkg_rows)
    out["package_rows"] = len(pkg_rows)
    out["package_by_status"] = {"|".join(k): v for k, v in sorted(pc.items())}
    out["status_count_diff"] = {"|".join(k): [oc.get(k, 0), pc.get(k, 0)] for k in set(oc) | set(pc) if oc.get(k, 0) != pc.get(k, 0)}

    # 3. hash everything
    orig_files = sorted({str(Path(r["base"]) / r["rel"].replace("\\", "/")) for r in orig_rows if r["rel"]})
    pkg_files = sorted(str(p) for p in (PKG / "attachments").rglob("*") if p.is_file())
    quarantine = sorted(str(p) for p in (ORIG / "KSB1_6400/attachments_quarantine_swapped").rglob("*") if p.is_file())
    with Pool(12) as pool:
        h_orig = {p: (h, s) for p, h, s in pool.imap_unordered(sha, orig_files, chunksize=8)}
        h_pkg = {p: (h, s) for p, h, s in pool.imap_unordered(sha, pkg_files, chunksize=8)}
        h_q = {p: (h, s) for p, h, s in pool.imap_unordered(sha, quarantine, chunksize=8)}
    out["original_referenced_files"] = len(orig_files)
    out["original_referenced_missing_on_disk"] = [p for p, (h, s) in h_orig.items() if h is None][:20]
    out["original_referenced_missing_count"] = sum(1 for h, s in h_orig.values() if h is None)
    # stated SHA vs actual, for originals that record one
    bad_stated = []
    for r in orig_rows:
        if r["rel"] and r["sha"]:
            h = h_orig.get(str(Path(r["base"]) / r["rel"].replace("\\", "/")), (None, 0))[0]
            if h and h != r["sha"]:
                bad_stated.append([r["ds"], r["run"], r["rel"], r["sha"], h])
    out["original_stated_sha_wrong"] = len(bad_stated)
    out["original_stated_sha_wrong_examples"] = bad_stated[:10]
    out["package_files"] = len(pkg_files)
    out["package_bytes"] = sum(s for h, s in h_pkg.values())
    out["quarantine_files"] = len(quarantine)

    pkg_hashes = {h for h, s in h_pkg.values()}
    orig_hashes = {h for h, s in h_orig.values() if h}
    q_hashes = {h for h, s in h_q.values() if h}
    # every delivered original payload present in package by content
    out["original_payload_hashes"] = len(orig_hashes)
    out["original_hashes_absent_from_package"] = len(orig_hashes - pkg_hashes)
    out["original_absent_examples"] = [p for p, (h, s) in h_orig.items() if h and h not in pkg_hashes][:20]
    # package content not traceable to any referenced original
    out["package_hashes_not_in_originals"] = len(pkg_hashes - orig_hashes)
    out["package_not_in_originals_examples"] = [p for p, (h, s) in h_pkg.items() if h not in orig_hashes][:20]
    out["package_hashes_only_in_quarantine"] = len((pkg_hashes & q_hashes) - orig_hashes)
    out["package_hashes_also_in_quarantine"] = len(pkg_hashes & q_hashes)

    # 4. package metadata rows: path exists, sha/size as stated
    meta_bad = []
    referenced = set()
    for r in pkg_rows:
        rel = r["attachment_relative_path"].strip()
        if not rel:
            continue
        p = str(PKG / "attachments" / rel.replace("\\", "/"))
        p = str(Path(p))
        referenced.add(p)
        got = h_pkg.get(p)
        if got is None:
            meta_bad.append(["missing", rel])
        elif got[0] != r["sha256"].lower() or str(got[1]) != r["size_bytes"]:
            meta_bad.append(["sha/size", rel, r["sha256"], got[0], r["size_bytes"], got[1]])
    out["package_meta_with_path"] = len([r for r in pkg_rows if r["attachment_relative_path"].strip()])
    out["package_meta_bad"] = len(meta_bad)
    out["package_meta_bad_examples"] = meta_bad[:10]
    out["package_files_unreferenced"] = [p for p in h_pkg if str(Path(p)) not in referenced][:20]
    out["package_files_unreferenced_count"] = sum(1 for p in h_pkg if str(Path(p)) not in referenced)
    # rows with a file in the ORIGINAL but no path in the PACKAGE (per ds/run/objtype/objid/entry)
    pk_index = {(r["dataset_id"], r["extraction_run_id"], r["sap_object_type"], r["sap_object_id"].lstrip("0"), r["entry_number"]): r
                for r in pkg_rows}
    lost = []
    for r in orig_rows:
        if not r["rel"]:
            continue
        k = (r["ds"], r["run"], r["objtype"], r["objid"].lstrip("0"), r["entry"])
        pr = pk_index.get(k)
        if pr is None or not pr["attachment_relative_path"].strip():
            lost.append([*k, r["status"], r["rel"]])
        else:
            oh = h_orig.get(str(Path(r["base"]) / r["rel"].replace("\\", "/")), (None,))[0]
            if oh and oh != pr["sha256"].lower():
                lost.append([*k, "SHA_DIFFERS", r["rel"], pr["attachment_relative_path"]])
    out["original_file_rows_without_package_file"] = len(lost)
    out["lost_examples"] = lost[:20]
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
