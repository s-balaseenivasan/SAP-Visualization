"""MKVZ: add the DERIVED plant a vendor represents, from the package's LFA1 file.

Revision ID: 0077
Revises: 0076

Owner 2026-12-09: *"add mkvz selection screen Plant, Pur Organization, company code,
Suplier, accounting group"*. The MKVZ list carries no plant. Asked how Plant should
work, the owner chose **"Add from LFA1"**: the only plant in the MKVZ package is
LFA1-WERKS, the plant a vendor itself represents (internal plant-vendors).

`materials_management.mkvz.plant_code` is DERIVED, NOT SOURCED from the MKVZ list.
It holds LFA1-WERKS of the row's vendor, from the cleared
`Data/MKVZ/data/mkvz_vendor_general.csv` (sha256 018217318d5b...), and is NULL for
every vendor whose LFA1 record names no plant. Measured 2026-12-09: 122 list vendors,
196 list rows; every value 4 characters; one plant per vendor. The vendor -> plant
pairs are pinned below (and in `app.datasets.mkvz_package.PLANT_BY_VENDOR`; a test
asserts both equal and re-derives them from the file), because a revision must not
read files.

Reversibility: REVERSIBLE. The downgrade drops the derived column; no sourced value
changes in either direction.

Large-table impact: NONE. One UPDATE of at most 196 of 11,712 rows, inside this
revision's transaction, with the fence bypass a migration is allowed.
"""
from __future__ import annotations

from typing import Final

from alembic import op

revision = "0077"
down_revision = "0076"
branch_labels = None
depends_on = None

Q: Final = "materials_management.mkvz"

PLANT_BY_VENDOR: Final[dict[str, str]] = {
    "500005": "1000", "500006": "3200", "500007": "3300", "500014": "3900",
    "500024": "5301", "500031": "1040", "500144": "4103", "500504": "1300",
    "500515": "1004", "500540": "2170", "500569": "9999", "500572": "1350",
    "500624": "1500", "500634": "3101", "500635": "3100", "500636": "3000",
    "500637": "3102", "500638": "3400", "500659": "4500", "500669": "3800",
    "500679": "1321", "500689": "3025", "500704": "2180", "500729": "9997",
    "500734": "1520", "500740": "1016", "500754": "9993", "500764": "1550",
    "500819": "5500", "500854": "1125", "500859": "3600", "500894": "1007",
    "500944": "9992", "500990": "4150", "501019": "1038", "501034": "5560",
    "501039": "1451", "501097": "6411", "501098": "6412", "501099": "3700",
    "501104": "6431", "501109": "1455", "501274": "1505", "501314": "7690",
    "501315": "7691", "501316": "7692", "501317": "7696", "501318": "7520",
    "501319": "7521", "501320": "7522", "501321": "7526", "501349": "3110",
    "501350": "3610", "501359": "6416", "501389": "4104", "501404": "5300",
    "501414": "4105", "501415": "4106", "501458": "6220", "501484": "1885",
    "501485": "1886", "501486": "1887", "501487": "1888", "501504": "6401",
    "501513": "6060", "501514": "5100", "501519": "6010", "501520": "6100",
    "501521": "6120", "501522": "6130", "501524": "6280", "501525": "6330",
    "501563": "6221", "501574": "6131", "501575": "6061", "501576": "6101",
    "501599": "3710", "501619": "6281", "501628": "6402", "501704": "1035",
    "501740": "5610", "501754": "6012", "501755": "6062", "501757": "6122",
    "501758": "6132", "501759": "6202", "501760": "6222", "501839": "7510",
    "501955": "6110", "501956": "6240", "502055": "6112", "502056": "6242",
    "502115": "6339", "502116": "6289", "502117": "6249", "502118": "6139",
    "502124": "6119", "502125": "6229", "502126": "6109", "502127": "6369",
    "502128": "6209", "502129": "6129", "502130": "6019", "502131": "6069",
    "502149": "6011", "502216": "6123", "502217": "6124", "502218": "6063",
    "502244": "6064", "502245": "6013", "502246": "6014", "502247": "6203",
    "502248": "6204", "502249": "6133", "502250": "6134", "502251": "6103",
    "502252": "6104", "502284": "5700", "502374": "6223", "502375": "6224",
    "502615": "6114", "502621": "6113",
}


COMMENT: Final = (
    "DERIVED, NOT SOURCED from the MKVZ list: LFA1-WERKS (Plant) of the row's vendor, "
    "from the MKVZ package's cleared vendor general data file. Set only for vendors "
    "that represent a plant (internal plant-vendors); NULL otherwise. Revision 0077."
)


def upgrade() -> None:
    op.execute(f"ALTER TABLE {Q} ADD COLUMN plant_code varchar(4)")
    quoted = COMMENT.replace("'", "''")
    op.execute(f"COMMENT ON COLUMN {Q}.plant_code IS '{quoted}'")
    values = ", ".join(f"('{v}', '{p}')" for v, p in sorted(PLANT_BY_VENDOR.items()))
    op.execute("SET LOCAL app.fencing_bypass = 'migration'")
    op.execute(
        f"UPDATE {Q} t SET plant_code = m.plant FROM (VALUES {values}) "  # noqa: S608 - pinned literal
        "AS m(vendor, plant) WHERE t.vendor_code = m.vendor"
    )
    op.execute("RESET app.fencing_bypass")


def downgrade() -> None:
    op.execute(f"ALTER TABLE {Q} DROP COLUMN plant_code")
