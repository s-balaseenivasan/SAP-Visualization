"""The single registry validator - rules a CHECK constraint cannot express.

Division of labour, per the approved architecture 6:
  * DATABASE CHECK   single-row, context-free: snake_case, length, US
                     spelling, no _pNNN, approval needs a reference.
  * THIS MODULE      cross-table and set-lookup rules: SAP technical-name
                     rejection, reserved identifiers, duplicate mappings.

NO COMPETING VALIDATORS. The snake_case pattern, the forbidden-pattern
list and the _pNNN rejection are IMPORTED from app.standards.naming rather
than restated, so there is exactly one definition of each rule.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from app.standards.naming import (
    FORBIDDEN_COLUMN_PATTERNS,
    explain_column,
    is_valid_column_name,
)

#: PostgreSQL reserved words that cannot be a bare column name.
#: Not the full keyword list: the ones a business vocabulary plausibly hits.
RESERVED_IDENTIFIERS: Final = frozenset({
    "all", "analyse", "analyze", "and", "any", "array", "as", "asc", "both",
    "case", "cast", "check", "collate", "column", "constraint", "create",
    "current_catalog", "current_date", "current_role", "current_schema",
    "current_time", "current_timestamp", "current_user", "default",
    "deferrable", "desc", "distinct", "do", "else", "end", "except", "false",
    "fetch", "for", "foreign", "from", "grant", "group", "having", "in",
    "initially", "intersect", "into", "lateral", "leading", "limit",
    "localtime", "localtimestamp", "not", "null", "offset", "on", "only",
    "or", "order", "placing", "primary", "references", "returning", "select",
    "session_user", "some", "symmetric", "table", "then", "to", "trailing",
    "true", "union", "unique", "user", "using", "variadic", "when", "where",
    "window", "with", "authorization", "binary", "cross", "full", "inner",
    "is", "isnull", "join", "left", "like", "natural", "notnull", "outer",
    "overlaps", "right", "similar", "verbose",
})

#: SAP technical field names measured in the real extracts. A business
#: column name may never BE one of these - the rule a CHECK cannot express,
#: because it needs a set lookup.
SAP_TECHNICAL_FIELD_NAMES: Final = frozenset({
    # FI
    "bukrs", "belnr", "buzei", "gjahr", "monat", "budat", "bldat", "cpudt",
    "augdt", "augbl", "blart", "bschl", "koart", "shkzg", "hkont", "konto",
    "lifnr", "kunnr", "waers", "hwaer", "wrshb", "dmshb", "xblnr", "sgtxt",
    "usnam", "faedt", "zaldt", "jamon", "valut", "vbund", "prctr", "kostl",
    "gsber", "projk", "altkt", "fkber", "bewar", "awtyp", "awkey", "sname",
    # EC-PCA
    "rbukrs", "ryear", "poper", "racct", "rprctr", "rfarea", "rassc", "hsl",
    "ksl", "msl", "runit", "docnr", "docln", "docct", "docty", "stokz",
    "drcrk", "refdocnr", "refdocln", "refactiv", "wsdat", "rmvct", "aubel",
    # CO / PS
    "obart", "objid", "kstar", "wkgbtr", "kwaer", "wtgbtr", "twaer", "versn",
    "vrgng", "perab", "pobart", "pobid", "refbz", "psppp", "ps_psp_pnr",
    # MM
    "matnr", "werks", "lgort", "mblnr", "mjahr", "zeile", "bwart", "menge",
    "meins", "ebeln", "ebelp", "aufnr", "bedat", "ekorg", "ekgrp", "epstp",
    "pstyp", "loekz", "netpr", "peinh", "eindt", "aufpl", "aplzl", "banfn",
    "mwskz", "bstyp", "bsart", "bprme", "txjcd", "ematn", "zekkn", "gkont",
    # SD
    "vbeln", "vbelp", "vbel2",
    # AA
    "anln1", "anln2",
    # client / system
    "mandt", "awsys", "stflg", "timestmp",
})

#: Business names deliberately allowed although they collide with the
#: blocklist above, because the English business term IS that word and the
#: name is unambiguous in a business vocabulary. Kept short and explicit.
BLOCKLIST_EXCEPTIONS: Final[frozenset[str]] = frozenset()

_AMOUNT_BASES: Final = (
    "transaction_currency", "company_currency", "second_local_currency",
    "profit_center_currency", "controlling_area_currency",
)


@dataclass(frozen=True)
class RegistryViolation:
    rule: str
    subject: str
    detail: str

    def __str__(self) -> str:
        return f"[{self.rule}] {self.subject}: {self.detail}"


def _norm(name: object) -> str | None:
    return name.strip().lower() if isinstance(name, str) else None


def validate_canonical_name(name: object) -> list[RegistryViolation]:
    """Every naming rule for a canonical business column name.

    Case-insensitive throughout: `Posting_Date` must fail for the same
    reason `posting_date` would, and must not slip past a lowercase-only
    check.
    """
    out: list[RegistryViolation] = []
    if not isinstance(name, str) or not name.strip():
        return [RegistryViolation("NAME_EMPTY", repr(name), "a canonical name is required")]

    raw, low = name.strip(), name.strip().lower()

    # Case matters: the registry stores lowercase snake_case only.
    if raw != low:
        out.append(RegistryViolation(
            "NAME_NOT_LOWERCASE", raw,
            "canonical names are lowercase snake_case; "
            f"{raw!r} differs from {low!r}",
        ))

    # Reuse app.standards.naming rather than restating the pattern.
    if not is_valid_column_name(low):
        out.append(RegistryViolation(
            "NAME_INVALID", raw, explain_column(low) or "invalid column name",
        ))

    if len(low.encode("utf-8")) > 63:
        out.append(RegistryViolation(
            "NAME_TOO_LONG", raw,
            f"{len(low.encode('utf-8'))} bytes exceeds PostgreSQL's 63-byte "
            f"identifier limit",
        ))

    if low in RESERVED_IDENTIFIERS:
        out.append(RegistryViolation(
            "NAME_RESERVED", raw,
            f"{low!r} is a reserved SQL identifier and would require quoting "
            f"in every generated statement",
        ))

    if low in SAP_TECHNICAL_FIELD_NAMES and low not in BLOCKLIST_EXCEPTIONS:
        out.append(RegistryViolation(
            "NAME_IS_SAP_FIELD", raw,
            f"{low!r} is an SAP technical field name and may never be an "
            f"application-facing column name (ADR-049)",
        ))

    if "centre" in low:
        out.append(RegistryViolation(
            "NAME_BRITISH_SPELLING", raw,
            "US spelling is the standard: use 'center', not 'centre'",
        ))

    for pattern, why in FORBIDDEN_COLUMN_PATTERNS:
        if pattern.search(low):
            out.append(RegistryViolation("NAME_FORBIDDEN_PATTERN", raw, why))
            break

    return out


def validate_name_against_sap_field(
    canonical_name: object, sap_field_name: object
) -> list[RegistryViolation]:
    """A business name may not equal its own SAP field, case-insensitively."""
    a, b = _norm(canonical_name), _norm(sap_field_name)
    if a is None or b is None:
        return []
    if a == b:
        return [RegistryViolation(
            "NAME_EQUALS_SAP_FIELD", str(canonical_name),
            f"the business name equals its SAP field name {sap_field_name!r}; "
            f"ADR-049 forbids exposing an SAP technical name",
        )]
    return []


def validate_semantic_explicitness(
    *,
    canonical_name: str,
    semantic_domain: str,
    currency_column: str | None = None,
    unit_column: str | None = None,
) -> list[RegistryViolation]:
    """Currency, quantity, date and identifier semantics must be explicit."""
    out: list[RegistryViolation] = []
    low = canonical_name.strip().lower()

    if semantic_domain == "amount":
        if low == "amount":
            out.append(RegistryViolation(
                "AMOUNT_NO_BASIS", canonical_name,
                "a bare 'amount' is forbidden: the archive carries both "
                "transaction and company currency amounts",
            ))
        elif not any(low.endswith(b) for b in _AMOUNT_BASES):
            out.append(RegistryViolation(
                "AMOUNT_NO_BASIS", canonical_name,
                f"an amount name must state its currency basis, one of "
                f"{list(_AMOUNT_BASES)}",
            ))
        if currency_column is None:
            out.append(RegistryViolation(
                "AMOUNT_NO_CURRENCY_REF", canonical_name,
                "an amount must reference the business column holding its "
                "currency code",
            ))

    if semantic_domain == "quantity" and unit_column is None:
        out.append(RegistryViolation(
            "QUANTITY_NO_UNIT_REF", canonical_name,
            "a quantity must reference its unit-of-measure column; measured, "
            "MSL uses RUNIT while U_MENGE uses U_MEINS, so quantities sharing "
            "a name but not a unit cannot be summed",
        ))

    if semantic_domain == "business_date" and not low.endswith("_date"):
        out.append(RegistryViolation(
            "DATE_NOT_NAMED_DATE", canonical_name,
            "a business date name ends with '_date' and names its event, "
            "e.g. posting_date, purchase_order_date",
        ))

    return out


def detect_semantic_collisions(
    rows: list[tuple[str, str, str]],
) -> list[RegistryViolation]:
    """One canonical name claimed by incompatible semantic domains.

    `rows` is (canonical_name, semantic_domain, native_data_type).
    This is the rule that stops a business column name being reused for an
    incompatible concept.
    """
    by_name: dict[str, set[tuple[str, str]]] = {}
    for name, domain, dtype in rows:
        by_name.setdefault(name.strip().lower(), set()).add((domain, dtype))
    out: list[RegistryViolation] = []
    for name, variants in sorted(by_name.items()):
        if len(variants) > 1:
            out.append(RegistryViolation(
                "SEMANTIC_COLLISION", name,
                f"claimed by incompatible definitions {sorted(variants)}; one "
                f"business name must mean exactly one thing",
            ))
    return out


#: Legal mapping lifecycle transitions. Mirrors the database trigger in
#: migration 0009 - the trigger is authoritative; this is the pre-flight
#: check so a caller gets a clear error before hitting the database.
LEGAL_TRANSITIONS: Final = {
    "DRAFT": frozenset({"PROVISIONAL", "PENDING", "REJECTED"}),
    "PROVISIONAL": frozenset({"APPROVED", "PENDING", "REJECTED"}),
    "PENDING": frozenset({"PROVISIONAL", "REJECTED"}),
    "APPROVED": frozenset({"SUPERSEDED", "REJECTED"}),
    "REJECTED": frozenset({"PROVISIONAL"}),
    "SUPERSEDED": frozenset(),
}


def validate_transition(
    from_status: str, to_status: str
) -> list[RegistryViolation]:
    """Whether a lifecycle transition is legal."""
    allowed = LEGAL_TRANSITIONS.get(from_status)
    if allowed is None:
        return [RegistryViolation(
            "UNKNOWN_STATUS", from_status, "not a recognised mapping status",
        )]
    if to_status not in allowed:
        return [RegistryViolation(
            "ILLEGAL_TRANSITION", f"{from_status}->{to_status}",
            f"legal transitions from {from_status} are {sorted(allowed)}",
        )]
    return []


def is_production_eligible(
    *, mapping_status: str, concept_approval_status: str
) -> bool:
    """Only APPROVED-over-APPROVED is production-eligible.

    Mirrors sap_config.v_production_column_mapping. Kept deliberately dumb:
    anything other than both-approved is ineligible, so a new status can
    never become eligible by accident.
    """
    return mapping_status == "APPROVED" and concept_approval_status == "APPROVED"
