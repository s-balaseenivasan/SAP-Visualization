"""Tests for the ZFI114 logistics import spec and its owner approval."""
from __future__ import annotations

import csv
from decimal import Decimal
from pathlib import Path

import pytest

from app.datasets.logistics_sources import (
    BY_ID,
    EXECUTABLE_LOGISTICS_DATASETS,
    LOGISTICS_DATASETS,
    ZFI114_6400,
)
from app.importer.conversion import DateForm

#: Measured 2026-12-07 over all 860,426 rows of the delivered CSV.
MEASURED_ROWS = 860426
MEASURED_DC_QTY = Decimal("42500415.082")
MEASURED_PGI_QTY = Decimal("48777191.100")
MEASURED_MIGO_QTY = Decimal("41723948.958")


class TestTheSpecMatchesTheMeasurement:
    def test_column_count_is_the_measured_one(self):
        """56 = 3 extractor provenance + 53 SAP columns."""
        assert ZFI114_6400.expected_columns == 56
        assert len(ZFI114_6400.column_map) == 53

    def test_no_sap_field_name_is_an_application_facing_name(self):
        """Q17: no SAP technical field name may be a column name."""
        sap_names = {
            "BLDAT", "IPLANT", "RPLANT", "PROC", "DCNO", "VBELN", "BUDAT",
            "MATNR", "MAKTX", "EBELN", "LFIMG", "FORMJJ", "PGINO", "MIGONO",
            "NAME1", "NAME2", "WAYBILL", "TNAME", "LRNO", "ERNAM", "FKDAT",
            "BELNR_OAC", "BELNR_IAC", "EBELP", "VRKME", "J_1ILSTNO",
            "CITY1", "BEZEI", "REGIO", "KUNNR", "LIFNR", "STCD3_LFA1",
        }
        for target in ZFI114_6400.column_map.values():
            assert target.upper() not in sap_names, (
                f"{target!r} is an SAP technical field name"
            )
            assert target == target.lower(), f"{target!r} is not snake_case"

    def test_the_date_form_is_the_measured_one(self):
        """All six date columns are DD.MM.YYYY, 0 exceptions measured.

        `additional_date_forms` is empty on purpose: admitting a form
        the data does not use invites a silent misread, and ZFI114 has
        no slash-form value at all.
        """
        assert ZFI114_6400.date_form is DateForm.DD_DOT_MM_YYYY
        assert ZFI114_6400.additional_date_forms == ()

    def test_the_measured_row_count_is_recorded(self):
        assert ZFI114_6400.measured_rows == MEASURED_ROWS

    def test_control_totals_are_decimal_never_float(self):
        for col, per_unit in ZFI114_6400.expected_quantities.items():
            for unit, total in per_unit.items():
                assert isinstance(total, Decimal), (
                    f"{col}/{unit} is {type(total).__name__}; a float "
                    f"control total is not exact at this magnitude"
                )

    def test_control_totals_sum_to_the_measured_whole(self):
        """Per-unit totals must add up to the figure measured from the
        file, so a transcription slip in one unit cannot hide."""
        got = {
            col: sum(per_unit.values(), Decimal(0))
            for col, per_unit in ZFI114_6400.expected_quantities.items()
        }
        assert got["delivery_challan_quantity"] == MEASURED_DC_QTY
        assert got["goods_issue_quantity"] == MEASURED_PGI_QTY
        assert got["goods_receipt_quantity"] == MEASURED_MIGO_QTY

    def test_every_quantity_column_has_control_totals(self):
        assert set(ZFI114_6400.quantity_columns) == set(
            ZFI114_6400.expected_quantities
        )

    def test_the_unit_column_is_mapped(self):
        assert ZFI114_6400.unit_column in ZFI114_6400.column_map.values()


class TestOwnerApproval:
    """OWNER APPROVAL 2026-12-07: the 53 business names are approved."""

    def test_zfi114_is_approved_for_publication(self):
        assert "ZFI114_6400" in EXECUTABLE_LOGISTICS_DATASETS

    def test_approval_is_recorded_in_the_gate_not_at_a_call_site(self):
        """A `publish=True` that works because the caller asked is not a
        gate. Only datasets named here may be published."""
        for d in LOGISTICS_DATASETS:
            if d.dataset_id not in EXECUTABLE_LOGISTICS_DATASETS:
                pytest.fail(
                    f"{d.dataset_id} is registered but unapproved; this "
                    f"test exists so adding a dataset forces an "
                    f"explicit approval decision rather than inheriting "
                    f"one"
                )

class TestAgainstTheDeliveredFile:
    """The delivered header is the authority on its own layout."""

    @property
    def _source(self) -> Path:
        return Path(__file__).resolve().parents[3] / "Data" / (
            ZFI114_6400.relative_path
        )

    def test_the_spec_resolves_against_the_real_header(self):
        src = self._source
        if not src.is_file():
            pytest.skip(f"source archive not present: {src}")
        with src.open(encoding="utf-8-sig", newline="") as fh:
            header = next(csv.reader(fh))
        assert len(header) == ZFI114_6400.expected_columns
        cells = {h.strip() for h in header}
        missing = sorted(set(ZFI114_6400.column_map) - cells)
        assert not missing, (
            f"{len(missing)} mapped header cell(s) absent from the "
            f"delivered header: {missing}"
        )

    def test_the_bare_uom_cell_is_keyed_raw(self):
        """`parse_header_cell` reads the bare token `UOM` as a technical
        name and discards the label, so the map must key on the RAW
        delivered cell. If this spec ever keys on a parsed label, the
        unit column silently fails to resolve - and every quantity
        total is scoped BY that column."""
        assert "UOM" in ZFI114_6400.column_map
        assert ZFI114_6400.column_map["UOM"] == "unit_of_measure"


class TestRegistryShape:
    def test_by_id_covers_every_dataset(self):
        assert set(BY_ID) == {d.dataset_id for d in LOGISTICS_DATASETS}

    def test_zfi114_has_no_fiscal_expectation(self):
        """ZFI114 has NO fiscal column. Nothing in the spec may imply
        one, because deriving a fiscal year is inventing a business
        fact."""
        names = set(ZFI114_6400.column_map.values())
        assert not {n for n in names if "fiscal" in n or "period" in n}
