"""ME2J catalogue, revision 0070 and the importer's pure part.

Pins: the catalogue literal equals the migration's; every SAP field keeps ME2K's name
and type (one name per field, Q17); the derived-column SQL applies ME2K's rules
(0068, 0069) to `me2j`; the column plan refuses silent field loss.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from app.datasets import me2j_package as J
from app.datasets import me2k_package as K
from app.importer.me2j_package_import import Me2jImportRefused, plan_columns

VERSIONS = Path(__file__).resolve().parents[2] / "alembic" / "versions"


def _rev(name: str):
    path = next(VERSIONS.glob(f"{name}_*.py"))
    spec = importlib.util.spec_from_file_location(f"rev{name}", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_catalogue_equals_migration() -> None:
    assert _rev("0070").COLUMNS == J.COLUMNS


def test_every_sap_field_keeps_me2k_name_and_type() -> None:
    me2k = {c[3]: (c[0], c[1]) for c in K.COLUMNS if not c[2].startswith("source:") and c[3] != "-"}
    me2j = {c[3]: (c[0], c[1]) for c in J.COLUMNS if c[3] != "-"}
    assert set(me2j) == set(me2k)
    assert me2j == me2k
    # The two names the package itself got differently.
    assert J.PACKAGE_NAME_TO_COLUMN["net_order_value_amount"] == "account_assignment_net_value_amount"
    assert J.PACKAGE_NAME_TO_COLUMN["vendor_account_name"] == "vendor_name"


def test_derivations_are_me2ks_rules_on_me2j() -> None:
    party = K.DERIVE_PARTY_SQL.replace("materials_management.me2k", "materials_management.me2j")
    assert party == J.DERIVE_PARTY_SQL
    # ME2J has no SAP item net value, so ME2K's rule minus that one branch.
    counted = (
        K.DERIVE_COUNTED_ITEM_NET_VALUE_SQL
        .replace("materials_management.me2k", "materials_management.me2j")
        .replace("            WHEN item_net_order_value_amount IS NOT NULL "
                 "THEN item_net_order_value_amount\n", "")
        .replace("            WHEN item_net_order_value_amount IS NOT NULL "
                 "THEN 'SAP_ITEM_NET_VALUE'\n", "")
    )
    assert counted == J.DERIVE_COUNTED_SQL
    assert _rev("0070").BASES == _rev("0068").BASES


def test_targets_cover_every_row() -> None:
    for d in J.ME2J_DATASETS:
        assert sum(d.counted_basis_rows.values()) == d.rows
        assert d.vendor_rows + d.supplying_plant_rows == d.rows


def _header() -> list[str]:
    return [c[2] for c in J.COLUMNS] + list(J.NOT_STORED)


def test_plan_maps_every_table_column() -> None:
    table = [c[0] for c in J.COLUMNS]
    positions = plan_columns(_header(), table)
    assert [_header()[p] for p in positions] == [c[2] for c in J.COLUMNS]


@pytest.mark.parametrize("mutate", ["extra", "missing", "repeat"])
def test_plan_refuses(mutate: str) -> None:
    header = _header()
    table = [c[0] for c in J.COLUMNS]
    if mutate == "extra":
        header.append("surprise_column")
    elif mutate == "missing":
        header.remove("net_price_amount")
    else:
        header.append(header[0])
    with pytest.raises(Me2jImportRefused):
        plan_columns(header, table)
