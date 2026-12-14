"""The missing-frontend-build scenario (owner decision 2026-12-05 §4).

WHY THESE TESTS EXIST
---------------------
`main.py` used to serve `frontend/dist` if a build existed and the pre-React
vanilla tree `frontend/src` otherwise. That fallback reads as resilience and
behaves as concealment: during the React migration the server quietly served
the OLD application through a full round of verification, and nothing
reported that the build being asked for was absent. "The new build is
serving" and "the new build is missing and you are looking at the old one"
were indistinguishable from outside.

The vanilla tree is now deleted (ADR-050 Part F) and the fallback with it.
These tests pin the replacement behaviour so it cannot quietly return:

* a missing build is DETECTABLE - readiness FAILs and the reason is named;
* liveness stays PASS - the process is healthy and must not be restarted
  over a build artefact;
* API-only deployment is EXPLICIT - expressed by an environment variable,
  never by a probe that silently defaults to absent.

Both directions are asserted. A test that only checks the healthy case would
pass against a build of the application that had no check at all.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from app.core.health import Status, frontend_build_probe, liveness, readiness

pytestmark = pytest.mark.api


class _Settings:
    """The one attribute `readiness` reads."""

    class _Env:
        value = "local"

        @property
        def is_production_like(self) -> bool:
            return False

    environment = _Env()


class TestTheFrontendBuildProbe:
    def test_a_present_build_passes(self, tmp_path: Path) -> None:
        (tmp_path / "index.html").write_text("<!DOCTYPE html>", encoding="utf-8")
        status, detail = frontend_build_probe(tmp_path)()
        assert status is Status.PASS
        assert detail == "build present"

    def test_a_missing_directory_fails(self, tmp_path: Path) -> None:
        status, detail = frontend_build_probe(tmp_path / "nope")()
        assert status is Status.FAIL
        assert detail == "build missing"

    def test_an_EMPTY_build_directory_fails(self, tmp_path: Path) -> None:
        """The case a directory check would miss.

        A cleaned or interrupted build leaves `dist/` existing and empty.
        `is_dir()` is True, so the old guard would have mounted it and
        served 404s from a mount that looked configured. The probe checks
        the ENTRY POINT, so this is a distinct, named failure.
        """
        status, detail = frontend_build_probe(tmp_path)()
        assert status is Status.FAIL
        assert detail == "build directory present but empty"

    def test_a_directory_without_index_but_with_assets_still_fails(
        self, tmp_path: Path
    ) -> None:
        """Assets alone are not an application."""
        (tmp_path / "assets").mkdir()
        (tmp_path / "assets" / "index-abc.js").write_text("//", encoding="utf-8")
        status, _ = frontend_build_probe(tmp_path)()
        assert status is Status.FAIL


class TestReadinessCompositionp:
    def test_readiness_FAILS_when_the_build_is_missing(
        self, tmp_path: Path
    ) -> None:
        report = readiness(
            _Settings(), frontend_probe=frontend_build_probe(tmp_path / "nope")
        )
        assert report.status is Status.FAIL
        named = {c.name for c in report.checks}
        assert "frontend_build" in named, (
            "the failing check must be NAMED, or an operator sees a red "
            "readiness probe with no way to tell what is wrong"
        )

    def test_readiness_PASSES_when_the_build_is_present(
        self, tmp_path: Path
    ) -> None:
        """The other direction: the check must be able to succeed.

        Without this, a probe hard-wired to FAIL would satisfy the test
        above and break every deployment.
        """
        (tmp_path / "index.html").write_text("<!DOCTYPE html>", encoding="utf-8")
        report = readiness(
            _Settings(), frontend_probe=frontend_build_probe(tmp_path)
        )
        assert report.status is Status.PASS

    def test_an_api_only_deployment_omits_the_check_entirely(self) -> None:
        """API-only is expressed by passing no probe - and is reported as
        such by the check simply being ABSENT, not by a fabricated pass."""
        report = readiness(_Settings(), frontend_probe=None)
        assert report.status is Status.PASS
        assert "frontend_build" not in {c.name for c in report.checks}

    def test_liveness_is_unaffected_by_a_missing_build(self) -> None:
        """Liveness must never depend on a build artefact.

        An orchestrator restarts a pod that fails liveness. Restarting a
        process because a static file is absent cannot produce that file,
        so the pod would crash-loop over a condition a restart cannot fix.
        """
        assert liveness().status is Status.PASS


class TestTheApiOnlySwitch:
    def test_the_switch_is_opt_in_and_defaults_to_full_stack(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from app.api import main

        monkeypatch.delenv("API_ONLY_DEPLOYMENT", raising=False)
        assert main._api_only_deployment() is False

    @pytest.mark.parametrize("value", ["1", "true", "TRUE", "yes", "on"])
    def test_recognised_truthy_values(
        self, monkeypatch: pytest.MonkeyPatch, value: str
    ) -> None:
        from app.api import main

        monkeypatch.setenv("API_ONLY_DEPLOYMENT", value)
        assert main._api_only_deployment() is True

    @pytest.mark.parametrize("value", ["", "0", "false", "no", "maybe"])
    def test_anything_else_means_full_stack(
        self, monkeypatch: pytest.MonkeyPatch, value: str
    ) -> None:
        """Fail CLOSED. An unrecognised value must not disable the check -
        that would turn a typo into a silently unverified deployment."""
        from app.api import main

        monkeypatch.setenv("API_ONLY_DEPLOYMENT", value)
        assert main._api_only_deployment() is False


class TestTheFallbackCannotReturn:
    def test_main_defines_no_legacy_frontend_path(self) -> None:
        """Pinned as SOURCE text, deliberately.

        A behavioural test cannot catch the reintroduction of a fallback
        that only triggers when a build is absent - the suite runs with a
        build present. This asserts the mechanism is gone.
        """
        from app.api import main

        source = Path(main.__file__).read_text(encoding="utf-8")
        assert "_FRONTEND_LEGACY" not in source
        # The only permitted mention of the deleted tree is the comment
        # explaining why the fallback was removed.
        code_lines = [
            line for line in source.splitlines()
            if "frontend/src" in line and not line.lstrip().startswith("#")
        ]
        assert code_lines == [], f"live reference to the deleted tree: {code_lines}"

    def test_frontend_dir_is_unconditionally_the_build_directory(self) -> None:
        from app.api import main

        assert main.FRONTEND_DIR.name == "dist"
