"""ME2J spec invariants (no database, no source files).

Pins the three decisions the spec encodes, each of which a plausible edit could undo silently:
ME2J reuses ME2K's approved vocabulary, it is executable only because the owner approved it
(2026-12-08, holds item ME2J-3), and
its missing SAP amount total is `None` (NOT_MEASURED), never `{}` (a false AMOUNT_DIFFERENCE).
"""
from __future__ import annotations

import re

from app.datasets.me2j_sources import ME2J_1885, ME2J_6400
from app.datasets.purchasing_sources import EXECUTABLE_PURCHASING_DATASETS


def test_me2j_is_executable_on_the_owners_approval() -> None:
    # Approved 2026-12-08. Membership is the gate; removing it must stop the import.
    assert {"ME2J_1885", "ME2J_6400"} <= EXECUTABLE_PURCHASING_DATASETS


def test_6400_is_keyed_on_header_cells_that_name_their_sap_field() -> None:
    assert ME2J_6400.position_map is None
    assert len(ME2J_6400.column_map) == 122
    assert all(re.search(r"\([A-Z0-9_]+\)$", cell) for cell in ME2J_6400.column_map)


def test_1885_position_map_covers_exactly_the_123_sap_positions_but_the_spacer() -> None:
    pm = ME2J_1885.position_map
    assert pm is not None and len(pm) == 122 and len(set(pm.values())) == 122
    # 1 is the empty `_COLUMN_2` spacer and 124 the extractor's check column: neither is mapped.
    assert set(pm) == set(range(2, 124))
    assert set(ME2J_1885.dropped_positions or {}) == {1, 124}
    # The shift found in the processed package: SAP's 1885 list has ZEKKN at 82, not 63.
    assert pm[82] == "account_assignment_sequence_number"
    assert pm[69] == "vendor_name"


def test_no_sap_amount_total_means_no_expectation_not_an_empty_one() -> None:
    for d in (ME2J_1885, ME2J_6400):
        assert d.expected_currency_totals is None
