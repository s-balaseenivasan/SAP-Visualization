"""Cleared VCUST report and its related customer master extracts."""
from app.datasets.archive_package import ArchivePackage, PackageTable

DATASET_ID = "VCUST_6400"
TABLE = "vcust"
SCHEMA = "sales_distribution"

PACKAGE = ArchivePackage(
    t_code="VCUST", dataset_id=DATASET_ID, company_code="6400",
    source_system="SAP-GEP", schema=SCHEMA, mapping_version="vcust-package-v1",
    title="Customer List", module="Sales and Distribution",
    tables=(
        PackageTable(TABLE, "data/vcust_customer_list.csv", 2781,
                     "3748bcf9ed7e89c0077889faf724b259239e2f80abc61a20218bfdefc28caf5e"),
        PackageTable("vcust_kna1_general", "data/vcust_kna1_general.csv", 2535,
                     "ac129820d9066613fe093cb57f2bb6a196ff897fd6e04c6482954a8ec9e16196"),
        PackageTable("vcust_knb1_company", "data/vcust_knb1_company.csv", 2287,
                     "00717282418b493c6ba612984597e9e0bf5cada855ff4c5ea8952ecaec7063f8"),
        PackageTable("vcust_knvv_sales_area", "data/vcust_knvv_sales_area.csv", 5452,
                     "25a047a98249a0ed9a70b78abd8ffd311bcd2bcbb75574af2bf63b89ebf8fb3e"),
        PackageTable("vcust_adr6_email", "data/vcust_adr6_email.csv", 1434,
                     "6f72ea65b5c92577a66a916635300ff5c06c1482807a92b6575a9c0aec824f9c"),
        PackageTable("vcust_attachment", "data/vcust_attachment.csv", 18,
                     "eb53e22a88068bbca2922582f61d8cea4da9ecea87adda2ea0dee8bc48094240"),
    ),
)
