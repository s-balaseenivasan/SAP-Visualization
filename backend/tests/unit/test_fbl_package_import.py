"""The FBL package importer's pure rules, and the read path's agreement with 0061.

The database path (claim, fenced COPY, resume, reconciliation) was rehearsed
on scratch databases on 2026-12-09, including a process kill and resume.
These tests pin what needs no database.
"""
from __future__ import annotations

import importlib.util
from decimal import Decimal
from pathlib import Path
from types import ModuleType

import pytest

from app.datasets.fbl_package_sources import FBL_PACKAGE_DATASETS, by_id
from app.datasets.fbl_tables import TABLE_OF_TCODE
from app.datasets.per_tcode_report import CONCEPT_COLUMN, WITHHELD
from app.datasets.real_fi_report import EXECUTABLE_REAL_DATASETS
from app.datasets.tcode_layouts import TEMPLATE_LAYOUT
from app.importer.fbl_package_import import NOT_STORED, FblImportRefused, plan_columns


def _revision(stem: str) -> ModuleType:
    path = Path(__file__).resolve().parents[2] / "alembic" / "versions" / f"{stem}.py"
    spec = importlib.util.spec_from_file_location(f"_rev_{stem[:4]}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _live_tables() -> dict[str, list[tuple[str, str, str, str, int]]]:
    """0061's column lists as 0062 left them: the shape the database has now."""
    tables = _revision("0061_fbl_tables_from_verified_packages")._TABLES
    r62 = _revision("0062_fbl_columns_take_approved_names")
    renamed: dict[str, list[tuple[str, str, str, str, int]]] = {}
    for table, cols in tables.items():
        present = set(r62.PRESENT[table])
        renamed[table] = [
            (r62.RENAMES[c[0]] if c[0] in present else c[0], *c[1:]) for c in cols
        ]
    return renamed


HEADER = ["id", "company_code", "a", "b", "created_at"]


class TestPlanColumns:
    def test_maps_each_table_column_to_its_header_position(self) -> None:
        assert plan_columns(HEADER, ["b", "a"]) == [3, 2]

    def test_a_package_column_with_no_table_column_is_refused(self) -> None:
        with pytest.raises(FblImportRefused, match=r"silent field loss.*\['b'\]"):
            plan_columns(HEADER, ["a"])

    def test_a_table_column_the_package_does_not_fill_is_refused(self) -> None:
        with pytest.raises(FblImportRefused, match=r"does not fill: \['c'\]"):
            plan_columns(HEADER, ["a", "b", "c"])

    def test_a_repeated_header_is_refused(self) -> None:
        with pytest.raises(FblImportRefused, match="repeats"):
            plan_columns([*HEADER, "a"], ["a", "b"])

    def test_no_company_code_is_refused(self) -> None:
        with pytest.raises(FblImportRefused, match="company_code"):
            plan_columns(["id", "a", "b", "created_at"], ["a", "b"])

    def test_only_the_declared_columns_are_not_stored(self) -> None:
        assert set(NOT_STORED) == {"id", "created_at"}
        assert all(len(reason) > 20 for reason in NOT_STORED.values())


class TestSources:
    def test_the_four_cleared_datasets_are_the_executable_fi_datasets(self) -> None:
        ids = {d.dataset_id for d in FBL_PACKAGE_DATASETS}
        assert ids == set(EXECUTABLE_REAL_DATASETS)

    def test_the_protected_reference_is_unchanged(self) -> None:
        assert by_id("FBL1N_6400").local_totals == {"INR": Decimal("-1091062891.25")}
        assert by_id("FBL1N_6400").rows == 1_392_252

    def test_each_dataset_has_one_local_currency(self) -> None:
        for dataset in FBL_PACKAGE_DATASETS:
            assert len(dataset.local_totals) == 1, dataset.dataset_id
            assert dataset.t_code in TABLE_OF_TCODE

    def test_no_rmb_survives_normalisation(self) -> None:
        for dataset in FBL_PACKAGE_DATASETS:
            assert "RMB" not in dataset.document_totals

    def test_a_float_total_is_refused(self) -> None:
        from app.datasets.fbl_package_sources import FblPackageDataset

        with pytest.raises(TypeError, match="never float"):
            FblPackageDataset(
                dataset_id="X", t_code="FBL5N", company_code="1885",
                relative_path="x.csv", sha256="0" * 64, rows=1,
                local_totals={"LKR": 1.0},  # type: ignore[dict-item]
                document_totals={},
            )

    def test_an_unknown_dataset_is_refused(self) -> None:
        with pytest.raises(KeyError, match="not a cleared"):
            by_id("ME2K_6400")


class TestReadPathMatchesTheLiveTables:
    """The read path names physical columns; 0061 + 0062 define them. They must agree."""

    @pytest.fixture(scope="class")
    def columns(self) -> dict[str, set[str]]:
        tables = _live_tables()
        return {t: {c[0] for c in cols} | {"company_code"} for t, cols in tables.items()}

    def test_every_template_column_exists(self, columns: dict[str, set[str]]) -> None:
        for table, layout in TEMPLATE_LAYOUT.items():
            assert set(layout) <= columns[table], set(layout) - columns[table]

    def test_every_concept_column_exists_in_all_three(self, columns: dict[str, set[str]]) -> None:
        for table in columns:
            assert set(CONCEPT_COLUMN.values()) <= columns[table], table

    def test_withheld_columns_are_still_the_vendor_fields(self) -> None:
        tech = {
            t: {c[0]: c[2] for c in cols} for t, cols in _live_tables().items()
        }
        for table, withheld in WITHHELD.items():
            for column in withheld:
                assert tech[table][column] in {"LIFNR", "U_LIFNR", "KONTO"}, (table, column)

    def test_one_name_per_sap_field_across_the_three_tables(self) -> None:
        name_of: dict[str, set[str]] = {}
        for cols in _live_tables().values():
            for name, _type, tech, _heading, _pop in cols:
                if tech != "-":
                    name_of.setdefault(tech, set()).add(name)
        # The one divergence carried from the verified packages' own dictionaries:
        # U_NAME1 is the account holder's name, named per ledger. It is empty in
        # all three packages (0 populated rows), so no stored value depends on it.
        # FBL3N's "vendor" reading is the package's claim, unproven; recorded, not
        # silently renamed in an applied revision.
        known = {"U_NAME1": {"vendor_display_name", "customer_display_name"}}
        assert {k: v for k, v in name_of.items() if len(v) > 1} == known

    def test_amounts_follow_the_application_standard(self) -> None:
        for cols in _live_tables().values():
            for name, sqltype, *_ in cols:
                if name.endswith("_amount"):
                    assert sqltype == "numeric(23,2)", name


class TestApprovedNames:
    """Owner 2026-12-09: Q17 / registry names for every T-Code."""

    def test_no_package_term_survives_0062(self) -> None:
        r62 = _revision("0062_fbl_columns_take_approved_names")
        for table, cols in _live_tables().items():
            names = {c[0] for c in cols}
            assert names.isdisjoint(r62.RENAMES), (table, names & set(r62.RENAMES))

    def test_the_q17_prescribed_fields_carry_their_prescribed_names(self) -> None:
        prescribed = {"LIFNR": "vendor_code", "KOSTL": "cost_center", "WERKS": "plant_code",
                      "BUDAT": "posting_date"}
        for table, cols in _live_tables().items():
            for name, _t, tech, _h, _p in cols:
                if tech in prescribed:
                    assert name == prescribed[tech], (table, tech, name)

    def test_0062_renames_nothing_onto_an_existing_name(self) -> None:
        r62 = _revision("0062_fbl_columns_take_approved_names")
        tables = _revision("0061_fbl_tables_from_verified_packages")._TABLES
        for table, cols in tables.items():
            assert {c[0] for c in cols}.isdisjoint(r62.RENAMES.values()), table


class TestPackageTranslation:
    """After 0062 the package files keep their names; the tables do not."""

    def test_the_translation_is_exactly_0062s_renames(self) -> None:
        from app.datasets.fbl_tables import PACKAGE_NAME_TO_COLUMN

        r62 = _revision("0062_fbl_columns_take_approved_names")
        assert PACKAGE_NAME_TO_COLUMN == r62.RENAMES

    def test_a_package_term_is_planned_onto_its_approved_column(self) -> None:
        header = ["id", "company_code", "vendor_account_number", "created_at"]
        assert plan_columns(header, ["vendor_code"]) == [2]

    def test_without_translation_the_renamed_table_is_refused(self) -> None:
        header = ["id", "company_code", "vendor_account_number", "created_at"]
        with pytest.raises(FblImportRefused, match="disagree"):
            plan_columns(header, ["vendor_code"], renames={})

    def test_a_header_already_using_an_approved_name_is_refused(self) -> None:
        header = ["id", "company_code", "vendor_account_number", "vendor_code", "created_at"]
        with pytest.raises(FblImportRefused, match="two package columns"):
            plan_columns(header, ["vendor_code"])

    def test_every_real_package_header_plans_onto_the_live_table(self) -> None:
        import csv
        import os

        root = Path(os.environ.get("ARCHIVE_DATA_ROOT", ""))
        live = _live_tables()
        for dataset in FBL_PACKAGE_DATASETS:
            path = root / dataset.relative_path
            if not path.is_file():
                pytest.fail(f"{path} missing: set ARCHIVE_DATA_ROOT to Data/")
            with path.open(encoding="utf-8", newline="") as fh:
                header = next(csv.reader(fh))
            table = TABLE_OF_TCODE[dataset.t_code]
            columns = [c[0] for c in live[table]]
            positions = plan_columns(header, columns)
            assert len(positions) == len(columns), dataset.dataset_id
