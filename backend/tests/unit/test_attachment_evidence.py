"""Attachment evidence classification and the filter predicate (no database).

Each test pins a rule that was MEASURED on the real deliverables, most of
them with the defect the rule prevents written into the docstring.
"""
from __future__ import annotations

import csv
import dataclasses
import hashlib
from datetime import date
from pathlib import Path

import pytest

from app.importer.attachment_evidence import (
    _FILES_HEADER,
    _INSERT_ATTACHMENT,
    AUDIT_HEADER,
    MAPPING_HEADER,
    STATUS_DOWNLOADED,
    STATUS_NOT_DELIVERED,
    AttachmentState,
    EvidenceBasis,
    EvidenceRefused,
    EvidenceScope,
    MappingRow,
    attachment_parameters,
    classify_fbl1n,
    classify_fbl3n,
    classify_fbl5n,
    final_pass_failures,
    read_manifests,
    read_mapping,
    stored_archive_path,
    verify_files,
)


def _mapping_row(
    doc: str, *, status: str = STATUS_NOT_DELIVERED, created: str = "03/18/2022",
    size: str = "", sha: str = "", file_: str = "",
) -> list[str]:
    return ["1885", doc, "2022", "2, 3", "Bilds", "Archived document", created,
            "someone", size, sha, file_, status,
            "" if status == STATUS_DOWNLOADED else "Errors occurred"]


def _write_mapping(path: Path, rows: list[list[str]]) -> Path:
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(MAPPING_HEADER)
        w.writerows(rows)
    return path


class TestTheRunLog:
    def test_a_warning_in_the_final_pass_is_not_a_failure(self) -> None:
        """The measured trap: document 2200004472 errored in an earlier
        pass, and its final-pass row was only '... - trying again'. A first
        count that included `warn` rows reported it as unknown."""
        log = [
            (120, "x", "error", "01_1885_2200004472_2019: com_error"),
            (120, "x", "warn", "Retry of 1 failed / unread document(s) requested"),
            (120, "x", "warn", "01_1885_2200004472_2019: no row - trying again"),
            (120, "x", "warn", "Finished: 0 file(s), 0 error(s)"),
        ]
        result = final_pass_failures(log)
        assert result.failures == frozenset()
        assert result.runs[0].reconciles

    def test_a_final_pass_error_is_unknown(self) -> None:
        log = [
            (160, "x", "error", "00636_1885_5100002540_2022: RPC unavailable"),
            (160, "x", "warn", "Retry of 1 failed / unread document(s) requested"),
            (160, "x", "error", "00636_1885_5100002540_2022: RPC unavailable"),
            (160, "x", "warn", "Finished: 52 file(s), 1 error(s)"),
        ]
        assert final_pass_failures(log).failures == {("1885", "5100002540", 2022)}

    def test_documents_not_reopened_reconcile_the_reported_count(self) -> None:
        """Run 94 measured: 352 final-pass documents + 87 not reopened = 439."""
        log = [
            (94, "x", "warn", "Retry of 3 failed / unread document(s) requested; "
                              "2 whose attachments SAP refused are not opened again"),
            (94, "x", "error", "01_1885_5100000001_2017: did not deliver"),
            (94, "x", "warn", "Finished: 0 file(s), 3 error(s)"),
        ]
        run = final_pass_failures(log).runs[0]
        assert (run.final_pass_documents, run.not_reopened, run.reported_errors) == (1, 2, 3)

    def test_a_run_that_does_not_reconcile_refuses_everything(self) -> None:
        log = [
            (7, "x", "error", "01_1885_5100000001_2017: failed"),
            (7, "x", "warn", "Finished: 0 file(s), 2 error(s)"),
        ]
        with pytest.raises(EvidenceRefused, match="cannot be established"):
            final_pass_failures(log)


class TestTheMapping:
    def test_dates_are_month_first_only_when_proven(self, tmp_path: Path) -> None:
        rows = read_mapping(_write_mapping(tmp_path / "m.csv", [
            _mapping_row("5100000001", created="03/18/2022"),
        ]))
        assert rows[0].created_date is not None
        assert (rows[0].created_date.month, rows[0].created_date.day) == (3, 18)

    def test_a_day_first_value_refuses_the_whole_file(self, tmp_path: Path) -> None:
        """A day-first misread is silent for days 1-12, so one value with a
        first field over 12 disproves month-first for every row."""
        with pytest.raises(EvidenceRefused, match="not month-first"):
            read_mapping(_write_mapping(tmp_path / "m.csv", [
                _mapping_row("5100000001", created="03/04/2022"),
                _mapping_row("5100000002", created="18/03/2022"),
            ]))

    def test_an_unmeasured_status_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(EvidenceRefused, match="unmeasured status"):
            read_mapping(_write_mapping(tmp_path / "m.csv", [
                _mapping_row("5100000001", status="DONE"),
            ]))

    def test_downloaded_without_a_checksum_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(EvidenceRefused, match="availability needs all three"):
            read_mapping(_write_mapping(tmp_path / "m.csv", [
                _mapping_row("5100000001", status=STATUS_DOWNLOADED, size="3",
                             file_="attachments\\a.pdf"),
            ]))


class TestFileVerification:
    def _available(self, tmp_path: Path, content: bytes, *, sha: str | None = None,
                   file_: str = "attachments\\d\\a.pdf"):
        (tmp_path / "attachments" / "d").mkdir(parents=True)
        (tmp_path / "attachments" / "d" / "a.pdf").write_bytes(b"abc")
        return read_mapping(_write_mapping(tmp_path / "m.csv", [_mapping_row(
            "5100000001", status=STATUS_DOWNLOADED, size=str(len(content)),
            sha=sha or hashlib.sha256(content).hexdigest(), file_=file_,
        )]))

    def test_a_matching_file_is_verified(self, tmp_path: Path) -> None:
        rows = self._available(tmp_path, b"abc")
        assert rows[0].relative_path == "attachments/d/a.pdf"
        assert verify_files(rows, tmp_path) == 1

    def test_a_file_that_differs_from_its_checksum_refuses(self, tmp_path: Path) -> None:
        rows = self._available(tmp_path, b"abd")
        with pytest.raises(EvidenceRefused, match="SHA-256 differs"):
            verify_files(rows, tmp_path)

    def test_a_path_leaving_the_dataset_refuses(self, tmp_path: Path) -> None:
        rows = self._available(tmp_path, b"abc", file_="..\\..\\secret.txt")
        with pytest.raises(EvidenceRefused, match="leaves the dataset"):
            verify_files(rows, tmp_path)

    def test_an_available_row_without_a_path_is_refused_and_named(self, tmp_path: Path) -> None:
        # read_mapping never produces this; the check exists because an
        # assert would vanish under `python -O`. Built directly to reach it.
        rows = self._available(tmp_path, b"abc")
        broken = [dataclasses.replace(rows[0], relative_path=None)]
        with pytest.raises(EvidenceRefused, match="record 1: available but no path"):
            verify_files(broken, tmp_path)


class TestClassification:
    def test_four_states_and_their_bases(self, tmp_path: Path) -> None:
        mapping = read_mapping(_write_mapping(tmp_path / "m.csv", [
            _mapping_row("5100000001"),
        ]))
        published = {("1885", "5100000001", 2022), ("1885", "5100000002", 2022),
                     ("1885", "5100000003", 2022)}
        verdicts = classify_fbl3n(
            published, mapping, frozenset({("1885", "5100000003", 2022)})
        )
        by_doc = {k[1]: v for k, v in verdicts.items()}
        assert by_doc["5100000001"].state is AttachmentState.NOT_DELIVERED
        assert by_doc["5100000001"].basis is EvidenceBasis.ATTACHMENT_MAPPING
        assert by_doc["5100000002"].state is AttachmentState.NONE_FOUND
        assert by_doc["5100000002"].basis is EvidenceBasis.RUN_LOG
        assert by_doc["5100000002"].attachment_count == 0
        assert by_doc["5100000003"].state is AttachmentState.UNKNOWN
        assert by_doc["5100000003"].attachment_count is None
        assert {v.scope for v in verdicts.values()} == {EvidenceScope.FB03_ATTACHMENT_LIST}

    def test_evidence_for_an_unpublished_document_refuses(self, tmp_path: Path) -> None:
        """Never dropped silently, never attached to nothing."""
        mapping = read_mapping(_write_mapping(tmp_path / "m.csv", [
            _mapping_row("5100000009"),
        ]))
        with pytest.raises(EvidenceRefused, match="not in the published"):
            classify_fbl3n({("1885", "5100000001", 2022)}, mapping, frozenset())

    def _audit(self, tmp_path: Path, links: list[list[str]], numbers: list[str]):
        audit = tmp_path / "audit.csv"
        with audit.open("w", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(AUDIT_HEADER)
            w.writerows(links)
        export = tmp_path / "records.csv"
        with export.open("w", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["Account", "Document Number"])
            w.writerows([["1", n] for n in numbers])
        return audit, export

    def test_fbl5n_audit_matches_by_number_in_any_year(self, tmp_path: Path) -> None:
        audit, export = self._audit(tmp_path, [], ["0012345"])
        published = {("1885", "12345", 2019), ("1885", "12345", 2020)}
        verdicts = classify_fbl5n(published, audit, export)
        assert {v.state for v in verdicts.values()} == {AttachmentState.NONE_FOUND}
        assert {v.basis for v in verdicts.values()} == {EvidenceBasis.LINK_AUDIT}

    def test_fbl5n_audit_with_links_refuses(self, tmp_path: Path) -> None:
        audit, export = self._audit(tmp_path, [["a"] * 8], ["12345"])
        with pytest.raises(EvidenceRefused, match="link"):
            classify_fbl5n({("1885", "12345", 2019)}, audit, export)

    def test_fbl5n_uncovered_document_refuses(self, tmp_path: Path) -> None:
        audit, export = self._audit(tmp_path, [], ["11111"])
        with pytest.raises(EvidenceRefused, match="not in the audited export"):
            classify_fbl5n({("1885", "12345", 2019)}, audit, export)


class TestThePredicate:
    def _built(self, **spec_kw):
        from app.columns.registry_seed import synthetic_resolver
        from app.selection.modes import SelectionCriteria, SelectionMode
        from app.selection.query_builder import QuerySpec, build_select, build_totals
        from app.selection.registry import get

        cfg = get("FBL1N", "FBL1N_6400")
        resolver = synthetic_resolver()
        import dataclasses
        from datetime import date

        from app.columns.registry_seed import SYNTHETIC_DATASET_ID
        cfg = dataclasses.replace(cfg, dataset_id=SYNTHETIC_DATASET_ID)
        criteria = SelectionCriteria(
            mode=SelectionMode.DATE_RANGE, start_date=date(2019, 1, 1),
            end_date=date(2019, 12, 31),
        )
        spec = QuerySpec(
            table="financial_accounting.fbl1n", select_columns=("amount_company_currency",),
            sort_columns=(), key_columns=("fact_id",), **spec_kw,
        )
        select = build_select(cfg, criteria, spec, resolver=resolver)
        totals = build_totals(
            cfg, criteria, table="financial_accounting.fbl1n",
            amount_column="amount_company_currency",
            currency_column="company_currency_code", resolver=resolver,
            dataset_version_id=spec.dataset_version_id,
            attachment_states=spec.attachment_states,
        )
        return select, totals

    def test_grid_and_totals_carry_the_same_restriction(self) -> None:
        select, totals = self._built(
            dataset_version_id="v1", attachment_states=("FILE_AVAILABLE",)
        )
        for built in (select, totals):
            assert "financial_accounting.document_attachment_state" in built.sql
            assert built.params["attachment_states"] == ["FILE_AVAILABLE"]

    def test_without_version_scope_the_filter_is_refused(self) -> None:
        with pytest.raises(ValueError, match="version-scoped"):
            self._built(attachment_states=("NONE_FOUND",))

    def test_an_unknown_state_is_refused(self) -> None:
        from app.selection.query_builder import UnsafeIdentifierError

        with pytest.raises(UnsafeIdentifierError):
            self._built(dataset_version_id="v1", attachment_states=("WITH",))

    def test_no_filter_adds_no_join(self) -> None:
        select, _ = self._built(dataset_version_id="v1")
        assert "document_attachment_state" not in select.sql


# ==========================================================================
# FBL1N_1885: per-document manifest directories (added 2026-12-07)
# ==========================================================================

class TestFbl1nManifestReader:
    """`read_manifests` must refuse rather than guess.

    FBL1N_1885's evidence is not a delivered file: it is one directory
    per document holding `_status.tsv` and `_files.tsv` in UTF-16,
    written by the extraction tool. Measured over all 12,287
    directories: DONE 10,037, ARCHIVE_ERROR 2,237, NONE 11, PARTIAL 2.
    """

    @staticmethod
    def _doc(
        tmp_path: Path, name: str, status: str,
        files: list[tuple[str, str]] | None = None,
        on_disk: dict[str, bytes] | None = None,
    ) -> Path:
        d = tmp_path / name
        d.mkdir(parents=True)
        (d / "_status.tsv").write_text(
            f"status\t{status}\nmessage\ttest\n", encoding="utf-16"
        )
        if files is not None:
            rows = ["\t".join(_FILES_HEADER)]
            for seq, (filename, result) in enumerate(files, start=1):
                rows.append(
                    f"{seq}\tTitle {seq}\tAdobe Acrobat Reader\tTester\t"
                    f"02.05.2022\t{filename}\t{result}\t"
                )
            (d / "_files.tsv").write_text("\n".join(rows), encoding="utf-16")
        for fn, payload in (on_disk or {}).items():
            (d / fn).write_bytes(payload)
        return d

    def test_an_unmeasured_status_refuses_the_import(
        self, tmp_path: Path
    ) -> None:
        """An unrecognised state must not be classified as any of the four.

        Silently mapping it would make a statement about the archive
        that nothing measured.
        """
        self._doc(tmp_path, "FI_1885_2022_1900000608", "SOMETHING_NEW")
        with pytest.raises(EvidenceRefused, match="unmeasured status"):
            read_manifests(tmp_path, "1885")

    def test_a_missing_status_file_refuses(self, tmp_path: Path) -> None:
        (tmp_path / "FI_1885_2022_1900000608").mkdir(parents=True)
        with pytest.raises(EvidenceRefused, match="no _status.tsv"):
            read_manifests(tmp_path, "1885")

    def test_an_unmeasured_files_header_refuses(self, tmp_path: Path) -> None:
        d = self._doc(tmp_path, "FI_1885_2022_1900000608", "DONE")
        (d / "_files.tsv").write_text(
            "seq\tname\tunexpected\n", encoding="utf-16"
        )
        with pytest.raises(EvidenceRefused, match="unmeasured header"):
            read_manifests(tmp_path, "1885")

    def test_inv_directories_are_not_line_item_evidence(
        self, tmp_path: Path
    ) -> None:
        """⚠ THE DEFECT THIS PREVENTS, measured 2026-12-07.

        The directory holds 9,156 `FI_` directories AND 3,131 `INV_`
        ones. `INV_` is a DIFFERENT SAP object (invoices), with 229
        directories carrying 230 files of its own. Counting both gave
        "515 available / 518 files"; the correct figure for FBL1N line
        items is **286 / 288**. Merging them would attach an invoice's
        attachment to an accounting document.
        """
        self._doc(tmp_path, "FI_1885_2022_1900000608", "DONE")
        # An INV_ directory carrying a DELIVERED file. Measured: 229 of
        # the 3,131 INV_ directories hold 230 files between them, and
        # counting them produced the wrong figure "515 available / 518
        # files" against the correct 286 / 288.
        self._doc(
            tmp_path, "INV_1885_2018_5101921194", "DONE",
            files=[("001_invoice.pdf", "EXPORTED")],
            on_disk={"001_invoice.pdf": b"%PDF-1.4 invoice"},
        )
        statuses, rows = read_manifests(tmp_path, "1885")
        # ⚠ BOTH assertions are required. The first version checked only
        # the status keys, and an INV_-accepting regex SURVIVED it -
        # mutation-tested 2026-12-07, 34 of 34 still passed. The invoice
        # directory parses to a key of its own, so a test that merely
        # looks for the FI_ key finds it either way.
        assert list(statuses) == [("1885", "1900000608", 2022)], (
            "an INV_ directory was classified as line-item evidence"
        )
        assert rows == [], (
            "an INV_ directory's attachment was counted as an FBL1N "
            "line-item attachment; INV_ is a different SAP object"
        )

    def test_a_listed_file_absent_from_disk_is_not_available(
        self, tmp_path: Path
    ) -> None:
        """Availability is measured from the FILESYSTEM, not the manifest.

        A manifest row claiming a file proves the extraction tried, not
        that the bytes are there to serve.
        """
        self._doc(
            tmp_path, "FI_1885_2022_1900000608", "DONE",
            files=[("001_I_8166.pdf", "EXPORTED")],
        )
        _statuses, rows = read_manifests(tmp_path, "1885")
        assert len(rows) == 1
        assert rows[0].available is False
        assert rows[0].sha256 is None
        assert rows[0].relative_path is None

    def test_a_delivered_file_carries_its_own_hash_and_size(
        self, tmp_path: Path
    ) -> None:
        payload = b"%PDF-1.4 test"
        self._doc(
            tmp_path, "FI_1885_2022_1900000608", "DONE",
            files=[("001_I_8166.pdf", "EXPORTED")],
            on_disk={"001_I_8166.pdf": payload},
        )
        _statuses, rows = read_manifests(tmp_path, "1885")
        assert rows[0].available is True
        assert rows[0].size_bytes == len(payload)
        assert rows[0].sha256 == hashlib.sha256(payload).hexdigest()
        assert rows[0].relative_path is not None
        assert rows[0].relative_path.endswith("001_I_8166.pdf")

    def test_the_manifest_date_is_read_day_first(
        self, tmp_path: Path
    ) -> None:
        """`DD.MM.YYYY` here, where FBL3N's mapping is `MM/DD/YYYY`.

        Reading one form as the other is SILENT for days 1-12, so each
        reader states its own. `02.05.2022` is 2 May, not 5 February.
        """
        self._doc(
            tmp_path, "FI_1885_2022_1900000608", "DONE",
            files=[("f.pdf", "EXPORTED")], on_disk={"f.pdf": b"x"},
        )
        _statuses, rows = read_manifests(tmp_path, "1885")
        assert rows[0].created_date == date(2022, 5, 2)


class TestFbl1nClassification:
    def test_a_published_document_with_no_manifest_refuses(self) -> None:
        """It was never CHECKED, so NONE_FOUND would be a false claim."""
        published = {("1885", "1900000608", 2022), ("1885", "1900000609", 2022)}
        statuses = {("1885", "1900000608", 2022): "DONE"}
        with pytest.raises(EvidenceRefused, match="never checked"):
            classify_fbl1n(published, statuses, [])

    def test_archive_error_is_not_delivered_never_none_found(self) -> None:
        """Q5/D2: SAP LISTS the attachment and refused the bytes.

        `NONE_FOUND` would say the archive holds no attachment for this
        document, which is a different and untrue fact.
        """
        key = ("1885", "1900000608", 2022)
        verdicts = classify_fbl1n({key}, {key: "ARCHIVE_ERROR"}, [])
        assert verdicts[key].state is AttachmentState.NOT_DELIVERED

    def test_partial_with_every_file_failed_is_not_delivered(self) -> None:
        """Measured 2026-12-07: both PARTIAL documents are exactly this.

        Every row reads "SAP did not deliver the file". The first
        version classified them UNKNOWN, which hides a KNOWN refusal
        behind "we cannot tell" - weaker than the evidence supports.
        """
        key = ("1885", "5100001391", 2018)
        rows = [
            MappingRow(
                source_record_number=n, key=key, line_item_numbers="",
                title="Bilds", attachment_type="Archived document",
                created_date=None, created_by="", size_bytes=None,
                sha256=None, relative_path=None, available=False,
                sap_message="SAP did not deliver the file",
            )
            for n in (1, 2)
        ]
        verdicts = classify_fbl1n({key}, {key: "PARTIAL"}, rows)
        assert verdicts[key].state is AttachmentState.NOT_DELIVERED

    def test_any_delivered_file_makes_the_document_available(self) -> None:
        key = ("1885", "1900000608", 2022)
        rows = [
            MappingRow(
                source_record_number=1, key=key, line_item_numbers="",
                title="I 8166", attachment_type="pdf", created_date=None,
                created_by="", size_bytes=10, sha256="a" * 64,
                relative_path="x/y.pdf", available=True, sap_message="",
            ),
            MappingRow(
                source_record_number=2, key=key, line_item_numbers="",
                title="other", attachment_type="pdf", created_date=None,
                created_by="", size_bytes=None, sha256=None,
                relative_path=None, available=False, sap_message="failed",
            ),
        ]
        verdicts = classify_fbl1n({key}, {key: "DONE"}, rows)
        assert verdicts[key].state is AttachmentState.FILE_AVAILABLE
        assert verdicts[key].attachment_count == 2

    def test_done_with_no_files_is_none_found(self) -> None:
        """SAP was asked and held nothing. Distinct from NOT_DELIVERED."""
        key = ("1885", "1900000608", 2022)
        verdicts = classify_fbl1n({key}, {key: "DONE"}, [])
        assert verdicts[key].state is AttachmentState.NONE_FOUND

    def test_every_published_document_gets_exactly_one_verdict(self) -> None:
        keys = {("1885", f"19000006{n:02d}", 2022) for n in range(10)}
        statuses = dict.fromkeys(keys, "DONE")
        verdicts = classify_fbl1n(keys, statuses, [])
        assert set(verdicts) == keys


class TestStoredArchivePathIsTheStoreLayout:
    """`stored_archive_path`: the column names the file in the SERVING store.

    MEASURED DEFECT, 2026-12-07. The stored path was
    `f"{directory}/{source_relative}"`, which for FBL1N_1885 produced
    `FBL1N_1885/attachments/FI_1885_2022_1900000608/001_I_8166.pdf`. That
    is true of neither tree: `Data/` nests the file under its extraction
    run (`FBL1N_1885/FBL1N_1885_20100401_20240331/attachments/...`) and
    the store has no `attachments/` level at all. 288 of 503 rows resolved
    nowhere and every one answered `FILE_001` 404.
    """

    def test_the_attachments_level_is_not_stored(self) -> None:
        assert stored_archive_path(
            "FBL1N_1885", "attachments/FI_1885_2022_1900000608/001_I_8166.pdf"
        ) == "FBL1N_1885/FI_1885_2022_1900000608/001_I_8166.pdf"

    def test_the_flat_fbl3n_shape_is_handled_by_the_same_rule(self) -> None:
        """One rule, no per-dataset special case.

        FBL3N's source directory is flat, so its source-relative path also
        begins `attachments/`. Measured: all 503 recorded paths held
        exactly one such segment, across both datasets.
        """
        assert stored_archive_path(
            "FBL3N_1885",
            "attachments/1885_5100002501_2022/15497_1885_5100002501_2022__1097737.pdf",
        ) == (
            "FBL3N_1885/1885_5100002501_2022/"
            "15497_1885_5100002501_2022__1097737.pdf"
        )

    def test_a_path_without_the_segment_is_unchanged(self) -> None:
        """Idempotent, so a corrected source cannot be mangled."""
        already = "FBL1N_1885/FI_1885_2022_1900000608/001_I_8166.pdf"
        assert stored_archive_path("FBL1N_1885", already.split("/", 1)[1]) == already

    def test_a_directory_named_attachments_in_the_filename_survives(self) -> None:
        """Only a whole path SEGMENT is dropped, never a substring.

        A file really called `attachments.pdf`, or a document directory
        whose name merely contains the word, must not be altered: that
        would point the column at a file that does not exist.
        """
        assert stored_archive_path(
            "FBL1N_1885", "attachments/DOC_attachments_2022/attachments.pdf"
        ) == "FBL1N_1885/DOC_attachments_2022/attachments.pdf"

    def test_the_stored_path_is_never_the_naive_join(self) -> None:
        """THE NEGATIVE CONTROL: reinstating the old expression fails here.

        Asserted as a property rather than against a literal, so it also
        catches a future variant of the same mistake.
        """
        directory, source = "FBL1N_1885", "attachments/FI_1885_2022_1/001.pdf"
        naive = f"{directory}/{source}"
        assert stored_archive_path(directory, source) != naive, (
            "the stored path is the naive source join again -- the shape that "
            "resolves under no archive root (288 of 503 rows, FILE_001 404)"
        )


def _column_position(insert_sql: str, column: str) -> int:
    """`column`'s 0-based position in an INSERT's own column list.

    Read from the SQL, never hardcoded: a reordered column list would
    otherwise make the test inspect the wrong parameter and pass.
    """
    columns = insert_sql.split("(", 1)[1].split(")", 1)[0]
    names = [c.strip() for c in columns.split(",")]
    return names.index(column)


class TestTheImportWritesTheStoreLayout:
    """The value that reaches `archive_relative_path`, not the helper alone.

    MEASURED GAP 2026-12-07: `stored_archive_path` was tested (four tests
    fail if it is broken) but the import's CALL to it was not - replacing
    the call with the raw source path, which is exactly the defect `0041`
    corrected in the data, passed all 67 attachment tests. These drive
    the real manifest reader over the real FBL1N source shape and assert
    the parameter the INSERT receives.
    """

    _DOC = "FI_1885_2022_1900000608"
    _FILE = "001_I_8166.pdf"

    def _source_tree(self, tmp_path: Path) -> Path:
        """`FBL1N_1885/<extraction run>/attachments/<doc>/...`, as delivered."""
        attachments = (
            tmp_path / "Data" / "FBL1N_1885" / "FBL1N_1885_20100401_20240331"
            / "attachments"
        )
        TestFbl1nManifestReader._doc(
            attachments, self._DOC, "DONE",
            files=[(self._FILE, "OK"), ("002_missing.pdf", "FAILED")],
            on_disk={self._FILE: b"%PDF-1.4 payload"},
        )
        return attachments

    def _params(self, tmp_path: Path) -> list[tuple[object, ...]]:
        _, rows = read_manifests(self._source_tree(tmp_path), "1885")
        return attachment_parameters(
            rows, dataset_directory="FBL1N_1885",
            common=("FBL1N", "SAP-ECC", "1885"), version="dsv-test",
            run_id="ATTTEST", source_file_id="sf-test",
        )

    def test_the_stored_path_is_the_store_layout(self, tmp_path: Path) -> None:
        at = _column_position(_INSERT_ATTACHMENT, "archive_relative_path")
        stored = [p[at] for p in self._params(tmp_path)]
        assert stored == [f"FBL1N_1885/{self._DOC}/{self._FILE}", None], (
            "the INSERT would not write the Attachments/ store layout for a "
            "delivered file (and NULL for an undelivered one)"
        )

    def test_the_stored_path_resolves_in_the_store(self, tmp_path: Path) -> None:
        """The consequence, not the string: the path names the file."""
        at = _column_position(_INSERT_ATTACHMENT, "archive_relative_path")
        params = self._params(tmp_path)
        store = tmp_path / "Attachments" / "FBL1N_1885" / self._DOC
        store.mkdir(parents=True)
        (store / self._FILE).write_bytes(b"%PDF-1.4 payload")
        target = tmp_path / "Attachments" / str(params[0][at])
        assert target.is_file()
        sha_at = _column_position(_INSERT_ATTACHMENT, "content_sha256")
        assert hashlib.sha256(target.read_bytes()).hexdigest() == params[0][sha_at]

    def test_no_stored_path_keeps_the_source_only_levels(self, tmp_path: Path) -> None:
        """Neither `attachments/` nor the extraction run reaches the column."""
        at = _column_position(_INSERT_ATTACHMENT, "archive_relative_path")
        for p in self._params(tmp_path):
            if p[at] is None:
                continue
            segments = str(p[at]).split("/")
            assert "attachments" not in segments
            assert "FBL1N_1885_20100401_20240331" not in segments

    def test_parameters_match_the_insert_column_count(self, tmp_path: Path) -> None:
        columns = _INSERT_ATTACHMENT.split("(", 1)[1].split(")", 1)[0]
        n = len([c for c in columns.split(",") if c.strip()])
        assert {len(p) for p in self._params(tmp_path)} == {n}

