"""The two guards that let a killed import resume instead of being stuck forever.

Measured 2026-12-07: a real process killed after its first committed batch, in
each of the controlling, purchasing, logistics and FI chains, was refused on
every re-run with "already imported", because each chain registers its version
in the claim's own transaction and `already_imported` matched it. The fix lets
an IMPORTING version resume; these tests pin both directions of the guards.
"""
from __future__ import annotations

from typing import Any

import pytest

from app.datasets import catalogue_store
from app.datasets.catalogue_store import is_interrupted_import, resumable_prior_rows


class _Cursor:
    """Returns one fixed row for the single SELECT `resumable_prior_rows` runs."""

    def __init__(self, row: tuple[int, int, int, int]) -> None:
        self.row = row
        self.params: Any = None

    def execute(self, sql: str, params: Any = None) -> None:
        self.params = params

    def fetchone(self) -> tuple[int, int, int, int]:
        return self.row


def _prior(row: tuple[int, int, int, int], resumed_from: int = 5000) -> int:
    return resumable_prior_rows(
        _Cursor(row), table_sql='"s"."t"', import_run_id="R1",
        dataset_version_id="dsv-x-r1", resumed_from=resumed_from,
    )


class TestResumablePriorRows:
    def test_sound_committed_rows_are_counted(self) -> None:
        # rows, distinct record numbers, highest record number, foreign-version rows
        assert _prior((4998, 4998, 5000, 0)) == 4998

    def test_no_committed_rows_resumes_from_nothing(self) -> None:
        assert _prior((0, 0, 0, 0), resumed_from=0) == 0

    def test_a_row_beyond_the_checkpoint_is_refused(self) -> None:
        # Resuming continues after `resumed_from`, so this row would load twice.
        with pytest.raises(ValueError, match="beyond the checkpoint"):
            _prior((5001, 5001, 5001, 0))

    def test_duplicate_record_numbers_are_refused(self) -> None:
        with pytest.raises(ValueError, match="duplicate source record"):
            _prior((5000, 4999, 5000, 0))

    def test_rows_under_another_version_are_refused(self) -> None:
        with pytest.raises(ValueError, match="other than dsv-x-r1"):
            _prior((5000, 5000, 5000, 3))

    def test_the_values_are_bound_not_interpolated(self) -> None:
        cur = _Cursor((0, 0, 0, 0))
        resumable_prior_rows(cur, table_sql='"s"."t"', import_run_id="R1",
                             dataset_version_id="dsv-x-r1", resumed_from=0)
        assert cur.params == ("dsv-x-r1", "R1")


class TestIsInterruptedImport:
    @pytest.mark.parametrize("state", ["LOADED", "VALIDATING", "READY_FOR_APPROVAL",
                                       "PUBLISHED", "SUPERSEDED"])
    def test_a_version_past_importing_is_a_completed_import(
        self, monkeypatch: pytest.MonkeyPatch, state: str
    ) -> None:
        # The other direction: replaying a finished import duplicates every record.
        monkeypatch.setattr(catalogue_store, "version_row", lambda cur, v: {"state": state})
        assert is_interrupted_import(object(), "v") is False

    def test_an_importing_version_is_interrupted(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(catalogue_store, "version_row",
                            lambda cur, v: {"state": "IMPORTING"})
        assert is_interrupted_import(object(), "v") is True
