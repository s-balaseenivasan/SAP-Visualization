"""The attachment popup's contract, pinned where a backend test can see it.

OWNER REQUEST 2026-12-07: "first show popup if user i waant full screen
then that option show it" - an attachment opens in a MODAL, and full
screen is an option the user chooses, never the default. Before this the
row detail drew a plain `target="_blank"` link, so the file left the
application and the user lost their place in the grid.

⚠ WHY A TEXT-READING TEST. The frontend has no unit-test runner, and
this project has recorded twice that a React defect passes `tsc`, the
production build and the entire backend suite ("unit tests miss UI
surface leaks"). Reading the file as text is deliberately crude; the
alternative is no check in the pytest gate at all. A behavioural check
belongs in Playwright and needs a working database, which `historical_data`
is not at the time of writing (its tablespace was on a USB stick that
detached).

THE DEFECT THIS GUARDS IS NOT "the popup disappears". It is the
**single-source-of-truth** one: the UI deciding for itself which file
types are previewable. Measured over the 8,805-file store on 2026-12-07,
only **3,227** are displayable by a browser (.pdf 3,055, images 172);
**5,578** are not, and `.msg` alone is **4,290**. If the UI kept its own
extension list it would drift from `serving.INLINE_MEDIA_TYPES`, and the
screen would offer a preview the route answers as a download.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

_FRONTEND = Path(__file__).resolve().parents[2] / ".." / "frontend" / "src"
_VIEWER = _FRONTEND / "components" / "AttachmentViewer.tsx"
_ROW_DETAIL = _FRONTEND / "components" / "RowDetail.tsx"
_TYPES = _FRONTEND / "api" / "types.ts"
_APP_CSS = _FRONTEND / "styles" / "app.css"


def _source(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _strip_comments(text: str) -> str:
    """Code only - a comment explaining the popup mentions every term."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"^\s*//.*$", "", text, flags=re.M)


class TestTheFilesThisSuiteReadsExist:
    @pytest.mark.parametrize(
        "path", [_VIEWER, _ROW_DETAIL, _TYPES, _APP_CSS]
    )
    def test_the_file_is_where_this_test_expects(self, path: Path) -> None:
        """Guard: a moved file makes every check below vacuous."""
        assert path.is_file(), f"not found: {path}"

    def test_the_comment_stripper_leaves_code_behind(self) -> None:
        for path in (_VIEWER, _ROW_DETAIL):
            code = _strip_comments(_source(path))
            assert "return" in code, (
                f"stripping comments emptied {path.name}; this suite is blind"
            )


class TestItIsAPopupAndNotANewTab:
    def test_the_row_detail_no_longer_opens_a_new_tab(self) -> None:
        """The defect the owner reported, in one line.

        `target="_blank"` on the attachment link sent the file to a new
        browser tab: the user left the application, and a 403 or a
        FILE_002 rendered as the browser's own error page.
        """
        code = _strip_comments(_source(_ROW_DETAIL))
        assert 'target="_blank"' not in code, (
            "the row detail still opens an attachment in a new tab; the "
            "owner asked for a popup"
        )

    def test_the_open_control_shows_the_viewer(self) -> None:
        code = _strip_comments(_source(_ROW_DETAIL))
        assert "setViewing(file)" in code, (
            "the Open control no longer opens the popup"
        )
        assert "<AttachmentViewer" in code, (
            "RowDetail no longer renders the AttachmentViewer"
        )

    def test_nothing_is_shown_until_a_user_asks(self) -> None:
        """"FIRST show popup" means closed until clicked, so the initial
        state must be null rather than a file."""
        code = _strip_comments(_source(_ROW_DETAIL))
        assert re.search(
            r"useState<DocumentAttachmentFile \| null>\(null\)", code
        ), (
            "the viewer's state does not start as null, so a popup could "
            "open before the user clicks Open"
        )

    def test_it_is_a_native_dialog(self) -> None:
        """The browser owns focus trapping, Escape and page inertness.

        A hand-rolled overlay gets those wrong, which is why
        `SidePanel` and `.multi-dialog` both use `<dialog>`.
        """
        code = _strip_comments(_source(_VIEWER))
        assert "showModal()" in code, (
            "the viewer does not use showModal(), so focus is not trapped "
            "and Escape may not close it"
        )
        assert "<dialog" in code, "the viewer is not a native <dialog>"


class TestFullScreenIsOfferedAndNotForced:
    def test_full_screen_uses_the_real_fullscreen_api(self) -> None:
        """A maximised div still sits inside the browser chrome; the
        owner asked for full screen."""
        code = _strip_comments(_source(_VIEWER))
        assert "requestFullscreen()" in code, (
            "full screen is not the native Fullscreen API"
        )
        assert "exitFullscreen()" in code, "full screen cannot be exited"

    def test_it_is_not_entered_automatically(self) -> None:
        """"if user i waant full screen" - on request only."""
        code = _strip_comments(_source(_VIEWER))
        assert "useState(false)" in code, (
            "the full-screen flag does not start false"
        )
        # The request must sit behind a handler, never in an effect that
        # runs on open.
        assert re.search(r"onClick=\{toggleFull\}", code), (
            "requestFullscreen is not driven by a user click"
        )

    def test_the_button_is_hidden_when_the_browser_refuses(self) -> None:
        """A control that silently does nothing is worse than none."""
        code = _strip_comments(_source(_VIEWER))
        assert "fullscreenEnabled" in code, (
            "the full-screen button is offered without checking that the "
            "browser allows it"
        )

    def test_the_label_follows_the_browser_not_the_click(self) -> None:
        """Escape exits full screen with no click, so the label must come
        from the event or it goes stale."""
        code = _strip_comments(_source(_VIEWER))
        # ⚠ THE FIRST VERSION SURVIVED ITS MUTATION (2026-12-07): it
        # asserted that the string 'fullscreenchange' appeared SOMEWHERE,
        # and `removeEventListener('fullscreenchange', ...)` satisfied
        # that even with the ADD deleted. Both halves are now required,
        # named separately, so removing either fails.
        assert "addEventListener('fullscreenchange'" in code, (
            "the viewer does not ADD a fullscreenchange listener, so its "
            "button label goes stale when Escape exits full screen"
        )
        assert "removeEventListener('fullscreenchange'" in code, (
            "the fullscreenchange listener is never removed, so each "
            "mount leaks one"
        )
        assert "document.fullscreenElement !== null" in code, (
            "the full-screen flag is not read from the document, so it "
            "records what was requested rather than what happened"
        )


class TestPreviewabilityHasOneSourceOfTruth:
    """THE RULE WORTH FAILING ON."""

    def test_the_server_decides_what_is_previewable(self) -> None:
        from app.api.v1.retrieval_routes import _previewable
        from app.attachments.serving import INLINE_MEDIA_TYPES

        # Derived from the serving dict, not from a second list.
        assert _previewable("doc/file.pdf", "AVAILABLE") is True
        assert _previewable("doc/file.PDF", "AVAILABLE") is True
        assert _previewable("doc/mail.msg", "AVAILABLE") is False
        assert _previewable("doc/book.xlsx", "AVAILABLE") is False
        for suffix in INLINE_MEDIA_TYPES:
            assert _previewable(f"d/x{suffix}", "AVAILABLE") is True, (
                f"{suffix} is inline for the download route but not "
                f"previewable for the UI; the two have diverged"
            )

    def test_a_withheld_file_is_never_previewable(self) -> None:
        """`NOT_DELIVERED` has no bytes, and is withheld from the UI."""
        from app.api.v1.retrieval_routes import _previewable

        assert _previewable("doc/file.pdf", "NOT_DELIVERED") is False, (
            "a file SAP never delivered is offered for preview; there is "
            "nothing to show"
        )

    def test_a_missing_path_is_not_previewable(self) -> None:
        from app.api.v1.retrieval_routes import _previewable

        assert _previewable(None, "AVAILABLE") is False
        assert _previewable("", "AVAILABLE") is False

    def test_the_extension_comes_from_the_filename_not_the_title(
        self,
    ) -> None:
        """An SAP `attachment_title` is free text and often carries no
        extension, so deriving the type from it would mark real PDFs as
        un-previewable."""
        source = _source(
            Path(__file__).resolve().parents[2]
            / "app" / "api" / "v1" / "retrieval_routes.py"
        )
        assert '"inline": _previewable(r[8], r[4])' in source, (
            "the inline flag is no longer derived from "
            "archive_relative_path (r[8]) and availability (r[4])"
        )

    def test_the_ui_keeps_no_extension_list_of_its_own(self) -> None:
        """A second list would drift from the server's."""
        code = _strip_comments(_source(_VIEWER))
        for suffix in (".pdf", ".msg", ".xlsx", ".zip", ".png"):
            assert f"'{suffix}'" not in code, (
                f"AttachmentViewer tests for {suffix} itself instead of "
                f"reading the server's `inline` flag; that list will "
                f"drift from serving.INLINE_MEDIA_TYPES"
            )

    def test_the_client_type_declares_the_flag(self) -> None:
        types = _source(_TYPES)
        start = types.index("export interface DocumentAttachmentFile {")
        body = types[start : types.index("\n}", start)]
        assert re.search(r"^  inline: boolean;$", body, re.M), (
            "DocumentAttachmentFile does not declare `inline`, so the "
            "viewer cannot tell a previewable file from a download"
        )


class TestTheUnpreviewableMajorityIsHandled:
    def test_a_download_only_file_gets_a_download_card(self) -> None:
        """5,578 of 8,805 files cannot be displayed - the majority."""
        code = _strip_comments(_source(_VIEWER))
        assert "!file.inline ?" in code, (
            "the viewer does not branch on `inline`, so a .msg would be "
            "framed as if a browser could render it"
        )
        # Scoped to the download-only BRANCH, not the whole file: the header
        # carries its own Download button, so a file-wide substring check
        # would still pass with the card's control deleted.
        start = code.index("!file.inline ?")
        end = code.index("load.kind === 'loading'", start)
        card = code[start:end]
        assert "onClick={download}" in card, (
            "no download control is offered for a file that cannot be "
            "previewed"
        )
        # The control must download THROUGH the client (2026-12-09). It was
        # an `<a href download>`: a navigation this code cannot observe, so
        # a 401/403/FILE_002 refusal was saved to disk as a JSON problem
        # document under the attachment's own name, and an expired session
        # never returned the user to sign-in.
        assert "downloadAttachment(" in code, (
            "the download does not go through client.ts, so a refusal "
            "cannot be reported and an expired session is not detected"
        )
        assert "download={" not in code and "href={" not in code, (
            "a plain download link is back; its refusals are saved as "
            "files instead of being shown"
        )

    def test_the_bytes_are_fetched_so_an_error_is_this_app_s_own(
        self,
    ) -> None:
        """Framing the API URL would render a 403 as the browser's error
        page, and the user would read an authorization refusal as a
        corrupt file."""
        code = _strip_comments(_source(_VIEWER))
        # Through `send` (client.ts's single HTTP path) since 2026-12-08, so
        # the refusal also arrives as an ApiError and an expired session
        # returns to sign-in (frontend audit F4). Still a fetch, never a
        # framed API URL.
        assert "await send(" in code and "<iframe" in code, (
            "the viewer frames a URL rather than fetching it, so a "
            "refusal cannot be reported in this application's words"
        )
        assert "createObjectURL" in code and "revokeObjectURL" in code, (
            "object URL is not created and revoked; the bytes would be "
            "held after the popup closes"
        )

    def test_an_unpreviewable_file_is_not_downloaded_to_be_shown(
        self,
    ) -> None:
        """Fetching a 12 MiB .zip nobody asked to open wastes it."""
        code = _strip_comments(_source(_VIEWER))
        assert "if (!file || !file.inline)" in code, (
            "the fetch effect does not skip a download-only file, so "
            "megabytes are pulled to render a download button"
        )


class TestTheStylesExist:
    """A dialog with no CSS renders as an unstyled box.

    This project's recorded lesson: an invented `var()` name renders
    unstyled with NO error, so the tokens are checked too.
    """

    def test_the_viewer_has_styles(self) -> None:
        css = _source(_APP_CSS)
        assert ".attachment-viewer {" in css, (
            "no styles for .attachment-viewer; the popup would render as "
            "an unstyled native dialog"
        )
        assert ".attachment-viewer::backdrop" in css, (
            "no backdrop, so the page behind stays fully visible"
        )

    def test_every_token_the_viewer_styles_use_is_defined(self) -> None:
        css = _source(_APP_CSS)
        block = css[css.index("/* Attachment viewer") :]
        used = set(re.findall(r"var\((--[a-z0-9-]+)\)", block))
        defined = set(re.findall(r"(--[a-z0-9-]+)\s*:", css))
        defined |= set(
            re.findall(
                r"(--[a-z0-9-]+)\s*:",
                _source(_FRONTEND / "styles" / "tokens.css"),
            )
        )
        missing = sorted(used - defined)
        assert not missing, (
            f"these CSS variables are used by the attachment viewer and "
            f"defined nowhere, so they render unstyled with no error: "
            f"{missing}"
        )
        assert used, "the viewer block uses no tokens - wrong block read"

    def test_the_open_control_is_restyled_for_a_button(self) -> None:
        """It changed from <a> to <button>, which carries the browser's
        own background, border and font."""
        css = _source(_FRONTEND / "styles" / "workspace.css")
        block = css[css.index(".row-detail__open {") :][:400]
        for rule in ("border: 0", "background: none", "font: inherit"):
            assert rule in block, (
                f"`.row-detail__open` is now a <button> but does not "
                f"reset `{rule}`, so the cell shows a grey native button"
            )
