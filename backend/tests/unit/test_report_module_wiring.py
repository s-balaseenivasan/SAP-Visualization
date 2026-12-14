"""Every published report module is wired to the route that serves it.

Owner, 2026-12-08: *"check the frontend shows MB51 and KSB1 and all
poblish tcode working properly"*, then *"fix all three"*.

WHY THIS FILE EXISTS
--------------------
3,620 backend tests passed while MB51@6400, KSB1@1885, COOIS@6400 and
ME2N@6400 all answered **500** on execute. The integration suite SKIPS
these datasets (`archive_analyst` cannot execute them under §9 per-T-Code
scope narrowing), so the grid "is not observable here" - a skip in place
of a pass. Only driving the real request path found it.

So these tests assert the STRUCTURAL property that was missing: a dataset
the application classifies as executable must match exactly one resolver
predicate in `retrieval_routes._prepare`. A dataset matching none falls
through to the FI resolver, which profiles only the four FBL datasets,
and raises `ResolutionError [DATASET_NOT_PROFILED]` - served as a 500.

These are unit tests ON PURPOSE: they need no database, no grant and no
session, so they cannot be skipped into silence the way the integration
tests were.
"""
from __future__ import annotations

import pytest

from app.datasets import selection_reports
from app.datasets.cji3_report import (
    REPORT_TABLE as CJI3_REPORT_TABLE,
)
from app.datasets.cji3_report import (
    cji3_field_set,
    is_cji3_report,
)
from app.datasets.cji3_sources import EXECUTABLE_CJI3_DATASETS
from app.datasets.controlling_report import (
    CONTROLLING_TABLE_OF_DATASET,
    controlling_field_set,
    is_controlling_report,
)
from app.datasets.execution_class import ExecutionClass, classify
from app.datasets.logistics_report import (
    LOGISTICS_TABLE_OF_DATASET,
    is_logistics_report,
)
from app.datasets.material_document_report import (
    MATERIAL_DOCUMENT_TABLE_OF_DATASET,
    is_material_document_report,
    material_document_field_set,
)
from app.datasets.me2n_report import (
    ME2N_TABLE_OF_DATASET,
    business_date_column,
    is_me2n_report,
    me2n_field_set,
)
from app.datasets.production_order_report import (
    PRODUCTION_ORDER_TABLE_OF_DATASET,
    is_production_order_report,
)
from app.datasets.purchasing_report import (
    PURCHASING_TABLE_OF_DATASET,
    is_purchasing_report,
)
from app.datasets.real_fi_report import is_executable_real

#: Every own-table predicate the route consults, in the route's order.
PREDICATES = (
    ("selection_report", selection_reports.REPORT_OF.__contains__),
    ("logistics", is_logistics_report),
    ("purchasing", is_purchasing_report),
    ("material_document", is_material_document_report),
    ("cji3", is_cji3_report),
    ("controlling", is_controlling_report),
    ("production_order", is_production_order_report),
    ("me2n", is_me2n_report),
)

#: The four modules wired in this change, with the field-set builder the
#: route calls for each. COOIS is absent: its builder reads the package
#: mapping from `ARCHIVE_DATA_ROOT`, which a unit test must not require.
FIELD_SET_OF = {
    **dict.fromkeys(selection_reports.REPORT_OF, selection_reports.field_set),
    "MB51_6400": material_document_field_set,
    "MB51_1885": material_document_field_set,
    "KSB1_1885": controlling_field_set,
    "KSB1_6400": controlling_field_set,
    "CJI3_1885": cji3_field_set,
    "CJI3_6400": cji3_field_set,
    "ME2N_6400": me2n_field_set,
    "ME2N_1885": me2n_field_set,
}

ALL_TABLE_MAPS = (
    selection_reports.REPORT_OF,
    LOGISTICS_TABLE_OF_DATASET,
    PURCHASING_TABLE_OF_DATASET,
    MATERIAL_DOCUMENT_TABLE_OF_DATASET,
    CONTROLLING_TABLE_OF_DATASET,
    PRODUCTION_ORDER_TABLE_OF_DATASET,
    ME2N_TABLE_OF_DATASET,
)


def _own_table_datasets() -> list[str]:
    out = set(EXECUTABLE_CJI3_DATASETS)
    for m in ALL_TABLE_MAPS:
        out.update(m)
    return sorted(out)


@pytest.mark.parametrize("dataset_id", _own_table_datasets())
def test_every_own_table_dataset_matches_exactly_one_predicate(
    dataset_id: str,
) -> None:
    """THE REGRESSION. Zero matches = the 500 this change fixed; two
    matches = the route's first-wins order silently decides which table a
    dataset is read from, which must never be left to ordering."""
    hits = [name for name, pred in PREDICATES if pred(dataset_id)]
    assert len(hits) == 1, f"{dataset_id} matched {hits}, expected exactly 1"


@pytest.mark.parametrize("dataset_id", _own_table_datasets())
def test_an_own_table_dataset_is_never_served_by_the_fi_resolver(
    dataset_id: str,
) -> None:
    """The FI resolver profiles only the four FBL datasets. A dataset
    reaching it raises DATASET_NOT_PROFILED, served as a 500."""
    assert not is_executable_real(dataset_id)


@pytest.mark.parametrize("dataset_id", _own_table_datasets())
def test_every_wired_dataset_is_classified_executable(dataset_id: str) -> None:
    """Wiring a BLOCKED dataset would route around its own refusal."""
    assert classify(dataset_id) is ExecutionClass.REAL_APPROVED


@pytest.mark.parametrize("dataset_id", sorted(EXECUTABLE_CJI3_DATASETS))
def test_cji3_uses_the_project_system_table(dataset_id: str) -> None:
    assert is_cji3_report(dataset_id)
    assert not is_controlling_report(dataset_id)
    assert dataset_id not in CONTROLLING_TABLE_OF_DATASET
    assert CJI3_REPORT_TABLE == "project_system.cji3"


@pytest.mark.parametrize(("dataset_id", "builder"), sorted(FIELD_SET_OF.items()))
def test_the_field_set_the_route_builds_is_not_empty(
    dataset_id: str, builder: object
) -> None:
    """An empty field set serves a grid with NO COLUMNS, which reads as
    'the archive holds nothing for this dataset' - a different fact about
    the archive, and the failure mode a published-but-unreachable dataset
    already produced once."""
    fs = builder(dataset_id)  # type: ignore[operator]
    assert fs.fields, f"{dataset_id} produced an empty field set"
    assert any(f.default_visible for f in fs.fields), (
        f"{dataset_id} has no default-visible column"
    )


def test_me2n_base_date_is_the_package_date_for_both_companies() -> None:
    """Since revision 0066 (owner 2026-12-09, "one date column") both ME2N
    datasets read the rebuilt package table, which populates
    `purchase_order_date` (BEDAT) in every row of both companies. Before
    0066 ME2N@1885 had ZERO populated `purchase_order_date` rows and used
    `document_date`; that id (8207) is now retired."""
    assert business_date_column("ME2N_6400") == "purchase_order_date"
    assert business_date_column("ME2N_1885") == "purchase_order_date"


def test_me2n_ids_survive_the_package_rebuild() -> None:
    """A stored column id must keep naming the same column. Ids come from
    the frozen pre-0066 order, never from the package's order, and the two
    retired columns are neither served nor reused."""
    from app.datasets import me2n_report as N
    from app.selection.registry import (
        ME2N_1885_BUSINESS_DATE,
        ME2N_6400_BUSINESS_DATE,
    )

    assert N.column_id("purchase_order_date") == 8228
    assert N.column_id("purchasing_document_number") == 8202
    assert N.column_id("item_category_purchasing") == 8231
    assert N.column_id("smart_number") == 8268
    assert ME2N_6400_BUSINESS_DATE == ME2N_1885_BUSINESS_DATE == 8228
    for retired in N.RETIRED_COLUMNS:
        assert retired not in N.BUSINESS_COLUMN_ORDER
        with pytest.raises(KeyError):
            N.column_id(retired)
    served = {N.column_id(n) for n in N.BUSINESS_COLUMN_ORDER}
    assert len(served) == len(N.BUSINESS_COLUMN_ORDER) == 67
    assert 8207 not in served and 8214 not in served


def test_me2n_base_date_raises_for_an_unwired_dataset() -> None:
    """It must RAISE, never default. A silent default would pick a column
    that may not exist on that dataset, and the resulting empty grid
    would again read as an empty archive."""
    with pytest.raises(KeyError):
        business_date_column("ME2K_6400")


def test_registry_id_ranges_do_not_overlap() -> None:
    """Each report module owns a disjoint id range. An overlap would make
    two different business concepts share one id, so a saved column
    layout would silently resolve to the wrong column."""
    from app.datasets import (
        controlling_report as C,
    )
    from app.datasets import (
        material_document_report as M,
    )
    from app.datasets import (
        me2n_report as N,
    )

    ranges = {
        "MB51": {M.column_id(n) for n in M.BUSINESS_COLUMN_ORDER},
        "KSB1": {C.column_id(n) for n in C.BUSINESS_COLUMN_ORDER},
        "ME2N": {N.column_id(n) for n in N.BUSINESS_COLUMN_ORDER},
    }
    names = sorted(ranges)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            overlap = ranges[a] & ranges[b]
            assert not overlap, f"{a} and {b} share ids {sorted(overlap)[:5]}"


def test_the_columns_route_dispatches_every_own_table_dataset() -> None:
    """THE SECOND ROUTE. `/catalogue/{key}/columns` builds the grid's
    headers and column picker - "The frontend renders exactly these
    headers" - and it dispatched on `cls is REAL_APPROVED`, which sends
    EVERY real dataset to the FI resolver.

    Measured on the running application 2026-12-08 as `admin`, BEFORE the
    fix: ME2N@6400, ME2K@6400, ZFI114@6400, MB51@6400 and KSB1@1885 each
    advertised **0 fields and 13 omitted**, every omission
    `DATASET_NOT_PROFILED`, while FBL1N@6400 correctly advertised 13.
    AFTER: 69 / 121 / 53 / 216 / 139, FBL1N unchanged.

    ME2K and ZFI114 were PRE-EXISTING, so this is the same root cause
    reaching a second route - which is why the route now consults one
    helper rather than repeating the predicate chain.
    """
    from app.api.v1.catalogue_routes import _own_table_field_set

    for dataset_id in _own_table_datasets():
        fs = _own_table_field_set(dataset_id)
        assert fs is not None, (
            f"{dataset_id} is served from its own table but the columns "
            "route would fall through to the FI resolver, advertising 0 "
            "columns for a dataset whose grid returns rows"
        )
        assert fs.fields, f"{dataset_id} advertises an empty field set"


def test_the_columns_route_leaves_the_fi_datasets_to_the_fi_resolver() -> None:
    """The negative control. If `_own_table_field_set` ever claimed an FI
    dataset, FBL1N would stop advertising its 13 approved concepts - the
    inverse defect, and the one that would silently change a published
    dataset's grid."""
    from app.api.v1.catalogue_routes import _own_table_field_set

    for dataset_id in ("FBL1N_6400", "FBL1N_1885", "FBL3N_1885", "FBL5N_1885"):
        assert _own_table_field_set(dataset_id) is None, (
            f"{dataset_id} must be resolved by the FI resolver"
        )


def test_a_blocked_dataset_is_never_advertised_as_executable() -> None:
    """A BLOCKED dataset must be listed with `executable: false` AND a
    reason, never offered as runnable.

    MEASURED IN A REAL BROWSER against production 2026-12-08:

        KE5Z@6400  executable=True  class=BLOCKED  reason=None
        CJI3@6400  executable=True  class=BLOCKED  reason=None

    `entry_to_dict` read `"executable": cfg is not None`, which tests only
    whether a SELECTION CONFIGURATION exists and never consults the
    execution class. Both have configs and are blocked, so the landing
    page offered them, the user pressed Execute, and the server answered
    `400 SEL_001`. The refusal was right and arrived in the wrong place:
    a card that should read "unavailable, here is why" looked ready, so an
    honest block presented as a broken report.

    `/catalogue` said yes while `_prepare` said no - the project's own
    "advertised and accepted need one rule", in a new pair of routes.
    """
    from app.contract.catalogue import CATALOGUE, entry_to_dict
    from app.selection import registry as selection_registry

    offered_blocked: list[str] = []
    for entry in CATALOGUE.values():
        cls = classify(entry.dataset_id)
        if cls is not ExecutionClass.BLOCKED:
            continue
        try:
            cfg = selection_registry.get(entry.t_code, entry.dataset_id)
        except KeyError:
            cfg = None
        body = entry_to_dict(entry, cfg, include_evidence=False)
        if body["executable"]:
            offered_blocked.append(entry.key())
        else:
            assert body.get("not_executable_reason"), (
                f"{entry.key()} is refused with no reason; a blank reason "
                "reads as a fault rather than a stated block"
            )
    assert offered_blocked == [], (
        f"blocked datasets advertised as executable: {offered_blocked}"
    )


def test_every_catalogue_entry_carries_a_coverage_block() -> None:
    """`coverage` must be present on EVERY entry, executable or not.

    It used to be written only in the executable branch while the
    frontend's own type (`src/api/types.ts`) declared it REQUIRED, so
    `Landing.tsx` dereferenced `entry.coverage.from` unconditionally.
    Marking KE5Z and CJI3 non-executable therefore crashed the entire
    landing page - `TypeError: Cannot read properties of undefined
    (reading 'from')` inside the catalogue map, a BLANK SCREEN with no
    cards at all, captured in a real browser.

    The defect was latent, not introduced: any non-executable entry would
    have done it. Coverage is a fact about the DATA, not about whether a
    report may be run.
    """
    from app.contract.catalogue import CATALOGUE, entry_to_dict
    from app.selection import registry as selection_registry

    for entry in CATALOGUE.values():
        try:
            cfg = selection_registry.get(entry.t_code, entry.dataset_id)
        except KeyError:
            cfg = None
        body = entry_to_dict(entry, cfg, include_evidence=False)
        assert "coverage" in body, f"{entry.key()} has no coverage block"
        assert set(body["coverage"]) == {"from", "to"}, (
            f"{entry.key()} coverage block has unexpected keys"
        )


def test_every_report_column_exists_on_its_table() -> None:
    """A report may only select columns its table actually has.

    Measured on the live request path 2026-12-08, the moment the owner's
    grant made COOIS reachable:

        psycopg.errors.UndefinedColumn: column "source_file" does not exist
        HINT: Perhaps you meant ... "production_order.source_file_id"

    served as `500 GEN_500`. COOIS builds its column list from the package
    mapping, which carries the PACKAGE's names, while the importer renames
    three lineage columns on the way in (`LINEAGE_RENAMES`). Exactly 2 of
    246 were affected - `source_file` and `source_row_no` - so 244 columns
    and all the data were correct and the report was still unusable.

    This test needs no database: it compares the report's column list with
    the source module's own declared rename map.
    """
    from app.datasets.production_order_report import column_order
    from app.datasets.production_order_sources import LINEAGE_RENAMES

    served = set(column_order())
    leaked = sorted(served & set(LINEAGE_RENAMES))
    assert leaked == [], (
        f"the report serves pre-rename package names {leaked}; the table "
        f"holds their renamed forms "
        f"{[LINEAGE_RENAMES[c] for c in leaked]}"
    )
    for renamed in LINEAGE_RENAMES.values():
        assert renamed in served, (
            f"{renamed!r} is the stored column but the report does not "
            "serve it"
        )


def test_a_report_on_its_own_table_names_its_amount_and_currency() -> None:
    """`_Prepared`'s amount/currency DEFAULTS are FI column names, so any
    report reading its own table must name its own pair or inherit columns
    that do not exist.

    Measured: COOIS answered `500 GEN_500` with
    `psycopg.errors.UndefinedColumn: column "transaction_currency_code"
    does not exist`. COOIS's real pair is
    `estimated_costs_amount`/`currency_code` - INR in all 277,296 rows.

    MB51 is the deliberate exception and is asserted as such below: it is a
    QUANTITY report publishing no monetary total, so it names no pair and
    the unused defaults are never selected.
    """
    from app.datasets import controlling_report as C
    from app.datasets import me2n_report as N
    from app.datasets import production_order_report as P

    for mod, name in ((C, "KSB1"), (N, "ME2N"), (P, "COOIS")):
        assert getattr(mod, "AMOUNT_COLUMN", None), f"{name} names no amount column"
        assert getattr(mod, "CURRENCY_COLUMN", None), f"{name} names no currency column"

    from app.datasets import material_document_report as M

    assert not hasattr(M, "AMOUNT_COLUMN"), (
        "MB51 is a quantity report and must publish no monetary total; "
        "declaring an amount column here would assert one"
    )
