"""The server's column list and the React grid's must agree.

MEASURED GAP 2026-12-07: the full-column re-import raised the stored
business columns to 40-52 per dataset. `DISPLAY_COLUMNS` was widened from
15 to 42 and **the React grid still defined 15**, so the API served 27
columns no screen could render. Nothing failed: the backend suite passed,
the typecheck passed, and the grid rendered correctly - it simply rendered
less than the archive held.

That is this project's recorded "unit tests miss UI surface leaks" class.
A backend test cannot see a React file, so this one reads it as TEXT -
deliberately crude, because the alternative is no check at all.

The one permitted asymmetry is `document_date_quarantined`: the server
MUST send it (the grid consumes it inside the `document_date` cell to
render "corrupt in source" instead of a blank, because "no date supplied"
and "an impossible date supplied" are different facts) and the grid must
NOT show it as a column of its own.

RETIRED 2026-12-07 - the archive grid no longer exists
-------------------------------------------------------
The owner directed the Archive browser removed ("remove both", with the
archive notices). Its grid, `frontend/src/components/columns.tsx`, was
deleted with it, so the four checks that compared `DISPLAY_COLUMNS`
against that file had nothing left to compare: no screen renders
`GET /archive` any more, and "served but not rendered" is now true of
every column BY DESIGN, not a leak. They were removed, not skipped - a
skip would read as a check that might one day run.

What still applies is kept: the money rule, RE-POINTED at the grid that
remains - `views/Results.tsx::renderCell` - because "a served amount must
never pass through `Number()`" is a rule about every grid, not about the
one that was deleted.

2026-12-09: `GET /archive` itself was removed (it read
`financial_accounting.line_item`, dropped by revision 0065), and with it the
`ArchiveRow` type. Its two type checks went with it; the "amounts are typed
as strings" rule now scans EVERY interface in `api/types.ts`, not one.
"""
from __future__ import annotations

import re
from pathlib import Path

_RESULTS = (
    Path(__file__).resolve().parents[2]
    / ".." / "frontend" / "src" / "results" / "formatting.ts"
)
_TYPES = (
    Path(__file__).resolve().parents[2]
    / ".." / "frontend" / "src" / "api" / "types.ts"
)


def _render_cell_money_cases() -> str:
    """The `amount`/`decimal` branch of the Results grid's cell renderer."""
    text = _RESULTS.read_text(encoding="utf-8").replace("\r\n", "\n")
    start = text.index("function renderCell(")
    body = text[start : text.index("\n}\n", start)]
    m = re.search(
        r"case 'amount':\s*case 'decimal':(.*?)(?=\n\s*case |\n\s*default:)",
        body, re.S,
    )
    assert m is not None, (
        "renderCell has no `case 'amount': case 'decimal':` branch - the "
        "money check below would be blind"
    )
    return m.group(1)


class TestTheFilesAreWhereThisTestExpects:
    def test_the_files_are_where_this_test_expects(self) -> None:
        """Guard: a moved file would make every check below vacuous."""
        assert _RESULTS.is_file(), f"not found: {_RESULTS}"
        assert _TYPES.is_file(), f"not found: {_TYPES}"


class TestTheMoneyRulesSurviveInTheGrid:
    """Amounts must never become JS numbers.

    `numeric(23,2)` allows 21 integral digits; past 2^53 cents a JS
    number cannot represent every value exactly, and because
    `repr(float)` round-trips the naive check passes. The hazard is
    magnitude, so this is checked as text rather than behaviour.
    """

    def test_no_amount_cell_is_converted_with_number(self) -> None:
        branch = _render_cell_money_cases()
        offenders = re.findall(r"\b(Number|parseFloat|parseInt)\(", branch)
        assert not offenders, (
            f"formatting.ts renderCell converts a served amount with "
            f"{sorted(set(offenders))}. Monetary strings must stay strings."
        )
        assert "formatDecimalString(" in branch, (
            "renderCell's amount branch no longer formats through "
            "formatDecimalString - check what replaced it"
        )

    def test_amounts_are_declared_as_decimal_strings(self) -> None:
        text = _TYPES.read_text(encoding="utf-8").replace("\r\n", "\n")
        bodies = re.findall(r"^export interface \w+ \{\n(.*?)\n\}", text, re.S | re.M)
        assert len(bodies) > 10, "found almost no interfaces - this check would be blind"
        wrong: list[str] = []
        for line in "\n".join(bodies).splitlines():
            m = re.match(r"\s{2}([a-z0-9_]+)\??:\s*(.+?);", line)
            if m is None:
                continue
            name, declared = m.group(1), m.group(2)
            looks_monetary = (
                name == "total"
                or name.startswith("amount_")
                or name.endswith("_amount")
                or name.endswith("_rate")
            )
            if looks_monetary and "number" in declared:
                wrong.append(f"{name}: {declared}")
        assert not wrong, (
            f"these monetary fields are typed as `number`, which cannot "
            f"represent every numeric(23,2) value exactly: {wrong}"
        )
