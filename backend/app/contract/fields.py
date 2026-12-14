"""Field metadata for the frontend, GENERATED from the registry.

Owner instruction 2026-12-05 section 5: "Generate dynamic field metadata
from the Global Business Column Registry" and section 2: "Do not introduce
independent frontend, backend or export naming dictionaries."

This module is what makes that enforceable rather than aspirational. The
frontend receives its column list, labels, types and selection fields from
here at runtime, so there is no second place where a name could be typed.
If someone adds a hand-written label to a JavaScript file, it is not
wrong-looking - it is *unreachable*, because the grid renders what this
endpoint returns.

The generator refuses in three ways that matter:

* A concept that does not resolve for the dataset is OMITTED and the
  reason is reported. A blocked column (Q20's vendor pair) must not appear
  in field metadata at all - a frontend cannot offer a filter on a column
  the backend will refuse to query.
* No SAP technical field name is ever emitted. `sap_field_name` exists in
  the registry as provenance, and provenance is not application-facing
  (Q17). It is exposed only through the administrator evidence view.
* `data_type` is the *business* type the frontend formats by, not the
  PostgreSQL type. `DD-MM-YYYY` for a date and `DD-MM-YYYY HH:mm IST` for a
  timestamp are application-wide display standards; the grid needs to know
  which rule applies, not which storage type was used.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final

from app.columns.conformance import (
    NamingConformanceError,
    check_many,
    registry_vocabulary,
)
from app.columns.resolution import (
    RegistryResolver,
    ResolutionError,
    ResolvedColumn,
)
from app.selection.modes import FieldState, SelectionMode, TCodeSelectionConfig

#: Business display types. The frontend switches formatting on these, so
#: they are part of the contract: adding one is additive, renaming one is
#: breaking.
#:
#: `amount` always travels with its currency basis column, and `quantity`
#: with its unit - the projection layer guarantees that, and the grid uses
#: `basis_field` to render "1,234.56 INR" rather than a bare number.
DISPLAY_TYPE: Final[dict[str, str]] = {
    "text": "text",
    "date": "date",
    "timestamptz": "timestamp",
    "int": "integer",
    "integer": "integer",
    "quantity": "quantity",
}

#: Any registry `data_type` beginning with one of these maps to a numeric
#: display type. Declared as a prefix table because the registry carries
#: precision, e.g. `numeric(23,2)`.
_NUMERIC_PREFIXES: Final[tuple[tuple[str, str], ...]] = (
    ("numeric", "amount"),
)


def display_type_for(data_type: str, *, is_amount: bool, is_quantity: bool) -> str:
    """Map a registry data type to a frontend display type.

    `is_amount`/`is_quantity` come from the presence of a basis column, not
    from the name: a column is an amount because it has a currency basis,
    which is a structural fact, whereas guessing from a name containing
    "amount" would misclassify `amount_type` or miss `net_value`.
    """
    if is_amount:
        return "amount"
    if is_quantity:
        return "quantity"
    lowered = data_type.lower()
    for prefix, mapped in _NUMERIC_PREFIXES:
        if lowered.startswith(prefix):
            return mapped
    return DISPLAY_TYPE.get(lowered, "text")


@dataclass(frozen=True)
class FieldDescriptor:
    """One output column, as the frontend sees it.

    `field` is the English business name and also the JSON key of the value
    in a result row. There is deliberately no separate "key" and "name":
    one identifier per concept, everywhere.
    """

    field: str
    label: str
    display_type: str
    business_column_id: int
    is_identifier: bool = False
    basis_field: str | None = None
    sortable: bool = True
    filterable: bool = True
    #: Shown when the user has no saved layout. False only for a column a
    #: T-Code's template layout leaves out: it is still RETURNED, and the
    #: user can switch it on (`app.datasets.tcode_layouts`).
    default_visible: bool = True
    #: A caveat the reader needs beside the header, e.g. a name whose SOURCE
    #: mapping is not yet approved. Presentation only; never a new name.
    note: str | None = None

    def to_dict(self) -> dict[str, Any]:
        body: dict[str, Any] = {
            "field": self.field,
            "label": self.label,
            "type": self.display_type,
            "business_column_id": self.business_column_id,
            "identifier": self.is_identifier,
            "sortable": self.sortable,
            "filterable": self.filterable,
        }
        if self.basis_field:
            body["basis_field"] = self.basis_field
        # Emitted only when False, so every response without a template
        # layout is unchanged byte for byte.
        if not self.default_visible:
            body["default_visible"] = False
        if self.note:
            body["note"] = self.note
        return body


@dataclass(frozen=True)
class FieldSet:
    """Resolved output fields plus the honest record of what was left out."""

    dataset_id: str
    fields: tuple[FieldDescriptor, ...]
    #: (business_column_id, refusal_reason) for each concept that could not
    #: be exposed. Carried so an administrator can see *why* a column is
    #: absent instead of assuming the dataset does not have it.
    omitted: tuple[tuple[int, str], ...] = ()

    @property
    def field_names(self) -> tuple[str, ...]:
        return tuple(f.field for f in self.fields)

    def to_dict(self, *, include_omitted: bool) -> dict[str, Any]:
        body: dict[str, Any] = {
            "dataset_id": self.dataset_id,
            "fields": [f.to_dict() for f in self.fields],
        }
        if include_omitted:
            body["omitted"] = [
                {"business_column_id": cid, "reason": reason}
                for cid, reason in self.omitted
            ]
        return body


def _descriptor(col: ResolvedColumn, label: str) -> FieldDescriptor:
    is_amount = col.currency_basis_column is not None
    is_quantity = col.quantity_basis_column is not None
    return FieldDescriptor(
        field=col.canonical_name,
        label=label,
        display_type=display_type_for(
            col.data_type, is_amount=is_amount, is_quantity=is_quantity
        ),
        business_column_id=col.business_column_id,
        is_identifier=False,
        basis_field=col.currency_basis_column or col.quantity_basis_column,
    )


#: Columns whose FILTER presupposes a verified fiscal calendar (R-48). They
#: are always DISPLAYED as stored; filtering on them is refused for a
#: dataset whose fiscal semantics are unprofiled.
FISCAL_FILTER_COLUMNS: Final = frozenset({"fiscal_year", "fiscal_period"})


def unfilterable_columns(*, period_filtering_enabled: bool) -> frozenset[str]:
    """The columns the server will REFUSE to filter for this dataset.

    Reported through `filterable=False` so the metadata says what the
    filter parser does. Measured 2026-12-06: `filterable` was True for
    every column of every report while `_parse_filters` refused
    `fiscal_year` for FBL3N/FBL5N - a contract that offered a filter the
    server would then reject.
    """
    return frozenset() if period_filtering_enabled else FISCAL_FILTER_COLUMNS


def build_field_set(
    *,
    resolver: RegistryResolver,
    dataset_id: str,
    concept_ids: tuple[int, ...],
    identifier_ids: tuple[int, ...] = (),
    unfilterable: frozenset[str] = frozenset(),
) -> FieldSet:
    """Resolve concept ids into frontend field metadata.

    Order is preserved: `concept_ids` is the report's display order, which
    is a business decision (it mirrors the ALV layout users knew), not
    something the frontend should re-derive.

    `unfilterable` names columns the filter parser refuses for this
    dataset (see `unfilterable_columns`); they are marked
    `filterable=False` rather than omitted - the value is still shown.
    """
    fields: list[FieldDescriptor] = []
    omitted: list[tuple[int, str]] = []
    seen: set[str] = set()
    identifiers = set(identifier_ids)

    for cid in concept_ids:
        try:
            col = resolver.resolve(business_column_id=cid, dataset_id=dataset_id)
        except ResolutionError as exc:
            omitted.append((cid, exc.refusal.value))
            continue
        if col.canonical_name in seen:
            continue
        seen.add(col.canonical_name)
        label = _label_for(resolver, cid, col)
        desc = _descriptor(col, label)
        desc = FieldDescriptor(
            field=desc.field,
            label=desc.label,
            display_type=desc.display_type,
            business_column_id=desc.business_column_id,
            is_identifier=cid in identifiers,
            basis_field=desc.basis_field,
            sortable=desc.sortable,
            filterable=desc.field not in unfilterable,
        )
        fields.append(desc)

    _enforce_naming(resolver, fields)
    return FieldSet(
        dataset_id=dataset_id, fields=tuple(fields), omitted=tuple(omitted)
    )


def _enforce_naming(
    resolver: RegistryResolver, fields: list[FieldDescriptor]
) -> None:
    """Refuse to emit a field set that violates Q17.

    THE CHOKE POINT. Every application-facing name in this application is
    built from a `FieldDescriptor`: the API field key, the column label,
    the grid header, the Excel and CSV headers, the filter and sort
    vocabularies. Checking here covers all of them at once, which is why
    the check lives here rather than in each consumer - a per-consumer
    check is a per-consumer thing to forget, and forgetting one is what
    let `BLART` reach a rendered header on 2026-12-05 while 1,412 tests
    passed.

    It raises rather than filters. A silently dropped column would be a
    report that quietly omits data, and "never silently discard" outranks
    availability here; a refusal is visible, and the operator can fix the
    registry.
    """
    if not fields:
        return
    names, labels = registry_vocabulary(resolver)
    violations = check_many(
        {f.field: f.field for f in fields},
        surface="api_field",
        approved_names=names,
        approved_labels=labels,
    )
    violations += check_many(
        {f.field: f.label for f in fields},
        surface="display_label",
        approved_names=names,
        approved_labels=labels,
    )
    if violations:
        raise NamingConformanceError(violations)


def _label_for(
    resolver: RegistryResolver, cid: int, col: ResolvedColumn
) -> str:
    """The human label, from the registry concept.

    Falls back to the canonical name rather than to the source header: a
    source header can be an SAP ALV label, and ALV labels are exactly what
    Q17 keeps out of the application-facing surface. A missing label is a
    registry gap worth seeing as the bare English name.
    """
    concept = resolver.concept(cid)
    return (concept.display_label if concept else None) or col.canonical_name


# ----------------------------------------------------------- selection ---
#: Selection-screen field states the frontend understands. Mirrors
#: `app.selection.modes.FieldState`, re-exported through the contract so a
#: change to the internal enum is a deliberate contract change.
_FIELD_STATE: Final[dict[FieldState, str]] = {
    FieldState.MANDATORY: "mandatory",
    FieldState.OPTIONAL: "optional",
    FieldState.HIDDEN: "hidden",
    FieldState.DISABLED: "disabled",
}


def selection_descriptor(cfg: TCodeSelectionConfig) -> dict[str, Any]:
    """The dynamic selection screen for one T-Code, from its configuration.

    Owner instruction section 7: "Generate fields from verified dataset
    metadata" and "Do not force date or fiscal fields onto master/reference
    datasets". Both follow from reading the configuration instead of
    hardcoding a screen: ME2N reports `fiscal: hidden`, MB51 reports
    `date: mandatory`, and a master-data T-Code would report both hidden.

    `fiscal_enabled` is reported SEPARATELY from the field state because
    they mean different things: the field can be visible while posting
    period filtering stays gated off (R-48), and the frontend must explain
    that rather than silently dropping the user's input.
    """
    return {
        "t_code": cfg.t_code,
        "dataset_id": cfg.dataset_id,
        "modes": [m.value for m in cfg.supported_modes],
        "default_mode": cfg.default_mode.value,
        "mode_selectable": cfg.user_selectable_mode,
        "date": {
            "state": _FIELD_STATE[cfg.date_field_state],
            "coverage_from": _iso(cfg.coverage_from),
            "coverage_to": _iso(cfg.coverage_to),
        },
        "fiscal": {
            "state": _FIELD_STATE[cfg.fiscal_field_state],
            "enabled": cfg.sap_period_filtering_enabled,
            "supports_special_periods": cfg.supports_special_periods,
            "coverage_from": cfg.fiscal_coverage_from,
            "coverage_to": cfg.fiscal_coverage_to,
            # Why the field exists but cannot be used. Shown as help text
            # rather than left to the user to discover by being refused.
            "disabled_reason": (
                None
                if cfg.sap_period_filtering_enabled
                else "Posting-period semantics for this dataset are not yet "
                     "verified, so period filtering is disabled. Use the "
                     "date range."
            ),
        },
    }


def _iso(value: Any) -> str | None:
    """Dates cross the API as `YYYY-MM-DD` (API standard, not display)."""
    return None if value is None else value.isoformat()


def supported_modes_doc() -> list[dict[str, str]]:
    """Human-readable selection modes."""
    return [
        {
            "mode": SelectionMode.DATE_RANGE.value,
            "label": "Date Range",
            "description": "Select by business date.",
        },
        {
            "mode": SelectionMode.FISCAL_PERIOD_RANGE.value,
            "label": "Fiscal Period Range",
            "description": "Select by fiscal year and posting period.",
        },
        {
            "mode": SelectionMode.COMBINED.value,
            "label": "Date and Fiscal Period",
            "description": (
                "Both conditions are applied together (AND). Records must "
                "satisfy the date range and the fiscal period range."
            ),
        },
        {
            "mode": SelectionMode.NOTIFICATION_NUMBER.value,
            "label": "NC Number",
            "description": "Find a notification by its exact NC number.",
        },
        {
            "mode": SelectionMode.MASTER_DATA.value,
            "label": "Master Data",
            "description": "Search the master data using the report's fields.",
        },
    ]
