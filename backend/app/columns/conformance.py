"""One naming authority for every application-facing surface.

Owner instruction 2026-12-05 §3. Q17 forbids any SAP technical field name
on a surface the user can see, and the surfaces are plural: canonical
names, display labels, API column metadata, table headers, filter labels,
search and sort fields, saved layouts, Excel and CSV headers, tooltips,
report descriptions and generated column definitions.

WHY A SEPARATE MODULE
    Enforcement was previously spread across the places that happened to
    remember it, and the display-label path was simply missed - a
    mutation test on 2026-12-05 made the contract emit `BLART` as a
    column header and all 1,412 backend tests passed. One guarded path
    and one unguarded path is the same as no guard, because an attacker
    or a careless edit only needs the unguarded one.

WHY THE BLOCKLIST IS NOT ENOUGH ON ITS OWN
    §3 is explicit: "Do not rely solely on SAP_TECHNICAL_FIELD_NAMES."
    That set holds 119 names. SAP has tens of thousands, every customer
    adds `Z*` and `Y*` ones, and this archive has 1,105 distinct fields
    across 15 datasets of which only a fraction are listed. A blocklist
    answers "is this one of the names we already know about?" - useful,
    but it cannot answer "is this an approved English business name?".

    So conformance is checked two ways, and a name must pass both:

    1. ALLOW-LIST (primary): is this exactly a name or label the
       persisted Global Business Column Registry approved? The registry
       is the authoritative runtime source, so anything it did not
       approve is not conformant regardless of how it looks.
    2. BLOCK-LIST plus shape heuristics (secondary): catches a name that
       slipped into the registry itself, and gives a specific diagnostic
       instead of "not in the registry".

    The allow-list is what makes this robust against SAP names nobody
    listed; the block-list is what makes the failure message useful.

WHERE SAP NAMES REMAIN LEGITIMATE
    Source metadata, source processing, provenance mappings and
    restricted technical evidence. `is_application_facing=False` skips
    the check for exactly those callers, and the caller has to say so.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

from app.columns.resolution import RegistryResolver
from app.columns.validation import BLOCKLIST_EXCEPTIONS, SAP_TECHNICAL_FIELD_NAMES

#: Surfaces a name can appear on. Named so a violation says WHERE.
SURFACES: Final = (
    "canonical_name",
    "display_label",
    "api_field",
    "table_header",
    "filter_label",
    "search_field",
    "sort_field",
    "saved_layout",
    "excel_header",
    "csv_header",
    "tooltip",
    "report_description",
    "generated_column_definition",
)

#: An all-caps token of 3-8 letters, optionally with digits, is the shape
#: of essentially every SAP field name: BUKRS, BELNR, LIFNR, RACCT, HKONT.
#:
#: A heuristic, deliberately. It is the SECONDARY check - the registry
#: allow-list is what actually decides - and it exists to catch an
#: unlisted SAP name with a clear message rather than to be exhaustive.
_SAP_SHAPE = re.compile(r"^[A-Z][A-Z0-9_]{2,7}$")

#: Legitimate all-caps business terms that are NOT SAP field names.
#: Without this the shape heuristic would reject real English headers.
_SHAPE_EXCEPTIONS: Final = frozenset({
    "ID", "VAT", "GST", "PO", "GL", "WBS", "UOM", "IBAN", "SWIFT",
    "USD", "EUR", "INR", "CNY", "GBP", "JPY", "CHF", "SEK", "DKK",
})

#: A `U_` prefix proves nothing (CLAUDE.md: "infer anything from a `U_`
#: prefix" is listed under Never), but `U_LIFNR` is still an SAP name
#: reaching a surface, so the stripped form is checked too.
_SAP_PREFIXES: Final = ("u_", "z_", "y_")


@dataclass(frozen=True)
class Violation:
    """One non-conformant name, with enough detail to act on."""

    value: str
    surface: str
    reason: str
    context: str = ""

    def __str__(self) -> str:
        where = f" in {self.context}" if self.context else ""
        return f"{self.surface}{where}: {self.value!r} - {self.reason}"


def normalise(value: str) -> str:
    """Reduce a label to the token an SAP name would be hiding in.

    `B L A R T`, `blart.`, `BLART ` and `(BLART)` are the same leak, and
    a check that only compared the raw string would miss three of them.
    """
    return "".join(ch for ch in value if ch.isalnum()).lower()


def _strip_sap_prefix(token: str) -> str:
    for prefix in _SAP_PREFIXES:
        if token.startswith(prefix) and len(token) > len(prefix):
            return token[len(prefix):]
    return token


def check_name(
    value: str,
    *,
    surface: str,
    approved_names: frozenset[str] | None = None,
    approved_labels: frozenset[str] | None = None,
    context: str = "",
) -> Violation | None:
    """Check one name on one surface. Returns None when conformant.

    `approved_names` / `approved_labels` come from the registry. When
    BOTH are omitted only the block-list and shape checks run, which is
    weaker - callers that can supply the registry vocabulary should.
    """
    if surface not in SURFACES:
        raise ValueError(f"unknown surface {surface!r}; expected one of {SURFACES}")

    stripped = value.strip()
    if not stripped:
        return Violation(value, surface, "empty name", context)

    token = normalise(stripped)
    if not token:
        return Violation(value, surface, "name has no alphanumeric content", context)

    # --- primary: the registry allow-list -------------------------------
    approved = set()
    if approved_names:
        approved |= {normalise(n) for n in approved_names}
    if approved_labels:
        approved |= {normalise(label) for label in approved_labels}
    if approved and token in approved:
        return None

    # --- secondary: the known-name block-list ---------------------------
    for candidate in (token, _strip_sap_prefix(token)):
        if candidate in SAP_TECHNICAL_FIELD_NAMES and candidate not in BLOCKLIST_EXCEPTIONS:
            return Violation(
                value, surface,
                f"{candidate!r} is a known SAP technical field name; Q17 "
                "forbids it on any application-facing surface",
                context,
            )

    # --- secondary: the shape heuristic ---------------------------------
    # Strip surrounding punctuation a label might carry: "(BLART)",
    # "BLART:", "- BLART". A character class, not a substring.
    bare = re.sub(r"^[^0-9A-Za-z]+|[^0-9A-Za-z]+$", "", stripped)
    if (
        _SAP_SHAPE.match(bare)
        and bare not in _SHAPE_EXCEPTIONS
        and " " not in bare
    ):
        return Violation(
            value, surface,
            f"{bare!r} has the shape of an SAP technical field name "
            "(all-caps single token) and is not an approved business name",
            context,
        )

    # --- unapproved, but not recognisably an SAP name -------------------
    if approved:
        return Violation(
            value, surface,
            "not an approved name or label in the Global Business Column "
            "Registry, which is the authoritative runtime naming source",
            context,
        )
    return None


def check_many(
    values: dict[str, str],
    *,
    surface: str,
    approved_names: frozenset[str] | None = None,
    approved_labels: frozenset[str] | None = None,
) -> list[Violation]:
    """Check a mapping of context -> name. Returns every violation.

    Every violation, not the first: a caller fixing one name wants to
    know about the other four in the same payload.
    """
    out: list[Violation] = []
    for context, value in values.items():
        violation = check_name(
            value, surface=surface, approved_names=approved_names,
            approved_labels=approved_labels, context=context,
        )
        if violation is not None:
            out.append(violation)
    return out


def registry_vocabulary(
    resolver: RegistryResolver,
) -> tuple[frozenset[str], frozenset[str]]:
    """The approved canonical names and display labels, from the registry.

    Read from the resolver rather than from a constant, because §3
    requires the persisted registry to be the authoritative runtime
    source and forbids an independent naming dictionary. A hard-coded
    copy here would BE that forbidden dictionary.
    """
    concepts = resolver.all_concepts()
    names = frozenset(c.canonical_name for c in concepts if c.canonical_name)
    labels = frozenset(c.display_label for c in concepts if c.display_label)
    return names, labels


class NamingConformanceError(RuntimeError):
    """An application-facing surface tried to emit a non-conformant name.

    A hard failure on purpose. The alternative - dropping the offending
    column - would turn a naming defect into a silently incomplete report,
    and "never silently discard source records or fields" is the stronger
    constraint. A refusal is loud, attributable and fixable.

    Not an HTTP 4xx: no request can cause this. It means the registry or
    the generator is wrong, so it surfaces as a 500 with a correlation id
    and the operator reads the message.
    """

    def __init__(self, violations: list[Violation]) -> None:
        self.violations = tuple(violations)
        detail = "; ".join(str(v) for v in violations)
        super().__init__(
            f"{len(violations)} naming violation(s) blocked this response "
            f"(Q17): {detail}"
        )
