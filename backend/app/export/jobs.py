"""Asynchronous background export job manager.

Large exports (> SYNCHRONOUS_EXPORT_MAX_ROWS) cannot run safely inside
one HTTP request: holding a socket and a PostgreSQL transaction across
hundreds of thousands or millions of rows times out at the client or
proxy even though the streaming writers keep memory bounded.

This module runs those exports on a bounded worker pool, writes the
output file directly to a private temporary directory on disk, tracks
live row-count progress, supports cooperative cancellation, and enforces
owner-scoped access and retention cleanup.
"""
from __future__ import annotations

import contextlib
import logging
import shutil
import tempfile
import threading
import uuid
import weakref
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from app.errors.db_mapping import map_db_exception
from app.errors.taxonomy import AppError, Category
from app.export.writer import ExportCancelledError, ExportTruncationError

_LOG = logging.getLogger(__name__)

ExportJobStatus = Literal["queued", "running", "completed", "failed", "cancelled"]
ProgressCallback = Callable[[int], None]
CancelCheck = Callable[[], bool]
ExportRunner = Callable[[Path, ProgressCallback, CancelCheck], tuple[str, str]]

_TERMINAL_STATES = frozenset({"completed", "failed", "cancelled"})


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _cleanup_dir(path: str) -> None:
    shutil.rmtree(path, ignore_errors=True)


@dataclass
class ExportJob:
    """Internal and API representation of one asynchronous export job."""

    job_id: str
    owner_user_id: str
    dataset_key: str
    t_code: str
    company_code: str
    export_format: str
    row_count: int
    part_count: int
    synthetic: bool
    api_prefix: str
    created_at: datetime
    status: ExportJobStatus = "queued"
    rows_written: int = 0
    started_at: datetime | None = None
    completed_at: datetime | None = None
    expires_at: datetime | None = None
    filename: str | None = None
    media_type: str | None = None
    file_path: Path | None = None
    error_code: str | None = None
    error_detail: str | None = None
    cancel_requested: bool = False
    cancel_event: threading.Event = field(default_factory=threading.Event, repr=False)
    future: Future[None] | None = field(default=None, repr=False)

    def to_dict(self) -> dict[str, Any]:
        """Safe API snapshot. Never exposes internal filesystem paths."""
        prefix = self.api_prefix.rstrip("/")
        base = f"{prefix}/export-jobs/{self.job_id}"
        return {
            "job_id": self.job_id,
            "status": self.status,
            "key": self.dataset_key,
            "t_code": self.t_code,
            "company_code": self.company_code,
            "format": self.export_format,
            "row_count": self.row_count,
            "rows_written": self.rows_written,
            "part_count": self.part_count,
            "synthetic": self.synthetic,
            "cancel_requested": self.cancel_requested,
            "created_at": self.created_at.isoformat(),
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "filename": self.filename,
            "error_code": self.error_code,
            "error_detail": self.error_detail,
            "status_url": base,
            "download_url": f"{base}/download",
            "cancel_url": f"{base}/cancel",
        }


class ExportJobManager:
    """In-process coordinator and disk-backed artefact store for async exports."""

    def __init__(
        self,
        *,
        max_workers: int = 2,
        retention_seconds: int = 3600,
        max_finished_jobs: int = 200,
        storage_dir: Path | None = None,
    ) -> None:
        if max_workers < 1:
            raise ValueError("max_workers must be >= 1")
        if retention_seconds < 1:
            raise ValueError("retention_seconds must be >= 1")
        self._retention = timedelta(seconds=retention_seconds)
        self._max_finished_jobs = max_finished_jobs
        self._lock = threading.Lock()
        self._jobs: dict[str, ExportJob] = {}
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix="sap-export-job",
        )
        self._closed = False
        self._finalizer: weakref.finalize[[str], ExportJobManager] | None
        if storage_dir is None:
            self._dir = Path(tempfile.mkdtemp(prefix="sap_export_jobs_"))
            self._finalizer = weakref.finalize(self, _cleanup_dir, str(self._dir))
        else:
            storage_dir.mkdir(parents=True, exist_ok=True)
            self._dir = storage_dir
            self._finalizer = None

    def submit(
        self,
        *,
        owner_user_id: str,
        dataset_key: str,
        t_code: str,
        company_code: str,
        export_format: str,
        row_count: int,
        part_count: int,
        synthetic: bool,
        api_prefix: str,
        runner: ExportRunner,
    ) -> dict[str, Any]:
        """Queue a background export job and return its initial API snapshot."""
        now = _utc_now()
        job_id = uuid.uuid4().hex
        ext = "xlsx" if export_format == "xlsx" else "zip"
        output_path = self._dir / f"{job_id}.{ext}"

        job = ExportJob(
            job_id=job_id,
            owner_user_id=owner_user_id,
            dataset_key=dataset_key,
            t_code=t_code,
            company_code=company_code,
            export_format=export_format,
            row_count=row_count,
            part_count=part_count,
            synthetic=synthetic,
            api_prefix=api_prefix,
            created_at=now,
        )

        with self._lock:
            if self._closed:
                raise AppError(
                    Category.EXPORT_FAILED,
                    detail="Export worker pool is shutting down; please retry shortly.",
                )
            self._purge_expired_locked(now)
            self._jobs[job_id] = job
            job.future = self._executor.submit(
                self._execute_job, job, output_path, runner
            )
            return job.to_dict()

    def get_for_user(self, job_id: str, owner_user_id: str) -> dict[str, Any] | None:
        """Return a safe snapshot for `owner_user_id`, or None if absent/unowned."""
        now = _utc_now()
        with self._lock:
            self._purge_expired_locked(now)
            job = self._jobs.get(job_id)
            if job is None or job.owner_user_id != owner_user_id:
                return None
            return job.to_dict()

    def get_download_for_user(
        self, job_id: str, owner_user_id: str
    ) -> tuple[dict[str, Any] | None, Path | None]:
        """Return `(snapshot, file_path)` for `owner_user_id`, or `(None, None)`."""
        now = _utc_now()
        with self._lock:
            self._purge_expired_locked(now)
            job = self._jobs.get(job_id)
            if job is None or job.owner_user_id != owner_user_id:
                return None, None
            return job.to_dict(), job.file_path

    def cancel(self, job_id: str, owner_user_id: str) -> dict[str, Any] | None:
        """Request cancellation of an export job owned by `owner_user_id`."""
        now = _utc_now()
        with self._lock:
            self._purge_expired_locked(now)
            job = self._jobs.get(job_id)
            if job is None or job.owner_user_id != owner_user_id:
                return None
            if job.status in _TERMINAL_STATES:
                return job.to_dict()
            job.cancel_requested = True
            job.cancel_event.set()
            if job.status == "queued" and job.future is not None and job.future.cancel():
                job.status = "cancelled"
                job.completed_at = now
                job.expires_at = now + self._retention
            return job.to_dict()

    def shutdown(self, *, wait: bool = False) -> None:
        """Cancel pending work and clean up temporary output files."""
        with self._lock:
            self._closed = True
            for job in self._jobs.values():
                job.cancel_event.set()
        self._executor.shutdown(wait=wait, cancel_futures=True)
        if self._finalizer is not None:
            self._finalizer()

    def _execute_job(
        self, job: ExportJob, output_path: Path, runner: ExportRunner
    ) -> None:
        started = _utc_now()
        with self._lock:
            if job.cancel_event.is_set() or job.status == "cancelled":
                job.status = "cancelled"
                job.completed_at = started
                job.expires_at = started + self._retention
                return
            job.status = "running"
            job.started_at = started

        def on_progress(written: int) -> None:
            with self._lock:
                job.rows_written = max(job.rows_written, written)

        def should_cancel() -> bool:
            return job.cancel_event.is_set()

        try:
            filename, media_type = runner(output_path, on_progress, should_cancel)
            finished = _utc_now()
            with self._lock:
                if job.cancel_event.is_set():
                    self._remove_file(output_path)
                    job.status = "cancelled"
                    job.completed_at = finished
                    job.expires_at = finished + self._retention
                    return
                job.filename = filename
                job.media_type = media_type
                job.file_path = output_path
                job.rows_written = job.row_count
                job.status = "completed"
                job.completed_at = finished
                job.expires_at = finished + self._retention
        except ExportCancelledError:
            self._remove_file(output_path)
            finished = _utc_now()
            with self._lock:
                job.status = "cancelled"
                job.completed_at = finished
                job.expires_at = finished + self._retention
        except ExportTruncationError:
            self._remove_file(output_path)
            finished = _utc_now()
            _LOG.warning("export job %s aborted due to row/part mismatch", job.job_id)
            with self._lock:
                job.status = "failed"
                job.error_code = Category.EXPORT_FAILED.value
                job.error_detail = (
                    "The dataset changed while the export was running. "
                    "Please start the export again."
                )
                job.completed_at = finished
                job.expires_at = finished + self._retention
        except AppError as exc:
            self._remove_file(output_path)
            finished = _utc_now()
            _LOG.warning(
                "export job %s failed with %s", job.job_id, exc.code
            )
            with self._lock:
                job.status = "failed"
                job.error_code = exc.code
                job.error_detail = exc.detail
                job.completed_at = finished
                job.expires_at = finished + self._retention
        except Exception as exc:  # noqa: BLE001 - mapped to safe taxonomy error
            self._remove_file(output_path)
            mapped = map_db_exception(exc)
            if mapped.category is Category.INTERNAL_ERROR:
                mapped = AppError(
                    Category.EXPORT_FAILED,
                    detail="The export could not be completed. Please try again.",
                )
            _LOG.exception("export job %s raised unexpected error", job.job_id)
            finished = _utc_now()
            with self._lock:
                job.status = "failed"
                job.error_code = mapped.code
                job.error_detail = mapped.detail
                job.completed_at = finished
                job.expires_at = finished + self._retention

    @staticmethod
    def _remove_file(path: Path | None) -> None:
        if path is None:
            return
        with contextlib.suppress(OSError):
            path.unlink(missing_ok=True)

    def _purge_expired_locked(self, now: datetime) -> None:
        expired = [
            jid
            for jid, job in self._jobs.items()
            if job.status in _TERMINAL_STATES
            and job.expires_at is not None
            and job.expires_at <= now
        ]
        for jid in expired:
            job = self._jobs.pop(jid)
            self._remove_file(job.file_path)

        finished = [
            job
            for job in self._jobs.values()
            if job.status in _TERMINAL_STATES
        ]
        if len(finished) > self._max_finished_jobs:
            finished.sort(key=lambda j: j.completed_at or j.created_at)
            excess = len(finished) - self._max_finished_jobs
            for job in finished[:excess]:
                self._jobs.pop(job.job_id, None)
                self._remove_file(job.file_path)
