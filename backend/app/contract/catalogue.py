"""The authorized T-Code catalogue, as the landing screen consumes it.

Joins three independent sources that must never be merged into one blob:

* **Authorization** - which T-Codes this user may see at all.
* **Selection configuration** - what the selection screen looks like.
* **Dataset completeness** - what is honestly known about the data.

Owner instruction section 4: "Expose only relevant completeness
information in the application. Provide concise user-facing notices and
more detailed evidence for authorized administrators." That is the
`include_evidence` flag, and it defaults to **False** - the safe direction.
Evidence text quotes extraction reports and measured row counts, which is
operational detail a report consumer does not need and should not have to
interpret.

A T-Code the user is not authorized for is ABSENT, not greyed out. A
disabled entry still discloses that the dataset exists, and the project's
authorization model is fail-closed by design.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final

from app.columns.registry_seed import SYNTHETIC_DATASET_ID
from app.datasets import registry as dataset_registry
from app.datasets.completeness import CompletenessState, DatasetCompleteness
from app.datasets.execution_class import (
    ExecutionClass,
    blocked_reason,
    classify,
)
from app.datasets.selection_reports import REPORTS
from app.selection.modes import TCodeSelectionConfig


@dataclass(frozen=True)
class CatalogueEntry:
    """One authorized (T-Code, dataset) pair."""

    t_code: str
    dataset_id: str
    company_code: str
    title: str
    module: str
    description: str

    #: Overrides the derived key. Needed only where two DATASETS share a
    #: (t_code, company_code) - the synthetic pilot sits alongside the
    #: real FBL1N@6400, and a derived key would collide with it. Default
    #: `None` keeps every real entry on the derived form.
    key_override: str | None = None

    def key(self) -> str:
        """The stable identifier the frontend routes on.

        `FBL1N@6400` rather than a bare T-Code: the same transaction can be
        delivered for more than one company, and those are different
        datasets with different coverage and different completeness. The
        project's own selection registry is keyed this way already.
        """
        return self.key_override or f"{self.t_code}@{self.company_code}"


#: Business descriptions of the delivered transactions. English business
#: language, no SAP field names - these are what a user reads in the
#: launcher. Module names follow the SAP application areas the users knew,
#: which Q17 does not touch: a module is not a column name.
CATALOGUE: dict[str, CatalogueEntry] = {
    "FBL1N@6400": CatalogueEntry(
        t_code="FBL1N", dataset_id="FBL1N_6400", company_code="6400",
        title="Vendor Line Items", module="Financial Accounting",
        description="Vendor open and cleared line items from the archive.",
    ),
    # Company 1885 was MISSING here while being imported, published and
    # the only FBL1N dataset that can actually execute
    # (`EXECUTABLE_REAL_DATASETS`): 6400's header is LABEL_ONLY, so Q20's
    # six unresolved columns keep it out of real retrieval. The selection
    # screen builds its company dropdown from the catalogue entries
    # sharing a T-Code, so the omission showed the user the exact INVERSE
    # of what works - 6400 offered and unable to serve a real row, 1885
    # serving 11,688 real rows and not listed at all.
    "FBL1N@1885": CatalogueEntry(
        t_code="FBL1N", dataset_id="FBL1N_1885", company_code="1885",
        title="Vendor Line Items", module="Financial Accounting",
        description="Vendor open and cleared line items from the archive.",
    ),
    # The synthetic development pilot, addressable BY NAME.
    #
    # It used to be reachable only by selecting the REAL `FBL1N@6400`
    # and falling through to it, which is exactly the silent
    # substitution this entry exists to end: the user asked for 1.39 M
    # archived records and got a fixture. Giving it its own key makes
    # choosing the fixture a decision, and frees `FBL1N@6400` to refuse
    # honestly (Q20).
    "FBL1N@6400-SYNTHETIC": CatalogueEntry(
        t_code="FBL1N", dataset_id=SYNTHETIC_DATASET_ID, company_code="6400",
        title="Vendor Line Items (synthetic development fixture)",
        module="Financial Accounting",
        description=(
            "SYNTHETIC development data - not real archived SAP records. "
            "Exercises the retrieval path where a real mapping is not yet "
            "approved."
        ),
        key_override="FBL1N@6400-SYNTHETIC",
    ),
    "FBL3N@1885": CatalogueEntry(
        t_code="FBL3N", dataset_id="FBL3N_1885", company_code="1885",
        title="G/L Account Line Items", module="Financial Accounting",
        description="General ledger account line items.",
    ),
    "FBL5N@1885": CatalogueEntry(
        t_code="FBL5N", dataset_id="FBL5N_1885", company_code="1885",
        title="Customer Line Items", module="Financial Accounting",
        description="Customer open and cleared line items.",
    ),
    "KSB1@1885": CatalogueEntry(
        t_code="KSB1", dataset_id="KSB1_1885", company_code="1885",
        title="Cost Center Line Items", module="Controlling",
        description="Cost centre actual line items.",
    ),
    "KSB1@6400": CatalogueEntry(
        t_code="KSB1", dataset_id="KSB1_6400", company_code="6400",
        title="Cost Center Line Items", module="Controlling",
        description="Cost center actual line items.",
    ),
    "CJI3@6400": CatalogueEntry(
        t_code="CJI3", dataset_id="CJI3_6400", company_code="6400",
        title="Project Actual Line Items", module="Project System",
        description="Project actual cost line items.",
    ),
    "CJI3@1885": CatalogueEntry(
        t_code="CJI3", dataset_id="CJI3_1885", company_code="1885",
        title="Project Actual Line Items", module="Project System",
        description="Project actual cost line items.",
    ),
    "MB51@6400": CatalogueEntry(
        t_code="MB51", dataset_id="MB51_6400", company_code="6400",
        title="Material Document List", module="Materials Management",
        description="Material document movements.",
    ),
    "MB51@1885": CatalogueEntry(
        t_code="MB51", dataset_id="MB51_1885", company_code="1885",
        title="Material Document List", module="Materials Management",
        description="Material document movements.",
    ),
    "QM03@6400": CatalogueEntry(
        t_code="QM03", dataset_id="QM03_6400", company_code="6400",
        title="Quality Notifications", module="Quality Management",
        description="Find a quality notification by NC Number.",
    ),
    # Owner 2026-12-09: "start import mkvz" (revisions 0072/0077), published.
    "MKVZ@6400": CatalogueEntry(
        t_code="MKVZ", dataset_id="MKVZ_6400", company_code="6400",
        title="Suppliers by Purchasing Organization", module="Materials Management",
        description="The supplier list per purchasing organization: address, account "
        "group, order currency, payment terms and purchasing blocks.",
    ),
    # Owner 2026-12-09: "start import VA05" (revision 0078), report list only.
    "VA05@6400": CatalogueEntry(
        t_code="VA05", dataset_id="VA05_6400", company_code="6400",
        title="Sales Orders", module="Sales and Distribution",
        description="The sales order list, one row per schedule line: customer, "
        "material, quantities, delivery dates and net value.",
    ),
    "VCUST@6400": CatalogueEntry(
        t_code="VCUST", dataset_id="VCUST_6400", company_code="6400",
        title="Customer List", module="Sales and Distribution",
        description="Search the SAP customer list by customer account number or name.",
    ),
    "ME2N@6400": CatalogueEntry(
        t_code="ME2N", dataset_id="ME2N_6400", company_code="6400",
        title="Purchasing Documents by Number", module="Materials Management",
        description="Purchasing documents, including scheduling agreements.",
    ),
    # ⚠ PUBLISHED SINCE 2026-12-07 AND UNREACHABLE UNTIL THIS ENTRY - the
    # SAME defect the ZFI114 comment below records, recurring. Owner
    # 2026-12-08: *"frontend show some tcode show single Tcode"*. The
    # database holds ME2N for BOTH companies and the landing screen lists
    # THIS DICT, not the database, so company 1885's 8,713 published rows
    # had no card, no selection screen and no route in - indistinguishable
    # from "the archive holds no ME2N for 1885".
    #
    # ⚠ ITS BASE DATE IS NOT 6400's. Measured through the RLS request path:
    # ME2N@1885 has ZERO populated `purchase_order_date` rows, while
    # `document_date` is populated in all 8,713 (2012-01-25..2024-03-26, 0
    # NULL). Its selection config therefore declares `document_date`; using
    # 6400's column would return nothing under a MANDATORY date filter and
    # read as an empty archive.
    "ME2N@1885": CatalogueEntry(
        t_code="ME2N", dataset_id="ME2N_1885", company_code="1885",
        title="Purchasing Documents by Number", module="Materials Management",
        description="Purchasing documents, including scheduling agreements.",
    ),
    # Imported, reconciled and PUBLISHED 2026-12-07 and, until this entry,
    # unreachable: the landing screen lists this dict, not the database
    # (owner: "import data frontend not show check it").
    "ZFI114@6400": CatalogueEntry(
        t_code="ZFI114", dataset_id="ZFI114_6400", company_code="6400",
        title="Stock Transfer Report", module="Materials Management",
        description=(
            "Stock transfers between plants: delivery challans, goods issue "
            "and goods receipt quantities, with GST details."
        ),
    ),
    # Owner 2026-12-08: "add coois to catalogue", then "use GSTRP basic
    # start date and add coois to allow list". PUBLISHED the same day and,
    # until this entry, unreachable - the landing screen lists this dict,
    # not the database, the same gap ZFI114 had.
    #
    # ⚠ A CATALOGUE ENTRY ALONE WAS NOT ENOUGH, and the project's own
    # tests said so. My first attempt added only this entry, expecting
    # `entry_to_dict`'s `executable: false` branch to list COOIS as
    # visible-but-not-runnable. Two tests refused it:
    # `test_every_catalogue_entry_has_a_selection_configuration` (the
    # omission is invisible in /catalogue and surfaces only on the
    # selection screen) and `test_every_catalogued_dataset_is_classified`
    # (UNCLASSIFIED is a fail-closed backstop, not a resting state). Both
    # are right; the entry needs a selection config AND an execution
    # class, which is why those exist now.
    "COOIS@6400": CatalogueEntry(
        t_code="COOIS", dataset_id="COOIS_6400", company_code="6400",
        title="Production Order Headers", module="Production Planning",
        description=(
            "Production order headers: order and material, scheduled and "
            "actual dates, quantities and status."
        ),
    ),
    # Owner 2026-12-07: "wire ME2K to the frontend like ZFI114".
    "ME2K@6400": CatalogueEntry(
        t_code="ME2K", dataset_id="ME2K_6400", company_code="6400",
        title="Purchasing Documents by Cost Center", module="Materials Management",
        description=(
            "Purchasing document items with their account assignment: cost "
            "center, G/L account, order quantities and net order values."
        ),
    ),
    # Owner 2026-12-09: "next me2m" (revision 0071).
    "ME2M@6400": CatalogueEntry(
        t_code="ME2M", dataset_id="ME2M_6400", company_code="6400",
        title="Purchasing Documents by Material", module="Materials Management",
        description=(
            "Purchase order items as SAP's ME2M listed them: vendor or supplying "
            "plant, material, plant, quantities still to deliver and invoice, net "
            "order value."
        ),
    ),
    "ME2M@1885": CatalogueEntry(
        t_code="ME2M", dataset_id="ME2M_1885", company_code="1885",
        title="Purchasing Documents by Material", module="Materials Management",
        description=(
            "Purchase order items as SAP's ME2M listed them: vendor or supplying "
            "plant, material, plant, quantities still to deliver and invoice, net "
            "order value."
        ),
    ),
    # Owner 2026-12-09: "next start me2j" (revision 0070).
    "ME2J@6400": CatalogueEntry(
        t_code="ME2J", dataset_id="ME2J_6400", company_code="6400",
        title="Purchasing Documents for Project", module="Materials Management",
        description=(
            "Purchase order items with their account assignment to WBS elements: "
            "vendor, plant, quantities, net price and item net value."
        ),
    ),
    "ME2J@1885": CatalogueEntry(
        t_code="ME2J", dataset_id="ME2J_1885", company_code="1885",
        title="Purchasing Documents for Project", module="Materials Management",
        description=(
            "Purchase order items with their account assignment to WBS elements: "
            "vendor, plant, quantities, net price and item net value."
        ),
    ),
    # Owner 2026-12-09: "then start me2k import" (revision 0067).
    "ME2K@1885": CatalogueEntry(
        t_code="ME2K", dataset_id="ME2K_1885", company_code="1885",
        title="Purchasing Documents by Cost Center", module="Materials Management",
        description=(
            "Purchasing document items with their account assignment: cost "
            "center, G/L account, order quantities and net order values."
        ),
    ),
}


CATALOGUE.update({
    f"{r.t_code}@{company}": CatalogueEntry(
        t_code=r.t_code, dataset_id=dataset, company_code=company,
        title=r.title, module=r.module, description=r.title + ".",
    )
    for r in REPORTS for dataset, company in r.companies
})


def _completeness_block(
    c: DatasetCompleteness, *, include_evidence: bool
) -> dict[str, Any]:
    """Completeness for one dataset, at the caller's authorization level.

    The user-facing form carries the dimension STATES and the plain-English
    notices. The administrator form adds the evidence string and the
    measured counts behind each state.
    """
    block: dict[str, Any] = {
        "dataset_id": c.dataset_id,
        "states": {name: s.state.value for name, s in c.dimensions()},
        "notices": list(c.notices()),
        "archive_limitations": list(c.archive_limitations),
        "requires_publication_approval": c.requires_publication_approval,
    }
    if include_evidence:
        block["evidence"] = {
            name: {
                "state": s.state.value,
                "evidence": s.evidence,
                "affected_count": s.affected_count,
                "population_count": s.population_count,
            }
            for name, s in c.dimensions()
        }
    return block


#: Execution classes that cannot be RUN, whatever their selection
#: configuration says. `UNCLASSIFIED` is included deliberately: an
#: unclassified dataset has had no execution decision made, and
#: advertising it as runnable would be asserting one.
_NOT_EXECUTABLE: Final = frozenset(
    {ExecutionClass.BLOCKED, ExecutionClass.UNCLASSIFIED}
)


def entry_to_dict(
    entry: CatalogueEntry,
    cfg: TCodeSelectionConfig | None,
    *,
    include_evidence: bool,
) -> dict[str, Any]:
    """One catalogue row for the landing screen."""
    completeness = dataset_registry.get(entry.dataset_id)
    cls = classify(entry.dataset_id)
    executable = cfg is not None and cls not in _NOT_EXECUTABLE
    body: dict[str, Any] = {
        "key": entry.key(),
        "t_code": entry.t_code,
        "dataset_id": entry.dataset_id,
        "company_code": entry.company_code,
        # Published so the UI can tell a development fixture from the
        # real archive WITHOUT parsing the title, and so the company
        # dropdown can exclude it: the fixture shares company 6400 with
        # the real FBL1N@6400 and would otherwise render "6400" twice.
        "execution_class": cls.value,
        "title": entry.title,
        "module": entry.module,
        "description": entry.description,
        "completeness": _completeness_block(
            completeness, include_evidence=include_evidence
        ),
        # Whether the transaction can actually be RUN. A catalogue entry
        # that cannot be executed is still listed, because hiding it would
        # look like the archive lacks the data; it is listed with a reason.
        #
        # ⚠ BOTH CONDITIONS, NOT JUST THE SELECTION CONFIG. This read
        # `cfg is not None` until 2026-12-08, which tests only whether a
        # SELECTION CONFIGURATION exists and never consults the EXECUTION
        # CLASS. KE5Z@6400 and CJI3@6400 have selection configs and are
        # `BLOCKED`, so the landing page advertised them as runnable with
        # `not_executable_reason: null` - measured in a real browser
        # against production:
        #
        #   KE5Z@6400  executable=True  class=BLOCKED  reason=None
        #   CJI3@6400  executable=True  class=BLOCKED  reason=None
        #
        # The user clicked Execute and got `400 SEL_001`. The refusal text
        # was correct and arrived in the wrong place: a card that should
        # have been marked unavailable WITH ITS REASON instead looked
        # ready, so an honest block read as a broken report.
        #
        # This is the project's own "advertised and accepted need one
        # rule": `/catalogue` said yes while `_prepare` said no, and each
        # route was self-consistent, so neither could see it.
        "executable": executable,
    }
    if cfg is None or not executable:
        # The SPECIFIC reason, never a generic one. A blocked dataset's
        # reason names the open question; a dataset with no selection
        # configuration says so. Reporting the wrong one sends the reader
        # to look for a missing config that is not missing.
        body["not_executable_reason"] = (
            blocked_reason(entry.dataset_id)
            if cls in _NOT_EXECUTABLE
            else "No approved selection configuration exists for this dataset yet."
        )
    # ⚠ ALWAYS PRESENT, EVEN WHEN NOT EXECUTABLE. `coverage` used to be
    # written only in the executable branch, and the frontend's own type
    # declares it REQUIRED (`src/api/types.ts`), so `Landing.tsx`
    # dereferences `entry.coverage.from` unconditionally. Making KE5Z and
    # CJI3 non-executable therefore crashed the WHOLE landing page with
    # `TypeError: Cannot read properties of undefined (reading 'from')`
    # inside the catalogue `Array.map` - a blank screen, no cards at all,
    # measured in a real browser against production.
    #
    # The latent defect predates that change: any non-executable entry
    # would have done it, and one existed only because every listed
    # dataset happened to have a selection config.
    #
    # Coverage is a fact about the DATA, not about whether a report may be
    # run, so sending it always is also the more honest contract: a
    # blocked dataset still covers the dates it covers.
    body["coverage"] = {
        "from": (
            cfg.coverage_from.isoformat()
            if cfg is not None and cfg.coverage_from
            else None
        ),
        "to": (
            cfg.coverage_to.isoformat()
            if cfg is not None and cfg.coverage_to
            else None
        ),
    }
    return body


def user_facing_notice_count(dataset_id: str) -> int:
    """How many notices a dataset carries. Used for a badge on the card."""
    return len(dataset_registry.get(dataset_id).notices())


def has_known_gap(dataset_id: str) -> bool:
    """True when some dimension is worse than verified-complete.

    Drives the amber indicator on a catalogue card. Deliberately NOT named
    `is_incomplete`: `NOT_APPLICABLE` is not a gap, and `UNVERIFIED` is not
    the same as incomplete - it means nobody has checked.
    """
    c = dataset_registry.get(dataset_id)
    return any(
        s.state
        not in (
            CompletenessState.VERIFIED_COMPLETE,
            CompletenessState.NOT_APPLICABLE,
        )
        for _, s in c.dimensions()
    ) or bool(c.archive_limitations)
