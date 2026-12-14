"""How a dataset may be executed - stated explicitly, never defaulted.

WHY THIS MODULE EXISTS
----------------------
`_Prepared.synthetic` used to default to **`True`**, so a dataset became
synthetic by **omission** rather than by decision. Combined with an
`entry.t_code != "FBL1N"` special case, selecting the real `FBL1N@6400`
fell through to the synthetic pilot table: the user asked for 1,392,252
archived SAP records and was served a development fixture behind a
banner, with an empty grid when nothing matched.

An empty grid reads as *"the archive holds nothing for this
selection"*. That is a **different fact about the archive** from *"this
dataset cannot be executed yet"*, and the user cannot tell them apart.

So classification is now a **closed enumeration with no default**. A
dataset that nobody classified is `UNCLASSIFIED` and is **REFUSED** -
fail closed, the same reasoning that makes an empty authorization scope
raise rather than return nothing.
"""
from __future__ import annotations

from enum import Enum
from typing import Final

from app.columns.registry_seed import SYNTHETIC_DATASET_ID
from app.datasets.cji3_sources import EXECUTABLE_CJI3_DATASETS
from app.datasets.controlling_sources import EXECUTABLE_CONTROLLING_DATASETS
from app.datasets.logistics_sources import EXECUTABLE_LOGISTICS_DATASETS
from app.datasets.material_document_sources import (
    EXECUTABLE_MATERIAL_DOCUMENT_DATASETS,
)
from app.datasets.me2m_package import EXECUTABLE_ME2M_DATASETS
from app.datasets.mkvz_report import EXECUTABLE_MKVZ_DATASETS
from app.datasets.production_order_sources import (
    EXECUTABLE_PRODUCTION_ORDER_DATASETS,
)
from app.datasets.purchasing_sources import EXECUTABLE_PURCHASING_DATASETS
from app.datasets.qm03_package import DATASET_ID as QM03_DATASET_ID
from app.datasets.real_fi_report import EXECUTABLE_REAL_DATASETS
from app.datasets.selection_reports import REPORT_OF
from app.datasets.va05_report import EXECUTABLE_VA05_DATASETS
from app.datasets.vcust_package import DATASET_ID as VCUST_DATASET_ID


class ExecutionClass(str, Enum):
    """What a dataset id is allowed to do. No member means "assume"."""

    #: Owner-approved real mapping over `financial_accounting.line_item`.
    REAL_APPROVED = "REAL_APPROVED"
    #: A development fixture. Must be labelled as such in every response.
    SYNTHETIC_FIXTURE = "SYNTHETIC_FIXTURE"
    #: Archived and published, but not executable as a report yet, with
    #: a stated reason the user can act on.
    BLOCKED = "BLOCKED"
    #: Nobody classified it. Refused - never silently anything else.
    UNCLASSIFIED = "UNCLASSIFIED"


#: Datasets deliberately NOT executable, each with the reason a user
#: reads. The reason is required: a refusal a user cannot act on is
#: indistinguishable from a fault.
#:
#: `FBL1N_6400` is here and not merely absent from
#: `EXECUTABLE_REAL_DATASETS`, because "absent" is how it silently became
#: synthetic in the first place.
_NO_APPROVED_MAPPING: Final = (
    "{t_code} cannot be executed as a report yet: it has no approved "
    "source mapping. Its archived records can be viewed in the Archive "
    "browser."
)

BLOCKED_REASONS: Final[dict[str, str]] = {
    # Catalogued, archived, and awaiting an approved source mapping.
    # These were ALREADY refused before explicit classification existed
    # (the old `entry.t_code != "FBL1N"` branch), so listing them here
    # preserves their exact message rather than degrading it to the
    # generic "no execution classification" text - which would wrongly
    # report a known limitation as a configuration gap.
    # ⚠ `KSB1_1885` AND `MB51_6400` WERE HERE and were removed 2026-12-08
    # on the owner's instruction ("wire MB51_6400 and KSB1_1885
    # properly"). Their reason read "it has no approved source mapping",
    # which production CONTRADICTED: both carry `mapping_approved = true`
    # and `layout_verified = true`, and both sat in their own approved
    # allow-lists (`EXECUTABLE_CONTROLLING_DATASETS`,
    # `EXECUTABLE_MATERIAL_DOCUMENT_DATASETS`) all along.
    #
    # ⚠ `ME2N_6400` WAS HERE and was removed 2026-12-08 on the owner's
    # instruction ("remove the stale ME2N blocked entry"). Its reason
    # read "it has no approved source mapping", which stopped being true
    # on 2026-12-07 when the owner approved ME2N_6400's business column
    # names and it entered `EXECUTABLE_PURCHASING_DATASETS`; the stale
    # entry was simply never removed.
    #
    # It was UNREACHABLE, not merely wrong. `retrieval_routes` branches
    # on `classify()`, which returned REAL_APPROVED because the
    # purchasing allow-list is consulted BEFORE `BLOCKED_REASONS`, so
    # `blocked_reason` was never called for it and no user ever saw the
    # false sentence. That is what made it survive - and it meant
    # `classify` was giving the right answer for an order-dependent
    # reason, which is the one thing
    # `test_execution_classes_are_disjoint` exists to forbid. That test
    # had compared 3 of the 6 sets `classify` reads and so could not see
    # the overlap at all (found 2026-12-08 while wiring COOIS; the test
    # now compares every set).
    #
    # `ME2N_1885`, approved the same day, was never added here - so the
    # defect was in one of the pair, which is why no symmetry check
    # caught it either.
    # ⚠ Must fit `app/errors/problem.py::MAX_DETAIL_CHARS` (500), which
    # TRUNCATES rather than wrapping - measured: an earlier draft of the
    # (since removed) FBL1N_6400 entry ran to 569 characters and the user
    # was served a sentence cut off at "because its ex". The cap was NOT
    # raised to fit the message; the message was written to fit the cap.
    #
    # ⚠ `FBL1N_6400` WAS HERE and was removed 2026-12-06. Its reason said
    # six columns cannot be resolved from a `LABEL_ONLY` extract (Q20) and
    # that "executing it would mean guessing which field a column holds".
    # The first half is true and still is; the conclusion did not follow.
    # Measured against 6400's own header: the 3 duplicated labels occupy 6
    # positions (User Name 24/37, Vendor 28/84, Cleared/open items symbol
    # 29/100) and **0 of the 13 report concepts bind to any of them**, so
    # the report resolves with no guessing at all. Q20 remains OPEN and
    # those 6 columns remain unexposed - see
    # `real_fi_report.FBL1N_6400_UNRESOLVED_POSITIONS`.
    #
    # The lesson, recorded because it generalises: a block must be no
    # wider than the evidence for it. This one refused 1,392,252
    # reconciled records over 6 columns nobody had asked to see.
}

#: Datasets that ARE the synthetic pilot. Membership is explicit, so a
#: response can only be labelled synthetic because a dataset was
#: declared synthetic - never because a flag defaulted.
SYNTHETIC_DATASETS: Final[frozenset[str]] = frozenset({SYNTHETIC_DATASET_ID})


def classify(dataset_id: str) -> ExecutionClass:
    """The dataset's execution class. Total, and never guesses.

    Order matters only in that the three populated classes are disjoint;
    an id in two of them is a configuration error caught by
    `test_execution_classes_are_disjoint`.
    """
    if dataset_id in EXECUTABLE_REAL_DATASETS:
        return ExecutionClass.REAL_APPROVED
    # Logistics datasets the owner approved for publication (ZFI114_6400,
    # 2026-12-07). Their approval lives beside their import specification,
    # so the gate that permits publishing is the gate that permits reading.
    if dataset_id in EXECUTABLE_LOGISTICS_DATASETS:
        return ExecutionClass.REAL_APPROVED
    # Purchasing datasets whose 122 business names the owner approved
    # (ME2K_6400, 2026-12-07), on the same principle.
    if dataset_id in EXECUTABLE_PURCHASING_DATASETS:
        return ExecutionClass.REAL_APPROVED
    # Production order datasets the owner approved for execution
    # (COOIS_6400, 2026-12-08: "add coois to allow list"), on the same
    # principle. ⚠ `EXECUTABLE_PRODUCTION_ORDER_DATASETS` already held
    # COOIS_6400 from its import approval and was NOT consulted here, so
    # the dataset was publishable and unclassifiable at the same time -
    # the same shape as the §9 deferral: a set that exists and that no
    # decision path reads.
    if dataset_id in EXECUTABLE_PRODUCTION_ORDER_DATASETS:
        return ExecutionClass.REAL_APPROVED
    # Material document and controlling datasets the owner approved for
    # execution 2026-12-08 ("wire MB51_6400 and KSB1_1885 properly").
    #
    # ⚠ BOTH LISTS ALREADY EXISTED AND WERE NOT READ HERE, and both
    # datasets ALREADY had a catalogue entry AND a selection
    # configuration. The archived (2026-12-09) `material_document_import.py:336` and
    # `controlling_import.py:312` each honour their own list, so the
    # lists gated the IMPORT while nothing gated READING - and
    # `BLOCKED_REASONS` then told users they had "no approved source
    # mapping", which production contradicted (`mapping_approved = true`,
    # `layout_verified = true`). This single branch is what was missing;
    # the false reason was a symptom of its absence.
    if dataset_id in EXECUTABLE_MATERIAL_DOCUMENT_DATASETS:
        return ExecutionClass.REAL_APPROVED
    if dataset_id in EXECUTABLE_CONTROLLING_DATASETS:
        return ExecutionClass.REAL_APPROVED
    if dataset_id in EXECUTABLE_CJI3_DATASETS:
        return ExecutionClass.REAL_APPROVED
    if dataset_id in EXECUTABLE_ME2M_DATASETS:
        return ExecutionClass.REAL_APPROVED
    if dataset_id in EXECUTABLE_MKVZ_DATASETS:
        return ExecutionClass.REAL_APPROVED
    if dataset_id in EXECUTABLE_VA05_DATASETS:
        return ExecutionClass.REAL_APPROVED
    if dataset_id in REPORT_OF:
        return ExecutionClass.REAL_APPROVED
    if dataset_id in (QM03_DATASET_ID, VCUST_DATASET_ID):
        return ExecutionClass.REAL_APPROVED
    if dataset_id in SYNTHETIC_DATASETS:
        return ExecutionClass.SYNTHETIC_FIXTURE
    if dataset_id in BLOCKED_REASONS:
        return ExecutionClass.BLOCKED
    return ExecutionClass.UNCLASSIFIED


def blocked_reason(dataset_id: str) -> str:
    """The user-facing reason, or a refusal that says it is unclassified.

    An `UNCLASSIFIED` dataset gets a deliberately different message: it
    is a gap in configuration, not a known limitation of the archive,
    and conflating the two would hide the gap.
    """
    reason = BLOCKED_REASONS.get(dataset_id)
    if reason is not None:
        return reason
    return (
        f"{dataset_id} has no execution classification, so it cannot be "
        "executed. This is a configuration gap, not a property of the "
        "archived data."
    )


def is_synthetic(dataset_id: str) -> bool:
    """True only for a dataset DECLARED synthetic."""
    return dataset_id in SYNTHETIC_DATASETS
