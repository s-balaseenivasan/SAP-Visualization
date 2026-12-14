"""The authorized T-Code catalogue and the dynamic selection screen.

Authorization is applied as a FILTER, not as a per-entry flag: a T-Code
the user cannot run is absent from the response entirely. Returning it
with `"authorized": false` would disclose which datasets exist, and the
archive's company scoping exists precisely to prevent that.
"""
from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.api.deps import AppContainer, Authenticated, container, current_user
from app.api.v1.retrieval_routes import _wide_columns_if_loaded, wide_report_fields
from app.auth.authorization import (
    authorize_company,
    authorize_dataset,
    authorize_tcode,
)
from app.columns.registry_seed import (
    FBL1N_KEY_COLUMNS,
    FBL1N_SYNTHETIC_COLUMNS,
    synthetic_resolver,
)
from app.contract.catalogue import CATALOGUE, entry_to_dict
from app.contract.envelope import CONTRACT_VERSION, ok
from app.contract.fields import (
    FieldSet,
    build_field_set,
    selection_descriptor,
    supported_modes_doc,
    unfilterable_columns,
)
from app.core.settings import get_settings
from app.datasets import selection_reports
from app.datasets.cji3_report import cji3_field_set, is_cji3_report
from app.datasets.controlling_report import (
    controlling_field_set,
    is_controlling_report,
)
from app.datasets.execution_class import ExecutionClass, classify
from app.datasets.logistics_report import (
    is_logistics_report,
    logistics_field_set,
)
from app.datasets.material_document_report import (
    is_material_document_report,
    material_document_field_set,
)
from app.datasets.me2j_report import is_me2j_report, me2j_field_set
from app.datasets.me2m_report import is_me2m_report, me2m_field_set
from app.datasets.me2n_report import is_me2n_report, me2n_field_set
from app.datasets.mkvz_report import is_mkvz_report, mkvz_field_set
from app.datasets.production_order_report import (
    is_production_order_report,
    production_order_field_set,
)
from app.datasets.purchasing_report import (
    is_purchasing_report,
    purchasing_field_set,
)
from app.datasets.qm03_report import is_qm03_report, qm03_field_set
from app.datasets.real_fi_report import (
    REAL_FI_KEY_COLUMNS,
    REAL_FI_REPORT_COLUMNS,
    real_fi_resolver,
)
from app.datasets.va05_report import is_va05_report, va05_field_set
from app.datasets.vcust_report import is_vcust_report, vcust_field_set
from app.errors.taxonomy import AppError, Category
from app.selection import registry as selection_registry

router = APIRouter(tags=["catalogue"])

#: The pilot runs on synthetic fixtures. There is deliberately no real
#: resolver: constructing one requires approved source mappings, and none
#: is authorised.
RESOLVER = synthetic_resolver()


#: Databases that hold REAL archived SAP records.
#:
#: MEASURED DEFECT 2026-12-07: `FBL1N@6400-SYNTHETIC` - a synthetic
#: development fixture, explicitly "not real archived SAP records" - was
#: listed in the production menu beside the four real datasets, so
#: `FBL1N` appeared THREE times and one of them was fabricated data. The
#: entry is correct and must stay (the browser suite drives the retrieval
#: path through it where no real mapping is approved); what was missing
#: was any gate on WHERE it is offered.
#:
#: Keyed on the connected database, NOT on `APP_ENV`. `APP_ENV` defaults
#: to `local`, so a gate reading it would FAIL OPEN: the fixture would
#: stay visible on the real archive until somebody remembered to set a
#: variable, and forgetting it shows fabricated records next to
#: 1,392,252 reconciled ones. The database name is what the server is
#: actually serving, and it cannot be forgotten into the wrong state.
PRODUCTION_DATABASES: frozenset[str] = frozenset({"historical_data"})


def _serves_real_archive() -> bool:
    """True when this process is connected to a real-archive database."""
    try:
        return get_settings().database.database in PRODUCTION_DATABASES
    except Exception:  # pragma: no cover - settings always load in practice
        # Fail CLOSED: an unreadable configuration hides the fixture
        # rather than risking it beside real financial records.
        return True


def _is_authorized(auth: Authenticated, t_code: str, company: str) -> bool:
    """The SAME rule execution applies (`retrieval_routes._require_entry`).

    The two single-dimension checks alone admitted a (company, T-Code)
    pair nobody granted: a user holding 1885 for FBL3N only and 6400 for
    FBL1N was offered FBL1N@1885, then refused with AUTHZ on Execute
    (frontend audit S1, 2026-12-08). Advertised and accepted need one rule.
    """
    try:
        authorize_tcode(auth.user, t_code)
        authorize_company(auth.user, company)
        authorize_dataset(auth.user, company, t_code)
    except AppError:
        return False
    return True


@router.get("/catalogue")
def catalogue(
    auth: Annotated[Authenticated, Depends(current_user)],
) -> dict[str, Any]:
    """Every T-Code this user may open, with coverage and completeness."""
    # Administrators see the evidence behind each completeness state;
    # everyone else sees the plain-English notices only (owner section 4).
    include_evidence = auth.user.is_admin

    # Synthetic fixtures are never offered beside real archived records.
    hide_synthetic = _serves_real_archive()

    entries = []
    for key, entry in CATALOGUE.items():
        if not _is_authorized(auth, entry.t_code, entry.company_code):
            continue
        if hide_synthetic and classify(entry.dataset_id) is (
            ExecutionClass.SYNTHETIC_FIXTURE
        ):
            continue
        try:
            cfg = selection_registry.get(entry.t_code, entry.dataset_id)
        except KeyError:
            cfg = None
        entries.append(entry_to_dict(entry, cfg, include_evidence=include_evidence))
        del key

    return ok(
        entries,
        contract_version=CONTRACT_VERSION,
        selection_modes=supported_modes_doc(),
        # Named so the UI can label synthetic output without inspecting
        # table names. Owner section 9: synthetic records must be clearly
        # distinguished from real historical data.
        data_source=RESOLVER.source.value,
    )


def _require_entry(auth: Authenticated, key: str) -> Any:
    entry = CATALOGUE.get(key)
    if entry is None:
        # A T-Code that does not exist and one the user may not see return
        # the SAME error. Distinguishing them would enumerate the archive.
        raise AppError(Category.TCODE_DENIED, context={"key": key})
    # A hidden fixture must be UNREACHABLE, not merely unlisted. Every
    # per-dataset route resolves through here, so one check closes the
    # selection screen, the column list and execution together - removing
    # it from the menu alone would leave it fully usable by key, which is
    # a cosmetic fix wearing the shape of a real one. Same error as an
    # unknown key, so the response does not disclose that it exists.
    if _serves_real_archive() and classify(
        entry.dataset_id
    ) is ExecutionClass.SYNTHETIC_FIXTURE:
        raise AppError(Category.TCODE_DENIED, context={"key": key})
    authorize_tcode(auth.user, entry.t_code)
    authorize_company(auth.user, entry.company_code)
    # The pair, as on execution: a selection screen for a combination
    # nobody granted is the same leak as listing it.
    authorize_dataset(auth.user, entry.company_code, entry.t_code)
    return entry


@router.get("/catalogue/{key}/selection")
def selection_screen(
    key: str,
    auth: Annotated[Authenticated, Depends(current_user)],
) -> dict[str, Any]:
    """The dynamic selection screen for one T-Code, from its configuration."""
    entry = _require_entry(auth, key)
    try:
        cfg = selection_registry.get(entry.t_code, entry.dataset_id)
    except KeyError as exc:
        raise AppError(
            Category.SELECTION_INVALID,
            context={"key": key, "reason": "no_selection_configuration"},
        ) from exc

    return ok(
        selection_descriptor(cfg),
        contract_version=CONTRACT_VERSION,
        company_codes=[entry.company_code],
    )


def _own_table_field_set(dataset_id: str) -> FieldSet | None:
    """The field set for a dataset served from its OWN table, else None.

    One list, consulted by `/catalogue/{key}/columns` here and mirrored by
    `retrieval_routes._prepare`'s predicate chain, so what this endpoint
    ADVERTISES is built by the same resolver that will SERVE the rows.

    COOIS is included: its builder reads the package mapping under
    `ARCHIVE_DATA_ROOT`, which is required to serve COOIS at all, and the
    `/columns` request for COOIS is already a COOIS request.
    """
    if dataset_id in selection_reports.REPORT_OF:
        return selection_reports.field_set(dataset_id)
    if is_qm03_report(dataset_id):
        return qm03_field_set(dataset_id)
    if is_vcust_report(dataset_id):
        return vcust_field_set(dataset_id)
    if is_cji3_report(dataset_id):
        return cji3_field_set(dataset_id)
    if is_logistics_report(dataset_id):
        return logistics_field_set(dataset_id)
    if is_purchasing_report(dataset_id):
        return purchasing_field_set(dataset_id)
    if is_material_document_report(dataset_id):
        return material_document_field_set(dataset_id)
    if is_controlling_report(dataset_id):
        return controlling_field_set(dataset_id)
    if is_production_order_report(dataset_id):
        return production_order_field_set(dataset_id)
    if is_me2n_report(dataset_id):
        return me2n_field_set(dataset_id)
    if is_me2j_report(dataset_id):
        return me2j_field_set(dataset_id)
    if is_me2m_report(dataset_id):
        return me2m_field_set(dataset_id)
    if is_mkvz_report(dataset_id):
        return mkvz_field_set(dataset_id)
    if is_va05_report(dataset_id):
        return va05_field_set(dataset_id)
    return None


@router.get("/catalogue/{key}/columns")
def output_columns(
    key: str,
    auth: Annotated[Authenticated, Depends(current_user)],
    c: Annotated[AppContainer, Depends(container)],
) -> dict[str, Any]:
    """The output column definitions, generated from the registry.

    The frontend renders exactly these headers. It has no column list of
    its own, which is what makes "one naming authority" true rather than
    merely intended.
    """
    entry = _require_entry(auth, key)

    # Dispatched on the dataset's EXECUTION CLASS, exactly as
    # `retrieval_routes._prepare` does - so what this endpoint
    # ADVERTISES and what the query builder will ACCEPT are decided by
    # the same rule.
    #
    # ⚠ This read `if entry.t_code == "FBL1N": dataset_id =
    # SYNTHETIC_DATASET_ID` until 2026-12-06 - the same hardcoded
    # `t_code == "FBL1N"` exemption that was removed from `_prepare`,
    # surviving in a second route. Measured consequence on the running
    # application: the REAL `FBL1N@1885` had its columns built against
    # the SYNTHETIC fixture, so it advertised **16** filterable criteria
    # while its grid served **14**, and six of them - line_item_number,
    # assignment_reference, amount_transaction_currency,
    # transaction_currency_code, clearing_status, clearing_date - were
    # offered in the UI and then refused by the query builder with
    # *"it is not a column of this report"*, which reads as "this
    # archive has no such column" when the truth is "this dataset has no
    # mapping for it". FBL3N@1885 and FBL5N@1885 were unaffected,
    # because no `t_code` exemption named them.
    #
    # No test caught it: none drove every advertised criterion through
    # the query builder. `test_every_advertised_criterion_can_filter`
    # now does, for every executable dataset.
    cls = classify(entry.dataset_id)

    # ⚠ THE OWN-TABLE DATASETS MUST BE DISPATCHED BEFORE THE FI FALLBACK,
    # AND THIS ROUTE IS EXACTLY THE "SAME RULE IN A SECOND ROUTE" DEFECT
    # ITS OWN COMMENT ABOVE WARNS ABOUT, RECURRING.
    #
    # `cls is REAL_APPROVED` sent EVERY real dataset to
    # `real_fi_resolver()`, which profiles only the four FBL datasets.
    # Measured on the running application 2026-12-08, as `admin`:
    #
    #   ME2N@6400   fields=0  omitted=13   (every one DATASET_NOT_PROFILED)
    #   ME2K@6400   fields=0  omitted=13
    #   ZFI114@6400 fields=0  omitted=13
    #   MB51@6400   fields=0  omitted=13
    #   KSB1@1885   fields=0  omitted=13
    #   FBL1N@6400  fields=13 omitted=0    (correct)
    #
    # ME2K and ZFI114 are PRE-EXISTING - this is not a regression from
    # wiring MB51/KSB1/COOIS/ME2N; it is the same root cause reaching a
    # second route, which is why it is fixed here rather than worked
    # around in the frontend.
    #
    # This endpoint is what the grid builds its headers and column picker
    # from ("The frontend renders exactly these headers"), so a dataset
    # advertising zero columns has no usable grid metadata even when
    # execute returns rows correctly - the two routes disagreed, and each
    # was self-consistent, so neither could see it.
    own_table_field_set = _own_table_field_set(entry.dataset_id)
    if own_table_field_set is not None:
        include_omitted = auth.user.is_admin
        return ok(
            own_table_field_set.to_dict(include_omitted=include_omitted),
            contract_version=CONTRACT_VERSION,
            data_source=ExecutionClass.REAL_APPROVED.value,
        )

    if cls is ExecutionClass.SYNTHETIC_FIXTURE:
        resolver = RESOLVER
        concepts, keys = FBL1N_SYNTHETIC_COLUMNS, FBL1N_KEY_COLUMNS
        dataset_id = entry.dataset_id
    elif cls is ExecutionClass.REAL_APPROVED:
        resolver = real_fi_resolver()
        concepts, keys = REAL_FI_REPORT_COLUMNS, REAL_FI_KEY_COLUMNS
        dataset_id = entry.dataset_id
    else:
        # BLOCKED or UNCLASSIFIED: the dataset exists, no approved
        # mapping does. An empty field set with the refusals reported is
        # honest; advertising the synthetic slice's columns would not be.
        resolver = real_fi_resolver()
        concepts, keys = REAL_FI_REPORT_COLUMNS, REAL_FI_KEY_COLUMNS
        dataset_id = entry.dataset_id
    try:
        period_filtering = selection_registry.get(
            entry.t_code, entry.dataset_id
        ).sap_period_filtering_enabled
    except KeyError:
        # No selection configuration: nothing is executable, so no filter
        # is either. Fail closed rather than advertise one.
        period_filtering = False
    if cls is ExecutionClass.REAL_APPROVED:
        wide = _wide_columns_if_loaded(c, auth, entry)
        if wide is not None:
            return ok(
                wide_report_fields(
                    entry, wide, period_filtering_enabled=period_filtering
                ).to_dict(include_omitted=auth.user.is_admin),
                contract_version=CONTRACT_VERSION,
                data_source=ExecutionClass.REAL_APPROVED.value,
            )
    field_set = build_field_set(
        resolver=resolver,
        dataset_id=dataset_id,
        concept_ids=concepts,
        identifier_ids=keys,
        unfilterable=unfilterable_columns(
            period_filtering_enabled=period_filtering
        ),
    )
    include_omitted = auth.user.is_admin
    # `resolver.source` describes the RESOLVER, and for a BLOCKED or
    # UNCLASSIFIED dataset the field set is EMPTY - so reporting
    # `REAL_APPROVED` would assert an approved mapping that does not
    # exist. The execution class is the honest answer, and it is the
    # same vocabulary `/catalogue` publishes per entry.
    data_source = (
        resolver.source.value
        if cls in (
            ExecutionClass.SYNTHETIC_FIXTURE, ExecutionClass.REAL_APPROVED
        )
        else cls.value
    )
    return ok(
        field_set.to_dict(include_omitted=include_omitted),
        contract_version=CONTRACT_VERSION,
        data_source=data_source,
    )
