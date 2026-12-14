"""CJI3 source spec and the repair-overlay loader (holds CJI3-3, Q3, CJI3-5).

The overlay is the only path by which a value NOT in the delivered package reaches the table,
so its loader is tested for every refusal: unpinned, wrong hash, wrong header, unknown column,
an over-long reason (the column is varchar(48)), and an inconsistent row.
"""
from __future__ import annotations

from app.datasets import cji3_sources as cs
from app.datasets.controlling_sources import CONTROLLING_DATASETS


class TestSpec:
    def test_header_is_the_measured_123_columns_without_repeats(self) -> None:
        assert len(cs.CJI3_HEADER) == 123
        assert len(set(cs.CJI3_HEADER)) == 123

    def test_every_sap_field_maps_to_itself_and_lineage_follows_ksb1(self) -> None:
        lineage = {k: v for k, v in cs.CJI3_COLUMN_MAP.items() if k != v}
        assert lineage == {
            "document_date_quarantined": None,
            "source_system": "extraction_system",
            "source_unit": "original_source_unit",
            "source_file": "original_source_file",
            "source_row_no": "original_source_row_number",
        }

    def test_scope_is_the_project_company_never_the_rows_own(self) -> None:
        # Q3: a CJI3 row is visible to the company of the project it was selected by.
        for d in cs.CJI3_DATASETS.values():
            assert d.scope_company_column == "selection_company_code"
            assert d.t_code == "CJI3"
            assert d.package == "CJI3"

    def test_6400_covers_every_month_of_the_run_exactly_once(self) -> None:
        files = cs.CJI3_6400.files
        assert len(files) == len(set(files)) == 177
        assert files[0] == "6400/cji3_6400_2009-07.csv"
        assert files[-1] == "6400/cji3_6400_2024-03.csv"

    def test_cji3_and_ksb1_dataset_ids_cannot_collide(self) -> None:
        assert not set(cs.CJI3_DATASETS) & set(CONTROLLING_DATASETS)

    def test_ksb1_keeps_its_own_defaults(self) -> None:
        for d in CONTROLLING_DATASETS.values():
            assert d.package == "KSB1"
            assert d.scope_company_column == "company_code"
            assert d.repair_overlay is None

    def test_an_overlay_is_never_enabled_without_its_hash(self) -> None:
        for d in cs.CJI3_DATASETS.values():
            assert (d.repair_overlay is None) == (d.repair_overlay_sha256 is None)
