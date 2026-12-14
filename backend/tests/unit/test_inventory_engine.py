"""Wave B1/B3: traversal, identity, durable resume, integrity.

These run against a synthetic tree in `tmp_path`, never against `Data/`.
The archive is read-only and irreplaceable, and a test that needs to
create, change or delete files must not be pointed at it.

The real archive WAS measured separately (37 directories, 232,172 files,
312.75 GB, max depth 6, 0 walk errors) and those figures are recorded in
`docs/reports/`. What cannot be tested against the real archive is the
interesting half - a file changing mid-hash, an unreadable file, an
interrupted run - because provoking those requires writing.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.inventory.classification import FileClass
from app.inventory.integrity import (
    BASELINE_LIMITATION,
    available_workers,
    coverage_report,
    hash_file,
    verify,
)
from app.inventory.records import (
    IntegrityStatus,
    Verification,
    identify_directory,
)
from app.inventory.scanner import build_record, scan, walk_archive
from app.inventory.store import InventoryStore


@pytest.fixture
def archive(tmp_path: Path) -> Path:
    """A small synthetic archive with the shapes the real one has."""
    root = tmp_path / "Data"
    (root / "FBL1N_6400").mkdir(parents=True)
    (root / "FBL1N_6400" / "FBL1N_6400_2009_2024.csv").write_text(
        "a,b\n1,2\n", encoding="utf-8")
    (root / "FBL1N_6400" / "columns.tsv").write_text(
        "pos\tname\n", encoding="utf-8")
    deep = root / "KE5Z_6400" / "run1" / "deliverables" / "csv"
    deep.mkdir(parents=True)
    (deep / "KE5Z_final_FY2018.csv").write_text("x\n1\n", encoding="utf-8")
    corrected = root / "KE5Z_6400" / "run1" / "deliverables_corrected" / "csv"
    corrected.mkdir(parents=True)
    (corrected / "KE5Z_final_FY2018.csv").write_text("x\n2\n", encoding="utf-8")
    att = root / "COOIS_6400" / "attachments" / "ORD_1"
    att.mkdir(parents=True)
    (att / "_status.tsv").write_text("ok\n", encoding="utf-8")
    (att / "doc.pdf").write_bytes(b"%PDF-1.4\n")
    (root / "QM03_NCR").mkdir()
    (root / "QM03_NCR" / "ncr.csv").write_text("n\n", encoding="utf-8")
    return root


@pytest.fixture
def store(tmp_path: Path) -> InventoryStore:
    s = InventoryStore(tmp_path / "meta" / "inventory.sqlite")
    yield s
    s.close()


class TestTraversalIsUnbounded:
    """Wave B1: "Do not use depth-limited traversal."

    Measured on the real archive: max depth 6. A depth limit set from
    that would break the moment a T-Code arrives with one more level,
    and the failure would be a SILENT partial inventory.
    """

    def test_a_deeply_nested_file_is_found(self, tmp_path: Path) -> None:
        root = tmp_path / "Data"
        deep = root
        for i in range(40):
            deep = deep / f"level{i:02d}"
        deep.mkdir(parents=True)
        (deep / "buried.csv").write_text("x\n", encoding="utf-8")

        found = [p for p, _st, _d in walk_archive(root)]
        assert len(found) == 1
        assert found[0].name == "buried.csv"

    def test_depth_forty_does_not_hit_a_recursion_limit(
        self, tmp_path: Path
    ) -> None:
        """An explicit stack, not recursion.

        Python's default limit is 1000 frames; a recursive walk would
        also consume frames per level for other reasons. The point is
        that depth is bounded by the filesystem, not by this code.
        """
        root = tmp_path / "Data"
        deep = root
        for i in range(40):
            deep = deep / f"d{i}"
        deep.mkdir(parents=True)
        (deep / "f.txt").write_text("x", encoding="utf-8")
        depths = [d for _p, _st, d in walk_archive(root)]
        assert depths == [41]

    def test_an_unreadable_directory_is_reported_not_skipped(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A permissions error must not look like an empty folder.

        Simulated rather than chmod'ed: Windows ignores POSIX modes, so
        a chmod-based test would silently pass without testing anything.
        """
        root = tmp_path / "Data"
        (root / "X_6400").mkdir(parents=True)
        (root / "X_6400" / "a.csv").write_text("x", encoding="utf-8")

        real_scandir = os.scandir
        errors: list[str] = []

        def failing(path):  # type: ignore[no-untyped-def]
            if str(path).endswith("X_6400"):
                raise PermissionError(13, "Access is denied")
            return real_scandir(path)

        monkeypatch.setattr(os, "scandir", failing)
        files = list(walk_archive(
            root, on_error=lambda p, e: errors.append(f"{p}: {e}")
        ))
        assert files == []
        assert errors, "an unreadable directory must be REPORTED"
        assert "denied" in errors[0].lower()


class TestDirectoryIdentityNeverOverclaims:
    """Wave B1: "Do not infer company identity from a folder name alone."

    CLAUDE.md records a measured case where confusing company with plant
    would have dropped ~90% of valid rows, so a convention must never be
    promoted to a fact.
    """

    def test_a_conventional_directory_yields_inferred_not_verified(
        self,
    ) -> None:
        ident = identify_directory("FBL1N_6400")
        assert ident.t_code == "FBL1N"
        assert ident.company_code == "6400"
        assert ident.company_verification is Verification.INFERRED
        assert ident.t_code_verification is Verification.INFERRED
        assert "corroborated" in ident.note

    @pytest.mark.parametrize("directory", ["QM03_NCR", "QM03_DR509"])
    def test_a_non_numeric_suffix_yields_no_company(
        self, directory: str
    ) -> None:
        """MEASURED: these two directories really exist.

        A naive `split('_')[1]` would invent company codes `NCR` and
        `DR509`.
        """
        ident = identify_directory(directory)
        assert ident.t_code == "QM03"
        assert ident.company_code is None
        assert ident.company_verification is Verification.UNKNOWN

    def test_two_candidate_companies_yield_none(self) -> None:
        """MEASURED: `ZLO04_9004_9009_Export` really exists."""
        ident = identify_directory("ZLO04_9004_9009_Export")
        assert ident.t_code == "ZLO04"
        assert ident.company_code is None
        assert "2 candidate company codes" in ident.note

    def test_the_dataset_key_falls_back_to_the_directory(self) -> None:
        """So a dataset count never merges two directories that share a
        T-Code prefix but have no verified company."""
        assert identify_directory("QM03_NCR").logical_dataset == "QM03_NCR"
        assert (
            identify_directory("FBL1N_6400").logical_dataset == "FBL1N@6400"
        )

    def test_t_codes_and_datasets_are_counted_separately(self) -> None:
        """MEASURED on the real archive: 26 T-Codes, 37 datasets, with 10
        T-Codes spanning two companies each."""
        datasets = {
            identify_directory(d).logical_dataset
            for d in ("FBL1N_6400", "FBL1N_1885", "KE5Z_6400", "KE5Z_1885")
        }
        t_codes = {
            identify_directory(d).t_code
            for d in ("FBL1N_6400", "FBL1N_1885", "KE5Z_6400", "KE5Z_1885")
        }
        assert len(datasets) == 4
        assert len(t_codes) == 2


class TestTheScanIsReadOnlyAndComplete:
    def test_every_file_is_inventoried(
        self, archive: Path, store: InventoryStore
    ) -> None:
        prog = scan(archive, store)
        on_disk = sum(1 for _ in archive.rglob("*") if _.is_file())
        assert prog.files == on_disk
        assert store.totals()["files"] == on_disk

    def test_the_scan_does_not_modify_the_archive(
        self, archive: Path, store: InventoryStore
    ) -> None:
        """The property that matters most. Compared by content and
        mtime, because a read that updated an access time would still be
        acceptable but a changed mtime or byte would not."""
        before = {
            str(p.relative_to(archive)): (p.stat().st_mtime, p.read_bytes())
            for p in archive.rglob("*") if p.is_file()
        }
        scan(archive, store)
        after = {
            str(p.relative_to(archive)): (p.stat().st_mtime, p.read_bytes())
            for p in archive.rglob("*") if p.is_file()
        }
        assert before == after
        assert set(before) == set(after), "the scan created or removed a file"

    def test_sizes_and_totals_are_recorded(
        self, archive: Path, store: InventoryStore
    ) -> None:
        scan(archive, store)
        expected = sum(
            p.stat().st_size for p in archive.rglob("*") if p.is_file()
        )
        assert store.totals()["bytes"] == expected

    def test_classification_is_applied_during_the_scan(
        self, archive: Path, store: InventoryStore
    ) -> None:
        scan(archive, store)
        counts = store.counts_by("file_class")
        assert counts.get(FileClass.COLUMN_DEFINITIONS.value) == 1
        assert counts.get(FileClass.ATTACHMENT_MAPPING.value) == 1
        assert counts.get(FileClass.PHYSICAL_ATTACHMENT.value) == 1
        # Both deliverable trees are candidate transaction data.
        assert counts.get(FileClass.TRANSACTION_DATA.value) == 2

    def test_no_file_content_is_read_during_the_scan(
        self, archive: Path, store: InventoryStore, monkeypatch
    ) -> None:
        """What makes a 312 GB walk take 84 seconds.

        Any `open()` of an archive file during a scan would be a
        regression worth catching: it turns a metadata walk into a read
        of 312 GB.
        """
        opened: list[str] = []
        real_open = Path.open

        def spy(self, *a, **k):  # type: ignore[no-untyped-def]
            if str(self).startswith(str(archive)):
                opened.append(str(self))
            return real_open(self, *a, **k)

        monkeypatch.setattr(Path, "open", spy)
        scan(archive, store)
        assert opened == [], f"the scan read file content: {opened}"


class TestTheStoreIsDurableAndResumable:
    def test_a_rescan_does_not_duplicate_rows(
        self, archive: Path, store: InventoryStore
    ) -> None:
        scan(archive, store)
        first = store.totals()["files"]
        scan(archive, store)
        assert store.totals()["files"] == first

    def test_a_rescan_never_downgrades_a_recorded_hash(
        self, archive: Path, store: InventoryStore
    ) -> None:
        """The subtle one.

        A cheap metadata re-walk carries no hash. If the upsert wrote
        NULL over an existing sha256, re-running the fast scan would
        destroy integrity evidence - turning a safe operation into a
        silent loss.
        """
        scan(archive, store)
        verify(archive, store)
        hashed_before = store.integrity_coverage()["files_hashed"]
        assert hashed_before > 0

        scan(archive, store)          # metadata only, no hashes
        assert store.integrity_coverage()["files_hashed"] == hashed_before

    def test_a_checkpoint_survives_reopening_the_store(
        self, archive: Path, tmp_path: Path
    ) -> None:
        path = tmp_path / "meta" / "ck.sqlite"
        s1 = InventoryStore(path)
        scan(archive, s1)
        s1.set_checkpoint("probe", {"n": 7})
        s1.close()

        s2 = InventoryStore(path)
        assert s2.get_checkpoint("probe") == {"n": 7}
        assert s2.totals()["files"] > 0
        s2.close()

    def test_a_missing_file_is_marked_not_forgotten(
        self, archive: Path, store: InventoryStore
    ) -> None:
        scan(archive, store)
        target = archive / "QM03_NCR" / "ncr.csv"
        target.unlink()
        scan(archive, store)
        marked = store.mark_missing(
            int(store.latest_run()["run_id"])
        )
        assert marked >= 1
        assert store.counts_by("integrity_status").get("missing", 0) >= 1

    def test_an_unaggregatable_column_is_refused(
        self, store: InventoryStore
    ) -> None:
        with pytest.raises(ValueError, match="not aggregatable"):
            store.counts_by("relative_path; DROP TABLE file_record")


class TestIntegrityVerification:
    def test_a_hash_matches_hashlib(self, archive: Path) -> None:
        import hashlib

        target = archive / "FBL1N_6400" / "FBL1N_6400_2009_2024.csv"
        digest, read = hash_file(target)
        assert digest == hashlib.sha256(target.read_bytes()).hexdigest()
        assert read == target.stat().st_size

    def test_a_large_file_is_streamed_not_loaded(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Bounded memory, proven by the read SIZE rather than by
        measuring memory (which is flaky across machines)."""
        import hashlib

        big = tmp_path / "big.bin"
        payload = b"x" * (5 * 1024 * 1024)
        big.write_bytes(payload)

        # Count the reads: 5 MiB at 64 KiB must take ~80 of them, which
        # is only true if the file is streamed. Loading it whole would be
        # one read of 5 MiB.
        #
        # `io.BufferedReader` is a C type and cannot be patched, so the
        # wrapper goes around `Path.open` instead - which is also closer
        # to what the production code actually calls.
        reads: list[int] = []
        real_open = Path.open

        class CountingHandle:
            def __init__(self, handle) -> None:
                self._h = handle

            def read(self, n: int = -1) -> bytes:
                data = self._h.read(n)
                reads.append(len(data))
                return data

            def __enter__(self):
                return self

            def __exit__(self, *exc) -> bool:
                self._h.close()
                return False

        def counting_open(self, *a, **k):  # type: ignore[no-untyped-def]
            return CountingHandle(real_open(self, *a, **k))

        monkeypatch.setattr(Path, "open", counting_open)
        digest, read = hash_file(big, chunk_bytes=64 * 1024)
        monkeypatch.undo()

        assert read == len(payload)
        assert digest == hashlib.sha256(payload).hexdigest()
        non_empty = [n for n in reads if n]
        assert len(non_empty) >= 80, (
            f"5 MiB at 64 KiB should take ~80 reads, took {len(non_empty)}: "
            "the file was not streamed"
        )
        assert max(non_empty) <= 64 * 1024, (
            f"a single read returned {max(non_empty)} bytes, exceeding the "
            "chunk size - memory is not bounded"
        )

    def test_an_unhashed_file_is_not_integrity_verified(
        self, archive: Path, store: InventoryStore
    ) -> None:
        """Wave B3: "Do not silently mark an unhashed file as integrity
        verified." Size and mtime are hints, not proof."""
        scan(archive, store)
        rec = build_record(
            archive / "FBL1N_6400" / "columns.tsv",
            (archive / "FBL1N_6400" / "columns.tsv").stat(),
            archive,
        )
        assert rec.integrity_status is IntegrityStatus.CATALOGUED
        assert not rec.is_integrity_verified
        assert rec.verification_method == "size_and_mtime_only"

    def test_hashing_marks_files_verified(
        self, archive: Path, store: InventoryStore
    ) -> None:
        scan(archive, store)
        prog = verify(archive, store)
        assert prog.files_hashed > 0
        cov = store.integrity_coverage()
        assert cov["files_hashed"] == prog.files_hashed
        assert cov["bytes_hashed"] == prog.bytes_hashed

    def test_resume_never_rehashes(
        self, archive: Path, store: InventoryStore
    ) -> None:
        scan(archive, store)
        first = verify(archive, store, max_files=2)
        second = verify(archive, store, max_files=2)
        total = store.integrity_coverage()["files_hashed"]
        assert first.files_hashed == 2
        assert total == first.files_hashed + second.files_hashed

    def test_cancellation_stops_between_files(
        self, archive: Path, store: InventoryStore
    ) -> None:
        scan(archive, store)
        calls = {"n": 0}

        def cancel() -> bool:
            calls["n"] += 1
            return calls["n"] > 2

        prog = verify(archive, store, cancel=cancel)
        assert prog.files_hashed <= 2

    def test_a_file_changed_during_hashing_is_not_verified(
        self, archive: Path, store: InventoryStore, monkeypatch
    ) -> None:
        """Wave B3 names this case explicitly.

        A hash of content that has since changed describes nothing, so
        recording it as verified would be worse than not hashing: it
        would be a false integrity claim.
        """
        scan(archive, store)
        target = archive / "FBL1N_6400" / "FBL1N_6400_2009_2024.csv"

        import app.inventory.integrity as integ

        real_hash = integ.hash_file

        def hash_then_change(path, **kw):  # type: ignore[no-untyped-def]
            result = real_hash(path, **kw)
            if path == target:
                target.write_text("a,b\n1,2\n3,4\n", encoding="utf-8")
                os.utime(target, (0, 0))
            return result

        monkeypatch.setattr(integ, "hash_file", hash_then_change)
        prog = verify(archive, store)
        assert prog.changed_during_scan >= 1

        counts = store.counts_by("integrity_status")
        assert counts.get("changed_during_scan", 0) >= 1

    def test_an_unreadable_file_is_recorded_as_unreadable(
        self, archive: Path, store: InventoryStore, monkeypatch
    ) -> None:
        scan(archive, store)
        import app.inventory.integrity as integ

        def boom(path, **kw):  # type: ignore[no-untyped-def]
            raise PermissionError(13, "Access is denied")

        monkeypatch.setattr(integ, "hash_file", boom)
        prog = verify(archive, store)
        assert prog.unreadable > 0
        assert prog.files_hashed == 0
        assert store.counts_by("integrity_status").get("unreadable", 0) > 0

    def test_a_vanished_file_is_recorded_as_missing(
        self, archive: Path, store: InventoryStore
    ) -> None:
        scan(archive, store)
        (archive / "QM03_NCR" / "ncr.csv").unlink()
        prog = verify(archive, store)
        assert prog.missing >= 1

    def test_duplicate_content_is_detected_by_hash(
        self, archive: Path, store: InventoryStore
    ) -> None:
        """MEASURED motivation: the archive holds
        `FBL1N_6400_2009-07-01_2024-03-31` as BOTH .csv and .xlsx, and
        KE5Z FY2017 in two deliverable trees. File-level duplication has
        to be visible before Wave B4 can choose."""
        twin = archive / "FBL1N_6400" / "copy_of_extract.csv"
        twin.write_text("a,b\n1,2\n", encoding="utf-8")
        scan(archive, store)
        verify(archive, store)
        groups = store.duplicate_content_groups()
        assert groups, "identical content must be grouped by hash"
        assert any(n >= 2 for _sha, n, _b in groups)


class TestTheBaselineLimitationIsStated:
    """Wave B3 requires this explicitly, and requires it stated - so it
    is asserted rather than trusted to a document."""

    def test_the_limitation_text_is_unambiguous(self) -> None:
        assert "CANNOT prove" in BASELINE_LIMITATION
        assert "before this run" in BASELINE_LIMITATION

    def test_the_coverage_report_carries_it(
        self, archive: Path, store: InventoryStore
    ) -> None:
        scan(archive, store)
        verify(archive, store)
        report = coverage_report(store)
        assert report["baseline_limitation"] == BASELINE_LIMITATION
        assert "unmodified before this baseline" in report["does_not_prove"]
        assert report["baseline_generated_utc"]


class TestWorkerLimits:
    def test_the_default_is_one_worker(self) -> None:
        """Disk-bound work: parallel readers turn a sequential scan into
        random I/O. A default of cpu_count() would be a guess."""
        assert available_workers() == 1

    def test_a_request_is_honoured_within_a_ceiling(self) -> None:
        assert available_workers(2) == 2
        assert available_workers(10_000) <= (os.cpu_count() or 1) * 2

    def test_zero_workers_is_refused(self) -> None:
        with pytest.raises(ValueError, match="at least 1"):
            available_workers(0)
