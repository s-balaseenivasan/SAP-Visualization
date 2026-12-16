"""Historical report execution: HTTP -> selection engine -> PostgreSQL.

This route REUSES the existing selection engine rather than rebuilding
one (owner instruction section 8). It contributes only the HTTP shape:
parsing a request, applying authorisation, and rendering the result.
Everything that decides WHAT is queried lives in
`app.selection.query_builder`, and everything that decides WHICH columns
may be exposed lives in `app.columns.projection`.

Three properties worth stating because they are easy to lose:

* **The RLS scope is applied to the connection, not to the SQL.** The
  query contains no company predicate. If this route forgot to set the
  scope, the fail-closed policy returns zero rows rather than everything.
* **Totals cover the whole filtered set, per currency.** Never the page,
  and never a single blended number across currencies (invariants I4/I7).
* **Keyset pagination only.** The builder refuses a descending cursor,
  because a non-uniform ordering silently skips or repeats rows.
"""
from __future__ import annotations

import base64
import dataclasses
import json
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import PurePosixPath
from typing import Annotated, Any, Final, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Response
from fastapi import Path as FastApiPath
from psycopg import sql as psycopg_sql
from pydantic import BaseModel, Field

from app.api.deps import AppContainer, Authenticated, container, current_user, verify_csrf
from app.attachments.record_filter import record_attachment_filter, supports_record_filter
from app.attachments.trace import TRACE_DATASET, TraceAttachment, attachments_for_trace_row
from app.auth.authorization import scope_for_dataset
from app.columns.registry_seed import (
    FBL1N_KEY_COLUMNS,
    FBL1N_SYNTHETIC_COLUMNS,
    SYNTHETIC_FBL1N_TABLE,
    synthetic_resolver,
)
from app.contract.envelope import CONTRACT_VERSION, ok
from app.contract.fields import (
    FISCAL_FILTER_COLUMNS,
    FieldSet,
    build_field_set,
    unfilterable_columns,
)
from app.datasets import cji3_report, qm03_report, selection_reports, vcust_report
from app.datasets import registry as dataset_registry
from app.datasets.catalogue_store import published_version_for
from app.datasets.controlling_report import (
    AMOUNT_COLUMN as CONTROLLING_AMOUNT_COLUMN,
)
from app.datasets.controlling_report import (
    BUSINESS_DATE_COLUMN as CONTROLLING_DATE_COLUMN,
)
from app.datasets.controlling_report import (
    CONTROLLING_RESOLVER,
    CONTROLLING_TABLE_OF_DATASET,
    controlling_field_set,
    is_controlling_report,
)
from app.datasets.controlling_report import (
    CURRENCY_COLUMN as CONTROLLING_CURRENCY_COLUMN,
)
from app.datasets.execution_class import (
    ExecutionClass,
    blocked_reason,
    classify,
    is_synthetic,
)
from app.datasets.fbl_tables import (
    PER_TCODE_MAPPING_VERSION,
    TABLE_OF_TCODE,
    TargetColumn,
    read_target_columns,
)
from app.datasets.fbl_tables import (
    SCHEMA as PER_TCODE_SCHEMA,
)
from app.datasets.logistics_report import (
    LOGISTICS_RESOLVER,
    LOGISTICS_TABLE_OF_DATASET,
    QUANTITY_COLUMNS,
    UNIT_COLUMN,
    is_logistics_report,
    logistics_field_set,
)
from app.datasets.material_document_report import (
    BUSINESS_DATE_COLUMN as MATERIAL_DOCUMENT_DATE_COLUMN,
)
from app.datasets.material_document_report import (
    MATERIAL_DOCUMENT_RESOLVER,
    MATERIAL_DOCUMENT_TABLE_OF_DATASET,
    is_material_document_report,
    material_document_field_set,
)
from app.datasets.material_document_report import (
    QUANTITY_COLUMN as MATERIAL_DOCUMENT_QUANTITY_COLUMN,
)
from app.datasets.material_document_report import (
    UNIT_COLUMN as MATERIAL_DOCUMENT_UNIT_COLUMN,
)
from app.datasets.me2j_report import (
    AMOUNT_COLUMN as ME2J_AMOUNT_COLUMN,
)
from app.datasets.me2j_report import (
    BUSINESS_DATE_COLUMN as ME2J_DATE_COLUMN,
)
from app.datasets.me2j_report import (
    CURRENCY_COLUMN as ME2J_CURRENCY_COLUMN,
)
from app.datasets.me2j_report import (
    ME2J_RESOLVER,
    ME2J_TABLE_OF_DATASET,
    is_me2j_report,
    me2j_field_set,
)
from app.datasets.me2j_report import (
    PICKLIST_FIELDS as ME2J_PICKLIST_FIELDS,
)
from app.datasets.me2m_report import (
    AMOUNT_COLUMN as ME2M_AMOUNT_COLUMN,
)
from app.datasets.me2m_report import (
    BUSINESS_DATE_COLUMN as ME2M_DATE_COLUMN,
)
from app.datasets.me2m_report import (
    CURRENCY_COLUMN as ME2M_CURRENCY_COLUMN,
)
from app.datasets.me2m_report import (
    ME2M_RESOLVER,
    ME2M_TABLE_OF_DATASET,
    is_me2m_report,
    me2m_field_set,
)
from app.datasets.me2m_report import (
    PICKLIST_FIELDS as ME2M_PICKLIST_FIELDS,
)
from app.datasets.me2m_report import (
    RECORD_SCOPE as ME2M_RECORD_SCOPE,
)
from app.datasets.me2n_report import (
    AMOUNT_COLUMN as ME2N_AMOUNT_COLUMN,
)
from app.datasets.me2n_report import (
    CURRENCY_COLUMN as ME2N_CURRENCY_COLUMN,
)
from app.datasets.me2n_report import (
    ME2N_RESOLVER,
    ME2N_TABLE_OF_DATASET,
    is_me2n_report,
    me2n_field_set,
)
from app.datasets.me2n_report import (
    PICKLIST_FIELDS as ME2N_PICKLIST_FIELDS,
)
from app.datasets.me2n_report import (
    PO_STATUS_CONDITIONS as ME2N_PO_STATUS_CONDITIONS,
)
from app.datasets.me2n_report import (
    PO_STATUS_FIELD as ME2N_PO_STATUS_FIELD,
)
from app.datasets.me2n_report import (
    business_date_column as me2n_business_date_column,
)
from app.datasets.mkvz_report import (
    MKVZ_RESOLVER,
    MKVZ_TABLE_OF_DATASET,
    is_mkvz_report,
    mkvz_field_set,
)
from app.datasets.mkvz_report import (
    PICKLIST_FIELDS as MKVZ_PICKLIST_FIELDS,
)
from app.datasets.per_tcode_report import (
    apply_template_layout,
    merge_field_sets,
    per_tcode_resolver,
    physical_of,
    wide_extra_fields,
)
from app.datasets.production_order_report import (
    AMOUNT_COLUMN as PRODUCTION_ORDER_AMOUNT_COLUMN,
)
from app.datasets.production_order_report import (
    BUSINESS_DATE_COLUMN as PRODUCTION_ORDER_DATE_COLUMN,
)
from app.datasets.production_order_report import (
    CURRENCY_COLUMN as PRODUCTION_ORDER_CURRENCY_COLUMN,
)
from app.datasets.production_order_report import (
    PRODUCTION_ORDER_TABLE,
    is_production_order_report,
    production_order_field_set,
    production_order_resolver_cached,
)
from app.datasets.purchasing_report import (
    AMOUNT_COLUMN as PURCHASING_AMOUNT_COLUMN,
)
from app.datasets.purchasing_report import (
    BUSINESS_DATE_COLUMN as PURCHASING_DATE_COLUMN,
)
from app.datasets.purchasing_report import (
    CURRENCY_COLUMN as PURCHASING_CURRENCY_COLUMN,
)
from app.datasets.purchasing_report import (
    PURCHASING_RESOLVER,
    PURCHASING_TABLE_OF_DATASET,
    is_purchasing_report,
    purchasing_field_set,
    reporting_currency_totals,
)
from app.datasets.real_fi_report import (
    REAL_FI_KEY_COLUMNS,
    REAL_FI_REPORT_COLUMNS,
    is_executable_real,
    physical_column,
)
from app.datasets.va05_report import (
    AMOUNT_COLUMN as VA05_AMOUNT_COLUMN,
)
from app.datasets.va05_report import (
    CURRENCY_COLUMN as VA05_CURRENCY_COLUMN,
)
from app.datasets.va05_report import (
    ORDER_COLUMN as VA05_ORDER_COLUMN,
)
from app.datasets.va05_report import (
    VA05_RESOLVER,
    VA05_TABLE_OF_DATASET,
    is_va05_report,
    va05_field_set,
)
from app.db.session import apply_session_scope
from app.errors.taxonomy import AppError, Category
from app.selection import registry as selection_registry
from app.selection.modes import SelectionCriteria, SelectionMode, validate
from app.selection.query_builder import (
    ATTACHMENT_DOCUMENT_COLUMN_BY_TABLE,
    ATTACHMENT_EXISTS_BY_TABLE,
    FILTER_OPERATORS,
    BuiltQuery,
    ColumnFilter,
    FilterNotPermittedError,
    QuerySpec,
    SelectionColumnUnavailableError,
    build_attachment_counts,
    build_quantity_totals,
    build_select,
    build_totals,
    ordering_columns,
)
from app.selection.registry import (
    verify_coois_business_date,
    verify_me2n_business_date,
)
from app.standards.pagination import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    pagination_meta,
    validate_page_size,
)

router = APIRouter(tags=["retrieval"])

RESOLVER = synthetic_resolver()

#: The same approved concepts over the per-T-Code tables (0036/0040).
PER_TCODE_RESOLVER = per_tcode_resolver()

#: The per-T-Code tables' business columns, read once from the live
#: catalog per table. The schema changes only by migration, and a
#: migration is followed by a server restart.
_WIDE_COLUMNS: dict[str, tuple[TargetColumn, ...]] = {}

#: Amount and currency columns of the per-T-Code tables: `DMSHB` and
#: `HWAER`, the same basis `line_item` sums (R-68).
PER_TCODE_AMOUNT_COLUMN: Final = "local_currency_amount"
PER_TCODE_CURRENCY_COLUMN: Final = "local_currency_code"


def _wide_columns_if_loaded(
    c: AppContainer | None, auth: Authenticated, entry: Any
) -> tuple[str, tuple[TargetColumn, ...]] | None:
    """`(table, columns)` when the WIDE report can serve this dataset.

    Owner 2026-12-07: *"i want all column show ui"*. The wide report
    reads the per-T-Code table, which holds every delivered column - but
    only for a published version that was actually loaded into it
    (by a per-T-Code importer). So the choice is made from the
    DATABASE, per request: the per-T-Code table must hold rows of the
    CURRENT published version. Otherwise the request is served by the
    13-column `line_item` report exactly as before - never by an empty
    wide table, which would read as "the archive holds nothing".

    Read on its own short borrow, released before the request's main
    connection is taken (sequential, never two at once - the DB_002
    finding was about holding two).
    """
    if c is None or not is_executable_real(entry.dataset_id):
        return None
    table = TABLE_OF_TCODE.get(entry.t_code)
    pool = getattr(c, "pool", None)
    if table is None or pool is None:
        return None
    with pool.connection() as conn, conn.cursor() as cur:
        apply_session_scope(cur, scope_for_dataset(auth.user, entry.t_code))
        version_id = published_version_for(cur, entry.dataset_id)
        if version_id is None:
            return None
        if not _wide_holds_version(cur, table, version_id):
            return None
        columns = _WIDE_COLUMNS.get(table)
        if columns is None:
            columns = read_target_columns(cur, table)
            _WIDE_COLUMNS[table] = columns
    return table, columns


def wide_report_fields(
    entry: Any,
    wide: tuple[str, tuple[TargetColumn, ...]],
    *,
    period_filtering_enabled: bool,
) -> FieldSet:
    concepts = build_field_set(
        resolver=PER_TCODE_RESOLVER,
        dataset_id=entry.dataset_id,
        concept_ids=REAL_FI_REPORT_COLUMNS,
        identifier_ids=REAL_FI_KEY_COLUMNS,
        unfilterable=unfilterable_columns(period_filtering_enabled=period_filtering_enabled),
    )
    table, columns = wide
    extras, withheld = wide_extra_fields(table, columns)
    return apply_template_layout(table, merge_field_sets(concepts, extras, withheld))


def _wide_holds_version(cur: Any, table: str, version_id: str) -> bool:
    """True only for a COMPLETED wide load of exactly this published version.

    Rows existing is not enough: a load that stopped half way (the
    production tablespace is a USB stick that has dropped out mid-session)
    would leave rows of the version behind, and serving them would be a
    partial report that looks complete. So the load's own claim must say it
    finished - `LOADED` and acknowledged - for the SAME source bytes the
    version was published from (`content_sha256 = source_checksum`), under
    the per-T-Code loader's mapping version.
    """
    # `table` comes from TABLE_OF_TCODE, a fixed allow-list - never input.
    cur.execute(
        "SELECT EXISTS ("  # noqa: S608 - fixed allow-listed table name
        "  SELECT 1 FROM sap_config.import_run_claim c"
        "  JOIN sap_config.dataset_version v"
        "    ON v.dataset_version_id = %(v)s"
        "   AND c.dataset_id = v.dataset_id"
        "   AND c.content_sha256 = v.source_checksum"
        "  WHERE c.mapping_version = %(m)s"
        "    AND c.state = 'LOADED'"
        "    AND c.acknowledged_at IS NOT NULL"
        ") AND EXISTS ("
        f"  SELECT 1 FROM {PER_TCODE_SCHEMA}.{table}"
        "  WHERE dataset_version_id = %(v)s)",
        {"v": version_id, "m": PER_TCODE_MAPPING_VERSION},
    )
    row = cur.fetchone()
    return bool(row and row[0])


#: The synthetic pilot table, schema-qualified. The schema separation is
#: what keeps a synthetic row unreachable from a business-schema query.
SYNTHETIC_TABLE_QUALIFIED = f"sap_synthetic.{SYNTHETIC_FBL1N_TABLE}"


def _require_published_version(cur: Any, dataset_id: str) -> str:
    """The published version id for `dataset_id`, or refuse the request.

    §7: *"Unpublished records remain inaccessible."* Returning rows
    without this scope would expose an importing or superseded version,
    which is exactly what `QuerySpec.dataset_version_id` exists to
    prevent - but that predicate is only as good as the value supplied
    to it, and before this it was never supplied at all.

    Refusing is the correct behaviour for "nothing is published", not
    returning an empty grid: an empty grid reads as *"this archive holds
    no matching records"*, which is a statement about the data. The
    truth is that no version is available to query, which is a statement
    about the dataset's lifecycle. Conflating them would let a
    mid-import dataset look like an empty one.

    TAKES A CURSOR, NOT THE CONTAINER

    The first version of this opened its own pool connection, so every
    retrieval request borrowed TWO. Measured against a live server: the
    request returned `DB_002` (*"Service busy"*) because the second
    checkout contended with the first. Resolving on the caller's cursor
    also makes the version, the grid and the totals share one snapshot -
    a publication committing between two connections could otherwise
    scope the grid to a version the totals never saw.
    """
    version_id = published_version_for(cur, dataset_id)
    if version_id is None:
        raise AppError(
            Category.DATASET_NOT_PUBLISHED,
            detail=(
                "No published version of this dataset is available. "
                "Records become retrievable only after an import "
                "completes, reconciles exactly and is published."
            ),
            context={"dataset_id": dataset_id},
        )
    return version_id


class FilterSpec(BaseModel):
    """One server-side filter, named by its BUSINESS column.

    `field` is an English business name - the same name the grid header
    and the export carry. No SAP technical name is accepted here, which
    is why the filter surface needs no separate naming dictionary: it is
    the projection's own vocabulary.
    """

    field: str = Field(min_length=1, max_length=64)
    operator: str = Field(
        min_length=1,
        max_length=32,
        description="eq, ne, gt, gte, lt, lte, contains, contains_any, "
                    "starts_with, in, is_null, is_not_null, leading_code_in",
    )
    value: Any = None


class ExecuteRequest(BaseModel):
    mode: str = Field(min_length=1, max_length=16, description="A, B, C, M or N")
    notification_number: str | None = Field(default=None, max_length=32)
    start_date: date | None = None
    end_date: date | None = None
    fy_from: int | None = Field(default=None, ge=1990, le=2100)
    period_from: int | None = Field(default=None, ge=1, le=16)
    fy_to: int | None = Field(default=None, ge=1990, le=2100)
    period_to: int | None = Field(default=None, ge=1, le=16)
    page_size: int = Field(default=DEFAULT_PAGE_SIZE, ge=1, le=1000)
    cursor: str | None = Field(default=None, max_length=4096)
    sort: list[str] | None = Field(default=None, max_length=16)
    filters: list[FilterSpec] | None = Field(default=None, max_length=20)
    attachments: list[str] | None = Field(
        default=None,
        max_length=8,
        description=(
            "Restrict to documents in these attachment states: available, "
            "not_delivered, none_found, unknown. Offered only where the "
            "response's `attachments.offered` is true."
        ),
    )


#: API vocabulary -> `financial_accounting.document_attachment_state.attachment_state`.
#: Four values, never collapsed into "with/without": `not_delivered`
#: (SAP lists the attachment, the archive has no bytes) is neither.
ATTACHMENT_FILTER_VALUES: Final = {
    "available": "FILE_AVAILABLE",
    "not_delivered": "NOT_DELIVERED",
    "none_found": "NONE_FOUND",
    "unknown": "UNKNOWN",
}
_ATTACHMENT_API_OF: Final = {v: k for k, v in ATTACHMENT_FILTER_VALUES.items()}

#: What each (state, basis, scope) means, in the words the UI shows. The
#: owner accepted the run log as a basis for "none found" on condition
#: that the basis is shown, so it is part of the payload, not a tooltip
#: the client invents.
_ATTACHMENT_BASIS_TEXT: Final = {
    ("FILE_AVAILABLE", "ATTACHMENT_MAPPING", "FB03_ATTACHMENT_LIST"):
        "A file was delivered and verified against its recorded SHA-256 and size.",
    ("NOT_DELIVERED", "ATTACHMENT_MAPPING", "FB03_ATTACHMENT_LIST"):
        "SAP lists an attachment, but its content repository did not deliver "
        "the file. The archive holds no copy.",
    ("NONE_FOUND", "RUN_LOG", "FB03_ATTACHMENT_LIST"):
        "No attachment was recorded when the document was read in FB03 during "
        "extraction. Basis: the extraction run log. FB03's list does not show "
        "DMS links.",
    ("UNKNOWN", "RUN_LOG", "FB03_ATTACHMENT_LIST"):
        "The last read of the document failed, so its attachment state was "
        "never established.",
    ("NONE_FOUND", "LINK_AUDIT", "GOS_ARCHIVELINK_DMS"):
        "SAP's link tables (GOS, ArchiveLink and DMS) held no link for the "
        "document.",
}


def _parse_attachments(body: ExecuteRequest) -> tuple[str, ...]:
    """The requested states, or refuse an unknown value (400, not 500)."""
    if not body.attachments:
        return ()
    unknown = sorted(set(body.attachments) - set(ATTACHMENT_FILTER_VALUES))
    if unknown:
        raise AppError(
            Category.SELECTION_INVALID,
            detail=(
                f"Unknown attachment filter value(s) {unknown}. Use "
                f"{sorted(ATTACHMENT_FILTER_VALUES)}."
            ),
            context={"reason": "unknown_attachment_state"},
        )
    return tuple(sorted({ATTACHMENT_FILTER_VALUES[v] for v in body.attachments}))


def _require_wide_rows(cur: Any, prepared: _Prepared, version_id: str) -> None:
    """Re-check, on the request's own snapshot, that the wide table holds
    the version the query will be scoped to.

    The choice of table was made on an earlier borrow. A publication
    committing in between would scope the wide query to a version it does
    not hold, and the grid would answer with zero rows - which reads as
    "the archive holds nothing". Refused instead, retryably.
    """
    schema, _, table = prepared.table.partition(".")
    if schema != PER_TCODE_SCHEMA or table not in TABLE_OF_TCODE.values():
        return
    if not _wide_holds_version(cur, table, version_id):
        raise AppError(
            Category.DATASET_NOT_PUBLISHED,
            detail=(
                "The published version changed while this report was "
                "being prepared. Run it again."
            ),
            context={"dataset_id": prepared.entry.dataset_id},
        )


def _attachment_summary(
    cur: Any,
    prepared: _Prepared,
    version_id: str,
    selection: BuiltQuery | None = None,
) -> dict[str, Any]:
    """Whether attachment filtering is offered, and the evidence behind it.

    Read on the request's own cursor, AFTER the session scope is applied,
    so the counts are the documents this user may see. A dataset with no
    evidence rows is `offered: false` with the reason - never offered
    with every count zero, which would read as "no document has an
    attachment".

    WHETHER it is offered is decided over the whole published version -
    a selection that happens to hold no attachment must not make the
    control vanish. The COUNTS are over `selection` when one is given
    (`build_attachment_counts`): owner, 2026-12-07, *"particular period
    data filter that time count not change still old count show"*. Every
    state the dataset carries is reported, at 0 where the selection holds
    none of it, so the evidence list does not change shape with the dates.
    """
    if prepared.table not in ATTACHMENT_EXISTS_BY_TABLE:
        return {
            "offered": False,
            "note": (
                "Attachment status was not delivered for this dataset, so its "
                "records cannot be filtered by attachment."
            ),
        }
    cur.execute(
        "SELECT attachment_state, evidence_basis, evidence_scope, count(*) "
        "FROM financial_accounting.document_attachment_state "
        "WHERE line_item_version_id = %(v)s GROUP BY 1, 2, 3 ORDER BY 1, 2, 3",
        {"v": version_id},
    )
    rows = cur.fetchall()
    if not rows:
        return {
            "offered": False,
            "note": (
                "Attachment evidence has not been imported for the published "
                "version of this dataset, so its records cannot be filtered "
                "by attachment."
            ),
        }
    dataset_documents = sum(int(count) for *_, count in rows)
    if selection is not None:
        cur.execute(_to_pyformat(selection.sql), selection.params)
        in_selection = {
            (state, basis, scope): int(count)
            for state, basis, scope, count in cur.fetchall()
        }
    else:
        in_selection = {(st, b, sc): int(n) for st, b, sc, n in rows}
    documents = dict.fromkeys(ATTACHMENT_FILTER_VALUES, 0)
    evidence = []
    for state, basis, scope, _dataset_count in rows:
        count = in_selection.get((state, basis, scope), 0)
        documents[_ATTACHMENT_API_OF[state]] += count
        evidence.append({
            "state": _ATTACHMENT_API_OF[state],
            "basis": basis,
            "scope": scope,
            "documents": count,
            "meaning": _ATTACHMENT_BASIS_TEXT.get((state, basis, scope), ""),
        })
    return {
        "offered": True,
        "unit": "documents",
        # What the counts are OVER, stated rather than implied: the menu
        # once showed whole-dataset counts beside a 2019 grid.
        "counted_over": "selection" if selection is not None else "dataset",
        "dataset_documents": dataset_documents,
        "documents": documents,
        "evidence": evidence,
        "note": (
            "Attachments belong to the accounting document, so filtering keeps "
            "every line item of each matching document."
        ),
    }


def _plan_for_attachment_filter(cur: Any, states: tuple[str, ...]) -> None:
    """Ask for a hash join, for THIS transaction only, when filtering.

    Measured 2026-12-06 on FBL3N@1885 (126,874 line items), as `sap_app`
    under the 1885 scope: the planner estimates ONE outer row from
    `financial_accounting.line_item` - the row-security predicate
    `company_code = ANY(string_to_array(current_setting(...)))` cannot
    be estimated - so it chooses a nested loop and probes the evidence
    index 126,874 times: **~800 ms** for `none_found`, against **149 ms**
    with a hash join over the same rows. Rewriting EXISTS as `IN (...)`
    produced the identical plan, so the shape of the predicate was not
    the cause; the estimate is.

    `set_config(..., true)` is TRANSACTION-local: it ends when the
    request's transaction does and cannot reach the next borrower of a
    pooled connection. It is applied only when an attachment filter is
    in force, so unfiltered retrieval keeps the plans it had. It changes
    no server configuration.
    """
    if states:
        cur.execute("SELECT set_config('enable_nestloop', 'off', true)")


def _require_attachment_evidence(
    summary: dict[str, Any], states: tuple[str, ...], key: str
) -> None:
    if states and not summary["offered"]:
        raise AppError(
            Category.SELECTION_INVALID,
            detail=summary["note"],
            context={"key": key, "reason": "no_attachment_evidence"},
        )


def _record_attachment_summary(c: AppContainer) -> dict[str, Any]:
    return {
        "offered": c.settings.archive_data_root is not None,
        "unit": "records",
        "counted_over": "selection",
        "note": "With attachment keeps records with a linked file in the archive.",
    }


def _with_record_attachment_filter(
    cur: Any, c: AppContainer, prepared: _Prepared, states: tuple[str, ...],
    filters: tuple[ColumnFilter, ...],
) -> tuple[ColumnFilter, ...]:
    if not states:
        return filters
    if states != ("FILE_AVAILABLE",):
        raise AppError(Category.SELECTION_INVALID, detail="Choose With attachment for this report.")
    root = c.settings.archive_data_root
    if root is None:
        raise AppError(Category.SELECTION_INVALID, detail="The attachment archive is not configured.")
    cur.execute(
        "SELECT content_sha256 FROM materials_management.me2m_attachment "
        "WHERE download_withheld AND content_sha256 IS NOT NULL"
    )
    withheld = {row[0].lower() for row in cur.fetchall()}
    try:
        linked = record_attachment_filter(
            root, prepared.entry.dataset_id, prepared.table, prepared.entry.company_code, withheld,
        )
    except (OSError, ValueError) as exc:
        raise AppError(
            Category.FILE_NOT_FOUND, detail="The attachment archive index is unavailable.",
        ) from exc
    return (*filters, ColumnFilter("fact_id", "record_attachment", linked))


def _encode_cursor(values: tuple[Any, ...]) -> str:
    """Opaque, URL-safe cursor.

    Encoded rather than exposed as raw column values so a client cannot
    hand-craft one that reorders the keyset and silently skips rows. It
    is NOT encryption and is not treated as trusted: every decoded value
    is still bound as a query parameter.
    """
    payload = json.dumps([_jsonable(v) for v in values], separators=(",", ":"))
    return base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=")


def _decode_cursor(raw: str) -> tuple[Any, ...]:
    try:
        padded = raw + "=" * (-len(raw) % 4)
        decoded = json.loads(base64.urlsafe_b64decode(padded.encode()).decode())
    except Exception as exc:
        raise AppError(
            Category.SELECTION_INVALID,
            context={"reason": "malformed_cursor"},
        ) from exc
    if not isinstance(decoded, list):
        raise AppError(
            Category.SELECTION_INVALID, context={"reason": "malformed_cursor"}
        )
    return tuple(decoded)


def _jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        # Amounts cross the API as STRINGS. A float would round
        # 23-significant-digit money, and JSON numbers are doubles.
        return str(value)
    if isinstance(value, date):
        return value.isoformat()
    return value


def _require_entry(auth: Authenticated, key: str) -> Any:
    from app.api.deps import require_authorized_entry

    return require_authorized_entry(auth, key)


#: The surrogate key appended to every keyset ordering.
#:
#: Not a business column and never displayed - it exists solely to make the
#: ordering total. See `_prepare` for the measurement that required it.
KEYSET_TIEBREAK_COLUMN: Final = "fact_id"


@dataclass(frozen=True)
class _Prepared:
    """Everything an execute OR an export needs, resolved once.

    Extracted so the two routes cannot diverge. A duplicated copy of
    this setup is how an export would eventually project a column the
    execute path blocks - and a blocked column is blocked because an
    owner approval or an Extraction Team answer is missing (Q20), not
    as a formality.
    """

    entry: Any
    cfg: Any
    criteria: SelectionCriteria
    field_set: Any
    #: PHYSICAL columns, in SQL. The builder's projection guard and the
    #: keyset operate on these.
    select_columns: tuple[str, ...]
    key_columns: tuple[str, ...]
    #: The same columns by their API (business) name, same order. Rows
    #: are keyed by these; they differ only where a stored column predates
    #: its registry name (`reference` -> `reference_document_number`).
    api_columns: tuple[str, ...] = ()
    resolver: Any = None
    table: str = SYNTHETIC_TABLE_QUALIFIED
    amount_column: str | None = "amount_transaction_currency"
    currency_column: str | None = "transaction_currency_code"
    #: A QUANTITY report (ZFI114): totals are per unit of measure over
    #: these columns, never per currency. Empty for every amount report.
    unit_column: str | None = None
    quantity_columns: tuple[str, ...] = ()
    #: True where the currency column holds SOURCE codes (ME2K), so the
    #: totals are re-keyed to the Q19 reporting code (RMB -> CNY) after the
    #: query. The FI tables store the reporting code already.
    reports_source_currency: bool = False
    #: `QuerySpec.dataset_scope`: the catalogue's own (t_code,
    #: company_code) for a table shared by several datasets. Applied to the
    #: grid, the totals and the export alike.
    dataset_scope: tuple[tuple[str, str], ...] = ()
    #: Virtual filter fields defined by the report, not by a column: field
    #: -> value key -> condition groups (see `me2n_report.PO_STATUS_CONDITIONS`).
    #: Filtered with operator `in` on the keys; the conditions are code.
    derived_filters: Mapping[str, Mapping[str, tuple[tuple[tuple[str, str, int | Decimal | str], ...], ...]]] = (
        dataclasses.field(default_factory=dict)
    )
    #: NO DEFAULT, deliberately. This used to be `= True`, so a dataset
    #: became synthetic by OMISSION: anything not explicitly marked real
    #: was served from the development fixture behind a banner. Every
    #: construction site must now state which it is, and the value comes
    #: from `execution_class.classify`, never from a fallback.
    #:
    #: `kw_only` so it can stay MANDATORY while following fields that
    #: have defaults - giving it one to satisfy the dataclass ordering
    #: rule would reinstate the exact defect this removes.
    synthetic: bool = dataclasses.field(kw_only=True)

    @property
    def physical_of(self) -> dict[str, str]:
        return dict(zip(self.api_columns, self.select_columns, strict=True))

    @property
    def api_of(self) -> dict[str, str]:
        return dict(zip(self.select_columns, self.api_columns, strict=True))


_REQUIRED_LOOKUPS: Final = {
    "COOIS": ("order_number", 12, "production order"),
    "ZQM36": ("top_order_number", 12, "production order"),
    "QM03": ("notification_number", 20, "NC"),
}


def _takes_all_lookup_values(spec: FilterSpec) -> bool:
    return spec.operator == "in" and spec.value == ["*"]


def _has_required_lookup(
    field: str, length: int, filters: list[FilterSpec] | None,
) -> bool:
    for spec in filters or ():
        if spec.field != field:
            continue
        if _takes_all_lookup_values(spec):
            return True
        if spec.operator == "eq":
            numbers = [spec.value]
        elif spec.operator == "in" and isinstance(spec.value, list):
            numbers = spec.value
        else:
            continue
        if numbers and all(
            isinstance(number, str) and 1 <= len(number) <= length
            and number.isascii() and number.isdecimal()
            for number in numbers
        ):
            return True
    return False


def _prepare(
    auth: Authenticated,
    key: str,
    body: ExecuteRequest,
    c: AppContainer | None = None,
) -> _Prepared:
    entry = _require_entry(auth, key)

    # Execution class is STATED, never inferred. The previous form was
    #     real = is_executable_real(...)
    #     if entry.t_code != "FBL1N" and not real: refuse
    # which exempted EVERY FBL1N dataset from the refusal and dropped it
    # into the synthetic pilot. So selecting the real FBL1N@6400 - 1.39 M
    # archived records - silently served a development fixture, and an
    # empty result read as "the archive holds nothing for this selection"
    # rather than "this dataset cannot be executed yet".
    cls = classify(entry.dataset_id)

    if cls in (ExecutionClass.BLOCKED, ExecutionClass.UNCLASSIFIED):
        # Honest refusal carrying the SPECIFIC reason. A refusal a user
        # cannot act on is indistinguishable from a fault, and the
        # category's generic text ("The selection criteria are not
        # valid") would tell them to fix criteria that were never the
        # problem - for a refusal no criteria can cure.
        raise AppError(
            Category.SELECTION_INVALID,
            detail=blocked_reason(entry.dataset_id),
            context={
                "key": key,
                "dataset_id": entry.dataset_id,
                "execution_class": cls.value,
                "reason": (
                    "blocked_pending_question"
                    if cls is ExecutionClass.BLOCKED
                    else "no_execution_classification"
                ),
            },
        )

    real = cls is ExecutionClass.REAL_APPROVED

    try:
        cfg = selection_registry.get(entry.t_code, entry.dataset_id)
    except KeyError as exc:
        raise AppError(
            Category.SELECTION_INVALID,
            context={"key": key, "reason": "no_selection_configuration"},
        ) from exc

    # Authorized above, so the per-request probe runs only for a caller
    # who may see the dataset.
    # A logistics report reads its own table through its own resolver; it
    # has no wide per-T-Code table and no FI concept list.
    logistics = real and is_logistics_report(entry.dataset_id)
    purchasing = real and is_purchasing_report(entry.dataset_id)
    # Each of these reads its OWN table through its OWN resolver, exactly
    # like logistics and purchasing. A dataset matching no predicate here
    # falls through to the FI resolver, which profiles only the four FBL
    # datasets - so it raised `ResolutionError [DATASET_NOT_PROFILED]`,
    # served to the user as a 500. That is how MB51@6400, KSB1@1885,
    # COOIS@6400 and (pre-existing) ME2N@6400 were all broken at once.
    material_document = real and is_material_document_report(entry.dataset_id)
    cji3 = real and cji3_report.is_cji3_report(entry.dataset_id)
    controlling = real and is_controlling_report(entry.dataset_id)
    production_order = real and is_production_order_report(entry.dataset_id)
    qm03 = real and qm03_report.is_qm03_report(entry.dataset_id)
    vcust = real and vcust_report.is_vcust_report(entry.dataset_id)
    me2n = real and is_me2n_report(entry.dataset_id)
    me2j = real and is_me2j_report(entry.dataset_id)
    me2m = real and is_me2m_report(entry.dataset_id)
    mkvz = real and is_mkvz_report(entry.dataset_id)
    va05 = real and is_va05_report(entry.dataset_id)
    selection_report = selection_reports.REPORT_OF.get(entry.dataset_id) if real else None
    own_table = (
        logistics
        or purchasing
        or material_document
        or cji3
        or controlling
        or production_order
        or qm03
        or vcust
        or me2n
        or me2j
        or me2m
        or mkvz
        or va05
        or selection_report is not None
    )
    wide = _wide_columns_if_loaded(c, auth, entry) if real and not own_table else None
    concept_ids: tuple[int, ...]
    key_ids: tuple[int, ...]
    if selection_report is not None:
        resolver = selection_reports.RESOLVER
        dataset_id = entry.dataset_id
        concept_ids, key_ids = (), ()
    elif logistics:
        resolver = LOGISTICS_RESOLVER
        dataset_id = entry.dataset_id
        concept_ids, key_ids = (), ()
    elif purchasing:
        resolver = PURCHASING_RESOLVER
        dataset_id = entry.dataset_id
        concept_ids, key_ids = (), ()
    elif material_document:
        resolver = MATERIAL_DOCUMENT_RESOLVER
        dataset_id = entry.dataset_id
        concept_ids, key_ids = (), ()
    elif cji3:
        resolver = cji3_report.CJI3_RESOLVER
        dataset_id = entry.dataset_id
        concept_ids, key_ids = (), ()
    elif qm03:
        resolver = qm03_report.QM03_RESOLVER
        dataset_id = entry.dataset_id
        concept_ids, key_ids = (), ()
    elif vcust:
        resolver = vcust_report.VCUST_RESOLVER
        dataset_id = entry.dataset_id
        concept_ids, key_ids = (), ()
    elif controlling:
        resolver = CONTROLLING_RESOLVER
        dataset_id = entry.dataset_id
        concept_ids, key_ids = (), ()
    elif production_order:
        # Built on first use, not at import: COOIS reads its columns from
        # the package mapping under `ARCHIVE_DATA_ROOT`.
        #
        # The selection config's base date is a STATED constant
        # (`COOIS_BUSINESS_DATE`); this re-measures it from the mapping
        # here, where the archive genuinely is required. A drifted column
        # order refuses COOIS with a named error rather than filtering on
        # whatever column now holds that id - which would return a
        # plausible-looking wrong result.
        verify_coois_business_date()
        resolver = production_order_resolver_cached()
        dataset_id = entry.dataset_id
        concept_ids, key_ids = (), ()
    elif me2n:
        # The selection config declares ME2N@6400's base date as a stated
        # id (8228); this re-measures it from `me2n_report`. The previous
        # config used the SHARED FI id 1019, which this resolver does not
        # know - measured as `409 SEL_005 UNKNOWN_BUSINESS_COLUMN` on the
        # real request path.
        verify_me2n_business_date()
        resolver = ME2N_RESOLVER
        dataset_id = entry.dataset_id
        concept_ids, key_ids = (), ()
    elif me2j:
        resolver = ME2J_RESOLVER
        dataset_id = entry.dataset_id
        concept_ids, key_ids = (), ()
    elif me2m:
        resolver = ME2M_RESOLVER
        dataset_id = entry.dataset_id
        concept_ids, key_ids = (), ()
    elif mkvz:
        resolver = MKVZ_RESOLVER
        dataset_id = entry.dataset_id
        concept_ids, key_ids = (), ()
    elif va05:
        resolver = VA05_RESOLVER
        dataset_id = entry.dataset_id
        concept_ids, key_ids = (), ()
    elif wide is not None:
        # Every delivered column, from the per-T-Code table. The 13
        # approved concepts keep their registry names; only their
        # physical column differs.
        resolver = PER_TCODE_RESOLVER
        dataset_id = entry.dataset_id
        concept_ids, key_ids = REAL_FI_REPORT_COLUMNS, REAL_FI_KEY_COLUMNS
    elif real:
        # An FI dataset is served ONLY from its own per-T-Code table. The old
        # shared `financial_accounting.line_item` fallback was dropped by
        # revision 0065 (owner, 2026-12-09), so a dataset whose published
        # version has no completed per-T-Code load is refused by name - never
        # answered from an empty or missing table, which would read as "the
        # archive holds nothing".
        if getattr(c, "pool", None) is None:
            raise AppError(
                Category.DATABASE_UNAVAILABLE,
                context={"key": key, "reason": "no_database_pool"},
            )
        raise AppError(
            Category.DATASET_NOT_PUBLISHED,
            detail=(
                f"{entry.t_code} for company {entry.company_code} has no completed "
                "load of its published version in its own table."
            ),
            context={"key": key, "reason": "per_tcode_table_not_loaded"},
        )
    else:
        # The synthetic pilot. `cfg` is already the fixture's OWN
        # configuration (registry key `FBL1N@6400-SYNTHETIC`), so the
        # dataset id no longer has to be swapped onto a real dataset's
        # config - the fixture does not borrow a real dataset's identity.
        resolver = RESOLVER
        dataset_id = entry.dataset_id
        concept_ids, key_ids = FBL1N_SYNTHETIC_COLUMNS, FBL1N_KEY_COLUMNS

    try:
        mode = SelectionMode(body.mode)
    except ValueError as exc:
        raise AppError(
            Category.SELECTION_MODE_UNSUPPORTED,
            context={"mode": body.mode},
        ) from exc

    criteria = SelectionCriteria(
        mode=mode,
        start_date=body.start_date, end_date=body.end_date,
        fy_from=body.fy_from, period_from=body.period_from,
        fy_to=body.fy_to, period_to=body.period_to,
        notification_number=body.notification_number,
    )
    # Raises SelectionValidationError (a ValueError) on bad input; the
    # handler below converts it into a user-correctable problem response.
    from app.selection.modes import SelectionValidationError

    try:
        criteria = validate(criteria, cfg)
    except SelectionValidationError as exc:
        raise AppError(
            Category.SELECTION_INVALID, detail=str(exc),
            context={"key": key},
        ) from exc

    lookup = _REQUIRED_LOOKUPS.get(entry.t_code)
    if mode is SelectionMode.MASTER_DATA and lookup is not None:
        lookup_field, length, label = lookup
        if not _has_required_lookup(lookup_field, length, body.filters):
            raise AppError(
                Category.SELECTION_INVALID,
                detail=f"Enter at least one {label} number using 1 to {length} digits, or use * by itself.",
                context={"key": key, "field": lookup_field},
            )

    field_set = (
        selection_reports.field_set(dataset_id)
        if selection_report is not None
        else logistics_field_set(dataset_id)
        if logistics
        else purchasing_field_set(dataset_id)
        if purchasing
        else material_document_field_set(dataset_id)
        if material_document
        else cji3_report.cji3_field_set(dataset_id)
        if cji3
        else qm03_report.qm03_field_set(dataset_id)
        if qm03
        else vcust_report.vcust_field_set(dataset_id)
        if vcust
        else controlling_field_set(dataset_id)
        if controlling
        else production_order_field_set(dataset_id)
        if production_order
        else me2n_field_set(dataset_id)
        if me2n
        else me2j_field_set(dataset_id)
        if me2j
        else me2m_field_set(dataset_id)
        if me2m
        else mkvz_field_set(dataset_id)
        if mkvz
        else va05_field_set(dataset_id)
        if va05
        else wide_report_fields(entry, wide, period_filtering_enabled=cfg.sap_period_filtering_enabled)
        if wide is not None
        else build_field_set(
            resolver=resolver, dataset_id=dataset_id,
            concept_ids=concept_ids, identifier_ids=key_ids,
            unfilterable=unfilterable_columns(
                period_filtering_enabled=cfg.sap_period_filtering_enabled
            ),
        )
    )
    api_columns = field_set.field_names
    physical = tuple(
        (
            physical_of(f)
            if wide is not None
            else selection_report.physical(f.field) if selection_report is not None
            # Stored under the approved English name itself.
            else f.field if own_table
            else physical_column(f.business_column_id) if real
            else f.field
        )
        for f in field_set.fields
    )
    business_key = tuple(
        resolver.resolve(
            business_column_id=cid, dataset_id=dataset_id
        ).physical_column
        for cid in key_ids
    )
    # The business key is NOT unique in this archive, so it cannot order a
    # keyset on its own. Measured 2026-12-05 on the 100-row synthetic
    # fixture: documents 0000000113 and 0000000114 each appear TWICE with an
    # identical (company, document, fiscal year, line item) tuple - the two
    # deliberate SAME_KEY_OTHER_VALUES pairs the archive requires to be
    # storable (migration 0021 removed the uniqueness constraint on purpose).
    #
    # With a non-unique key the strict predicate `(key) > (cursor)` SKIPS
    # every row whose key EQUALS the cursor. A page ending on the first
    # member of a duplicate pair therefore drops the second member with no
    # error: measured, page sizes 1, 2, 4, 7, 8, 14 and 16 each lost rows
    # (page size 1 lost 2 of 100), while 3, 5, 6, 9-13 and 15 happened to
    # place their boundaries elsewhere and looked correct. That is why the
    # defect was intermittent rather than absent.
    #
    # `fact_id` is the table's surrogate key: bigint, NOT NULL, verified
    # unique (100/100 distinct). Appending it makes the ordering genuinely
    # total. Re-measured across page sizes 1-30: 0 rows lost, 0 repeated.
    # `financial_accounting.line_item.fact_id` is likewise its primary key.
    key_columns = (*business_key, KEYSET_TIEBREAK_COLUMN)
    # The tiebreaker must be SELECTED as well as ordered: the cursor is
    # built from `batch[-1][col]` for each key column, so a key column
    # missing from the projection cannot be read back. It is appended
    # only if the field set does not already carry it.
    if KEYSET_TIEBREAK_COLUMN not in physical:
        physical = (*physical, KEYSET_TIEBREAK_COLUMN)
        api_columns = (*api_columns, KEYSET_TIEBREAK_COLUMN)
    if selection_report is not None:
        report_order = (selection_report.order_column, *key_columns) if selection_report.order_column else key_columns
        derived_filters = (
            {
                selection_reports.ZMM67_SERIAL_FORMAT_FIELD: dict(
                    selection_reports.ZMM67_SERIAL_FORMAT_CONDITIONS
                )
            }
            if entry.t_code == "ZMM67"
            else {}
        )
        return _Prepared(
            entry=entry, cfg=cfg, criteria=criteria, field_set=field_set,
            select_columns=physical, key_columns=report_order, api_columns=api_columns,
            resolver=resolver, table=selection_report.table,
            dataset_scope=(("t_code", entry.t_code), ("company_code", entry.company_code)),
            amount_column=selection_report.amount_column, currency_column=selection_report.currency_column,
            unit_column=selection_report.unit_column,
            quantity_columns=(selection_report.quantity_column,) if selection_report.quantity_column else (),
            derived_filters=derived_filters,
            synthetic=False,
        )
    if logistics:
        # No business key: ZFI114 holds legitimate repeated rows (owner §8),
        # so the surrogate `fact_id` alone orders the keyset - unique by
        # primary key, which is all a keyset needs.
        return _Prepared(
            entry=entry, cfg=cfg, criteria=criteria, field_set=field_set,
            select_columns=physical, key_columns=key_columns,
            api_columns=api_columns, resolver=resolver,
            table=LOGISTICS_TABLE_OF_DATASET[entry.dataset_id],
            unit_column=UNIT_COLUMN,
            quantity_columns=tuple(QUANTITY_COLUMNS),
            synthetic=False,
        )
    if purchasing:
        # No business key is asserted unique, so `fact_id` stays the
        # tiebreaker - but behind the purchase order date, with the
        # dataset's own (t_code, company_code) stated, so the scope index
        # returns rows already in keyset order. Ordered by `fact_id` alone,
        # a narrow selection walked the primary key: January 2019 at plant
        # 6400 discarded 469,347 rows (840 ms) and, under browser load,
        # outran a 5 s wait. The date is NOT NULL in all 626,621 rows, and
        # the mandatory date range excludes NULL in any case, so the row
        # comparison of the keyset is exact. Totals are MONEY, per currency.
        return _Prepared(
            entry=entry, cfg=cfg, criteria=criteria, field_set=field_set,
            select_columns=physical,
            key_columns=(PURCHASING_DATE_COLUMN, KEYSET_TIEBREAK_COLUMN),
            dataset_scope=(
                ("t_code", entry.t_code), ("company_code", entry.company_code),
            ),
            api_columns=api_columns, resolver=resolver,
            table=PURCHASING_TABLE_OF_DATASET[entry.dataset_id],
            amount_column=PURCHASING_AMOUNT_COLUMN,
            currency_column=PURCHASING_CURRENCY_COLUMN,
            # Since 0067 the table stores CNY (RMB kept as evidence in
            # `source_document_currency_code`), so the totals need no re-keying.
            # PO status: the same fixed, derived definitions as ME2N (owner
            # 2026-12-09: ME2K gets ME2N's selection criteria); both tables carry
            # `quantity_still_to_deliver` / `quantity_still_to_invoice`.
            derived_filters={ME2N_PO_STATUS_FIELD: dict(ME2N_PO_STATUS_CONDITIONS)},
            synthetic=False,
        )
    if mkvz:
        # Vendor master data: no date, no totals. Ordered by `fact_id` alone
        # within the dataset scope - `mkvz_scope` (0072) leads with
        # (t_code, company_code), and the table holds 11,712 rows.
        return _Prepared(
            entry=entry, cfg=cfg, criteria=criteria, field_set=field_set,
            select_columns=physical, key_columns=key_columns,
            api_columns=api_columns, resolver=resolver,
            table=MKVZ_TABLE_OF_DATASET[entry.dataset_id],
            dataset_scope=(("t_code", entry.t_code), ("company_code", entry.company_code)),
            amount_column=None, currency_column=None, synthetic=False,
        )
    if va05:
        # Sales orders, no date: keyset (sales order, fact_id) within the
        # dataset scope = index `va05_scope` (0078). Totals sum the DERIVED
        # item value counted once per item (owner: "Count each item once"),
        # per currency - every schedule line repeats its item's value.
        return _Prepared(
            entry=entry, cfg=cfg, criteria=criteria, field_set=field_set,
            select_columns=physical,
            key_columns=(VA05_ORDER_COLUMN, KEYSET_TIEBREAK_COLUMN),
            api_columns=api_columns, resolver=resolver,
            table=VA05_TABLE_OF_DATASET[entry.dataset_id],
            dataset_scope=(("t_code", entry.t_code), ("company_code", entry.company_code)),
            amount_column=VA05_AMOUNT_COLUMN, currency_column=VA05_CURRENCY_COLUMN,
            synthetic=False,
        )
    if vcust:
        return _Prepared(
            entry=entry, cfg=cfg, criteria=criteria, field_set=field_set,
            select_columns=physical, key_columns=key_columns,
            api_columns=api_columns, resolver=resolver, table=vcust_report.REPORT_TABLE,
            dataset_scope=(("t_code", entry.t_code), ("company_code", entry.company_code)),
            amount_column=None, currency_column=None, synthetic=False,
        )
    if qm03:
        return _Prepared(
            entry=entry, cfg=cfg, criteria=criteria, field_set=field_set,
            select_columns=physical, key_columns=key_columns,
            api_columns=api_columns, resolver=resolver, table=qm03_report.REPORT_TABLE,
            dataset_scope=(("t_code", entry.t_code), ("company_code", entry.company_code)),
            amount_column=qm03_report.AMOUNT_COLUMN, currency_column=qm03_report.CURRENCY_COLUMN,
            synthetic=False,
        )
    if cji3:
        return _Prepared(
            entry=entry, cfg=cfg, criteria=criteria, field_set=field_set,
            select_columns=physical,
            key_columns=(cji3_report.DATE_COLUMN, KEYSET_TIEBREAK_COLUMN),
            api_columns=api_columns, resolver=resolver, table=cji3_report.REPORT_TABLE,
            dataset_scope=(("selection_company_code", entry.company_code),),
            amount_column=cji3_report.AMOUNT_COLUMN, currency_column=cji3_report.CURRENCY_COLUMN,
            synthetic=False,
        )
    if material_document:
        # `mb51_scope` is (t_code, company_code, posting_date, fact_id) -
        # MEASURED on the production index list, so the date-led keyset is
        # index-backed and returns rows already in order.
        return _Prepared(
            entry=entry, cfg=cfg, criteria=criteria, field_set=field_set,
            select_columns=physical,
            key_columns=(MATERIAL_DOCUMENT_DATE_COLUMN, KEYSET_TIEBREAK_COLUMN),
            dataset_scope=(
                ("t_code", entry.t_code), ("company_code", entry.company_code),
            ),
            api_columns=api_columns, resolver=resolver,
            table=MATERIAL_DOCUMENT_TABLE_OF_DATASET[entry.dataset_id],
            unit_column=MATERIAL_DOCUMENT_UNIT_COLUMN,
            quantity_columns=(MATERIAL_DOCUMENT_QUANTITY_COLUMN,),
            synthetic=False,
        )
    if controlling:
        # `ksb1_scope` is (t_code, company_code, posting_date, fact_id) -
        # measured, so the keyset is index-backed.
        #
        # ⚠ KSB1 HAS THREE RECONCILED AMOUNT COLUMNS. The
        # controlling-area pair is the default because it is the figure
        # KSB1's own report totals on and carries ONE currency per
        # company; the object- and transaction-currency amounts are served
        # as ordinary columns and are NOT dropped. Interchanging them is
        # `dmshb`-vs-`wrshb` (R-68) in a second T-Code - see
        # `controlling_report`'s docstring.
        return _Prepared(
            entry=entry, cfg=cfg, criteria=criteria, field_set=field_set,
            select_columns=physical,
            key_columns=(CONTROLLING_DATE_COLUMN, KEYSET_TIEBREAK_COLUMN),
            dataset_scope=(
                ("t_code", entry.t_code), ("company_code", entry.company_code),
            ),
            api_columns=api_columns, resolver=resolver,
            table=CONTROLLING_TABLE_OF_DATASET[entry.dataset_id],
            amount_column=CONTROLLING_AMOUNT_COLUMN,
            currency_column=CONTROLLING_CURRENCY_COLUMN,
            synthetic=False,
        )
    if production_order:
        # `coois_scope` is (t_code, company_code, basic_start_date,
        # fact_id) - measured. The index was built FOR this base date,
        # which independently corroborates the owner's GSTRP ruling.
        #
        # ⚠ No amount/currency override: COOIS's published control totals
        # are quantities and dates, not money.
        return _Prepared(
            entry=entry, cfg=cfg, criteria=criteria, field_set=field_set,
            select_columns=physical,
            key_columns=(PRODUCTION_ORDER_DATE_COLUMN, KEYSET_TIEBREAK_COLUMN),
            dataset_scope=(
                ("t_code", entry.t_code), ("company_code", entry.company_code),
            ),
            api_columns=api_columns, resolver=resolver,
            table=PRODUCTION_ORDER_TABLE,
            # Named, never defaulted: the `_Prepared` defaults are FI
            # column names COOIS does not have.
            amount_column=PRODUCTION_ORDER_AMOUNT_COLUMN,
            currency_column=PRODUCTION_ORDER_CURRENCY_COLUMN,
            synthetic=False,
        )
    if me2n:
        # Revision 0066's `me2n_scope` index is (t_code, company_code,
        # purchase_order_date, fact_id), and since 0066 both companies use
        # `purchase_order_date` as the base date, so the keyset is
        # index-ordered for both. RMB is stored as CNY by the package (the
        # source code kept in `source_document_currency_code`), so the
        # totals need no re-keying, as for FI.
        return _Prepared(
            entry=entry, cfg=cfg, criteria=criteria, field_set=field_set,
            select_columns=physical,
            key_columns=(
                me2n_business_date_column(entry.dataset_id),
                KEYSET_TIEBREAK_COLUMN,
            ),
            dataset_scope=(
                ("t_code", entry.t_code), ("company_code", entry.company_code),
            ),
            api_columns=api_columns, resolver=resolver,
            table=ME2N_TABLE_OF_DATASET[entry.dataset_id],
            amount_column=ME2N_AMOUNT_COLUMN,
            currency_column=ME2N_CURRENCY_COLUMN,
            derived_filters={ME2N_PO_STATUS_FIELD: dict(ME2N_PO_STATUS_CONDITIONS)},
            synthetic=False,
        )
    if me2j:
        # Revision 0070's `me2j_scope` index is (t_code, company_code,
        # purchase_order_date, fact_id); the date is NOT NULL in all 374,165
        # rows, so the keyset is index-ordered and exact. Totals are the
        # counted item net value per currency (CNY stored, no re-keying). PO
        # status: the same fixed, derived definitions as ME2N and ME2K.
        return _Prepared(
            entry=entry, cfg=cfg, criteria=criteria, field_set=field_set,
            select_columns=physical,
            key_columns=(ME2J_DATE_COLUMN, KEYSET_TIEBREAK_COLUMN),
            dataset_scope=(
                ("t_code", entry.t_code), ("company_code", entry.company_code),
            ),
            api_columns=api_columns, resolver=resolver,
            table=ME2J_TABLE_OF_DATASET[entry.dataset_id],
            amount_column=ME2J_AMOUNT_COLUMN,
            currency_column=ME2J_CURRENCY_COLUMN,
            derived_filters={ME2N_PO_STATUS_FIELD: dict(ME2N_PO_STATUS_CONDITIONS)},
            synthetic=False,
        )
    if me2m:
        # Revision 0071's `me2m_scope` index is (t_code, company_code,
        # record_source, purchase_order_date, fact_id). The table also holds
        # the package's contract items that ME2M did not list; the scope's
        # third pair keeps them out of the grid AND the totals. One row per
        # item, so the totals are SAP's ME2M net value per currency.
        return _Prepared(
            entry=entry, cfg=cfg, criteria=criteria, field_set=field_set,
            select_columns=physical,
            key_columns=(ME2M_DATE_COLUMN, KEYSET_TIEBREAK_COLUMN),
            dataset_scope=(
                ("t_code", entry.t_code), ("company_code", entry.company_code),
                ME2M_RECORD_SCOPE,
            ),
            api_columns=api_columns, resolver=resolver,
            table=ME2M_TABLE_OF_DATASET[entry.dataset_id],
            amount_column=ME2M_AMOUNT_COLUMN,
            currency_column=ME2M_CURRENCY_COLUMN,
            derived_filters={ME2N_PO_STATUS_FIELD: dict(ME2N_PO_STATUS_CONDITIONS)},
            synthetic=False,
        )
    if wide is not None:
        return _Prepared(
            entry=entry, cfg=cfg, criteria=criteria, field_set=field_set,
            select_columns=physical, key_columns=key_columns,
            api_columns=api_columns, resolver=resolver,
            table=f"{PER_TCODE_SCHEMA}.{wide[0]}",
            amount_column=PER_TCODE_AMOUNT_COLUMN,
            currency_column=PER_TCODE_CURRENCY_COLUMN,
            synthetic=False,
        )
    return _Prepared(
        entry=entry, cfg=cfg, criteria=criteria, field_set=field_set,
        select_columns=physical, key_columns=key_columns,
        api_columns=api_columns, resolver=resolver,
        # Stated, not defaulted: only a dataset DECLARED synthetic is
        # labelled synthetic. Reaching here with anything else is
        # impossible - BLOCKED and UNCLASSIFIED were refused above.
        synthetic=is_synthetic(entry.dataset_id),
    )


@router.post("/reports/{key}/execute")
def execute(
    key: str,
    body: ExecuteRequest,
    auth: Annotated[Authenticated, Depends(current_user)],
    c: Annotated[AppContainer, Depends(container)],
    _csrf: Annotated[None, Depends(verify_csrf)],
) -> dict[str, Any]:
    """Run one historical report and return a page of rows."""
    prepared = _prepare(auth, key, body, c)
    entry, cfg, criteria = prepared.entry, prepared.cfg, prepared.criteria
    field_set = prepared.field_set
    select_columns = prepared.select_columns
    key_columns = prepared.key_columns

    sort_columns = _parse_sort(body.sort, prepared)
    filters = _parse_filters(body.filters, prepared)
    attachment_states = _parse_attachments(body)
    record_attachment_mode = supports_record_filter(entry.dataset_id, prepared.table)
    page_size = validate_page_size(body.page_size)
    cursor = _decode_cursor(body.cursor) if body.cursor else None
    _validate_cursor_ordering(sort_columns, key_columns, cursor)
    attachments: dict[str, Any] = {}

    def build(cur: Any) -> tuple[Any, Any]:
        """Resolve the published version, then build both queries with it.

        Runs on the cursor `_run` owns, so the version read, the grid and
        the totals all share one connection and one snapshot. The SAME
        id goes to both queries: a totals panel scoped to a different
        version than its grid reports a total over rows nobody can see -
        the measured I8 defect, extended to version scope.
        """
        version_id = _require_published_version(cur, entry.dataset_id)
        _require_wide_rows(cur, prepared, version_id)
        try:
            selection_counts = (
                build_attachment_counts(
                    cfg, criteria,
                    table=prepared.table,
                    resolver=prepared.resolver,
                    dataset_version_id=version_id,
                    # The grid's own column filters, so the count beside
                    # each choice is what choosing it would return.
                    filters=filters,
                    projected=select_columns,
                )
                if prepared.table in ATTACHMENT_EXISTS_BY_TABLE
                else None
            )
        except SelectionColumnUnavailableError as exc:
            raise AppError(
                Category.FISCAL_MAPPING_UNVERIFIED, detail=str(exc),
                context={"key": key},
            ) from exc
        if record_attachment_mode:
            attachments.update(_record_attachment_summary(c))
            effective_filters = _with_record_attachment_filter(cur, c, prepared, attachment_states, filters)
            document_states: tuple[str, ...] = ()
        else:
            attachments.update(_attachment_summary(cur, prepared, version_id, selection_counts))
            _require_attachment_evidence(attachments, attachment_states, key)
            _plan_for_attachment_filter(cur, attachment_states)
            effective_filters = filters
            document_states = attachment_states
        spec = QuerySpec(
            table=prepared.table,
            select_columns=select_columns,
            sort_columns=sort_columns,
            key_columns=key_columns,
            page_size=page_size,
            cursor=cursor,
            filters=effective_filters,
            dataset_version_id=version_id,
            attachment_states=document_states,
            dataset_scope=prepared.dataset_scope,
        )
        try:
            return (
                build_select(
                    cfg, criteria, spec, resolver=prepared.resolver
                ),
                # The SAME filters the grid query uses. Measured
                # 2026-12-05: omitting them made the totals panel report
                # 400 rows over four currencies while the grid showed 101
                # under an INR filter. Totals must describe the rows on
                # screen - and the SAME documents the grid keeps (I8).
                _totals_query(
                    cfg, criteria, prepared,
                    filters=effective_filters,
                    version_id=version_id,
                    attachment_states=document_states,
                ),
            )
        except SelectionColumnUnavailableError as exc:
            raise AppError(
                Category.FISCAL_MAPPING_UNVERIFIED, detail=str(exc),
                context={"key": key},
            ) from exc
        except (FilterNotPermittedError, ValueError) as exc:
            # `_parse_filters` already refused this, so reaching here
            # means the two checks disagree. Still a 400, not a 500: the
            # builder's own guard is the one that actually protects the
            # projection, and a user-correctable problem must not be
            # reported as a server fault.
            raise AppError(
                Category.SELECTION_INVALID, detail=str(exc),
                context={"key": key},
            ) from exc

    scope = scope_for_dataset(auth.user, entry.t_code)
    rows, totals, partition_pruning = _run(
        c, build, scope, prepared.api_columns,
        quantity_columns=prepared.quantity_columns,
    )
    if record_attachment_mode and attachment_states:
        attachments["documents"] = {"available": sum(int(item["row_count"]) for item in totals)}

    has_more = len(rows) > page_size
    if has_more:
        rows = rows[:page_size]
    next_cursor = (
        _encode_cursor(tuple(
            # `sort_columns` rather than `spec.sort_columns`: they are
            # the same tuple, and the spec is now built inside the
            # connection so it is deliberately not in scope here.
            # Rows are keyed by API name; the ordering is physical.
            rows[-1][prepared.api_of[col]]
            # EVERY ordering column, as the builder orders them. Built from
            # the sort columns alone it answered page 2 of any sorted
            # result with a 500 (measured 2026-12-06).
            for col in ordering_columns(sort_columns, key_columns)
        ))
        if has_more and rows
        else None
    )

    completeness = dataset_registry.get(entry.dataset_id)
    quantity_meta: dict[str, Any] = {}
    count_meta: dict[str, int] = {}
    totals_note = (
        "Totals are reported per currency over the complete filtered "
        "set. Amounts in different currencies are never added."
    )
    if prepared.unit_column:
        # A QUANTITY report: no currency totals exist to report. `totals`
        # stays an empty list so no client reads per-unit figures as money.
        quantity_meta = {
            "totals_by_unit": totals,
            "quantity_basis": _quantity_basis(prepared),
        }
        # REPLACES the currency note. Measured 2026-12-07: sending it in
        # `quantity_meta` as well as below passed `totals_note` to `ok()`
        # twice, and every ZFI114 run answered GEN_500.
        totals_note = (
            "Quantities are totalled per unit of measure over the "
            "complete filtered set. Quantities in different units are "
            "never added; rows with no unit stated are their own group."
        )
        totals = []
    elif prepared.amount_column is None:
        count_meta["row_count"] = sum(group["row_count"] for group in totals)
        totals = []
        totals_note = "Row count for the complete filtered selection."
    elif prepared.reports_source_currency:
        # Q19: RMB is reported as CNY. Re-keyed AFTER the query, which still
        # groups by the stored source code, so the source code stays the
        # value the column filter matches.
        totals = reporting_currency_totals(totals)
        totals_note += (
            " RMB is reported as CNY (Q19); no amount is converted, and the "
            "grid shows each document's currency code as delivered."
        )
    return ok(
        rows,
        contract_version=CONTRACT_VERSION,
        columns=field_set.to_dict(include_omitted=False)["fields"],
        pagination=pagination_meta(
            page_size=page_size, next_cursor=next_cursor, has_more=has_more
        ),
        totals=totals,
        totals_basis=_totals_basis(prepared),
        # Never a single blended total. Stated in the payload so a client
        # cannot sum the per-currency figures and call it a grand total.
        totals_note=totals_note,
        **quantity_meta,
        **count_meta,
        warnings=[
            {"code": w.code, "message": w.message} for w in criteria.warnings
        ],
        completeness_notices=list(completeness.notices()),
        data_source=prepared.resolver.source.value,
        synthetic=prepared.synthetic,
        partition_pruning=partition_pruning,
        attachments=attachments,
    )


#: An accounting document number as the archive stores it. Checked so a
#: malformed key is a 400 the user can correct, not a query that finds
#: nothing and reads as "this document does not exist".
_DOCUMENT_NUMBER = re.compile(r"^[0-9A-Za-z]{1,20}$")


def _document_table(entry: Any) -> str:
    """The fact table a document is read from - the SAME rule `_prepare`
    applies, so the detail can never read a table execute refuses."""
    if entry.dataset_id in selection_reports.REPORT_OF:
        raise AppError(
            Category.SELECTION_INVALID,
            detail=f"Use the {entry.t_code} selection screen to look up its records.",
            context={"reason": "not_an_accounting_document_report"},
        )
    if cji3_report.is_cji3_report(entry.dataset_id):
        raise AppError(
            Category.SELECTION_INVALID,
            detail="CJI3 uses project cost line items. FI document detail is unavailable here.",
            context={"reason": "not_an_accounting_document_report"},
        )
    if qm03_report.is_qm03_report(entry.dataset_id):
        raise AppError(
            Category.SELECTION_INVALID,
            detail="Use the QM03 report to look up a quality notification by NC Number.",
            context={"reason": "not_an_accounting_document_report"},
        )
    if vcust_report.is_vcust_report(entry.dataset_id):
        raise AppError(
            Category.SELECTION_INVALID,
            detail="Use the VCUST report to search by Customer or Name.",
            context={"reason": "not_an_accounting_document_report"},
        )
    if is_va05_report(entry.dataset_id):
        raise AppError(
            Category.SELECTION_INVALID,
            detail="VA05 records are sales order schedule lines, not accounting "
            "documents: there is no accounting document to look up.",
            context={"reason": "not_an_accounting_document_report"},
        )
    if is_mkvz_report(entry.dataset_id):
        raise AppError(
            Category.SELECTION_INVALID,
            detail="MKVZ records are suppliers, not accounting documents: there is "
            "no accounting document to look up.",
            context={"reason": "not_an_accounting_document_report"},
        )
    if is_purchasing_report(entry.dataset_id):
        raise AppError(
            Category.SELECTION_INVALID,
            detail=(
                f"{entry.t_code} records are purchasing document items, not "
                "accounting documents: there is no accounting document to look up."
            ),
            context={"reason": "not_an_accounting_document_report"},
        )
    if is_logistics_report(entry.dataset_id):
        raise AppError(
            Category.SELECTION_INVALID,
            detail=(
                f"{entry.t_code} records are stock transfers, not accounting "
                "documents: there is no document to look up."
            ),
            context={"reason": "not_an_accounting_document_report"},
        )
    # ⚠ THESE FOUR WOULD OTHERWISE FALL TO THE FINAL `raise`, WHICH SAYS
    # "its report has no approved source mapping" - FALSE for every one of
    # them. They are owner-approved, imported, reconciled and PUBLISHED;
    # they simply are not accounting-document reports, so there is no
    # accounting document to look up. Measured 2026-12-08:
    # `is_executable_real` is False for MB51_6400, KSB1_1885, KSB1_6400,
    # COOIS_6400, ME2N_6400 and ME2N_1885, so none of them reached
    # `REAL_FI_TABLE` - the defect was a MISLEADING REFUSAL, not a
    # wrong-table read. A refusal that misstates the reason sends the user
    # (or an administrator) to look for a missing mapping that is not
    # missing.
    if is_material_document_report(entry.dataset_id):
        raise AppError(
            Category.SELECTION_INVALID,
            detail=(
                f"{entry.t_code} records are material document items, not "
                "accounting documents: there is no accounting document to "
                "look up."
            ),
            context={"reason": "not_an_accounting_document_report"},
        )
    if is_controlling_report(entry.dataset_id):
        raise AppError(
            Category.SELECTION_INVALID,
            detail=(
                f"{entry.t_code} records are controlling line items, not "
                "accounting documents: there is no accounting document to "
                "look up."
            ),
            context={"reason": "not_an_accounting_document_report"},
        )
    if is_production_order_report(entry.dataset_id):
        raise AppError(
            Category.SELECTION_INVALID,
            detail=(
                f"{entry.t_code} records are production orders, not "
                "accounting documents: there is no accounting document to "
                "look up."
            ),
            context={"reason": "not_an_accounting_document_report"},
        )
    if (
        is_me2n_report(entry.dataset_id)
        or is_me2j_report(entry.dataset_id)
        or is_me2m_report(entry.dataset_id)
    ):
        raise AppError(
            Category.SELECTION_INVALID,
            detail=(
                f"{entry.t_code} records are purchasing document items, not "
                "accounting documents: there is no accounting document to "
                "look up."
            ),
            context={"reason": "not_an_accounting_document_report"},
        )
    if is_executable_real(entry.dataset_id):
        # FI line items live in one table per T-Code since 2026-12-09
        # (revision 0061), and execute reads them there. Returning the old
        # shared table here made EVERY FBL document detail - and with it
        # the attachment list - answer "not found" for documents the grid
        # had just shown. Measured 2026-12-09: FBL1N@1885 1900000608/2022.
        per_tcode = TABLE_OF_TCODE.get(entry.t_code)
        if per_tcode is not None:
            return f"{PER_TCODE_SCHEMA}.{per_tcode}"
        raise AppError(
            Category.SELECTION_INVALID,
            detail=f"{entry.t_code} has no per-T-Code table to look documents up in.",
            context={"reason": "no_per_tcode_table"},
        )
    if entry.t_code == "FBL1N":
        return SYNTHETIC_TABLE_QUALIFIED
    raise AppError(
        Category.SELECTION_INVALID,
        detail=(
            f"{entry.t_code} cannot be executed yet: its report has no "
            "approved source mapping."
        ),
        context={"reason": "no_approved_source_mapping"},
    )


#: Most distinct values one tick-list returns. Measured: ME2N's largest is
#: 40 plants; a list past this is not a tick-list and is refused rather
#: than silently cut short.
MAX_VALUE_LIST: Final = 500

#: A larger, STATED cap for a field whose real population exceeds the default.
#: WBS element: 8,977 distinct values in ME2J@6400 (measured 2026-12-09); the
#: screen's tick-list has a search box and renders only the matches.
VALUE_LIST_LIMITS: Final[dict[str, int]] = {"wbs_element_code": 20_000}


@router.get("/reports/{key}/values/{field}")
def field_values(
    key: str,
    field: str,
    auth: Annotated[Authenticated, Depends(current_user)],
    c: Annotated[AppContainer, Depends(container)],
) -> dict[str, Any]:
    """The distinct values of one allow-listed column, for a tick-list.

    Read from the PUBLISHED version only, under the caller's own RLS
    session, exactly like execute - so the list never names a value from
    an unpublished import. Only columns a report declares as tick-list
    fields are served; any other field is refused, never answered from an
    arbitrary column.
    """
    entry = _require_entry(auth, key)
    tables = {
        **ME2N_TABLE_OF_DATASET, **PURCHASING_TABLE_OF_DATASET,
        **ME2J_TABLE_OF_DATASET, **ME2M_TABLE_OF_DATASET, **MKVZ_TABLE_OF_DATASET,
    }
    # Each report lists only the fields its own selection screen offers.
    allowed: tuple[str, ...] = ()
    if is_me2n_report(entry.dataset_id) or (
        entry.t_code == "ME2K" and is_purchasing_report(entry.dataset_id)
    ):
        allowed = ME2N_PICKLIST_FIELDS
    elif is_me2j_report(entry.dataset_id):
        allowed = ME2J_PICKLIST_FIELDS
    elif is_me2m_report(entry.dataset_id):
        allowed = ME2M_PICKLIST_FIELDS
    elif is_mkvz_report(entry.dataset_id):
        allowed = MKVZ_PICKLIST_FIELDS
    if field not in allowed:
        raise AppError(
            Category.SELECTION_INVALID,
            detail=f"{field!r} has no value list for {entry.t_code}.",
            context={"key": key, "field": field, "reason": "no_value_list"},
        )
    pool = getattr(c, "pool", None)
    if pool is None:
        raise AppError(
            Category.DATABASE_UNAVAILABLE,
            context={"reason": "no_connection_pool_configured"},
        )
    schema, name = tables[entry.dataset_id].split(".")
    limit = VALUE_LIST_LIMITS.get(field, MAX_VALUE_LIST)
    # ME2M's table also holds contract items ME2M did not list: the list
    # offers only values of the rows the report shows.
    extra_scope = (
        ME2M_RECORD_SCOPE if is_me2m_report(entry.dataset_id) else None
    )
    with pool.connection() as conn, conn.cursor() as cur:
        apply_session_scope(cur, scope_for_dataset(auth.user, entry.t_code))
        version_id = _require_published_version(cur, entry.dataset_id)
        cur.execute(
            psycopg_sql.SQL(
                "SELECT {col}, count(*) FROM {tbl} "
                "WHERE dataset_version_id = %(v)s AND t_code = %(t)s "
                "AND company_code = %(company)s AND {col} IS NOT NULL "
                "{extra}GROUP BY 1 ORDER BY 1 LIMIT %(limit)s"
            ).format(
                col=psycopg_sql.Identifier(field),
                tbl=psycopg_sql.Identifier(schema, name),
                extra=(
                    psycopg_sql.SQL("AND {c} = %(extra)s ").format(
                        c=psycopg_sql.Identifier(extra_scope[0]))
                    if extra_scope is not None else psycopg_sql.SQL("")
                ),
            ),
            {
                "v": version_id, "t": entry.t_code,
                "company": entry.company_code, "limit": limit + 1,
                "extra": extra_scope[1] if extra_scope is not None else None,
            },
        )
        found = cur.fetchall()
    if len(found) > limit:
        raise AppError(
            Category.SELECTION_INVALID,
            detail=f"{field!r} has more than {limit} values; use a typed list.",
            context={"key": key, "field": field, "reason": "value_list_too_long"},
        )
    return ok(
        [{"value": v, "row_count": n} for v, n in found],
        contract_version=CONTRACT_VERSION,
        field=field,
        correlation_id=_correlation_id(),
    )


@router.get("/reports/{key}/document")
def document_detail(
    key: str,
    company_code: str,
    document_number: str,
    fiscal_year: Annotated[int, Query(ge=1990, le=2100)],
    auth: Annotated[Authenticated, Depends(current_user)],
    c: Annotated[AppContainer, Depends(container)],
) -> dict[str, Any]:
    """Provenance and attachment evidence for ONE accounting document.

    What the row-detail panel shows beside the row's own values: which
    import run, source file and mapping produced the document's line
    items in the PUBLISHED version, and what the attachment evidence
    records for it. Every value is read from the database under the
    caller's own RLS scope; nothing is computed or inferred here.

    Read-only by construction (a GET with no write path). Authorised as
    execute is - the (company, T-Code) pair, then a session that cannot
    bypass row security - so a document outside the caller's scope is
    indistinguishable from one that does not exist.
    """
    entry = _require_entry(auth, key)
    table = _document_table(entry)
    if not _DOCUMENT_NUMBER.fullmatch(document_number):
        raise AppError(
            Category.SELECTION_INVALID,
            detail="An accounting document number is 1-20 letters or digits.",
            context={"key": key, "reason": "malformed_document_number"},
        )
    not_found = AppError(
        Category.NOT_FOUND,
        detail=(
            "No line item of this document is in the published version of "
            "this dataset within your access."
        ),
        context={"key": key},
    )
    # A report is one company's dataset: another company's document is not
    # in it, whatever the caller may hold elsewhere.
    if company_code != entry.company_code:
        raise not_found

    pool = getattr(c, "pool", None)
    if pool is None:
        raise AppError(
            Category.DATABASE_UNAVAILABLE,
            context={"reason": "no_connection_pool_configured"},
        )
    schema, name = table.split(".")
    doc = {
        "company_code": company_code,
        "document_number": document_number,
        "fiscal_year": fiscal_year,
    }
    with pool.connection() as conn, conn.cursor() as cur:
        apply_session_scope(cur, scope_for_dataset(auth.user, entry.t_code))
        version_id = _require_published_version(cur, entry.dataset_id)
        cur.execute(
            psycopg_sql.SQL(
                "SELECT import_run_id, source_file_id, mapping_version, count(*) "
                "FROM {} WHERE dataset_version_id = %(v)s "
                "AND company_code = %(company_code)s "
                "AND accounting_document_number = %(document_number)s "
                "AND fiscal_year = %(fiscal_year)s "
                "GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"
            ).format(psycopg_sql.Identifier(schema, name)),
            {"v": version_id, **doc},
        )
        groups = cur.fetchall()
        if not groups:
            raise not_found
        runs = sorted({g[0] for g in groups if g[0]})
        cur.execute(
            "SELECT import_run_id, relative_path, content_sha256, extraction_run "
            "FROM sap_config.import_run_claim WHERE import_run_id = ANY(%s) "
            "ORDER BY import_run_id",
            (runs,),
        )
        claims = {
            r[0]: {"relative_path": r[1], "content_sha256": r[2], "extraction_run": r[3]}
            for r in cur.fetchall()
        }
        cur.execute(
            "SELECT mapping_version, published_at FROM sap_config.dataset_version "
            "WHERE dataset_version_id = %s",
            (version_id,),
        )
        version_row = cur.fetchone()
        attachments = _document_attachments(cur, table, version_id, doc)

    return ok(
        {
            "document": {**doc, "line_items": sum(int(g[3]) for g in groups)},
            "provenance": {
                "dataset_version_id": version_id,
                "published_at": (
                    version_row[1].isoformat() if version_row and version_row[1] else None
                ),
                "sources": [
                    {
                        "import_run_id": g[0],
                        "source_file_id": g[1],
                        "mapping_version": g[2],
                        "line_items": int(g[3]),
                        # Absent, never invented, when the run has no claim
                        # row (the synthetic fixture predates claims).
                        **claims.get(g[0], {}),
                    }
                    for g in groups
                ],
            },
            "attachments": attachments,
        },
        contract_version=CONTRACT_VERSION,
    )

#: ME2M's attachment table (revision 0079) and what each link type is keyed on.
_ME2M_ATTACHMENT_TABLE: Final = "materials_management.me2m_attachment"
_ME2M_LINK_LABELS: Final[dict[str, str]] = {
    "BUS2012": "purchase_order",
    "LFA1": "vendor",
    "LFM1": "vendor_purchasing_organization",
    "LFB1": "vendor_company_code",
    "BUS1001006": "material",
}
_ME2M_AVAILABILITY: Final[dict[str, str]] = {
    "downloaded": "AVAILABLE",
    "note_text_saved": "AVAILABLE",
    "listed": "LISTED",
    "not_downloaded": "NOT_DELIVERED",
}


def me2m_link_keys(
    document_number: str, company_code: str,
    vendors: set[tuple[str, str]], materials: set[str],
) -> list[tuple[str, str]]:
    """(SAP object type, object key) of every object whose attachments a purchase
    order's rows reach. Pure.

    Keys as SAP's link table holds them, measured 2026-12-09: a purchase order and a
    vendor zero-padded to 10 digits; LFM1 = vendor + purchasing organization; LFB1 =
    vendor + company code; a material verbatim. Matched on the key, never on the
    package's PO list, which is cut at 50 POs on 416 entries.
    """
    keys = [("BUS2012", document_number.zfill(10))]
    for vendor, organization in sorted(vendors):
        if not vendor:
            continue
        padded = vendor.zfill(10)
        keys.append(("LFA1", padded))
        keys.append(("LFB1", padded + company_code))
        if organization:
            keys.append(("LFM1", padded + organization))
    keys.extend(("BUS1001006", m) for m in sorted(materials) if m)
    return sorted(set(keys))


@router.get("/reports/{key}/purchase-order")
def purchase_order_detail(
    key: str,
    document_number: str,
    auth: Annotated[Authenticated, Depends(current_user)],
    c: Annotated[AppContainer, Depends(container)],
) -> dict[str, Any]:
    """The attachments a purchase order's ME2M rows reach, grouped by what SAP
    attached them to: the purchase order itself, its vendor, or its material.

    Owner 2026-12-09: "next me2m attachments screen". Read under the caller's own
    session from the PUBLISHED version only, like execute. A file withheld by the
    owner is listed with its reason and is never offered for opening.
    """
    entry = _require_entry(auth, key)
    if not is_me2m_report(entry.dataset_id):
        raise AppError(
            Category.SELECTION_INVALID,
            detail=f"{entry.t_code} has no purchase order attachment view.",
            context={"key": key, "reason": "no_purchase_order_view"},
        )
    if not _DOCUMENT_NUMBER.fullmatch(document_number):
        raise AppError(
            Category.SELECTION_INVALID,
            detail="A purchasing document number is 1-20 letters or digits.",
            context={"key": key, "reason": "malformed_document_number"},
        )
    pool = getattr(c, "pool", None)
    if pool is None:
        raise AppError(
            Category.DATABASE_UNAVAILABLE,
            context={"reason": "no_connection_pool_configured"},
        )
    scope_column, scope_value = ME2M_RECORD_SCOPE
    with pool.connection() as conn, conn.cursor() as cur:
        apply_session_scope(cur, scope_for_dataset(auth.user, entry.t_code))
        version_id = _require_published_version(cur, entry.dataset_id)
        cur.execute(
            psycopg_sql.SQL(
                "SELECT vendor_code, purchasing_organization_code, material_code, "
                "vendor_or_supplying_plant, count(*) FROM {tbl} "
                "WHERE dataset_version_id = %(v)s AND t_code = %(t)s "
                "AND company_code = %(company)s AND {scope} = %(scope)s "
                "AND purchasing_document_number = %(po)s GROUP BY 1, 2, 3, 4"
            ).format(
                tbl=psycopg_sql.Identifier(*ME2M_TABLE_OF_DATASET[entry.dataset_id].split(".")),
                scope=psycopg_sql.Identifier(scope_column),
            ),
            {"v": version_id, "t": entry.t_code, "company": entry.company_code,
             "scope": scope_value, "po": document_number},
        )
        rows = cur.fetchall()
        if not rows:
            raise AppError(
                Category.NOT_FOUND,
                detail="This purchase order is not in the published version of this dataset.",
                context={"key": key},
            )
        keys = me2m_link_keys(
            document_number, entry.company_code,
            {(r[0] or "", r[1] or "") for r in rows}, {r[2] for r in rows if r[2]},
        )
        cur.execute(
            "SELECT attachment_id, sap_object_type, object_key, attachment_status, "
            "attachment_kind, attachment_title, created_on_date, archive_relative_path, "
            "size_bytes, status_reason, download_withheld, download_withheld_reason, "
            "linked_item_count "
            "FROM materials_management.me2m_attachment "
            "WHERE line_item_version_id = %(v)s AND company_code = %(company)s "
            "AND (sap_object_type, object_key) IN "
            "(SELECT * FROM unnest(%(types)s::text[], %(keys)s::text[])) "
            "ORDER BY sap_object_type, object_key, entry_number NULLS LAST, source_record_number",
            {"v": version_id, "company": entry.company_code,
             "types": [k[0] for k in keys], "keys": [k[1] for k in keys]},
        )
        found = cur.fetchall()
    vendor_names = sorted({r[3] for r in rows if r[3]})
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in found:
        availability = _ME2M_AVAILABILITY[r[3]]
        groups.setdefault((r[1], r[2]), []).append({
            "attachment_id": r[0],
            "title": r[5],
            "type": r[4],
            "created_date": r[6].isoformat() if r[6] else None,
            "availability": availability,
            "size_bytes": r[8],
            "sap_message": r[9],
            "withheld": bool(r[10]),
            "withheld_reason": r[11],
            "linked_item_count": r[12],
            "inline": (not r[10]) and _previewable(r[7], availability),
        })
    return ok(
        {
            "purchase_order": {
                "company_code": entry.company_code,
                "document_number": document_number,
                "items": sum(int(r[4]) for r in rows),
                "vendors": vendor_names,
            },
            "links": [
                {"linked_to": _ME2M_LINK_LABELS[t], "object_key": k, "files": files}
                for (t, k), files in sorted(
                    groups.items(), key=lambda g: (list(_ME2M_LINK_LABELS).index(g[0][0]), g[0][1]))
            ],
            "basis": (
                "SAP's attachment links (GOS) of the purchase order, its vendor and its "
                "material, as delivered with the ME2M extraction. Archive-server documents "
                "(ArchiveLink) were not checked."
            ),
        },
        contract_version=CONTRACT_VERSION,
    )


def _me2m_attachment_row(cur: Any, entry: Any, attachment_id: int) -> tuple[Any, ...] | None:
    version_id = _require_published_version(cur, entry.dataset_id)
    cur.execute(
        "SELECT attachment_status, archive_relative_path, size_bytes, content_sha256, "
        "import_run_id, source_file_id, download_withheld "
        "FROM materials_management.me2m_attachment "
        "WHERE attachment_id = %(id)s AND line_item_version_id = %(v)s "
        "AND t_code = %(t)s AND company_code = %(company)s",
        {"id": attachment_id, "v": version_id, "t": entry.t_code,
         "company": entry.company_code},
    )
    row: tuple[Any, ...] | None = cur.fetchone()
    return row


def _previewable(relative_path: str | None, availability: str) -> bool:
    """Can a browser DISPLAY this file, rather than download it?

    The single source of truth is `serving.INLINE_MEDIA_TYPES`, the same
    dict the download route uses to set `Content-Disposition`. A second
    list of extensions in the UI would drift from it, and the screen
    would offer a preview the server answers as a download.

    The extension comes from the STORED FILENAME, never from
    `attachment_title`: the title is free SAP text and often carries no
    extension at all.

    A file that is not AVAILABLE is never previewable - there is nothing
    to show, and `NOT_DELIVERED` is withheld from the UI entirely.
    """
    from app.attachments.serving import INLINE_MEDIA_TYPES

    if availability != "AVAILABLE" or not relative_path:
        return False
    return PurePosixPath(relative_path).suffix.lower() in INLINE_MEDIA_TYPES


def _document_attachments(
    cur: Any, table: str, version_id: str, doc: dict[str, Any]
) -> dict[str, Any]:
    """The document's attachment evidence, in the four-state vocabulary.

    `recorded: false` carries the REASON, never a state: a dataset or
    document with no evidence must not read as "no attachment".
    """
    if table not in ATTACHMENT_DOCUMENT_COLUMN_BY_TABLE:
        return {
            "recorded": False,
            "note": "Attachment status was not delivered for this dataset.",
        }
    cur.execute(
        "SELECT attachment_state, evidence_basis, evidence_scope, attachment_count "
        "FROM financial_accounting.document_attachment_state WHERE line_item_version_id = %(v)s "
        "AND company_code = %(company_code)s "
        "AND accounting_document_number = %(document_number)s "
        "AND fiscal_year = %(fiscal_year)s",
        {"v": version_id, **doc},
    )
    state = cur.fetchone()
    if state is None:
        return {
            "recorded": False,
            "note": (
                "No attachment evidence has been imported for this document in "
                "the published version."
            ),
        }
    cur.execute(
        "SELECT line_item_numbers, attachment_title, attachment_type, "
        "attachment_created_date, availability, size_bytes, sap_message, "
        "attachment_id, archive_relative_path "
        "FROM financial_accounting.document_attachment WHERE line_item_version_id = %(v)s "
        "AND company_code = %(company_code)s "
        "AND accounting_document_number = %(document_number)s "
        "AND fiscal_year = %(fiscal_year)s ORDER BY source_record_number",
        {"v": version_id, **doc},
    )
    return {
        "recorded": True,
        "state": _ATTACHMENT_API_OF[state[0]],
        "basis": state[1],
        "scope": state[2],
        # NULL for UNKNOWN: the count was never established, not zero.
        "count": state[3],
        "meaning": _ATTACHMENT_BASIS_TEXT.get((state[0], state[1], state[2]), ""),
        "files": [
            {
                "line_items": r[0],
                "title": r[1],
                "type": r[2],
                "created_date": r[3].isoformat() if r[3] else None,
                "availability": r[4],
                "size_bytes": r[5],
                "sap_message": r[6],
                # The handle for `GET /reports/{key}/attachments/{id}`.
                # Given for every file; only AVAILABLE ones can be served.
                "attachment_id": r[7],
                # Whether a browser can DISPLAY this type, so the UI can
                # preview it instead of downloading it.
                #
                # ⚠ DERIVED FROM THE SERVER'S OWN `INLINE_MEDIA_TYPES`,
                # never a second list in the UI. The route already
                # decides `Content-Disposition: inline` from that dict;
                # a client-side copy of the extensions would drift, and
                # the UI would offer a preview the server answers as a
                # download (or refuse to preview one it would display).
                # Measured 2026-12-07 over the 8,805-file store: 3,227
                # are previewable (.pdf 3,055, images 172) and 5,578 are
                # not - .msg alone is 4,290 - so this is the majority
                # case, not an edge one.
                "inline": _previewable(r[8], r[4]),
            }
            for r in cur.fetchall()
        ],
    }


def _trace_attachments_for_row(
    c: AppContainer, auth: Authenticated, entry: Any, sequence: int, line: int,
) -> list[TraceAttachment]:
    root = c.settings.archive_data_root
    if root is None:
        raise AppError(
            Category.FILE_NOT_FOUND, detail="Attachment files are not configured on this server.",
        )
    pool = c.pool
    if pool is None:
        raise AppError(Category.DATABASE_UNAVAILABLE)
    with pool.connection() as conn, conn.cursor() as cur:
        apply_session_scope(cur, scope_for_dataset(auth.user, entry.t_code))
        version = _require_published_version(cur, TRACE_DATASET)
        cur.execute(
            "SELECT vendor_number, component_material_number, final_material_number, "
            "purchasing_document_number FROM custom_reports.zqm36 "
            "WHERE dataset_version_id = %s AND company_code = %s "
            "AND tree_sequence_id = %s AND tree_line_number = %s",
            (version, entry.company_code, sequence, line),
        )
        row = cur.fetchone()
    if row is None:
        raise AppError(Category.NOT_FOUND, detail="This trace row is not in the published report.")
    vendor, component_material, final_material, purchase_order = row
    try:
        return attachments_for_trace_row(
            root, vendor=vendor, component_material=component_material,
            final_material=final_material, purchase_order=purchase_order,
        )
    except (OSError, ValueError) as exc:
        raise AppError(
            Category.FILE_NOT_FOUND, detail="The ZQM36 attachment index is unavailable.",
            context={"reason": "trace_attachment_index_unavailable"},
        ) from exc


@router.get("/reports/{key}/trace-attachments")
def trace_attachments(
    key: str,
    tree_sequence_id: Annotated[int, Query(ge=1, le=2**31 - 1)],
    tree_line_number: Annotated[int, Query(ge=1, le=2**31 - 1)],
    auth: Annotated[Authenticated, Depends(current_user)],
    c: Annotated[AppContainer, Depends(container)],
) -> dict[str, Any]:
    from app.auth.authorization import authorize_attachment

    authorize_attachment(auth.user)
    entry = _require_entry(auth, key)
    if entry.dataset_id != TRACE_DATASET:
        raise AppError(Category.NOT_FOUND)
    files = _trace_attachments_for_row(c, auth, entry, tree_sequence_id, tree_line_number)
    return ok(
        [
            {
                "attachment_id": file.attachment_id,
                "title": PurePosixPath(file.relative_path).name,
                "linked_to": file.linked_to,
                "object_key": file.object_key,
                "size_bytes": file.size_bytes,
                "inline": _previewable(file.relative_path, "AVAILABLE"),
            }
            for file in files
        ],
        contract_version=CONTRACT_VERSION,
    )


@router.get("/reports/{key}/attachments/{attachment_id}")
def attachment_file(
    key: str,
    attachment_id: Annotated[int, FastApiPath(ge=1)],
    auth: Annotated[Authenticated, Depends(current_user)],
    c: Annotated[AppContainer, Depends(container)],
    tree_sequence_id: Annotated[int | None, Query(ge=1, le=2**31 - 1)] = None,
    tree_line_number: Annotated[int | None, Query(ge=1, le=2**31 - 1)] = None,
) -> Response:
    """One delivered attachment file, for viewing in the browser.

    Owner request 2026-12-07: open an attachment from the row detail.

    Read-only (a GET with no write path), and refused unless EVERY check
    passes, in this order:

    1. the role permission to view attachments (`authorize_attachment`,
       as export checks its own permission first) - a caller without it
       learns nothing about whether the file exists;
    2. the (company, T-Code) dataset, exactly as execute authorises it;
    3. the attachment row, read under the caller's row-security scope for
       this dataset's PUBLISHED version - another company's attachment, or
       one of an unpublished version, is indistinguishable from none;
    4. `AVAILABLE` evidence: "recorded, not delivered" is answered as
       such (FILE_002), never as a missing file;
    5. the file itself: inside the archive root, the recorded size, and the
       recorded SHA-256, re-measured now (`app.attachments.serving`).

    A PDF or image opens inline; any other type downloads, because an
    archived HTML or SVG rendered on this origin could run script with the
    user's session.
    """
    from app.auth.authorization import authorize_attachment

    authorize_attachment(auth.user)
    entry = _require_entry(auth, key)
    not_found = AppError(Category.FILE_NOT_FOUND, context={"key": key})
    if entry.dataset_id == TRACE_DATASET:
        if tree_sequence_id is None or tree_line_number is None:
            raise not_found
        files = _trace_attachments_for_row(c, auth, entry, tree_sequence_id, tree_line_number)
        for file in files:
            if file.attachment_id == attachment_id:
                return _serve_attachment(
                    key, attachment_id, c.settings.archive_data_root, file.relative_path,
                    file.size_bytes, file.sha256, True,
                )
        raise not_found
    me2m = is_me2m_report(entry.dataset_id)
    if not me2m and _document_table(entry) not in ATTACHMENT_DOCUMENT_COLUMN_BY_TABLE:
        raise not_found
    data_root = c.settings.archive_data_root
    if data_root is None:
        raise AppError(
            Category.FILE_NOT_FOUND,
            detail="Attachment files are not configured on this server.",
            context={"key": key, "reason": "archive_data_root_not_configured"},
        )
    pool = getattr(c, "pool", None)
    if pool is None:
        raise AppError(
            Category.DATABASE_UNAVAILABLE,
            context={"reason": "no_connection_pool_configured"},
        )
    me2m_row: tuple[Any, ...] | None = None
    row: tuple[Any, ...] | None = None
    with pool.connection() as conn, conn.cursor() as cur:
        apply_session_scope(cur, scope_for_dataset(auth.user, entry.t_code))
        if me2m:
            me2m_row = _me2m_attachment_row(cur, entry, attachment_id)
        else:
            version_id = _require_published_version(cur, entry.dataset_id)
            cur.execute(
                "SELECT availability, archive_relative_path, size_bytes, "
                "content_sha256, import_run_id, source_file_id "
                "FROM financial_accounting.document_attachment "
                "WHERE attachment_id = %(id)s AND line_item_version_id = %(v)s "
                "AND t_code = %(t_code)s AND company_code = %(company_code)s",
                {"id": attachment_id, "v": version_id, "t_code": entry.t_code,
                 "company_code": entry.company_code},
            )
            row = cur.fetchone()
    # The connection is returned BEFORE any file is read: hashing a file
    # must never hold a pooled connection.
    if me2m:
        if me2m_row is None:
            raise not_found
        status, relative_path, size_bytes, sha256, run_id, source_file_id, withheld = me2m_row
        if withheld:
            # Owner 2026-12-09: kept as evidence, never served - checked BEFORE
            # the file is touched, so its bytes are never read for a request.
            raise AppError(Category.FILE_WITHHELD,
                           context={"key": key, "attachment_id": attachment_id})
        if _ME2M_AVAILABILITY[status] != "AVAILABLE":
            raise AppError(Category.ATTACHMENT_NOT_DELIVERED, context={"key": key})
        return _serve_attachment(
            key, attachment_id, data_root, relative_path, size_bytes, sha256,
            bool(run_id and source_file_id))
    if row is None:
        raise not_found
    availability, relative_path, size_bytes, sha256, run_id, source_file_id = row
    if availability != "AVAILABLE":
        raise AppError(Category.ATTACHMENT_NOT_DELIVERED, context={"key": key})
    return _serve_attachment(
        key, attachment_id, data_root, relative_path, size_bytes, sha256,
        bool(run_id and source_file_id))


def _serve_attachment(
    key: str, attachment_id: int, data_root: Any, relative_path: str | None,
    size_bytes: int | None, sha256: str | None, source_identity_verified: bool,
) -> Response:
    """Re-measure one recorded file and answer it - the one place a file is served."""
    from app.attachments.availability import Availability
    from app.attachments.serving import EXECUTABLE_SUFFIXES, resolve_attachment

    if relative_path and PurePosixPath(relative_path).suffix.lower() in EXECUTABLE_SUFFIXES:
        raise AppError(Category.FILE_WITHHELD, context={"key": key, "attachment_id": attachment_id})

    servable = resolve_attachment(
        data_root=data_root,
        relative_path=relative_path,
        recorded_size=size_bytes,
        recorded_sha256=sha256,
        document_relationship_verified=True,
        source_identity_verified=source_identity_verified,
    )
    verdict = servable.verdict
    if verdict.availability is Availability.CORRUPT:
        raise AppError(
            Category.FILE_CORRUPT,
            context={"key": key, "attachment_id": attachment_id,
                     "reason": verdict.reason_code},
        )
    if servable.content is None:
        raise AppError(
            Category.FILE_NOT_FOUND,
            context={"key": key, "attachment_id": attachment_id,
                     "reason": verdict.reason_code},
        )
    disposition = "inline" if servable.inline else "attachment"
    return Response(
        content=servable.content,
        media_type=servable.media_type,
        headers={
            "Content-Disposition": (
                f"{disposition}; filename*=UTF-8''{quote(servable.filename)}"
            ),
            "X-Content-Type-Options": "nosniff",
            # An archived document is confidential data: never cached by a
            # shared proxy, and not kept by the browser after the session.
            "Cache-Control": "private, no-store",
        },
    )


def _totals_query(
    cfg: Any,
    criteria: SelectionCriteria,
    prepared: _Prepared,
    *,
    filters: tuple[ColumnFilter, ...],
    version_id: str,
    attachment_states: tuple[str, ...],
) -> BuiltQuery:
    """The report's totals query: per unit for a quantity report, per
    currency otherwise. ONE choice, used by execute AND export, so the
    export's row count cannot come from a query the grid does not use.
    Either shape has `row_count` as its second column."""
    if prepared.unit_column:
        return build_quantity_totals(
            cfg, criteria,
            table=prepared.table,
            unit_column=prepared.unit_column,
            quantity_columns=prepared.quantity_columns,
            resolver=prepared.resolver,
            dataset_version_id=version_id,
            filters=filters,
            projected=prepared.select_columns,
            attachment_states=attachment_states,
            dataset_scope=prepared.dataset_scope,
        )
    return build_totals(
        cfg, criteria,
        table=prepared.table,
        amount_column=prepared.amount_column,
        currency_column=prepared.currency_column,
        resolver=prepared.resolver,
        dataset_version_id=version_id,
        filters=filters,
        projected=prepared.select_columns,
        attachment_states=attachment_states,
        dataset_scope=prepared.dataset_scope,
    )


def _quantity_basis(prepared: _Prepared) -> dict[str, Any]:
    """Which columns a quantity report totals, by their grid labels."""
    fields = {
        f["field"]: f
        for f in prepared.field_set.to_dict(include_omitted=False)["fields"]
    }
    unit = fields.get(prepared.unit_column or "")
    return {
        "unit_field": unit["field"] if unit else None,
        "unit_label": unit["label"] if unit else None,
        "quantities": [
            {"field": q, "label": fields[q]["label"]}
            for q in prepared.quantity_columns
            if q in fields
        ],
    }


def _totals_basis(prepared: _Prepared) -> dict[str, Any]:
    """WHICH amount the totals sum, and which grid column they group by.

    R-68: an amount is meaningless without its currency basis, and this
    report family sums different amounts per dataset - the company
    currency for the approved FI datasets, the transaction currency for
    the FBL1N pilot. Stated here so a client names the basis from the
    server's own descriptor instead of guessing it.

    `currency_field` is the grid column a client may filter to isolate
    one currency. It is given ONLY when that column is projected and
    filterable, so isolating a currency is the ordinary column filter -
    the same path that already scopes the grid, the totals and the
    export identically (I8) - never a second mechanism beside it.
    """
    fields = {
        f["field"]: f
        for f in prepared.field_set.to_dict(include_omitted=False)["fields"]
    }
    amount = fields.get(prepared.api_of.get(prepared.amount_column or "", ""))
    currency = fields.get(prepared.api_of.get(prepared.currency_column or "", ""))
    return {
        "amount_field": amount["field"] if amount else None,
        "amount_label": amount["label"] if amount else None,
        "currency_field": (
            currency["field"] if currency and currency["filterable"] else None
        ),
        "currency_label": currency["label"] if currency else None,
    }


#: Columns whose filtering depends on verified fiscal semantics (R-48).
_FISCAL_FILTER_COLUMNS: Final = FISCAL_FILTER_COLUMNS


def _parse_filters(
    specs: list[FilterSpec] | None, prepared: _Prepared
) -> tuple[ColumnFilter, ...]:
    """Validate requested filters against the PROJECTED columns.

    A filter on a column the query does not select is refused, not
    ignored. Ignoring it would return an unfiltered page that looks
    filtered - the user would read a partial answer as a complete one.
    And a column is absent from the projection for a reason: for
    FBL1N@6400 the vendor pair is withheld pending Q20, and it must not
    become reachable by naming it in a filter.
    """
    if not specs:
        return ()
    physical_of = prepared.physical_of
    types = {f.field: f.display_type for f in prepared.field_set.fields}
    projected = tuple(
        name for name in prepared.api_columns
        if name != KEYSET_TIEBREAK_COLUMN
    )
    if len(specs) > 20:
        raise AppError(
            Category.SELECTION_INVALID,
            detail=f"at most 20 filters are supported, got {len(specs)}",
        )
    out: list[ColumnFilter] = []
    required_lookup = _REQUIRED_LOOKUPS.get(prepared.entry.t_code)
    for spec in specs:
        derived = prepared.derived_filters.get(spec.field)
        if derived is not None:
            out.append(_derived_filter(spec, derived, physical_of))
            continue
        if spec.field not in projected:
            raise AppError(
                Category.SELECTION_INVALID,
                detail=(
                    f"cannot filter on {spec.field!r}: it is not a column "
                    "of this report."
                ),
                context={"field": spec.field},
            )
        if (
            prepared.criteria.mode is SelectionMode.MASTER_DATA
            and required_lookup is not None and spec.field == required_lookup[0]
            and _takes_all_lookup_values(spec)
        ):
            # Explicit all-values request. Dataset version and company scope
            # are still applied by the query builder.
            continue
        if (
            spec.field in _FISCAL_FILTER_COLUMNS
            and not prepared.cfg.sap_period_filtering_enabled
            and not (spec.field == "fiscal_year" and prepared.cfg.stored_fiscal_year_filtering_enabled)
        ):
            # R-48: the fiscal year and period are DISPLAYED as stored,
            # but filtering by them implies a fiscal calendar this
            # dataset has not been profiled against. Refused, not
            # ignored: an ignored filter returns an unfiltered page that
            # looks filtered.
            raise AppError(
                Category.SELECTION_INVALID,
                detail=(
                    f"cannot filter {prepared.entry.t_code} on "
                    f"{spec.field!r}: fiscal-period semantics for this "
                    "dataset are not yet verified (R-48). Select by "
                    "posting date instead."
                ),
                context={"field": spec.field, "reason": "fiscal_unverified"},
            )
        if spec.operator not in FILTER_OPERATORS:
            raise AppError(
                Category.SELECTION_INVALID,
                detail=(
                    f"unsupported filter operator {spec.operator!r}; "
                    f"supported: {', '.join(sorted(FILTER_OPERATORS))}"
                ),
            )
        out.append(
            ColumnFilter(
                column=physical_of[spec.field],
                operator=spec.operator,
                value=_coerce_filter_value(
                    spec, types.get(spec.field, "text")
                ),
            )
        )
    return tuple(out)


def _derived_filter(
    spec: FilterSpec,
    derived: Mapping[str, tuple[tuple[tuple[str, str, int | Decimal | str], ...], ...]],
    physical_of: dict[str, str],
) -> ColumnFilter:
    """A report-defined status filter: `in` over FIXED status keys.

    The user chooses keys; the SQL shape and constants come from the
    report's own definition. An unknown key is refused, never ignored - an
    ignored status would return an unfiltered page that looks filtered.
    """
    if spec.operator != "in":
        raise _bad_filter(spec, "supports only the 'in' operator")
    keys = spec.value
    if not isinstance(keys, list) or not keys:
        raise _bad_filter(spec, "requires a non-empty list")
    unknown = sorted({str(k) for k in keys} - set(derived))
    if unknown or not all(isinstance(k, str) for k in keys):
        raise _bad_filter(
            spec, f"accepts only {', '.join(sorted(derived))}; got {unknown or keys}"
        )
    groups = tuple(
        tuple((physical_of[col], op, const) for col, op, const in group)
        for key in dict.fromkeys(keys)
        for group in derived[key]
    )
    return ColumnFilter(column=spec.field, operator="any_of", value=groups)


_ISO_DATE: Final = re.compile(r"\d{4}-\d{2}-\d{2}")
_DECIMAL_TEXT: Final = re.compile(r"-?\d{1,21}(\.\d{1,6})?")
_INTEGER_TEXT: Final = re.compile(r"-?\d{1,18}")


def _coerce_filter_value(spec: FilterSpec, display_type: str) -> Any:
    """Turn a JSON filter value into a value of the COLUMN's type.

    Before this existed the value was bound exactly as JSON delivered it,
    and three defects were measured against the live API on 2026-12-06:

    - `amount gt "abc"` answered **500 GEN_500, retryable** - a typing
      mistake reported as a server fault, telling the user to retry a
      request that can never succeed.
    - `posting_date eq "04-08-2015"` answered 200 and matched **4 August**
      (3 rows): an untyped string is parsed by the SERVER's `DateStyle`
      (`ISO, DMY` here), so under `MDY` the identical request matches
      **8 April** (1 row). A filter's meaning must not depend on a session
      setting; only ISO `YYYY-MM-DD` is accepted, as the API standard says.
    - `amount gt 1000.5` was bound as a binary float against
      `numeric(23,2)`. Money is `Decimal`, never `float`; an amount must be
      sent as a STRING.

    A refusal is `SELECTION_INVALID` (400, not retryable): the user can
    correct it, the server cannot.
    """
    operator = spec.operator
    if operator in ("is_null", "is_not_null"):
        return None
    if operator in ("contains", "starts_with"):
        if not isinstance(spec.value, str) or not spec.value.strip():
            raise _bad_filter(spec, "requires non-empty text")
        return spec.value
    if operator in ("contains_any", "leading_code_in"):
        if display_type != "text":
            raise _bad_filter(spec, "applies to text columns only")
        if not isinstance(spec.value, list) or not spec.value:
            raise _bad_filter(spec, "requires a non-empty list of text values")
        if len(spec.value) > 1000:
            raise _bad_filter(spec, "accepts at most 1000 values")
        if not all(isinstance(v, str) and v.strip() for v in spec.value):
            raise _bad_filter(spec, "requires non-empty text values")
        if operator == "leading_code_in" and any(" " in v.strip() for v in spec.value):
            raise _bad_filter(spec, "requires codes without spaces")
        return [v.strip() for v in spec.value]
    if operator == "in":
        if not isinstance(spec.value, list) or not spec.value:
            raise _bad_filter(spec, "requires a non-empty list")
        if len(spec.value) > 1000:
            raise _bad_filter(spec, "accepts at most 1000 values")
        return [_scalar(spec, item, display_type) for item in spec.value]
    return _scalar(spec, spec.value, display_type)


def _scalar(spec: FilterSpec, value: Any, display_type: str) -> Any:
    # `bool` is an `int` in Python; `true` is never a valid filter value.
    if isinstance(value, bool) or value is None:
        raise _bad_filter(spec, "requires a value")
    if display_type == "date":
        if not isinstance(value, str) or not _ISO_DATE.fullmatch(value):
            raise _bad_filter(spec, "requires a date as YYYY-MM-DD")
        try:
            return date.fromisoformat(value)
        except ValueError as exc:
            raise _bad_filter(spec, f"{value!r} is not a calendar date") from exc
    if display_type == "timestamp":
        try:
            parsed = datetime.fromisoformat(value) if isinstance(value, str) else None
        except ValueError:
            parsed = None
        if parsed is None or parsed.tzinfo is None:
            raise _bad_filter(
                spec, "requires an ISO 8601 date-time WITH a timezone"
            )
        return parsed
    if display_type in ("amount", "quantity"):
        if isinstance(value, float):
            raise _bad_filter(
                spec,
                "requires the amount as a string, e.g. \"1000.50\": a binary "
                "float cannot carry an exact amount",
            )
        text = str(value) if isinstance(value, int) else value
        if not isinstance(text, str) or not _DECIMAL_TEXT.fullmatch(text):
            raise _bad_filter(spec, "requires a number such as 1000.50")
        return Decimal(text)
    if display_type == "integer":
        text = str(value) if isinstance(value, int) else value
        if not isinstance(text, str) or not _INTEGER_TEXT.fullmatch(text):
            raise _bad_filter(spec, "requires a whole number")
        return int(text)
    if not isinstance(value, str):
        raise _bad_filter(spec, "requires text")
    return value


def _bad_filter(spec: FilterSpec, problem: str) -> AppError:
    return AppError(
        Category.SELECTION_INVALID,
        detail=f"filter on {spec.field!r} ({spec.operator}) {problem}.",
        context={"field": spec.field, "reason": "invalid_filter_value"},
    )


def _validate_cursor_ordering(
    sort_columns: tuple[tuple[str, str], ...],
    key_columns: tuple[str, ...],
    cursor: tuple[Any, ...] | None,
) -> None:
    """Validate cursor ordering and arity before hitting the database."""
    if cursor is None:
        return
    if any(direction.lower() == "desc" for _, direction in sort_columns):
        raise AppError(
            Category.SELECTION_INVALID,
            detail="Keyset pagination requires ascending sort order.",
            context={"reason": "descending_sort_with_cursor"},
        )
    ordered_cols: list[str] = [col for col, _ in sort_columns]
    for col in key_columns:
        if col not in ordered_cols:
            ordered_cols.append(col)
    if len(cursor) != len(ordered_cols):
        raise AppError(
            Category.SELECTION_INVALID,
            detail="Cursor arity does not match ordering columns.",
            context={"reason": "cursor_arity_mismatch"},
        )


def _parse_sort(
    raw: list[str] | None, prepared: _Prepared
) -> tuple[tuple[str, str], ...]:
    """Parse `["posting_date:asc"]` into builder form.

    Only ASCENDING is accepted while a cursor may be in play: the builder
    refuses a descending keyset ordering outright, and accepting one here
    to fail later would produce a confusing error at the wrong layer.
    """
    if not raw:
        return ()
    physical_of = prepared.physical_of
    out: list[tuple[str, str]] = []
    for item in raw:
        name, _, direction = item.partition(":")
        direction = (direction or "asc").lower()
        if name not in physical_of:
            raise AppError(
                Category.SELECTION_INVALID,
                context={"reason": "unknown_sort_column", "column": name},
            )
        if direction not in ("asc", "desc"):
            raise AppError(
                Category.SELECTION_INVALID,
                context={"reason": "bad_sort_direction", "value": direction},
            )
        out.append((physical_of[name], direction))
    return tuple(out)


def _run(
    c: AppContainer,
    build: Any,
    scope: Any,
    columns: tuple[str, ...],
    *,
    quantity_columns: tuple[str, ...] = (),
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], bool]:
    """Resolve the version, build both queries and run them - one
    connection for all three.

    One connection, so the RLS scope set for the page is provably the
    same scope the totals were computed under. Two connections could
    drift and produce a total that does not match the rows.

    `build` is a callback taking the open cursor and returning
    `(built, totals_q)`. It is a callback rather than two prepared
    queries because the published dataset version has to be READ from
    the database before the queries can be built with it, and doing
    that read on a second connection cost one `DB_002` ("Service busy")
    per request on a live server - every retrieval borrowed two
    connections where one was needed. It also means the version, the
    grid and the totals share a single snapshot.
    """
    pool = getattr(c, "pool", None)
    if pool is None:
        raise AppError(
            Category.DATABASE_UNAVAILABLE,
            context={"reason": "no_connection_pool_configured"},
        )

    with pool.connection() as conn, conn.cursor() as cur:
        apply_session_scope(cur, scope)
        built, totals_q = build(cur)
        # psycopg uses %(name)s; the builder emits :name.
        sql = _to_pyformat(built.sql)
        totals_sql = _to_pyformat(totals_q.sql)
        # Fetch one extra row to decide `has_more` honestly rather
        # than inferring it from a full page.
        params = dict(built.params)
        params["limit"] = int(params["limit"]) + 1
        cur.execute(sql, params)
        fetched = cur.fetchall()
        rows = [
            {col: _jsonable(val) for col, val in zip(columns, record, strict=True)}
            for record in fetched
        ]
        cur.execute(totals_sql, totals_q.params)
        totals = (
            [
                {
                    # None = the source stated no unit; never a unit of its own.
                    "unit": r[0],
                    "row_count": r[1],
                    # Strings, like amounts: a quantity is exact (scale 3).
                    "quantities": {
                        q: _jsonable(v)
                        for q, v in zip(quantity_columns, r[2:], strict=True)
                    },
                }
                for r in cur.fetchall()
            ]
            if quantity_columns
            else [
                {
                    "currency": r[0],
                    "row_count": r[1],
                    "total": _jsonable(r[2]),
                }
                for r in cur.fetchall()
            ]
        )
        # Returned rather than read from `built` by the caller: `built`
        # is now created inside this connection, and partition pruning
        # is a real diagnostic the response reports.
        pruning = built.uses_partition_pruning
    return rows, totals, pruning


#: `:name` -> `%(name)s`, for psycopg.
#:
#: `(?<!:)` is load-bearing and was added after an integration test caught
#: the bug it prevents. PostgreSQL's cast syntax is `::int`, and a naive
#: `:([a-z_]\w*)` rewrites `fiscal_year::int` into `fiscal_year:%(int)s` -
#: producing a statement with a placeholder nobody supplies. Every
#: fiscal-mode query was corrupted this way, and it was invisible until
#: real SQL reached a real database: a mocked cursor accepts anything.
#:
#: A regex over the whole statement is otherwise safe because the builder
#: emits no string literals at all, so there is no literal for a colon to
#: hide inside.
_BIND_PARAM = re.compile(r"(?<!:):([a-z_][a-z0-9_]*)")


def _to_pyformat(sql: str) -> str:
    return _BIND_PARAM.sub(r"%(\1)s", sql)


#: Hard ceiling on a single synchronous export request.
#:
#: Not a Q21 threshold - Q21 decides the FORMAT, this decides whether the
#: work belongs in a request at all. The 312.75 GB archive will need an
#: asynchronous job for real exports; until that exists, refusing a
#: too-large request is honest where streaming it until the socket times
#: out is not. EXPORT_TOO_LARGE already exists in the taxonomy for this.
SYNCHRONOUS_EXPORT_MAX_ROWS = 100_000


class ExportRequest(ExecuteRequest):
    """An export reuses the selection criteria verbatim.

    Inheriting rather than redeclaring is deliberate: an export whose
    filters could differ from the screen's would break the manifest's
    promise that the file can be reproduced, and §5 requires the filters
    recorded verbatim for exactly that reason.

    The export uses the requested ordering across the whole filtered
    set. The grid's page size and cursor have no effect on the file.
    """

    columns: list[str] | None = Field(
        default=None,
        min_length=1,
        max_length=256,
        description="Visible report fields in display order. Omit for all report fields.",
    )
    format: Literal["auto", "xlsx", "csv", "pdf"] = Field(
        default="auto",
        description=(
            "Requested export format: 'auto' (Excel below 1M rows), 'xlsx', "
            "'csv', or 'pdf' (printable view, at most 5,000 rows)."
        ),
    )
    scope: Literal["filtered", "page", "selected"] = Field(
        default="filtered",
        description="Export scope: 'filtered' (all matching rows), 'page' (current page), or 'selected' (selected rows on current page).",
    )
    selected_indices: list[int] | None = Field(
        default=None,
        min_length=1,
        max_length=1000,
        description="0-based row indices on the current page when scope is 'selected'.",
    )
    acknowledge_format: bool = Field(
        default=False,
        description=(
            "Set after the user has been shown the format notice. "
            "Without it the endpoint returns the notice and writes "
            "no file, so a partitioned export can never start unannounced."
        ),
    )


@router.post("/reports/{key}/export")
def export_report(
    key: str,
    body: ExportRequest,
    auth: Annotated[Authenticated, Depends(current_user)],
    c: Annotated[AppContainer, Depends(container)],
    _csrf: Annotated[None, Depends(verify_csrf)],
) -> Any:
    """Export the whole filtered set as Excel or a partitioned CSV archive.

    Two-step by design (Q21 §6): the first call reports the row count and
    the format the user will receive, and only a call carrying
    `acknowledge_format` writes a file. "Starting a partitioned export
    with no warning" is explicitly prohibited, and a button labelled
    "Export to Excel" that returns a ZIP is the failure the standard
    names.
    """

    from app.auth.authorization import authorize_export
    from app.export.format_decision import PdfTooLargeError, decide

    # Permission first: a user who may not export learns nothing about
    # how many rows they would have received.
    authorize_export(auth.user)

    prepared = _prepare(auth, key, body, c)
    entry, cfg, criteria = prepared.entry, prepared.cfg, prepared.criteria
    scope = scope_for_dataset(auth.user, entry.t_code)

    pool = getattr(c, "pool", None)
    if pool is None:
        raise AppError(
            Category.DATABASE_UNAVAILABLE,
            context={"reason": "no_connection_pool_configured"},
        )

    columns = _export_columns(prepared, body.columns)
    filters = _parse_filters(body.filters, prepared)
    sort_columns = _parse_sort(body.sort, prepared)
    if any(direction != "asc" for _, direction in sort_columns):
        raise AppError(
            Category.SELECTION_INVALID,
            detail="Export supports ascending column order.",
        )
    attachment_states = _parse_attachments(body)

    with pool.connection() as conn, conn.cursor() as cur:
        # ONE snapshot for the count AND every page. See ExportSnapshot:
        # under `read committed` each statement would re-snapshot, so the
        # manifest count could disagree with the rows written.
        cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        apply_session_scope(cur, scope)
        # The count is scoped to the PUBLISHED VERSION, exactly as the
        # streamed rows are. Before 2026-12-06 it was not: the count read
        # every version in the table while `_stream_every_row` read one,
        # which only agreed because the synthetic table held one version.
        # `financial_accounting.line_item` holds the trial loads AND the approved
        # import of FBL3N/FBL5N, so an unscoped count would have declared
        # twice the rows the file holds.
        version_id = _require_published_version(cur, entry.dataset_id)
        _require_wide_rows(cur, prepared, version_id)
        if supports_record_filter(entry.dataset_id, prepared.table):
            filters = _with_record_attachment_filter(cur, c, prepared, attachment_states, filters)
            attachment_states = ()
        else:
            _require_attachment_evidence(
                _attachment_summary(cur, prepared, version_id),
                attachment_states, key,
            )
            _plan_for_attachment_filter(cur, attachment_states)

        page_rows_override: list[dict[str, Any]] | None = None
        scope_notes: tuple[str, ...] = ()
        if body.scope in ("page", "selected"):
            page_size = validate_page_size(body.page_size)
            cursor = _decode_cursor(body.cursor) if body.cursor else None
            _validate_cursor_ordering(sort_columns, prepared.key_columns, cursor)
            spec = QuerySpec(
                table=prepared.table,
                select_columns=prepared.select_columns,
                sort_columns=sort_columns,
                key_columns=prepared.key_columns,
                page_size=page_size,
                cursor=cursor,
                filters=filters,
                dataset_version_id=version_id,
                attachment_states=attachment_states,
                dataset_scope=prepared.dataset_scope,
            )
            try:
                built = build_select(cfg, criteria, spec, resolver=prepared.resolver)
            except SelectionColumnUnavailableError as exc:
                raise AppError(
                    Category.FISCAL_MAPPING_UNVERIFIED, detail=str(exc),
                    context={"key": key},
                ) from exc
            except (FilterNotPermittedError, ValueError) as exc:
                raise AppError(
                    Category.SELECTION_INVALID, detail=str(exc),
                    context={"key": key},
                ) from exc
            cur.execute(_to_pyformat(built.sql), dict(built.params))
            batch = cur.fetchall()
            output_indexes = {
                column["field"]: prepared.api_columns.index(column["field"])
                for column in columns
            }
            fetched_rows = [
                {name: record[index] for name, index in output_indexes.items()}
                for record in batch
            ]
            if body.scope == "selected":
                indices = body.selected_indices or []
                if not indices or len(set(indices)) != len(indices):
                    raise AppError(
                        Category.SELECTION_INVALID,
                        detail="Select one or more distinct rows to export.",
                        context={"reason": "invalid_selected_indices"},
                    )
                if any(idx < 0 or idx >= len(fetched_rows) for idx in indices):
                    raise AppError(
                        Category.SELECTION_INVALID,
                        detail="A selected row is not on the current page.",
                        context={"reason": "selected_index_out_of_range"},
                    )
                page_rows_override = [fetched_rows[idx] for idx in sorted(indices)]
                scope_notes = (
                    f"Scope: {len(page_rows_override):,} selected row(s) from the current page.",
                )
            else:
                page_rows_override = fetched_rows
                scope_notes = (
                    f"Scope: current page only ({len(page_rows_override):,} rows).",
                )
            row_count = len(page_rows_override)
        else:
            try:
                count_q = _totals_query(
                    cfg, criteria, prepared,
                    filters=filters,
                    version_id=version_id,
                    attachment_states=attachment_states,
                )
            except SelectionColumnUnavailableError as exc:
                raise AppError(
                    Category.FISCAL_MAPPING_UNVERIFIED, detail=str(exc),
                    context={"key": key},
                ) from exc
            except (FilterNotPermittedError, ValueError) as exc:
                raise AppError(
                    Category.SELECTION_INVALID, detail=str(exc),
                    context={"key": key},
                ) from exc
            cur.execute(_to_pyformat(count_q.sql), dict(count_q.params))
            row_count = sum(int(r[1]) for r in cur.fetchall())

        try:
            decision = decide(row_count, requested_format=body.format)
        except PdfTooLargeError as exc:
            # Told at the PREVIEW step, before any file: a PDF is refused
            # above its limit, never cut short.
            raise AppError(
                Category.EXPORT_TOO_LARGE,
                detail=str(exc),
                context={"key": key, "reason": "pdf_row_limit"},
            ) from exc

        if not body.acknowledge_format:
            # The notice, and no file. The user has not yet been told.
            # Counted but not streamed: the snapshot closes here.
            payload = decision.to_dict()
            payload["async_required"] = row_count > SYNCHRONOUS_EXPORT_MAX_ROWS
            payload["synchronous_max_rows"] = SYNCHRONOUS_EXPORT_MAX_ROWS
            return ok(
                payload,
                contract_version=CONTRACT_VERSION,
                acknowledgement_required=True,
                synthetic=prepared.synthetic,
            )

        if row_count > SYNCHRONOUS_EXPORT_MAX_ROWS:
            job = _submit_async_export(
                auth=auth,
                c=c,
                pool=pool,
                scope=scope,
                key=key,
                cfg=cfg,
                criteria=criteria,
                prepared=prepared,
                entry=entry,
                body=body,
                filters=filters,
                attachment_states=attachment_states,
                columns=columns,
                sort_columns=sort_columns,
                decision=decision,
                row_count=row_count,
                expected_version_id=version_id,
            )
            from fastapi.responses import JSONResponse

            return JSONResponse(
                status_code=202,
                content=ok(
                    job,
                    contract_version=CONTRACT_VERSION,
                    async_job=True,
                    synthetic=prepared.synthetic,
                ),
            )

        return _write_export(
            cur=cur, cfg=cfg, criteria=criteria, prepared=prepared,
            entry=entry, body=body, filters=filters, decision=decision,
            row_count=row_count, attachment_states=attachment_states,
            columns=columns, sort_columns=sort_columns,
            rows_override=page_rows_override, notes=scope_notes,
        )


def _authorize_export_job(
    c: AppContainer, auth: Authenticated, job_id: str, *, for_download: bool = False
) -> tuple[dict[str, Any], Any]:
    """Re-validate export permission, job ownership, and dataset scope."""
    from app.auth.authorization import authorize_export

    authorize_export(auth.user)
    if for_download:
        job, file_path = c.export_jobs.get_download_for_user(job_id, auth.user.user_id)
    else:
        job, file_path = c.export_jobs.get_for_user(job_id, auth.user.user_id), None
    if job is None:
        raise AppError(
            Category.NOT_FOUND,
            detail="Export job not found.",
            context={"job_id": job_id},
        )
    scope_for_dataset(auth.user, job["t_code"])
    return job, file_path


@router.get("/export-jobs/{job_id}")
def get_export_job(
    job_id: str,
    auth: Annotated[Authenticated, Depends(current_user)],
    c: Annotated[AppContainer, Depends(container)],
) -> dict[str, Any]:
    """Poll status and row progress for an asynchronous export job."""
    job, _ = _authorize_export_job(c, auth, job_id)
    return ok(
        job,
        contract_version=CONTRACT_VERSION,
        synthetic=bool(job["synthetic"]),
    )


@router.post("/export-jobs/{job_id}/cancel")
def cancel_export_job(
    job_id: str,
    auth: Annotated[Authenticated, Depends(current_user)],
    c: Annotated[AppContainer, Depends(container)],
    _csrf: Annotated[None, Depends(verify_csrf)],
) -> dict[str, Any]:
    """Request cancellation of a queued or running export job."""
    _authorize_export_job(c, auth, job_id)
    job = c.export_jobs.cancel(job_id, auth.user.user_id)
    if job is None:
        raise AppError(
            Category.NOT_FOUND,
            detail="Export job not found.",
            context={"job_id": job_id},
        )
    return ok(
        job,
        contract_version=CONTRACT_VERSION,
        synthetic=bool(job["synthetic"]),
    )


@router.get("/export-jobs/{job_id}/download")
def download_export_job(
    job_id: str,
    auth: Annotated[Authenticated, Depends(current_user)],
    c: Annotated[AppContainer, Depends(container)],
) -> Any:
    """Stream a completed asynchronous export file from disk."""
    from fastapi.responses import StreamingResponse

    job, file_path = _authorize_export_job(c, auth, job_id, for_download=True)
    status = job["status"]
    if status in ("queued", "running"):
        raise AppError(
            Category.SELECTION_INVALID,
            detail="This export is still being prepared. Please wait until it finishes.",
            context={"job_id": job_id, "status": status},
        )
    if status != "completed":
        raise AppError(
            Category.EXPORT_FAILED,
            detail=job.get("error_detail") or "Export did not complete.",
            context={"job_id": job_id, "status": status},
        )
    if file_path is None or not file_path.is_file():
        raise AppError(
            Category.FILE_NOT_FOUND,
            detail="Export file has expired or is no longer available.",
            context={"job_id": job_id},
        )

    filename = str(job.get("filename") or f"{job['t_code']}_{job['company_code']}.zip")
    fmt_value = str(job["format"])
    media_type = (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        if fmt_value == "xlsx"
        else "application/zip"
    )
    handle = file_path.open("rb")

    def _iter_chunks() -> Iterator[bytes]:
        try:
            while True:
                chunk = handle.read(65_536)
                if not chunk:
                    break
                yield chunk
        finally:
            handle.close()

    return StreamingResponse(
        _iter_chunks(),
        media_type=media_type,
        headers=_export_response_headers(
            row_count=int(job["row_count"]),
            part_count=int(job["part_count"]),
            fmt_value=fmt_value,
            synthetic=bool(job["synthetic"]),
            filename=filename,
        ),
    )


def _export_columns(
    prepared: _Prepared, requested: list[str] | None,
) -> list[dict[str, Any]]:
    fields = prepared.field_set.to_dict(include_omitted=False)["fields"]
    if requested is None:
        return fields
    available = {field["field"]: field for field in fields}
    unknown = [name for name in requested if name not in available]
    if unknown:
        raise AppError(
            Category.SELECTION_INVALID,
            detail="An export column is unavailable in this report.",
            context={"reason": "unknown_export_column", "column": unknown[0]},
        )
    if len(set(requested)) != len(requested):
        raise AppError(
            Category.SELECTION_INVALID,
            detail="Each export column must be selected once.",
            context={"reason": "duplicate_export_column"},
        )
    return [available[name] for name in requested]


def _build_export_manifest(
    *,
    prepared: _Prepared,
    entry: Any,
    body: ExportRequest,
    decision: Any,
    row_count: int,
    columns: list[dict[str, Any]],
    now_ist: datetime,
    correlation_id: str,
    notes: tuple[str, ...] = (),
) -> Any:
    from app.export.manifest import ExportManifest

    exported_names = {column["field"] for column in columns}
    omitted = _omitted_columns(prepared, entry) + tuple(
        {"name": field.label, "reason": "Hidden in the results grid"}
        for field in prepared.field_set.fields
        if field.field not in exported_names
    )
    return ExportManifest(
        t_code=entry.t_code,
        dataset=prepared.table,
        filters=_export_filters(body),
        company_codes=(entry.company_code,),
        total_row_count=row_count,
        part_count=decision.part_count,
        export_format=decision.fmt.value,
        format_reason=decision.notice,
        currency_normalisation=(
            "No monetary column: quantities are reported per unit of "
            "measure, exactly as delivered, and never converted."
            if prepared.unit_column
            else "Customer master list export."
            if prepared.amount_column is None
            else "Totals report RMB as CNY (Q19). No monetary conversion is "
            "applied; the rows carry each currency code as delivered."
            if prepared.reports_source_currency
            else "RMB is reported as CNY (Q19). No monetary conversion is "
            "applied and source_currency_code is preserved."
        ),
        columns_omitted=omitted,
        exported_at_ist=now_ist.strftime("%d-%m-%Y %H:%M IST"),
        correlation_id=correlation_id,
        source_system=prepared.resolver.source.value,
        synthetic=prepared.synthetic,
        part_index=1 if decision.part_count == 1 else None,
        notes=notes,
    )


def _export_file_meta(entry: Any, fmt: Any, stamp: str) -> tuple[str, str]:
    from app.export.format_decision import ExportFormat

    if fmt is ExportFormat.EXCEL:
        return (
            f"{entry.t_code}_{entry.company_code}_{stamp}.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    if fmt is ExportFormat.PDF:
        return (
            f"{entry.t_code}_{entry.company_code}_{stamp}.pdf",
            "application/pdf",
        )
    return (
        f"{entry.t_code}_{entry.company_code}_{stamp}_csv.zip",
        "application/zip",
    )


def _export_response_headers(
    *,
    row_count: int,
    part_count: int,
    fmt_value: str,
    synthetic: bool,
    filename: str,
) -> dict[str, str]:
    return {
        "Content-Disposition": f'attachment; filename="{filename}"',
        # Post-completion reconciliation (Q21 §6): the delivered
        # counts travel with the file, so the user can check them
        # against the screen without opening it.
        "X-Export-Row-Count": str(row_count),
        "X-Export-Part-Count": str(part_count),
        "X-Export-Format": fmt_value,
        "X-Export-Synthetic": "true" if synthetic else "false",
    }


def _submit_async_export(
    *,
    auth: Authenticated,
    c: AppContainer,
    pool: Any,
    scope: Any,
    key: str,
    cfg: Any,
    criteria: Any,
    prepared: _Prepared,
    entry: Any,
    body: ExportRequest,
    filters: tuple[ColumnFilter, ...],
    attachment_states: tuple[str, ...],
    columns: list[dict[str, Any]],
    sort_columns: tuple[tuple[str, str], ...],
    decision: Any,
    row_count: int,
    expected_version_id: str,
) -> dict[str, Any]:
    """Queue a large (> SYNCHRONOUS_EXPORT_MAX_ROWS) export on the background pool."""
    from app.export.format_decision import ExportFormat
    from app.export.writer import write_csv_archive_to_file, write_excel_to_file

    if decision.fmt is ExportFormat.PDF:
        # Unreachable by design (PDF_MAX_ROWS is far below the background
        # threshold); refused rather than letting the job's else-branch
        # write a CSV archive under a PDF request.
        raise AppError(
            Category.EXPORT_TOO_LARGE,
            detail="PDF exports run interactively only.",
            context={"reason": "pdf_not_backgroundable"},
        )

    correlation_id = _correlation_id()
    output_fields = tuple(column["field"] for column in columns)

    def _run_job(
        output_path: Any,
        on_progress: Any,
        should_cancel: Any,
    ) -> tuple[str, str]:
        now_ist = _now_ist()
        stamp = now_ist.strftime("%Y%m%d")
        manifest = _build_export_manifest(
            prepared=prepared,
            entry=entry,
            body=body,
            decision=decision,
            row_count=row_count,
            columns=columns,
            now_ist=now_ist,
            correlation_id=correlation_id,
        )
        filename, media_type = _export_file_meta(entry, decision.fmt, stamp)

        with pool.connection() as conn, conn.cursor() as cur:
            cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            apply_session_scope(cur, scope)
            live_version_id = _require_published_version(cur, entry.dataset_id)
            if live_version_id != expected_version_id:
                raise AppError(
                    Category.EXPORT_FAILED,
                    detail=(
                        "The published dataset version changed before the "
                        "export began. Please start the export again."
                    ),
                    context={"key": key},
                )
            rows = _stream_every_row(
                cur, cfg, criteria, prepared,
                filters=filters,
                attachment_states=attachment_states,
                output_fields=output_fields,
                sort_columns=sort_columns,
            )
            if decision.fmt is ExportFormat.EXCEL:
                write_excel_to_file(
                    columns=columns,
                    rows=rows,
                    manifest=manifest,
                    output_path=output_path,
                    on_progress=on_progress,
                    should_cancel=should_cancel,
                )
            else:
                write_csv_archive_to_file(
                    columns=columns,
                    rows=rows,
                    manifest=manifest,
                    stamp=stamp,
                    output_path=output_path,
                    on_progress=on_progress,
                    should_cancel=should_cancel,
                )
            conn.commit()
        return filename, media_type

    return c.export_jobs.submit(
        owner_user_id=auth.user.user_id,
        dataset_key=key,
        t_code=entry.t_code,
        company_code=entry.company_code,
        export_format=decision.fmt.value,
        row_count=row_count,
        part_count=decision.part_count,
        synthetic=prepared.synthetic,
        api_prefix=c.settings.api_prefix,
        runner=_run_job,
    )


def _write_export(
    *,
    cur: Any,
    cfg: Any,
    criteria: Any,
    prepared: _Prepared,
    entry: Any,
    body: ExportRequest,
    filters: tuple[ColumnFilter, ...],
    decision: Any,
    row_count: int,
    columns: list[dict[str, Any]],
    sort_columns: tuple[tuple[str, str], ...],
    attachment_states: tuple[str, ...] = (),
    rows_override: list[dict[str, Any]] | None = None,
    notes: tuple[str, ...] = (),
) -> Any:
    """Build the file from a STREAM of rows, inside the caller's snapshot.

    Split out so the snapshot's lifetime is visible in one place: the
    cursor belongs to the caller's transaction, the generator below reads
    through it, and the file is finished before the transaction closes.
    """
    from fastapi import Response

    from app.export.format_decision import ExportFormat
    from app.export.pdf_writer import PdfFontUnavailableError, write_pdf
    from app.export.writer import write_csv_archive, write_excel

    now_ist = _now_ist()
    manifest = _build_export_manifest(
        prepared=prepared,
        entry=entry,
        body=body,
        decision=decision,
        row_count=row_count,
        columns=columns,
        now_ist=now_ist,
        correlation_id=_correlation_id(),
        notes=notes,
    )

    stamp = now_ist.strftime("%Y%m%d")
    rows = (
        iter(rows_override)
        if rows_override is not None
        else _stream_every_row(
            cur, cfg, criteria, prepared, filters=filters,
            attachment_states=attachment_states,
            output_fields=tuple(column["field"] for column in columns),
            sort_columns=sort_columns,
        )
    )
    if decision.fmt is ExportFormat.EXCEL:
        payload = write_excel(columns=columns, rows=rows, manifest=manifest)
    elif decision.fmt is ExportFormat.PDF:
        try:
            payload = write_pdf(columns=columns, rows=rows, manifest=manifest)
        except PdfFontUnavailableError as exc:
            raise AppError(
                Category.CONFIGURATION_ERROR, detail=str(exc),
                context={"t_code": entry.t_code, "reason": "pdf_font_missing"},
            ) from exc
    else:
        payload = write_csv_archive(
            columns=columns, rows=rows, manifest=manifest, stamp=stamp
        )
    filename, media = _export_file_meta(entry, decision.fmt, stamp)

    return Response(
        content=payload,
        media_type=media,
        headers=_export_response_headers(
            row_count=row_count,
            part_count=decision.part_count,
            fmt_value=decision.fmt.value,
            synthetic=prepared.synthetic,
            filename=filename,
        ),
    )


def _omitted_columns(
    prepared: _Prepared, entry: Any
) -> tuple[dict[str, str], ...]:
    """Columns absent from the export, and why (§5).

    Two separate reasons, and reporting only the first would be
    misleading:

    * descriptors the field set itself marked omitted, and
    * concepts BLOCKED for this dataset, which never reach the field set
      at all - they are filtered before a descriptor is built, so an
      empty `omitted` list does NOT mean nothing was withheld.

    For FBL1N@6400 the second case is the Q20 vendor pair. Measured:
    `vendor_code` is not in the synthetic concept list, so the field
    set reports no omission; a manifest that printed "none" here would
    tell the reader the export is complete when a column is in fact
    withheld pending the Extraction Team.
    """
    from app.columns.registry_seed import BLOCKED_FOR_FBL1N_6400

    out: list[dict[str, str]] = []
    for f in prepared.field_set.to_dict(include_omitted=True).get("omitted", ()):
        out.append({
            "name": str(
                f.get("field") or f.get("name")
                or f"business_column_id={f.get('business_column_id', '?')}"
            ),
            "reason": str(f.get("reason") or "blocked"),
        })

    if entry.t_code == "FBL1N":
        for cid in sorted(BLOCKED_FOR_FBL1N_6400):
            concept = RESOLVER.concept(cid)
            out.append({
                "name": concept.canonical_name if concept else f"id={cid}",
                "reason": (
                    "BLOCKED - Q20: the LIFNR/U_LIFNR pair is unresolved "
                    "pending the Extraction Team, so no vendor column may "
                    "be exposed for this dataset"
                ),
            })
    return tuple(out)


def _export_filters(body: ExportRequest) -> dict[str, Any]:
    """The criteria, verbatim, for the manifest (§5)."""
    return {
        "mode": body.mode,
        **({"notification_number": body.notification_number} if body.notification_number else {}),
        "start_date": body.start_date.isoformat() if body.start_date else None,
        "end_date": body.end_date.isoformat() if body.end_date else None,
        "fy_from": body.fy_from,
        "period_from": body.period_from,
        "fy_to": body.fy_to,
        "period_to": body.period_to,
        "filters": (
            "; ".join(
                f"{f.field} {f.operator}"
                + ("" if f.value is None else f" {f.value}")
                for f in body.filters
            )
            if body.filters
            else None
        ),
        "attachments": (
            ", ".join(sorted(body.attachments)) if body.attachments else None
        ),
        "sort": ", ".join(body.sort) if body.sort else None,
    }


def _now_ist() -> datetime:
    from zoneinfo import ZoneInfo

    return datetime.now(tz=ZoneInfo("Asia/Kolkata"))


def _correlation_id() -> str:
    """The request's correlation id, for the manifest's support reference."""
    from app.core.context import current_correlation_id

    return current_correlation_id() or "not-recorded"


class ExportSnapshot:
    """One export's immutable view of the dataset, plus its row count.

    §5 requires "a consistent export snapshot or equivalent immutable
    dataset-version mechanism". This is it, and it exists because the
    default was measured to be insufficient: this PostgreSQL instance
    runs `default_transaction_isolation = read committed`, under which
    EVERY statement takes a fresh snapshot. A count followed by paged
    reads could therefore disagree - the manifest would declare one
    figure while the file held another, and the writer's row-count guard
    would reject a file that was never wrong, or worse, accept one that
    was.

    `REPEATABLE READ` fixes the snapshot at the first statement, so the
    count and every page are read from one immutable version of the
    data. The archive is read-only today and nothing writes to it, but
    "nothing writes to it" is a property of the current phase, not of
    the design - the import engine of §7 writes - and a correctness
    guarantee that holds only while a table is idle is not a guarantee.

    It also answers §5's "produce inconsistent results across pages":
    under one snapshot, pages cannot shift beneath the keyset.
    """

    def __init__(self, conn: Any, cur: Any, row_count: int) -> None:
        self.conn = conn
        self.cur = cur
        self.row_count = row_count


def _stream_every_row(
    cur: Any,
    cfg: Any,
    criteria: Any,
    prepared: _Prepared,
    *,
    output_fields: tuple[str, ...],
    sort_columns: tuple[tuple[str, str], ...],
    filters: tuple[ColumnFilter, ...] = (),
    attachment_states: tuple[str, ...] = (),
) -> Iterator[dict[str, Any]]:
    """Yield every matching row, one page in memory at a time.

    The accumulating predecessor this replaced built one list of every
    row, and that list was the memory ceiling on exports. Measured
    2026-12-05 at FBL1N's real 177-column width: **67,274 bytes/row**
    accumulating-plus-workbook against **678 bytes/row** streaming, a 99x
    reduction, which is the difference between a feasible full export
    (0.88 GiB) and an impossible one (87 GiB). See
    `docs/reports/export-memory-measurement-2026-12-05.md`.

    Takes an open cursor rather than the pool, so the caller owns the
    snapshot: the count and the rows must come from ONE transaction, and
    a generator that opened its own connection could not promise that.

    Keyset-pages at `MAX_PAGE_SIZE`. The 1,000-row guard is NOT raised -
    §5 forbids raising a retrieval limit to serve bulk exports, and
    paging reuses the cursor path already proven to neither skip nor
    repeat a row.

    Values keep their native Python types: the writer decides
    `DD-MM-YYYY` and 2-decimal money FROM the type, and re-parsing a
    rendered string back into a date is a conversion that can fail
    inside a file that must reconcile to the cent.
    """
    columns = prepared.select_columns
    output_indexes = {name: prepared.api_columns.index(name) for name in output_fields}
    cursor_indexes = tuple(
        columns.index(name) for name in ordering_columns(sort_columns, prepared.key_columns)
    )
    cursor: tuple[Any, ...] | None = None
    # Resolved on the CALLER'S cursor, inside the caller's transaction.
    # So the export is scoped to the version that was published at the
    # snapshot it reads - a publication committing mid-export cannot
    # make the file span two versions.
    version_id = published_version_for(cur, prepared.entry.dataset_id)
    if version_id is None:
        raise AppError(
            Category.DATASET_NOT_PUBLISHED,
            context={"dataset_id": prepared.entry.dataset_id},
        )
    while True:
        spec = QuerySpec(
            table=prepared.table,
            select_columns=columns,
            sort_columns=sort_columns,
            key_columns=prepared.key_columns,
            page_size=MAX_PAGE_SIZE,
            cursor=cursor,
            filters=filters,
            dataset_version_id=version_id,
            # The SAME restriction the count used, or the manifest's row
            # count would describe a different set from the file.
            attachment_states=attachment_states,
            dataset_scope=prepared.dataset_scope,
        )
        built = build_select(cfg, criteria, spec, resolver=prepared.resolver)
        cur.execute(_to_pyformat(built.sql), dict(built.params))
        batch = cur.fetchall()
        if not batch:
            return
        for record in batch:
            yield {name: record[index] for name, index in output_indexes.items()}
        if len(batch) < MAX_PAGE_SIZE:
            return
        # Advance the keyset by the last row's key columns. Without this
        # the same page would be fetched forever.
        cursor = tuple(batch[-1][index] for index in cursor_indexes)
