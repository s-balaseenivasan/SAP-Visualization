"""The cleared SAP GEP QM03 handover package, in parent-first load order."""
from app.datasets.archive_package import ArchivePackage, PackageTable

DATASET_ID = "QM03_6400"
COMPANY_CODE = "6400"
SOURCE_SYSTEM = "SAP-GEP"
SCHEMA = "quality_management"
TABLE = "qm03"
MAPPING_VERSION = "qm03-package-v1"


TABLES = (
    PackageTable(TABLE, "data/qm03_notification.csv", 1151,
                 "2da7c578ed1d3bdf82e3f25c84feac04c0b73bb73ce444cecc8d70b754bd18bc"),
    PackageTable("qm03_defect", "data/qm03_defect.csv", 1162,
                 "66ef8adea3c37b0884f0f1ba117ea547026c1c196f1decd6f3afcf5d647b93dd"),
    PackageTable("qm03_action_task", "data/qm03_action_task.csv", 1142,
                 "56ad942a2b135946da32e785aa0cfbf4c3f2ea7624d1acb77bf89766e607e46f"),
    PackageTable("qm03_partner", "data/qm03_partner.csv", 2353,
                 "f91a57f5e3353e5e559459513803fba4f82a750ff1ffb4a3a34a153dbb9561be"),
    PackageTable("qm03_long_text", "data/qm03_long_text.csv", 925,
                 "2a76c2e45b64ef377cb8cd60e8029c636838a9da225776b21c9e51ba190d6b29"),
    PackageTable("qm03_cost_order", "data/qm03_cost_order.csv", 193,
                 "92083fe57314a11732d0f11227d388ed90dbe9450dac0e0ea600ca10d15a6cf5"),
    PackageTable("qm03_workflow_log", "data/qm03_workflow_log.csv", 62,
                 "873e736731bd025402f4fc6be135f711dd094b6b1d92d814eb0152bb5fbc4e82"),
    PackageTable("qm03_attachment", "data/qm03_attachment.csv", 1020,
                 "01477c018fd8552039e35f241e134a02a867cebca86d800761c132b1cb8dc599"),
    PackageTable("qm03_attachment_census", "metadata/ncr_attachment_status_all.csv", 642,
                 "81e80008ecde41714e730a58e963f8ba9938e754820e8d3d7e03f64e682dcfc1"),
    PackageTable("qm03_sg145_po_trace", "data/qm03_sg145_po_trace.csv", 706_073,
                 "c20d680f8d875c6fb70312ab5cceba592b462d0a54c6e72cc4beb1a69feaf979"),
)

PACKAGE = ArchivePackage(
    t_code="QM03", dataset_id=DATASET_ID, company_code=COMPANY_CODE,
    source_system=SOURCE_SYSTEM, schema=SCHEMA, mapping_version=MAPPING_VERSION,
    title="Quality Notifications", module="Quality Management", tables=TABLES,
)
