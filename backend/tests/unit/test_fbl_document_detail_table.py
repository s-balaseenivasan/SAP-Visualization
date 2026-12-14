"""FBL document detail and attachments read the per-T-Code tables.

Measured 2026-12-09: after FI moved into `financial_accounting.fbl1n/fbl3n/
fbl5n` (revision 0061), execute read the new tables while `_document_table`
still returned `financial_accounting.line_item`. Every FBL row's detail
answered "not found", and both attachment guards (`!= ATTACHMENT_EVIDENCE_TABLE`)
withheld the evidence and refused every download, even after the evidence
was imported. Execute and detail must agree on one table, and the attachment
routes must accept every table the grid's attachment filter accepts.
"""
from __future__ import annotations

import pytest

from app.api.v1 import retrieval_routes
from app.contract.catalogue import CATALOGUE
from app.selection.query_builder import (
    ATTACHMENT_DOCUMENT_COLUMN_BY_TABLE,
    ATTACHMENT_EXISTS_BY_TABLE,
)

FBL_KEYS = ("FBL1N@1885", "FBL1N@6400", "FBL3N@1885", "FBL5N@1885")


@pytest.mark.parametrize("key", FBL_KEYS)
def test_detail_reads_the_per_tcode_table(key: str) -> None:
    entry = CATALOGUE[key]
    table = retrieval_routes._document_table(entry)
    assert table == f"financial_accounting.{entry.t_code.lower()}"


@pytest.mark.parametrize("key", FBL_KEYS)
def test_the_attachment_routes_accept_that_table(key: str) -> None:
    table = retrieval_routes._document_table(CATALOGUE[key])
    assert table in ATTACHMENT_DOCUMENT_COLUMN_BY_TABLE
    # The grid filter and the document routes accept the same tables.
    assert set(ATTACHMENT_DOCUMENT_COLUMN_BY_TABLE) == set(ATTACHMENT_EXISTS_BY_TABLE)


def test_the_guard_is_the_shared_list_not_the_old_table() -> None:
    import inspect  # noqa: PLC0415

    source = inspect.getsource(retrieval_routes)
    assert "table != ATTACHMENT_EVIDENCE_TABLE" not in source
