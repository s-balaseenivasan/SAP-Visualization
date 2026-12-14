"""Centralised application error taxonomy.

Design rules:
  * ONE exception class carrying a CATEGORY, not a class per error. The
    brief asks to avoid unnecessary classes where a reusable category
    suffices; a 40-class hierarchy would be ceremony, not safety.
  * Every category declares HTTP status, retryability, log severity and
    operational handling ONCE, in a table - so the mapping cannot drift
    between handlers.
  * The user-facing message is written for a business user and never
    reveals internals. Diagnostics travel in structured log fields.
  * Never disclose whether an unauthorised record exists.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import Enum
from typing import Any


class Retryability(str, Enum):
    NONE = "none"                    # will never succeed unchanged
    USER_CORRECTABLE = "user"        # user must change the input
    TRANSIENT = "transient"          # safe to retry with backoff
    AFTER_DELAY = "after_delay"      # retry only after Retry-After


class Category(str, Enum):
    """Stable machine-readable error codes. Never renumber or reuse."""

    # --- authentication / authorisation ---
    AUTHENTICATION_REQUIRED = "AUTH_001"
    AUTHENTICATION_FAILED = "AUTH_002"
    SESSION_EXPIRED = "AUTH_003"
    MFA_REQUIRED = "AUTH_004"
    AUTHORIZATION_DENIED = "AUTHZ_001"
    COMPANY_CODE_DENIED = "AUTHZ_002"
    SOURCE_SYSTEM_DENIED = "AUTHZ_003"
    TCODE_DENIED = "AUTHZ_004"
    EXPORT_DENIED = "AUTHZ_005"
    ATTACHMENT_DENIED = "AUTHZ_006"

    # --- selection validation ---
    SELECTION_INVALID = "SEL_001"
    DATE_RANGE_INVALID = "SEL_002"
    FISCAL_RANGE_INVALID = "SEL_003"
    SELECTION_MODE_UNSUPPORTED = "SEL_004"
    FISCAL_MAPPING_UNVERIFIED = "SEL_005"
    MANDATORY_FIELD_MISSING = "SEL_006"
    SPECIAL_PERIOD_NOT_ENABLED = "SEL_007"
    DATASET_NOT_PUBLISHED = "SEL_008"

    # --- database / infrastructure ---
    DATABASE_UNAVAILABLE = "DB_001"
    DATABASE_POOL_EXHAUSTED = "DB_002"
    QUERY_TIMEOUT = "DB_003"
    QUERY_CANCELLED = "DB_004"
    DEADLOCK_DETECTED = "DB_005"
    READ_ONLY_TRANSACTION = "DB_006"
    INTEGRITY_VIOLATION = "DB_007"

    # --- throughput ---
    RATE_LIMITED = "RATE_001"
    QUERY_COST_EXCEEDED = "RATE_002"

    # --- data operations ---
    IMPORT_FAILED = "IMP_001"
    EXPORT_FAILED = "EXP_001"
    EXPORT_TOO_LARGE = "EXP_002"
    FILE_NOT_FOUND = "FILE_001"
    ATTACHMENT_NOT_DELIVERED = "FILE_002"
    FILE_CORRUPT = "FILE_003"
    FILE_WITHHELD = "FILE_004"
    RECONCILIATION_FAILED = "RECON_001"

    # --- platform ---
    CONFIGURATION_ERROR = "CFG_001"
    BACKGROUND_JOB_FAILED = "JOB_001"
    NOT_FOUND = "GEN_001"
    INTERNAL_ERROR = "GEN_500"


@dataclass(frozen=True)
class Spec:
    status: int
    title: str
    message: str                 # safe, user-facing
    retry: Retryability
    severity: int                # logging level
    operations: str              # what an operator should do


_S = Retryability
_SPECS: dict[Category, Spec] = {
    # --- authentication ---
    Category.AUTHENTICATION_REQUIRED: Spec(
        401, "Authentication required", "Please sign in to continue.",
        _S.USER_CORRECTABLE, logging.INFO, "Normal. No action."),
    Category.AUTHENTICATION_FAILED: Spec(
        401, "Authentication failed", "Sign-in failed. Please check your credentials and try again.",
        _S.USER_CORRECTABLE, logging.WARNING,
        "Investigate repeated failures for one account or IP; possible credential stuffing."),
    Category.SESSION_EXPIRED: Spec(
        401, "Session expired", "Your session has expired. Please sign in again.",
        _S.USER_CORRECTABLE, logging.INFO, "Normal."),
    Category.MFA_REQUIRED: Spec(
        401, "Additional verification required",
        "Additional verification is required to continue.",
        _S.USER_CORRECTABLE, logging.INFO, "Normal for local accounts (ADR-018)."),

    # --- authorisation: never reveal whether the record exists ---
    Category.AUTHORIZATION_DENIED: Spec(
        403, "Access denied", "You do not have access to this resource.",
        _S.NONE, logging.WARNING, "Check the user's role assignment."),
    Category.COMPANY_CODE_DENIED: Spec(
        403, "Access denied", "You do not have access to the requested company code.",
        _S.NONE, logging.WARNING,
        "Verify company-code grants. Repeated attempts may indicate probing."),
    Category.SOURCE_SYSTEM_DENIED: Spec(
        403, "Access denied", "You do not have access to the requested source system.",
        _S.NONE, logging.WARNING, "Verify source-system grants."),
    Category.TCODE_DENIED: Spec(
        403, "Access denied", "You do not have access to this transaction.",
        _S.NONE, logging.WARNING, "Verify T-Code permissions."),
    Category.EXPORT_DENIED: Spec(
        403, "Export not permitted", "You do not have permission to export this data.",
        _S.NONE, logging.WARNING, "Verify export permission."),
    Category.ATTACHMENT_DENIED: Spec(
        403, "Access denied", "You do not have access to this attachment.",
        _S.NONE, logging.WARNING, "Verify attachment permission."),

    # --- selection ---
    Category.SELECTION_INVALID: Spec(
        400, "Invalid selection", "The selection criteria are not valid. Please review and try again.",
        _S.USER_CORRECTABLE, logging.INFO, "Normal user error."),
    Category.DATE_RANGE_INVALID: Spec(
        400, "Invalid date range", "The start date must be on or before the end date.",
        _S.USER_CORRECTABLE, logging.INFO, "Normal user error."),
    Category.FISCAL_RANGE_INVALID: Spec(
        400, "Invalid fiscal period range",
        "The 'from' fiscal period must not be later than the 'to' fiscal period.",
        _S.USER_CORRECTABLE, logging.INFO, "Normal user error."),
    Category.SELECTION_MODE_UNSUPPORTED: Spec(
        400, "Selection mode not supported",
        "This transaction does not support the selected search mode.",
        _S.USER_CORRECTABLE, logging.INFO,
        "Check the T-Code's configured selection modes."),
    Category.FISCAL_MAPPING_UNVERIFIED: Spec(
        409, "Fiscal period search unavailable",
        "Fiscal period search is not yet available for this dataset. "
        "Please use a date range, or the calendar period filter.",
        _S.NONE, logging.INFO,
        "Expected while a dataset is ungated (R-48). Profile the dataset to enable."),
    Category.MANDATORY_FIELD_MISSING: Spec(
        400, "Required information missing", "Please complete all required fields.",
        _S.USER_CORRECTABLE, logging.INFO, "Normal user error."),
    Category.SPECIAL_PERIOD_NOT_ENABLED: Spec(
        400, "Special periods not available",
        "Special posting periods are not available for this dataset.",
        _S.USER_CORRECTABLE, logging.INFO, "Dataset configuration."),
    # 409, not 404: the dataset exists and the user is authorized for it.
    # Only its lifecycle state makes it unqueryable, and that can change.
    # An empty 200 would be WRONG here - it reads as "this archive holds
    # no matching records", a claim about the data, when the truth is
    # that no version is available to query.
    Category.DATASET_NOT_PUBLISHED: Spec(
        409, "Dataset not yet available",
        "This historical dataset is not yet available for reporting. "
        "Records become retrievable once their import has completed, "
        "reconciled and been published.",
        _S.NONE, logging.INFO,
        "Check the dataset version lifecycle state in "
        "sap_config.dataset_version; publication is an authorized act."),

    # --- database ---
    Category.DATABASE_UNAVAILABLE: Spec(
        503, "Service temporarily unavailable",
        "The service is temporarily unavailable. Please try again shortly.",
        _S.TRANSIENT, logging.ERROR,
        "PAGE. Check database health, connectivity and disk."),
    Category.DATABASE_POOL_EXHAUSTED: Spec(
        503, "Service busy", "The service is busy. Please try again in a moment.",
        _S.AFTER_DELAY, logging.ERROR,
        "Check for long-running queries and pool sizing. May precede an outage."),
    Category.QUERY_TIMEOUT: Spec(
        504, "Query took too long",
        "Your query took too long to complete. Please narrow the selection "
        "criteria, for example a shorter date range.",
        _S.USER_CORRECTABLE, logging.WARNING,
        "Review the plan. Repeated timeouts suggest a missing index or too-broad default."),
    Category.QUERY_CANCELLED: Spec(
        499, "Query cancelled", "The query was cancelled.",
        _S.NONE, logging.INFO, "Normal when a user cancels."),
    Category.DEADLOCK_DETECTED: Spec(
        409, "Conflicting operation",
        "The operation conflicted with another and was not completed. Please try again.",
        _S.TRANSIENT, logging.WARNING, "Investigate if frequent."),
    Category.READ_ONLY_TRANSACTION: Spec(
        403, "Operation not permitted", "This operation is not permitted.",
        _S.NONE, logging.ERROR,
        "A write was attempted on a read-only path. Likely a code defect."),
    Category.INTEGRITY_VIOLATION: Spec(
        409, "Data conflict", "The operation conflicts with existing data.",
        _S.NONE, logging.ERROR, "Investigate; may indicate a duplicate import."),

    # --- throughput ---
    Category.RATE_LIMITED: Spec(
        429, "Too many requests", "Too many requests. Please wait a moment and try again.",
        _S.AFTER_DELAY, logging.WARNING, "Normal under load."),
    Category.QUERY_COST_EXCEEDED: Spec(
        400, "Selection too broad",
        "The selection is too broad to run interactively. Please narrow it, "
        "or schedule it as a background export.",
        _S.USER_CORRECTABLE, logging.INFO, "Guard working as intended."),

    # --- data operations ---
    Category.IMPORT_FAILED: Spec(
        500, "Import failed", "The import could not be completed.",
        _S.NONE, logging.ERROR, "Inspect the import manifest and quarantine."),
    Category.EXPORT_FAILED: Spec(
        500, "Export failed", "The export could not be completed.",
        _S.TRANSIENT, logging.ERROR, "Check the export job log."),
    Category.EXPORT_TOO_LARGE: Spec(
        400, "Export too large",
        "This export exceeds the interactive limit. Please schedule it as a "
        "background export, or narrow the selection.",
        _S.USER_CORRECTABLE, logging.INFO, "Guard working as intended."),
    Category.FILE_NOT_FOUND: Spec(
        404, "Not found", "The requested item could not be found.",
        _S.NONE, logging.INFO, "Normal."),
    Category.ATTACHMENT_NOT_DELIVERED: Spec(
        404, "Attachment unavailable",
        "This attachment exists in SAP but was not delivered with the archive, "
        "so it cannot be displayed.",
        _S.NONE, logging.INFO,
        "Expected: only 365 of 718,771 CJI3 attachment documents were delivered. "
        "Distinct from 'no attachment exists'."),
    Category.FILE_CORRUPT: Spec(
        422, "File could not be read", "This file could not be read.",
        _S.NONE, logging.ERROR, "Verify the checksum against the archive."),
    Category.FILE_WITHHELD: Spec(
        403, "File withheld",
        "This file is kept in the archive as evidence only and cannot be opened "
        "or downloaded.",
        _S.NONE, logging.WARNING,
        "By owner decision (2026-12-09): e.g. an executable program file attached in "
        "SAP. Distinct from 'not delivered' and from 'not found'."),
    Category.RECONCILIATION_FAILED: Spec(
        500, "Data verification failed",
        "This data could not be verified and has not been shown. "
        "Please contact support with the reference below.",
        _S.NONE, logging.CRITICAL,
        "PAGE. Never auto-retry. Financial totals do not reconcile - "
        "block publication and investigate."),

    # --- platform ---
    Category.CONFIGURATION_ERROR: Spec(
        500, "Configuration error", "The service is misconfigured. Please contact support.",
        _S.NONE, logging.CRITICAL, "PAGE. Service likely cannot serve correctly."),
    Category.BACKGROUND_JOB_FAILED: Spec(
        500, "Background task failed", "A background task did not complete.",
        _S.TRANSIENT, logging.ERROR, "Inspect the job record and attempt history."),
    Category.NOT_FOUND: Spec(
        404, "Not found", "The requested item could not be found.",
        _S.NONE, logging.INFO, "Normal."),
    Category.INTERNAL_ERROR: Spec(
        500, "Unexpected error",
        "Something went wrong. Please try again, or contact support with the "
        "reference below.",
        _S.TRANSIENT, logging.ERROR, "Investigate the correlation ID."),
}


def spec_for(category: Category) -> Spec:
    return _SPECS[category]


def all_categories() -> tuple[Category, ...]:
    return tuple(_SPECS)


class AppError(Exception):
    """The single application exception. Category carries the behaviour.

    `detail` overrides the user-facing message and MUST be safe to show.
    `context` is structured data for LOGS ONLY - never serialised into a
    response.
    """

    def __init__(
        self,
        category: Category,
        *,
        detail: str | None = None,
        field_errors: list[dict[str, str]] | None = None,
        context: dict[str, Any] | None = None,
        retry_after: int | None = None,
        cause: BaseException | None = None,
    ) -> None:
        self.category = category
        self.spec = spec_for(category)
        self.detail = detail or self.spec.message
        self.field_errors = field_errors or []
        self.context = context or {}
        self.retry_after = retry_after
        # Marks that this error has already been logged, so middleware does
        # not log it a second time (brief section 8).
        self.logged = False
        super().__init__(f"{category.value}: {self.spec.title}")
        if cause is not None:
            self.__cause__ = cause

    @property
    def code(self) -> str:
        return self.category.value

    @property
    def status(self) -> int:
        return self.spec.status

    @property
    def retryable(self) -> bool:
        return self.spec.retry in (Retryability.TRANSIENT, Retryability.AFTER_DELAY)

    def __repr__(self) -> str:
        return f"AppError({self.code}, status={self.status})"
