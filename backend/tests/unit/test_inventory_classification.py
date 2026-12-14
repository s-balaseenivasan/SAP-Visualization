"""Wave B2 classification: conservative by design, and tested for it.

The governing rule is `"Unknown files must remain unclassified until
verified"` plus `"Do not import every CSV or Excel file automatically"`.
So the tests below check two things that pull in opposite directions:

* a file with real evidence of its role IS classified, and
* a file without that evidence is NOT, however tabular it looks.

The second half is the one that matters. A classifier that labels
everything is worse than useless here: it would feed a column-definition
file into a fact table, and `columns.csv` and a 7 GiB line-item extract
are both `.csv`.
"""
from __future__ import annotations

import pytest

from app.inventory.classification import (
    IMPORTABLE_CLASSES,
    FileClass,
    classify,
    is_importable,
)


def _c(path: str, size: int = 1024) -> tuple[FileClass, str]:
    name = path.rsplit("/", 1)[-1]
    ext = "." + name.rsplit(".", 1)[-1] if "." in name else ""
    return classify(path, name=name, extension=ext, size_bytes=size)


class TestPartialAndTemporaryFilesAreCaughtFirst:
    """Before anything can read them as data.

    A truncated file classified as data becomes a SHORT IMPORT, which is
    the failure mode that looks like success: the rows load, the totals
    are wrong, and nothing errors.
    """

    @pytest.mark.parametrize("name", [
        "extract.csv.crdownload", "data.part", "file.csv.partial",
        "x.download", "y.tmp", "z.temp",
    ])
    def test_partial_download_suffixes(self, name: str) -> None:
        klass, reason = _c(f"FBL1N_6400/{name}")
        assert klass is FileClass.PARTIAL_DOWNLOAD
        assert "incomplete" in reason

    def test_the_measured_truncated_file(self) -> None:
        """MEASURED: the archive holds a real 223 MiB `.truncated` file.

        The first version of this classifier called it UNKNOWN, so a
        known-bad transfer would have looked merely unexamined.
        """
        klass, _ = _c(
            "VA05_6400/_sap_raw/VBAP_VBELN-00220X.json.truncated",
            size=234_316_901,
        )
        assert klass is FileClass.PARTIAL_DOWNLOAD

    @pytest.mark.parametrize("name", ["~$book.xlsx", "~temp.csv"])
    def test_editor_lock_files(self, name: str) -> None:
        klass, _ = _c(f"ME2N_6400/{name}")
        assert klass is FileClass.TEMPORARY


class TestStructuralPathEvidenceOutranksTheFileName:
    """Measured from the real archive, where the path is the strongest
    signal available without reading content."""

    def test_attachment_metadata_inside_an_attachments_subtree(self) -> None:
        """186,021 of 232,172 files are these. Leaving them UNKNOWN made
        80% of the archive look unexamined when the path is explicit."""
        klass, reason = _c("COOIS_6400/attachments/ORD_1044316/_status.tsv")
        assert klass is FileClass.ATTACHMENT_MAPPING
        assert "attachments/" in reason

    def test_a_pdf_inside_attachments_is_a_physical_attachment(self) -> None:
        klass, _ = _c("FBL1N_1885/attachments/FI_2018_x/invoice.pdf")
        assert klass is FileClass.PHYSICAL_ATTACHMENT

    def test_sap_raw_is_provenance_not_an_extract(self) -> None:
        klass, reason = _c("VA05_6400/_sap_raw/VBEP_ZAGT/VBEP_0023019296.json")
        assert klass is FileClass.EXTRACTION_REPORT
        assert "_sap_raw" in reason

    def test_report_directories_are_run_output(self) -> None:
        klass, _ = _c("ZQM36_6400/_report/ZQM36_2018_b0451.txt")
        assert klass is FileClass.EXTRACTION_REPORT

    def test_a_deliverable_is_candidate_transaction_data(self) -> None:
        klass, reason = _c(
            "KE5Z_6400/KE5Z_6400/run1/deliverables/csv/KE5Z_final_FY2018.csv"
        )
        assert klass is FileClass.TRANSACTION_DATA
        # The reason must NOT promise it is importable.
        assert "layout verification" in reason.lower()

    def test_the_corrected_overlay_is_recognised(self) -> None:
        """ADR-024: `deliverables_corrected/` REPLACES the primary.

        Measured: KE5Z_6400 FY2017 exists in both trees at 4.46 GiB
        each. Importing both would double that fiscal year.
        """
        klass, reason = _c(
            "KE5Z_6400/KE5Z_6400/run1/deliverables_corrected/csv/"
            "KE5Z_final_FY2017.csv"
        )
        assert klass is FileClass.TRANSACTION_DATA
        assert "corrected" in reason.lower()
        # The pairing decision belongs to Wave B4, not here.
        assert "Wave B4" in reason


class TestSupersededEvidence:
    def test_a_quarantine_subtree_is_superseded(self) -> None:
        """Measured: `attachments_quarantine_swapped`, 324 files."""
        klass, _ = _c(
            "MB51_6400/attachments_quarantine_swapped/x/doc.csv"
        )
        assert klass is FileClass.SUPERSEDED_EXTRACT

    def test_a_before_redo_copy_is_superseded(self) -> None:
        """Measured: four `.before_redo` files exist."""
        klass, reason = _c("KSB1_6400/KSB1_6400_2016-12.csv.before_redo")
        assert klass is FileClass.SUPERSEDED_EXTRACT
        assert "pre-correction" in reason

    def test_a_superseded_subtree_overrides_a_data_looking_name(
        self,
    ) -> None:
        klass, _ = _c("KE5Z_6400/old/deliverables/csv/KE5Z_final_FY2018.csv")
        assert klass is FileClass.SUPERSEDED_EXTRACT


class TestColumnDefinitionsAreNeverMistakenForData:
    """The most dangerous misclassification in the project.

    `Columns.xlsx` and `column_names.csv` describe an extract. Loading
    one as data would populate a fact table with field names.
    """

    @pytest.mark.parametrize("name", [
        "columns.tsv", "Columns.xlsx", "column_names.csv",
        "COLUMNS.CSV", "field_names.txt", "layout.csv",
    ])
    def test_column_definition_names(self, name: str) -> None:
        klass, _ = _c(f"FBL1N_1885/work/{name}")
        assert klass is FileClass.COLUMN_DEFINITIONS, name

    def test_a_mapping_file_is_not_data(self) -> None:
        klass, _ = _c("ME2N_6400/mapping_6400.xlsx")
        assert klass is FileClass.EXCEL_MAPPING

    def test_a_column_file_is_not_importable(self) -> None:
        klass, _ = _c("FBL1N_6400/columns.csv")
        assert not is_importable(klass)


class TestTheConservativeDefault:
    """The half that prevents a wrong import."""

    def test_a_bare_csv_in_a_tcode_root_stays_unknown(self) -> None:
        """MEASURED: `FBL1N_6400/FBL1N_6400_2009-07-01_2024-03-31.csv`
        is 0.87 GiB and almost certainly the main extract - and it still
        stays UNKNOWN, because the file name alone is not evidence of a
        verified layout. Wave C2 decides."""
        klass, reason = _c(
            "FBL1N_6400/FBL1N_6400_2009-07-01_2024-03-31.csv",
            size=934_000_000,
        )
        assert klass is FileClass.UNKNOWN
        assert "forbids assuming" in reason

    def test_an_unrecognised_extension_stays_unknown(self) -> None:
        klass, _ = _c("ZMM67_6400/session.unit")
        assert klass is FileClass.UNKNOWN

    def test_a_zero_byte_tabular_file_is_unknown_not_data(self) -> None:
        klass, reason = _c("KSB1_6400/empty.csv", size=0)
        assert klass is FileClass.UNKNOWN
        assert "ZERO bytes" in reason

    def test_an_executable_is_flagged_rather_than_filed(self) -> None:
        """Measured: 4 `.exe` and 13 `.vbs` files in a data archive."""
        klass, reason = _c("ZMM67_6400/runner.exe")
        assert klass is FileClass.UNKNOWN
        assert "reviewed" in reason

    def test_only_three_classes_are_ever_importable(self) -> None:
        """A narrow gate, asserted so widening it is a deliberate edit."""
        assert {
            FileClass.TRANSACTION_DATA,
            FileClass.MASTER_DATA,
            FileClass.REFERENCE_DATA,
        } == IMPORTABLE_CLASSES

    @pytest.mark.parametrize("klass", [
        FileClass.UNKNOWN, FileClass.COLUMN_DEFINITIONS,
        FileClass.EXCEL_MAPPING, FileClass.ATTACHMENT_MAPPING,
        FileClass.PHYSICAL_ATTACHMENT, FileClass.ERROR_LOG,
        FileClass.TEMPORARY, FileClass.PARTIAL_DOWNLOAD,
        FileClass.SUPERSEDED_EXTRACT, FileClass.DUPLICATE_FILE,
        FileClass.EXTRACTION_REPORT, FileClass.RECONCILIATION_REPORT,
    ])
    def test_nothing_else_is_importable(self, klass: FileClass) -> None:
        assert not is_importable(klass)


class TestEveryClassificationExplainsItself:
    """An inventory of 232,172 rows is auditable only if each row says
    WHY. A bare label cannot be reviewed."""

    @pytest.mark.parametrize("path", [
        "FBL1N_6400/data.csv",
        "COOIS_6400/attachments/ORD_1/_status.tsv",
        "KE5Z_6400/run/deliverables/csv/x.csv",
        "X_6400/file.pdf",
        "Y_6400/a.crdownload",
        "Z_6400/columns.tsv",
    ])
    def test_a_reason_is_always_given(self, path: str) -> None:
        _, reason = _c(path)
        assert reason, f"no reason for {path}"
        assert len(reason) > 20, f"reason too terse to audit: {reason!r}"


class TestZeroBytesCanNeverBeData:
    """A real defect, found 2026-12-05 by duplicate-content detection over
    the completed hash baseline.

    `COOIS_6400/deliverables/COOIS_attachment_mapping.csv` is ZERO bytes
    and was classified TRANSACTION_DATA - and so reported IMPORTABLE -
    because the `/deliverables/` structural rule won before the size check
    in the tabular-default branch could run.

    The failure mode is the one this project cares about most: an empty
    file imports as zero rows, the totals come out wrong, and nothing
    errors. A size rule that any path rule can bypass is not a rule.
    """

    def test_the_measured_file_is_no_longer_importable(self) -> None:
        klass, reason = _c(
            "COOIS_6400/deliverables/COOIS_attachment_mapping.csv", size=0
        )
        assert klass is FileClass.UNKNOWN
        assert not is_importable(klass)
        assert "ZERO bytes" in reason

    @pytest.mark.parametrize("path", [
        # Every structural rule that could otherwise win.
        "KE5Z_6400/r/deliverables/csv/KE5Z_final_FY2018.csv",
        "KE5Z_6400/r/deliverables_corrected/csv/KE5Z_final_FY2017.csv",
        "COOIS_6400/attachments/ORD_1/_status.tsv",
        "VA05_6400/_sap_raw/VBEP/x.json",
        "ZQM36_6400/_report/x.txt",
        "FBL1N_1885/work/columns.tsv",
        "MB51_6400/MB51_6400_Jul2009-Mar2024/4_SAP_original_exports/j1.txt",
    ])
    def test_no_path_rule_can_promote_an_empty_file(self, path: str) -> None:
        klass, reason = _c(path, size=0)
        assert not is_importable(klass), f"{path} -> {klass}"
        assert "ZERO bytes" in reason

    def test_the_same_paths_still_classify_when_non_empty(self) -> None:
        """The guard must not break the structural rules it precedes."""
        klass, _ = _c(
            "KE5Z_6400/r/deliverables/csv/KE5Z_final_FY2018.csv", size=4096
        )
        assert klass is FileClass.TRANSACTION_DATA
        assert is_importable(klass)

    def test_a_partial_download_of_zero_bytes_is_still_caught(self) -> None:
        """Order check: the zero-byte guard is first, so it reports ZERO
        bytes rather than the suffix. Either answer is safe - what matters
        is that it is never importable."""
        klass, _ = _c("FBL1N_6400/x.csv.crdownload", size=0)
        assert not is_importable(klass)
