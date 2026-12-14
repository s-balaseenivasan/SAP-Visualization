"""Unit tests for streaming file export writers and ExportJobManager."""
from __future__ import annotations

import sys
import threading
import time
import zipfile
from datetime import date
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest

BACKEND = Path(__file__).resolve().parents[2]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.errors.taxonomy import AppError, Category  # noqa: E402
from app.export.jobs import ExportJobManager  # noqa: E402
from app.export.manifest import ExportManifest  # noqa: E402
from app.export.writer import (  # noqa: E402
    ExportCancelledError,
    ExportTruncationError,
    write_csv_archive_to_file,
    write_excel_to_file,
)

pytestmark = [pytest.mark.unit]

COLUMNS = [
    {"field": "company_code", "label": "Company Code"},
    {"field": "accounting_document_number", "label": "Accounting Document"},
    {"field": "posting_date", "label": "Posting Date"},
    {"field": "amount_company_currency", "label": "Amount in Company Currency"},
]


def _rows(n: int):
    for i in range(n):
        yield {
            "company_code": "6400",
            "accounting_document_number": f"{1900000000 + i:013d}",
            "posting_date": date(2019, 9, 24),
            "amount_company_currency": Decimal("2.50"),
        }


def _manifest(rows: int, parts: int = 1, fmt: str = "xlsx") -> ExportManifest:
    return ExportManifest(
        t_code="FBL1N",
        dataset="sap_synthetic.fbl1n_line_item_synthetic",
        filters={"mode": "A", "start_date": "2019-01-01"},
        company_codes=("6400",),
        total_row_count=rows,
        part_count=parts,
        export_format=fmt,
        format_reason="test",
        currency_normalisation="RMB reported as CNY (Q19)",
        columns_omitted=(),
        exported_at_ist="10-12-2026 12:30 IST",
        correlation_id="cid-test",
        source_system="SYNTHETIC_FIXTURE",
        synthetic=True,
    )


class TestStreamingFileWriters:
    def test_write_excel_to_file_streams_and_reports_progress(self, tmp_path: Path) -> None:
        out = tmp_path / "out.xlsx"
        progress: list[int] = []
        write_excel_to_file(
            columns=COLUMNS,
            rows=_rows(1_205),
            manifest=_manifest(1_205),
            output_path=out,
            on_progress=progress.append,
        )
        assert out.is_file()
        assert progress == [1_000, 1_205]
        wb = openpyxl.load_workbook(out)
        assert wb["FBL1N"].max_row - 1 == 1_205
        wb.close()

    def test_write_excel_to_file_cleans_up_on_cancellation(self, tmp_path: Path) -> None:
        out = tmp_path / "cancelled.xlsx"
        seen = 0

        def rows_gen():
            nonlocal seen
            for row in _rows(1_000):
                seen += 1
                yield row

        with pytest.raises(ExportCancelledError):
            write_excel_to_file(
                columns=COLUMNS,
                rows=rows_gen(),
                manifest=_manifest(1_000),
                output_path=out,
                should_cancel=lambda: seen >= 300,
            )
        assert not out.exists()

    def test_write_csv_archive_to_file_partitions_and_cleans_up(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("app.export.writer.CSV_PARTITION_ROWS", 100)
        out = tmp_path / "out.zip"
        progress: list[int] = []
        write_csv_archive_to_file(
            columns=COLUMNS,
            rows=_rows(250),
            manifest=_manifest(250, parts=3, fmt="csv-archive"),
            stamp="20261210",
            output_path=out,
            on_progress=progress.append,
        )
        assert out.is_file()
        assert progress == [250]
        with zipfile.ZipFile(out) as archive:
            csvs = sorted(n for n in archive.namelist() if n.endswith(".csv"))
            assert len(csvs) == 3
            assert "manifest.txt" in archive.namelist()
            assert "README.txt" in archive.namelist()

        bad = tmp_path / "bad.zip"
        with pytest.raises(ExportTruncationError):
            write_csv_archive_to_file(
                columns=COLUMNS,
                rows=_rows(250),
                manifest=_manifest(250, parts=1, fmt="csv-archive"),
                stamp="20261210",
                output_path=bad,
            )
        assert not bad.exists()


class TestExportJobManager:
    def _wait(self, mgr: ExportJobManager, job_id: str, user_id: str) -> dict:
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            snap = mgr.get_for_user(job_id, user_id)
            assert snap is not None
            if snap["status"] in ("completed", "failed", "cancelled"):
                return snap
            time.sleep(0.02)
        raise AssertionError(f"job {job_id} did not finish in time")

    def test_submit_completes_tracks_progress_and_enforces_owner(
        self, tmp_path: Path
    ) -> None:
        mgr = ExportJobManager(max_workers=1, storage_dir=tmp_path)
        try:
            def runner(output_path: Path, on_progress, _should_cancel):
                on_progress(500)
                output_path.write_bytes(b"PK\x03\x04fake")
                return "ME2M_6400_20261210.xlsx", "application/octet-stream"

            created = mgr.submit(
                owner_user_id="user-1",
                dataset_key="ME2M@6400",
                t_code="ME2M",
                company_code="6400",
                export_format="xlsx",
                row_count=1000,
                part_count=1,
                synthetic=False,
                api_prefix="/api/v1",
                runner=runner,
            )
            done = self._wait(mgr, created["job_id"], "user-1")
            assert done["status"] == "completed"
            assert done["rows_written"] == 1000
            assert done["filename"] == "ME2M_6400_20261210.xlsx"
            assert "file_path" not in done
            assert mgr.get_for_user(created["job_id"], "other-user") is None
            assert mgr.get_download_for_user(created["job_id"], "other-user") == (None, None)
            snap, path = mgr.get_download_for_user(created["job_id"], "user-1")
            assert snap is not None and path is not None and path.is_file()
        finally:
            mgr.shutdown(wait=True)

    def test_cancel_stops_running_job_and_removes_partial_file(
        self, tmp_path: Path
    ) -> None:
        mgr = ExportJobManager(max_workers=1, storage_dir=tmp_path)
        started = threading.Event()
        try:
            def runner(output_path: Path, _on_progress, should_cancel):
                output_path.write_bytes(b"partial")
                started.set()
                while not should_cancel():
                    time.sleep(0.01)
                raise ExportCancelledError("cancelled")

            created = mgr.submit(
                owner_user_id="user-1",
                dataset_key="ME2M@6400",
                t_code="ME2M",
                company_code="6400",
                export_format="csv-archive",
                row_count=200_000,
                part_count=1,
                synthetic=False,
                api_prefix="/api/v1",
                runner=runner,
            )
            assert started.wait(timeout=2.0)
            assert mgr.cancel(created["job_id"], "other-user") is None
            mgr.cancel(created["job_id"], "user-1")
            done = self._wait(mgr, created["job_id"], "user-1")
            assert done["status"] == "cancelled"
            assert not (tmp_path / f"{created['job_id']}.zip").exists()
        finally:
            mgr.shutdown(wait=True)

    def test_failed_job_maps_error_safely_and_cleans_file(
        self, tmp_path: Path
    ) -> None:
        mgr = ExportJobManager(max_workers=1, storage_dir=tmp_path)
        try:
            def runner(output_path: Path, _on_progress, _should_cancel):
                output_path.write_bytes(b"partial")
                raise AppError(Category.QUERY_TIMEOUT, detail="Timed out.")

            created = mgr.submit(
                owner_user_id="user-1",
                dataset_key="ME2M@6400",
                t_code="ME2M",
                company_code="6400",
                export_format="xlsx",
                row_count=150_000,
                part_count=1,
                synthetic=False,
                api_prefix="/api/v1",
                runner=runner,
            )
            done = self._wait(mgr, created["job_id"], "user-1")
            assert done["status"] == "failed"
            assert done["error_code"] == "DB_003"
            assert done["error_detail"] == "Timed out."
            assert not (tmp_path / f"{created['job_id']}.xlsx").exists()
        finally:
            mgr.shutdown(wait=True)
