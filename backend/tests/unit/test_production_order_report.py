"""COOIS's report module: the ids a selection configuration needs.

Owner 2026-12-08: *"use GSTRP basic start date and add coois to allow
list"*. COOIS_6400 was PUBLISHED and unreachable; wiring it needed three
things, and the first attempt supplied only one.

⚠ WHAT THE PROJECT'S OWN TESTS CAUGHT. Adding the catalogue entry alone
failed `test_every_catalogue_entry_has_a_selection_configuration` and
`test_every_catalogued_dataset_is_classified`. The assumption was that
`entry_to_dict`'s `executable: false` branch made "listed but not
runnable" a supported state; the code path tolerates it, the invariant
forbids it, and the gap would have been invisible until a user clicked
through to the selection screen.
"""
from __future__ import annotations

import pytest

from app.datasets import production_order_report as por
from app.datasets.production_order_sources import (
    COOIS_6400,
    EXECUTABLE_PRODUCTION_ORDER_DATASETS,
)


class TestTheColumnListComesFromTheMappingFile:
    """Not from a second copy in Python that could drift from it."""

    def test_every_delivered_column_is_a_concept(self) -> None:
        order = por.column_order()
        assert len(order) == 246, len(order)
        assert len(set(order)) == len(order), "duplicate column name"

    def test_ids_are_contiguous_from_the_declared_base(self) -> None:
        order = por.column_order()
        ids = [por.column_id(n) for n in order]
        assert ids == list(
            range(por.PRODUCTION_ORDER_ID_BASE,
                  por.PRODUCTION_ORDER_ID_BASE + len(order))
        )

    def test_the_id_range_does_not_collide_with_another_report(self) -> None:
        """7400-7645. A collision would bind one id to two concepts."""
        from app.datasets.logistics_report import LOGISTICS_ID_BASE
        from app.datasets.per_tcode_report import PER_TCODE_ID_BASE
        from app.datasets.purchasing_report import PURCHASING_ID_BASE

        lo = por.PRODUCTION_ORDER_ID_BASE
        hi = lo + len(por.column_order()) - 1
        assert (lo, hi) == (7400, 7645)
        # ZFI114 7000-7052, ME2K 7200-7321, per-T-Code 9000+.
        assert lo >= LOGISTICS_ID_BASE + 53
        assert lo >= PURCHASING_ID_BASE + 122
        assert hi < PER_TCODE_ID_BASE

    def test_a_name_that_is_not_delivered_is_refused(self) -> None:
        """The refusing direction: an id is never invented."""
        with pytest.raises(KeyError):
            por.column_id("a_column_nobody_delivered")

    def test_ids_do_not_depend_on_row_order_in_the_file(self) -> None:
        """Assigned over `output_position`, so a reordered file is stable."""
        rows = por.delivered_columns()
        positions = [p for p, *_ in rows]
        assert positions == sorted(positions)


class TestTheBusinessDateIsTheOwnersChoice:
    def test_the_base_date_is_gstrp_basic_start_date(self) -> None:
        assert por.BUSINESS_DATE_COLUMN == "basic_start_date"

    def test_it_is_a_date_column_in_the_mapping(self) -> None:
        """Typed from the mapping's declared type, never from the name."""
        row = next(
            r for r in por.delivered_columns()
            if r[1] == por.BUSINESS_DATE_COLUMN
        )
        _, _, pg_type, sap_field, _ = row
        assert pg_type == "date"
        assert sap_field == "GSTRP", sap_field

    def test_created_on_date_was_not_chosen(self) -> None:
        """ERDAT is equally 100% populated and dates the ROW, not the order.

        Pinned because both columns pass a "100% populated" filter, so a
        future change could swap them without any measurement failing.
        """
        assert por.BUSINESS_DATE_COLUMN != "created_on_date"
        erdat = next(
            r for r in por.delivered_columns() if r[3] == "ERDAT"
        )
        assert erdat[1] == "created_on_date"


class TestTypesAreDerivedNotGuessedFromNames:
    """A `*_date` column the mapping types `integer` is a day count."""

    def test_a_numeric_type_is_preserved_with_its_scale(self) -> None:
        assert por._data_type('"numeric(15,3)"') == "numeric(15,3)"

    def test_declared_types_win_over_the_name(self) -> None:
        assert por._data_type("integer") == "integer"
        assert por._data_type("varchar(20)") == "text"
        assert por._data_type("time") == "time"

    def test_every_date_typed_concept_is_date_typed_in_the_mapping(self) -> None:
        concepts = {
            c.business_column_id: c
            for c in por.production_order_resolver().all_concepts()
        }
        for position, name, pg_type, _, _ in por.delivered_columns():
            got = concepts[por.column_id(name)].data_type
            assert got == por._data_type(pg_type), (name, position, got)


class TestTheDefaultLayoutNamesRealColumns:
    def test_default_visible_columns_are_delivered(self) -> None:
        """⚠ THE FIRST DRAFT GUESSED FOUR AND ALL FOUR WERE WRONG.

        `material_number`, `order_type`, `plant` and `order_status` do
        not exist; the delivered names are `material_code`,
        `order_type_code`, `plant_code` and `system_status`. A guessed
        name is silently dropped from the default layout, so the column
        simply would not appear and nothing would report why.
        """
        order = set(por.column_order())
        missing = [c for c in por.DEFAULT_VISIBLE if c not in order]
        assert missing == [], missing

    def test_the_base_date_is_visible_by_default(self) -> None:
        assert por.BUSINESS_DATE_COLUMN in por.DEFAULT_VISIBLE


class TestTheResolverIsScopedToCooisAlone:
    def test_it_approves_coois_and_nothing_else(self) -> None:
        """Approved for COOIS_6400; another dataset resolves to nothing.

        The refusing direction matters more than the passing one: a
        resolver that approved every dataset would hand COOIS's 246
        column ids to a dataset whose columns they do not describe.
        """
        r = por.production_order_resolver()
        assert len(r.approved_columns_for("COOIS_6400")) == 246
        assert r.approved_columns_for("FBL1N_6400") == ()

    def test_no_sap_technical_name_is_application_facing(self) -> None:
        """Q17: a concept's own name is English; the technical name is not.

        Checked against the Q17 block-list's own subject: every concept
        name must be snake_case English, and none may BE a delivered SAP
        field name - `GSTRP` is in the mapping as provenance and must not
        appear as a canonical name.
        """
        sap_names = {r[3] for r in por.delivered_columns() if r[3]}
        assert "GSTRP" in sap_names, "the mapping should carry the technical name"
        for c in por.production_order_resolver().all_concepts():
            name = c.canonical_name
            assert name == name.lower(), name
            assert " " not in name
            assert name.upper() not in sap_names, (
                f"{name!r} is a SAP technical field name exposed as a "
                f"business column name (Q17)"
            )

    def test_the_mapping_records_the_technical_name_as_provenance(self) -> None:
        """Built from `_mappings`, which is what carries it."""
        maps = {m.physical_column: m for m in por._mappings()}
        assert maps["basic_start_date"].sap_field_name == "GSTRP"
        assert maps["basic_start_date"].dataset_id == "COOIS_6400"
        assert {m.dataset_id for m in maps.values()} == {"COOIS_6400"}

    def test_the_table_is_the_published_one(self) -> None:
        assert por.PRODUCTION_ORDER_TABLE == "production.coois"  # renamed by 0060
        assert (
            f"{COOIS_6400.target_schema}.{COOIS_6400.target_table}"
        ) == por.PRODUCTION_ORDER_TABLE


class TestTheAllowListIsConsultedNotMerelyDeclared:
    """⚠ `EXECUTABLE_PRODUCTION_ORDER_DATASETS` EXISTED AND WAS UNREAD.

    It held `COOIS_6400` from the import approval, and
    `execution_class.classify` never looked at it - so COOIS was
    publishable and unclassifiable at once. A set that exists and that no
    decision path reads is the §9 deferral shape: the declaration is not
    the control.
    """

    def test_coois_is_in_the_allow_list(self) -> None:
        assert "COOIS_6400" in EXECUTABLE_PRODUCTION_ORDER_DATASETS

    def test_classify_consults_it(self) -> None:
        from app.datasets.execution_class import ExecutionClass, classify

        assert classify("COOIS_6400") is ExecutionClass.REAL_APPROVED

    def test_an_unapproved_production_dataset_is_not_approved(self) -> None:
        """The refusing direction, so the list is a gate and not a label."""
        from app.datasets.execution_class import ExecutionClass, classify

        assert classify("COOIS_1885") is not ExecutionClass.REAL_APPROVED
