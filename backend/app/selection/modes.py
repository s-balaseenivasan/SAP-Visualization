"""Date (A), fiscal (B), combined (C), master data (M), and NC lookup (N).

Configuration-driven per (t_code, dataset). No mode is hardcoded across
T-Codes: purchasing and QM reports genuinely have no posting period, while
FI/CO reports have both. See docs/selection-engine.md 3.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import Enum

from .fiscal import (
    FiscalValidationError,
    fiscal_period_key,
    validate_fiscal_range,
)


class SelectionMode(str, Enum):
    DATE_RANGE = "A"
    FISCAL_PERIOD_RANGE = "B"
    COMBINED = "C"
    MASTER_DATA = "M"
    NOTIFICATION_NUMBER = "N"


class FieldState(str, Enum):
    MANDATORY = "mandatory"
    OPTIONAL = "optional"
    HIDDEN = "hidden"
    DISABLED = "disabled"


class SelectionValidationError(ValueError):
    """User-facing validation failure. Never auto-corrects input."""


@dataclass(frozen=True)
class SelectionWarning:
    code: str
    message: str


@dataclass(frozen=True)
class TCodeSelectionConfig:
    """Registry row governing one (t_code, dataset) selection screen."""

    t_code: str
    dataset_id: str
    supported_modes: tuple[SelectionMode, ...]
    default_mode: SelectionMode
    user_selectable_mode: bool = True

    #: Stable Global Business Column Registry ids - NOT column names.
    #: A4 (owner instruction 2026-12-05 section 5): the selection
    #: configuration must not carry SAP technical field names. Storing an
    #: id rather than a name also means renaming a concept cannot orphan a
    #: configuration (Q26, approved).
    #:
    #: The id says WHICH concept; `RegistryResolver` says which physical
    #: column that concept binds to for this dataset. Dataset-specific
    #: semantics survive, because FBL1N and ME2N point their date id at
    #: *different* concepts (`posting_date` vs `purchase_order_date`) -
    #: the textual `budat`->`posting_date` substitution was explicitly
    #: rejected for exactly that reason.
    business_date_column_id: int | None = None
    fiscal_year_column_id: int | None = None
    fiscal_period_column_id: int | None = None

    supports_special_periods: bool = False
    sap_period_filtering_enabled: bool = False

    coverage_from: date | None = None
    coverage_to: date | None = None
    fiscal_coverage_from: int | None = None   # fiscal_period_key
    fiscal_coverage_to: int | None = None

    date_field_state: FieldState = FieldState.OPTIONAL
    fiscal_field_state: FieldState = FieldState.OPTIONAL
    notification_number_column_id: int | None = None
    #: A verified stored fiscal year can be filtered without offering a fiscal period range.
    stored_fiscal_year_filtering_enabled: bool = False

    def __post_init__(self) -> None:
        if not self.supported_modes:
            raise ValueError(f"{self.t_code}: supported_modes must not be empty")
        if self.default_mode not in self.supported_modes:
            raise ValueError(
                f"{self.t_code}: default_mode {self.default_mode} "
                f"not in supported_modes {self.supported_modes}"
            )
        if SelectionMode.NOTIFICATION_NUMBER in self.supported_modes and not self.notification_number_column_id:
            raise ValueError(f"{self.t_code}: notification number column is required for mode N")
        needs_date = {SelectionMode.DATE_RANGE, SelectionMode.COMBINED}
        if needs_date & set(self.supported_modes) and not self.business_date_column_id:
            raise ValueError(
                f"{self.t_code}: business_date_column_id required for modes A/C"
            )
        needs_fiscal = {SelectionMode.FISCAL_PERIOD_RANGE, SelectionMode.COMBINED}
        if needs_fiscal & set(self.supported_modes):
            if not (self.fiscal_year_column_id and self.fiscal_period_column_id):
                raise ValueError(
                    f"{self.t_code}: fiscal_year_column_id and "
                    f"fiscal_period_column_id required for modes B/C"
                )


@dataclass
class SelectionCriteria:
    """User input for one execution. Values are used exactly as entered."""

    mode: SelectionMode
    start_date: date | None = None
    end_date: date | None = None
    fy_from: int | None = None
    period_from: int | None = None
    fy_to: int | None = None
    period_to: int | None = None
    warnings: list[SelectionWarning] = field(default_factory=list)
    notification_number: str | None = None

    @property
    def fiscal_key_from(self) -> int | None:
        if self.fy_from is None or self.period_from is None:
            return None
        return fiscal_period_key(self.fy_from, self.period_from)

    @property
    def fiscal_key_to(self) -> int | None:
        if self.fy_to is None or self.period_to is None:
            return None
        return fiscal_period_key(self.fy_to, self.period_to)


def _require_dates(c: SelectionCriteria) -> None:
    missing = [n for n, v in (("Start Date", c.start_date), ("End Date", c.end_date))
               if v is None]
    if missing:
        raise SelectionValidationError(
            f"Missing mandatory field(s): {', '.join(missing)}"
        )
    if c.start_date > c.end_date:  # type: ignore[operator]
        raise SelectionValidationError(
            f"Start Date ({c.start_date}) must be less than or equal to "
            f"End Date ({c.end_date})"
        )


def _require_fiscal(c: SelectionCriteria, cfg: TCodeSelectionConfig) -> None:
    pairs = (
        ("Fiscal Year From", c.fy_from), ("Posting Period From", c.period_from),
        ("Fiscal Year To", c.fy_to), ("Posting Period To", c.period_to),
    )
    missing = [n for n, v in pairs if v is None]
    if missing:
        raise SelectionValidationError(
            f"Missing mandatory field(s): {', '.join(missing)}"
        )
    try:
        validate_fiscal_range(
            c.fy_from, c.period_from, c.fy_to, c.period_to,  # type: ignore[arg-type]
            allow_special=cfg.supports_special_periods,
        )
    except FiscalValidationError as exc:
        raise SelectionValidationError(str(exc)) from exc


def validate(c: SelectionCriteria, cfg: TCodeSelectionConfig) -> SelectionCriteria:
    """Validate criteria against config.

    Blocks on hard errors, warns on soft ones, and never changes a value the
    user entered.
    """
    if c.mode not in cfg.supported_modes:
        raise SelectionValidationError(
            f"{cfg.t_code} does not support selection mode {c.mode.value}; "
            f"supported: {', '.join(m.value for m in cfg.supported_modes)}"
        )

    uses_date = c.mode in (SelectionMode.DATE_RANGE, SelectionMode.COMBINED)
    uses_fiscal = c.mode in (SelectionMode.FISCAL_PERIOD_RANGE, SelectionMode.COMBINED)

    if c.mode is SelectionMode.NOTIFICATION_NUMBER:
        number = c.notification_number or ""
        if not (1 <= len(number) <= 20 and number.isascii() and number.isdecimal()):
            raise SelectionValidationError("Enter one NC number using 1 to 20 digits.")
    elif c.notification_number is not None:
        raise SelectionValidationError("NC Number is only available in notification lookup mode.")

    if c.mode in (SelectionMode.MASTER_DATA, SelectionMode.NOTIFICATION_NUMBER) and any(
        value is not None for value in (
            c.start_date, c.end_date, c.fy_from, c.period_from, c.fy_to, c.period_to,
        )
    ):
        raise SelectionValidationError("This selection mode accepts no date or fiscal range.")

    if uses_fiscal and not cfg.sap_period_filtering_enabled:
        raise SelectionValidationError(
            f"SAP posting-period filtering is not yet enabled for dataset "
            f"'{cfg.dataset_id}'. Its posting-period semantics are pending "
            f"validation. Use Date Range, or the explicitly labelled "
            f"Calendar Period filter."
        )

    if uses_date:
        _require_dates(c)
    if uses_fiscal:
        _require_fiscal(c, cfg)

    # --- soft warnings: allow execution, inform the user ---
    if uses_date and cfg.coverage_from and cfg.coverage_to:
        if c.start_date < cfg.coverage_from or c.end_date > cfg.coverage_to:  # type: ignore[operator]
            c.warnings.append(SelectionWarning(
                "COVERAGE_DATE",
                f"Selected dates extend beyond available coverage "
                f"({cfg.coverage_from} to {cfg.coverage_to}). "
                f"Records outside coverage do not exist in the archive.",
            ))

    if uses_fiscal and cfg.fiscal_coverage_from and cfg.fiscal_coverage_to:
        if (c.fiscal_key_from < cfg.fiscal_coverage_from  # type: ignore[operator]
                or c.fiscal_key_to > cfg.fiscal_coverage_to):  # type: ignore[operator]
            c.warnings.append(SelectionWarning(
                "COVERAGE_FISCAL",
                "Selected fiscal periods extend beyond available coverage.",
            ))

    if c.mode is SelectionMode.COMBINED:
        c.warnings.extend(_combined_conflict_warnings(c))

    return c


def _combined_conflict_warnings(c: SelectionCriteria) -> list[SelectionWarning]:
    """Warn when date and fiscal ranges plausibly cannot intersect.

    Uses a deliberately conservative calendar-year bound: under any SAP
    variant a fiscal year overlaps only the calendar years FY-1..FY. A
    warning never blocks execution - both conditions are still applied.
    """
    start_date, end_date = c.start_date, c.end_date
    fy_from, fy_to = c.fy_from, c.fy_to
    if start_date is None or end_date is None or fy_from is None or fy_to is None:
        return []
    fiscal_min_year = fy_from - 1
    fiscal_max_year = fy_to
    if end_date.year < fiscal_min_year or start_date.year > fiscal_max_year:
        # Periods are optional in mode C; render them only when supplied so
        # the message never shows a bare "None" to the user.
        p_from = f"/{c.period_from:02d}" if c.period_from is not None else ""
        p_to = f"/{c.period_to:02d}" if c.period_to is not None else ""
        return [SelectionWarning(
            "CONFLICTING_SELECTION",
            f"Date range ({start_date} to {end_date}) and fiscal period "
            f"range ({fy_from}{p_from} to {fy_to}{p_to}) "
            f"do not appear to overlap. Both conditions are applied with AND "
            f"logic, so this will likely return no records.",
        )]
    return []
