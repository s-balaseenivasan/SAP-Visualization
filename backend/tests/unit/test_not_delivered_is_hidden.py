"""`NOT_DELIVERED` must not reach any user-facing surface.

OWNER DECISION 2026-12-07: "NOT_DELIVERED no need to show ui".

⚠ THE EVIDENCE IS NOT DELETED, AND THESE TESTS DO NOT PERMIT DELETING IT.
Measured in `historical_data` the same day: 2,241 FBL1N@1885 attachment
files across 2,239 documents are `NOT_DELIVERED` because SAP's content
repository REFUSED to deliver a file it had listed ("Errors occurred when
the function was executed"). That is the open Q5/D2 blocker; it needs SAP
Basis, and SAP is decommissioned, so the evidence cannot be re-obtained.
The rows stay in `financial_accounting.document_attachment*` and the API
still returns the state. Only the UI withholds it, which is why every
check here reads a REACT file and none reads the database.

⚠ WHY A TEXT-READING TEST. The frontend has no unit-test runner, and this
project has twice recorded that a React defect passes `tsc`, the
production build and the whole backend suite - "unit tests miss UI
surface leaks". Reading the file as text is deliberately crude, because
the alternative is no check in the pytest gate at all. The behavioural
check is `e2e/tests/not_delivered_hidden.spec.ts`.

THE DEFECT THIS GUARDS AGAINST IS NOT "the state reappears". It is the
opposite substitution: recoding a withheld document as `none_found`, so
the UI asserts "No attachment found" for a document SAP holds one for.
That is a different and FALSE fact about the archive, and owner rule §17
forbids deriving availability that way.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

_FRONTEND = Path(__file__).resolve().parents[2] / ".." / "frontend" / "src"
_RESULTS = _FRONTEND / "components" / "results" / "TransactionResultsPage.tsx"
_ROW_DETAIL = _FRONTEND / "components" / "RowDetail.tsx"


def _source(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _strip_comments(text: str) -> str:
    """Code only.

    A comment EXPLAINING why `not_delivered` is hidden necessarily
    mentions it, and the explanation is the most valuable part of this
    change. Checking raw text would therefore force the reasoning out of
    the file to make a test pass - this project's own
    "a bypass whose justification is not written down" trap, inverted.
    """
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return re.sub(r"^\s*//.*$", "", text, flags=re.M)


class TestTheFilesThisSuiteReadsExist:
    """Guard: a moved or renamed file makes every check below vacuous."""

    @pytest.mark.parametrize("path", [_RESULTS, _ROW_DETAIL])
    def test_the_file_is_where_this_test_expects(self, path: Path) -> None:
        assert path.is_file(), f"not found: {path}"

    def test_the_comment_stripper_leaves_code_behind(self) -> None:
        """If stripping removed everything, every check would pass."""
        for path in (_RESULTS, _ROW_DETAIL):
            code = _strip_comments(_source(path))
            assert "ATTACHMENT" in code or "attachments" in code, (
                f"stripping comments emptied {path.name}, so this suite "
                f"is blind"
            )


class TestTheFilterNoLongerReturnsWithheldDocuments:
    """"With attachment" must mean the file is really there."""

    def test_the_with_choice_is_available_only(self) -> None:
        """BEFORE: `['available', 'not_delivered']` - so the filter
        returned 2,525 FBL1N documents, 2,239 of which have no file to
        show. AFTER: 286, every one openable."""
        code = _strip_comments(_source(_RESULTS))
        match = re.search(
            r"with:\s*\{\s*label:\s*'With attachment',\s*states:\s*\[([^\]]*)\]",
            code,
        )
        assert match is not None, (
            "the 'With attachment' choice is no longer declared in the "
            "shape this test reads; re-point it rather than deleting it"
        )
        states = {s.strip().strip("'\"") for s in match.group(1).split(",") if s.strip()}
        assert states == {"available"}, (
            f"'With attachment' maps to {sorted(states)}; the owner's "
            f"2026-12-07 decision withholds 'not_delivered' from the UI, "
            f"so a document whose file SAP refused must not be returned "
            f"by a filter that promises an attachment"
        )

    def test_the_without_choice_was_not_widened_to_absorb_it(self) -> None:
        """THE REAL HAZARD, AND THE ONE WORTH FAILING ON.

        Adding `not_delivered` to "Without attachment" would make the UI
        state that SAP recorded no attachment for 2,239 documents it
        recorded one for. Hiding a fact is the owner's call; asserting
        its opposite is not.
        """
        code = _strip_comments(_source(_RESULTS))
        match = re.search(
            r"without:\s*\{\s*label:\s*'Without attachment',\s*states:\s*\[([^\]]*)\]",
            code,
        )
        assert match is not None, "the 'Without attachment' choice is not declared"
        states = {s.strip().strip("'\"") for s in match.group(1).split(",") if s.strip()}
        assert "not_delivered" not in states, (
            "'Without attachment' now includes 'not_delivered', so the "
            "UI asserts that SAP held no attachment for 2,239 documents "
            "it DID hold one for. Owner rule §17: never derive "
            "attachment availability from a link row."
        )
        assert states == {"none_found"}, (
            f"'Without attachment' maps to {sorted(states)}, expected "
            f"only 'none_found'"
        )

    def test_no_user_facing_count_of_withheld_documents_remains(self) -> None:
        """The menu hint printed "for 2,239 SAP did not deliver it"."""
        code = _strip_comments(_source(_RESULTS))
        offenders = [
            line.strip() for line in code.splitlines()
            if "count('not_delivered')" in line or 'count("not_delivered")' in line
        ]
        assert not offenders, (
            f"the Attachments menu still renders a count of withheld "
            f"documents: {offenders}"
        )


class TestTheRowDetailWithholdsBothTheBadgeAndTheFiles:
    def test_the_hidden_set_is_declared_and_holds_not_delivered(self) -> None:
        code = _strip_comments(_source(_ROW_DETAIL))
        match = re.search(r"HIDDEN_STATES\s*=\s*new Set<[^>]*>\(\[([^\]]*)\]\)", code)
        assert match is not None, (
            "RowDetail no longer declares HIDDEN_STATES, so a withheld "
            "state would render its badge again"
        )
        states = {s.strip().strip("'\"") for s in match.group(1).split(",") if s.strip()}
        assert states == {"not_delivered"}, (
            f"HIDDEN_STATES holds {sorted(states)}; exactly "
            f"{{'not_delivered'}} is withheld. Adding 'none_found' or "
            f"'available' here would hide real, answerable evidence."
        )

    def test_the_badge_is_guarded_by_the_hidden_set(self) -> None:
        code = _strip_comments(_source(_ROW_DETAIL))
        assert "HIDDEN_STATES.has(attachments.state)" in code, (
            "the state badge is no longer guarded, so 'Recorded, not "
            "delivered' renders again"
        )

    def test_withheld_files_are_filtered_out_of_the_table(self) -> None:
        """EVERY read of `attachments.files` must go through the filter.

        ⚠ THE FIRST VERSION OF THIS TEST SURVIVED ITS OWN MUTATION
        (measured 2026-12-07). It asserted that the string
        `filter(isShown)` appeared SOMEWHERE in the file. Because the
        filter was then called twice - once in the "is there a table?"
        guard, once in the rows - removing it from the rows alone left
        the other occurrence, and all 13 tests passed while 2,241 "Not
        delivered" rows rendered.

        The code now filters in ONE function, and this test asserts the
        property instead of the substring: no bare `attachments.files`
        may be iterated or measured.
        """
        code = _strip_comments(_source(_ROW_DETAIL))
        assert re.search(
            r"export function shownFiles\([^)]*\)[^{]*\{[^}]*NOT_DELIVERED",
            code, re.S,
        ), (
            "shownFiles no longer excludes NOT_DELIVERED, so withheld "
            "files render again"
        )
        # Any use of the raw list other than passing it to the filter is
        # a path that would render withheld files.
        bare = [
            line.strip() for line in code.splitlines()
            if "attachments.files" in line
            and "shownFiles(attachments.files)" not in line
        ]
        assert not bare, (
            f"these lines read the raw file list instead of "
            f"shownFiles(...), so withheld files reach the screen: {bare}"
        )
        # Both surfaces - the guard and the rows - must be filtered.
        assert code.count("shownFiles(attachments.files)") >= 2, (
            f"only {code.count('shownFiles(attachments.files)')} filtered "
            f"use(s) of the file list; both the table guard and the rows "
            f"must be filtered, or an empty table renders its headers"
        )

    def test_the_not_delivered_wording_is_gone_from_the_file_table(
        self,
    ) -> None:
        """A cell reading 'Not delivered' is the surface itself."""
        code = _strip_comments(_source(_ROW_DETAIL))
        assert "'Not delivered'" not in code, (
            "RowDetail still renders the literal 'Not delivered'"
        )

    def test_the_withheld_note_claims_nothing_about_the_document(
        self,
    ) -> None:
        """THE SUBSTITUTION GUARD, on the wording a user actually reads.

        The note shown instead of the badge must not say the document
        has no attachment - it has one; SAP would not hand it over.
        """
        code = _strip_comments(_source(_ROW_DETAIL))
        match = re.search(
            r"HIDDEN_STATE_NOTE\s*(?::\s*string)?\s*=\s*\n?\s*'([^']*)'", code
        )
        assert match is not None, (
            "HIDDEN_STATE_NOTE is no longer declared as a plain string "
            "literal; this test reads the words the user sees"
        )
        note = match.group(1).lower()
        for forbidden in (
            "no attachment found",
            "no attachment was recorded",
            "has no attachment",
            "none found",
        ):
            assert forbidden not in note, (
                f"the withheld-state note says {forbidden!r}, which "
                f"asserts that SAP held no attachment for a document "
                f"that HAS one. Hiding the state is the owner's "
                f"decision; stating its opposite is a false fact about "
                f"the archive."
            )


class TestTheEvidenceItselfIsNotDeleted:
    """The decision is about DISPLAY. Nothing here may become a licence
    to drop the rows, which cannot be re-obtained from a decommissioned
    SAP system."""

    def test_the_backend_still_serves_the_state(self) -> None:
        from app.attachments.availability import Availability

        assert Availability.NOT_DELIVERED.value == "NOT_DELIVERED", (
            "the server no longer models NOT_DELIVERED; the UI was to "
            "withhold it, not the API to forget it"
        )

    def test_the_api_type_still_declares_the_availability(self) -> None:
        """A withheld value must still arrive, or the UI could not tell
        a refused attachment from one that never existed - and the
        hiding would become the substitution this suite forbids."""
        types = _source(_FRONTEND / "api" / "types.ts")
        assert "'AVAILABLE' | 'NOT_DELIVERED'" in types, (
            "DocumentAttachmentFile.availability no longer admits "
            "NOT_DELIVERED, so the client cannot distinguish a refused "
            "file from an absent one"
        )
        assert "'not_delivered'" in types, (
            "AttachmentFilterValue no longer admits 'not_delivered'"
        )
