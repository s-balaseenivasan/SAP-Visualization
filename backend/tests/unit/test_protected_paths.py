"""Protected source and extraction-tool paths (owner decision §1/§16).

These tests exist because a `.gitignore` entry prevents a COMMIT, not a
WRITE. The emphasis is on the refusals and on the two bypasses a naive
implementation would have: string-prefix matching and case.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from app.inventory.protected_paths import (
    PROTECTED_DIRECTORIES,
    SOURCE_DIRECTORIES,
    TOOL_DIRECTORIES,
    ProtectedPathError,
    Protection,
    assert_no_tool_dependency,
    assert_readable,
    assert_writable,
    classify,
    is_protected,
    is_secret_config,
    is_tool_path,
    protected_root,
    workspace_root,
)


class TestTheDirectoryNamesMatchTheFilesystem:
    """§1: "Verify the actual directory names before updating project
    configuration."

    A name invented from the owner's message would protect nothing. This
    test fails if a directory is renamed or if the list drifts.
    """

    def test_all_four_tool_directories_exist(self) -> None:
        root = workspace_root()
        missing = [d for d in TOOL_DIRECTORIES if not (root / d).is_dir()]
        assert not missing, f"not on disk: {missing}"

    def test_all_source_directories_exist(self) -> None:
        root = workspace_root()
        missing = [d for d in SOURCE_DIRECTORIES if not (root / d).is_dir()]
        assert not missing, f"not on disk: {missing}"

    def test_the_main_2_suffix_is_not_a_typo(self) -> None:
        """`SAP-ECC-Integration-main-2` really carries `-main-2`, unlike
        its siblings' bare `-3`/`-4`. Asserted because it looks wrong."""
        assert "SAP-ECC-Integration-main-2" in TOOL_DIRECTORIES
        assert (workspace_root() / "SAP-ECC-Integration-main-2").is_dir()

    def test_every_protected_directory_is_listed_once(self) -> None:
        assert len(PROTECTED_DIRECTORIES) == len(set(PROTECTED_DIRECTORIES))
        assert len(PROTECTED_DIRECTORIES) == 7

    def test_no_tool_directory_is_discovered_dynamically(self) -> None:
        """The list is explicit, so adding a fifth copy to the workspace
        does NOT silently extend protection - it fails this test instead,
        which is the signal to make a deliberate decision."""
        root = workspace_root()
        on_disk = {
            p.name for p in root.iterdir()
            if p.is_dir() and p.name.startswith("SAP-ECC-Integration")
        }
        assert on_disk == set(TOOL_DIRECTORIES), (
            "the workspace's SAP-ECC-Integration* directories no longer "
            f"match the protected list: on disk {sorted(on_disk)}, "
            f"listed {sorted(TOOL_DIRECTORIES)}"
        )


class TestWritesAreAlwaysRefused:
    @pytest.mark.parametrize("path", [
        "Data/FBL1N_6400/x.csv",
        "Templates/GEP - MB51.XLSX",
        "UI Refer/screen.png",
        "SAP-ECC-Integration/backend/app/worker.py",
        "SAP-ECC-Integration-main-2/README.md",
        "SAP-ECC-Integration-3/tools/me2k_export/fbl1n_lib.ps1",
        "SAP-ECC-Integration-4/backend/app/sap/export_parser.py",
    ])
    def test_a_protected_path_cannot_be_written(self, path: str) -> None:
        with pytest.raises(ProtectedPathError):
            assert_writable(path)

    def test_the_refusal_is_a_permission_error(self) -> None:
        """Callers already handling OS permission failures behave
        correctly without knowing this type."""
        with pytest.raises(PermissionError):
            assert_writable("Data/x.csv")

    def test_a_source_refusal_says_where_to_write_instead(self) -> None:
        with pytest.raises(ProtectedPathError, match="read-only"):
            assert_writable("Data/x.csv")

    def test_a_tool_refusal_cites_the_owner_decision(self) -> None:
        with pytest.raises(ProtectedPathError, match=r"\u00a71|owner"):
            assert_writable("SAP-ECC-Integration-3/x.ps1")

    def test_an_unprotected_path_is_writable(self) -> None:
        assert_writable("backend/app/inventory/store.py")
        assert_writable("docs/reports/x.md")

    def test_there_is_no_override_parameter(self) -> None:
        """Deliberate: nothing legitimate writes into these trees, so a
        flag would only be a way to defeat the control."""
        import inspect

        sig = inspect.signature(assert_writable)
        assert list(sig.parameters) == ["path"]


class TestSegmentMatchingNotStringPrefix:
    """The bypass a naive `startswith` implementation would have."""

    @pytest.mark.parametrize("path", [
        "DataWarehouse/x.csv",
        "Data_old/x.csv",
        "Databricks/notebook.py",
        "SAP-ECC-Integration-5/new.ps1",
        "TemplatesBackup/x.xlsx",
    ])
    def test_a_similar_name_is_not_protected(self, path: str) -> None:
        assert not is_protected(path), path
        assert_writable(path)

    @pytest.mark.parametrize("path", [
        "c:/Users/x/Desktop/SAP Visualization/Data/f.csv",
        "../../Data/f.csv",
        "some/nested/Data/f.csv",
    ])
    def test_a_protected_segment_matches_at_any_depth(
        self, path: str
    ) -> None:
        assert is_protected(path), path

    def test_backslash_paths_are_normalised(self) -> None:
        r"""Windows is the platform here, so `Data\x.csv` must match."""
        assert is_protected(r"Data\FBL1N_6400\x.csv")
        with pytest.raises(ProtectedPathError):
            assert_writable(r"SAP-ECC-Integration-3\tools\x.ps1")

    @pytest.mark.parametrize("path", [
        "data/x.csv", "DATA/x.csv", "templates/x.xlsx",
        "sap-ecc-integration-3/x.ps1", "SAP-ECC-INTEGRATION/x.py",
    ])
    def test_case_cannot_bypass_protection(self, path: str) -> None:
        """On Windows `data/` and `Data/` are the SAME directory. A
        case-sensitive check would be bypassable by typing a different
        case."""
        assert is_protected(path), path
        with pytest.raises(ProtectedPathError):
            assert_writable(path)

    def test_the_root_reported_is_the_canonical_spelling(self) -> None:
        assert protected_root("data/x.csv") == "Data"
        assert protected_root("SAP-ECC-INTEGRATION-3/x") == (
            "SAP-ECC-Integration-3"
        )


class TestReadsArePermittedExceptSecrets:
    """The tool copies exist to be read - that is how the KE5Z parser
    defect was traced. Only `.env` is withheld."""

    @pytest.mark.parametrize("path", [
        "SAP-ECC-Integration-3/tools/me2k_export/fbl1n_lib.ps1",
        "SAP-ECC-Integration/backend/app/sap/export_parser.py",
        "Data/FBL1N_6400/FBL1N_6400_2009-07-01_2024-03-31.csv",
    ])
    def test_technical_references_are_readable(self, path: str) -> None:
        assert_readable(path)

    @pytest.mark.parametrize("path", [
        "SAP-ECC-Integration/backend/.env",
        "SAP-ECC-Integration-3/backend/.env",
        "SAP-ECC-Integration-4/backend/.env.local",
    ])
    def test_secret_config_is_refused_even_for_reading(
        self, path: str
    ) -> None:
        assert is_secret_config(path), path
        with pytest.raises(ProtectedPathError, match="separately authorized"):
            assert_readable(path)

    def test_the_refusal_names_the_missing_authorization(self) -> None:
        """Not a pretence that the file is absent: the message says what
        would be needed, so the boundary is auditable."""
        with pytest.raises(ProtectedPathError) as exc:
            assert_readable("SAP-ECC-Integration/backend/.env")
        assert exc.value.protection is Protection.SECRET_CONFIG
        assert "authorized" in str(exc.value)

    def test_a_dotenv_outside_a_tool_copy_is_not_covered_here(self) -> None:
        """This module guards the TOOL copies. The project's own secrets
        are handled by its configuration layer, not by this list."""
        assert not is_secret_config("backend/.env")


class TestRuntimeIndependence:
    """§1: "The historical visualization application must remain
    independent of them at runtime.\""""

    def test_a_tool_path_is_detected(self) -> None:
        assert is_tool_path("SAP-ECC-Integration-3/tools/x.ps1")
        assert not is_tool_path("Data/x.csv")

    def test_a_clean_path_set_passes(self) -> None:
        assert_no_tool_dependency([
            "backend/app/api/main.py", "Data/FBL1N_6400/x.csv",
        ])

    def test_a_tool_path_in_the_runtime_set_is_refused(self) -> None:
        with pytest.raises(ProtectedPathError, match="runtime"):
            assert_no_tool_dependency([
                "backend/app/api/main.py",
                "SAP-ECC-Integration-3/tools/me2k_export/me2k_lib.ps1",
            ])

    def test_no_shipped_module_references_a_tool_directory_in_code(
        self,
    ) -> None:
        """Scan application source for a tool directory in EXECUTABLE code.

        Citing a tool copy in a docstring is legitimate and valuable -
        `app/etl/ke5z_sources.py` records where the KE5Z parser defect's
        root cause was found, and that provenance should stay. A hardcoded
        path or an import is what must never ship.

        So the check parses each module and inspects string LITERALS in
        code, ignoring docstrings and comments. Comparing raw text would
        force the removal of exactly the documentation this project needs.
        """
        import ast

        app_dir = Path(__file__).resolve().parents[2] / "app"
        # Two modules name these directories as DATA, by design:
        #   protected_paths.py  - the protected list itself
        #   tool_provenance.py  - MEASURED_COPIES, which owner decision
        #                         §2 requires to record each copy's
        #                         identity and parser capabilities
        # Neither opens a path inside them; see
        # `test_the_exempt_modules_never_open_a_tool_path`, which proves
        # this exemption is not a blanket hole.
        naming_is_their_job = {"protected_paths.py", "tool_provenance.py"}
        offenders: list[str] = []
        for py in app_dir.rglob("*.py"):
            if py.name in naming_is_their_job:
                continue
            text = py.read_text(encoding="utf-8", errors="replace")
            if not any(t in text for t in TOOL_DIRECTORIES):
                continue
            tree = ast.parse(text, filename=str(py))
            docstrings = {
                node.body[0].value
                for node in ast.walk(tree)
                if isinstance(
                    node,
                    ast.Module | ast.ClassDef
                    | ast.FunctionDef | ast.AsyncFunctionDef,
                )
                and node.body
                and isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
                and isinstance(node.body[0].value.value, str)
            }
            for node in ast.walk(tree):
                if not isinstance(node, ast.Constant):
                    continue
                if not isinstance(node.value, str) or node in docstrings:
                    continue
                for tool in TOOL_DIRECTORIES:
                    if tool in node.value:
                        offenders.append(
                            f"{py.name}:{node.lineno}: {tool}"
                        )
            for node in ast.walk(tree):
                if isinstance(node, ast.Import | ast.ImportFrom):
                    mod = getattr(node, "module", "") or ""
                    names = " ".join(a.name for a in node.names)
                    for tool in TOOL_DIRECTORIES:
                        key = tool.lower().replace("-", "_")
                        if key in mod.lower() or key in names.lower():
                            offenders.append(
                                f"{py.name}:{node.lineno}: imports {tool}"
                            )
        assert not offenders, (
            "application CODE references an extraction-tool directory "
            f"(docstrings are allowed): {offenders}"
        )

    def test_the_code_scan_would_catch_a_real_hardcoded_path(self) -> None:
        """Proves the scan above is not vacuous.

        The previous version of this test flagged a docstring citation in
        `ke5z_sources.py`. Relaxing it to ignore docstrings risks ignoring
        everything, so this asserts the relaxed form still catches a
        literal in executable code.
        """
        import ast

        sample = (
            '"""A docstring naming SAP-ECC-Integration-3 is fine."""\n'
            'TOOL = "SAP-ECC-Integration-3/tools/x.ps1"\n'
        )
        tree = ast.parse(sample)
        doc = ast.get_docstring(tree)
        assert doc is not None and "SAP-ECC-Integration-3" in doc

        found = [
            n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant)
            and isinstance(n.value, str)
            and n.value != doc
            and any(t in n.value for t in TOOL_DIRECTORIES)
        ]
        assert found == ["SAP-ECC-Integration-3/tools/x.ps1"]


class TestClassification:
    def test_each_kind_is_reported(self) -> None:
        assert classify("Data/x.csv") is Protection.SOURCE_ARCHIVE
        assert classify("SAP-ECC-Integration/x.py") is (
            Protection.EXTRACTION_TOOL
        )
        assert classify("SAP-ECC-Integration/backend/.env") is (
            Protection.SECRET_CONFIG
        )
        assert classify("backend/app/x.py") is None

    def test_secret_outranks_tool(self) -> None:
        """A `.env` is inside a tool copy, so both could apply. The
        narrower, stricter classification must win, or reads of secrets
        would be permitted."""
        assert classify("SAP-ECC-Integration-4/backend/.env") is (
            Protection.SECRET_CONFIG
        )


class TestWorkspaceRootResolution:
    def test_it_finds_the_directory_holding_the_source_trees(self) -> None:
        root = workspace_root()
        assert (root / "Data").is_dir()
        assert (root / "backend").is_dir()

    def test_it_does_not_hardcode_a_depth(self) -> None:
        """Resolved by walking up until a protected source directory is
        found, so moving this module does not break it."""
        from app.inventory import protected_paths

        a = workspace_root()
        b = workspace_root(Path(protected_paths.__file__))
        assert a == b

    def test_it_raises_rather_than_guessing_when_absent(
        self, tmp_path: Path
    ) -> None:
        with pytest.raises(FileNotFoundError, match="no workspace root"):
            workspace_root(tmp_path / "nowhere" / "deep")

    def test_the_exempt_modules_never_open_a_tool_path(self) -> None:
        """Proves the exemption above is narrow.

        `protected_paths.py` and `tool_provenance.py` are allowed to NAME
        the tool directories, because recording them is their purpose.
        They must still never OPEN one - no `open`, `Path(...)`, `read_*`
        or `rglob` applied to a literal containing a tool directory. An
        exemption nobody checks is just a hole.
        """
        import ast

        app_dir = Path(__file__).resolve().parents[2] / "app"
        io_calls = {
            "open", "read_text", "read_bytes", "iterdir", "rglob",
            "glob", "scandir", "walk", "listdir", "write_text",
            "write_bytes", "unlink", "mkdir", "rename", "replace",
        }
        offenders: list[str] = []
        for name in ("protected_paths.py", "tool_provenance.py"):
            path = next(app_dir.rglob(name))
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                fn = node.func
                called = (
                    fn.attr if isinstance(fn, ast.Attribute)
                    else getattr(fn, "id", "")
                )
                if called not in io_calls:
                    continue
                for arg in ast.walk(node):
                    if (
                        isinstance(arg, ast.Constant)
                        and isinstance(arg.value, str)
                        and any(t in arg.value for t in TOOL_DIRECTORIES)
                    ):
                        offenders.append(
                            f"{name}:{node.lineno}: {called}("
                            f"{arg.value[:40]!r})"
                        )
        assert not offenders, (
            "an exempt module performs file I/O on a literal tool path: "
            f"{offenders}"
        )

    def test_provenance_records_the_directories_as_data(self) -> None:
        """The reason the exemption exists: §2 requires each copy's
        identity to be recorded, so the names must appear as data."""
        from app.inventory.tool_provenance import MEASURED_COPIES

        recorded = {c.directory for c in MEASURED_COPIES}
        assert recorded == set(TOOL_DIRECTORIES)
