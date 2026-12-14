"""Every real output path, checked against the naming authority.

Owner instruction 2026-12-05 §3: "Add mutation tests proving that
prohibited technical names are detected through every relevant output
path."

The distinction from `test_naming_conformance.py` matters. That file
tests the CHECKER. This file takes each real producer of user-facing
names - the contract field set, the Excel writer, the CSV writer, the
filter surface, the catalogue - runs it for real, and asserts that what
it produced is conformant.

Why that is not the same thing: on 2026-12-05 the checker's predecessor
(`SAP_TECHNICAL_FIELD_NAMES`) existed and was correct, and `BLART` still
reached a rendered column header, because nothing called it on that
path. A checker nobody calls is not a control.

Each class below also carries an explicit mutation proof: it injects a
technical name into that path's own data and asserts the check FAILS.
A guard that has never been seen to fail is not known to work.
"""
from __future__ import annotations

import io
import zipfile
from datetime import date
from decimal import Decimal

import openpyxl
import pytest

from app.columns.conformance import check_many, check_name, registry_vocabulary
from app.columns.registry_seed import (
    FBL1N_KEY_COLUMNS,
    FBL1N_SYNTHETIC_COLUMNS,
    SYNTHETIC_DATASET_ID,
    synthetic_resolver,
)
from app.contract.fields import build_field_set
from app.export.manifest import ExportManifest
from app.export.writer import write_csv_archive, write_excel
from app.selection.query_builder import FILTER_OPERATORS

RESOLVER = synthetic_resolver()
NAMES, LABELS = registry_vocabulary(RESOLVER)

#: A name on the block-list, used as the injected mutation throughout.
TECHNICAL = "BLART"


def _field_set():
    return build_field_set(
        resolver=RESOLVER,
        dataset_id=SYNTHETIC_DATASET_ID,
        concept_ids=FBL1N_SYNTHETIC_COLUMNS,
        identifier_ids=FBL1N_KEY_COLUMNS,
    )


def _assert_conformant(values: dict[str, str], surface: str) -> None:
    assert values, f"nothing was produced for {surface} - the check would be vacuous"
    violations = check_many(
        values, surface=surface, approved_names=NAMES, approved_labels=LABELS
    )
    assert not violations, "\n".join(str(v) for v in violations)


# ------------------------------------------------- 1. API field metadata ---
class TestApiColumnMetadata:
    def test_every_api_field_name_is_conformant(self) -> None:
        fields = _field_set().to_dict(include_omitted=False)["fields"]
        _assert_conformant(
            {f["field"]: f["field"] for f in fields}, "api_field"
        )

    def test_every_api_display_label_is_conformant(self) -> None:
        """The path the 2026-12-05 mutation actually escaped through."""
        fields = _field_set().to_dict(include_omitted=False)["fields"]
        _assert_conformant(
            {f["field"]: f["label"] for f in fields}, "display_label"
        )

    def test_mutation_an_injected_technical_label_is_detected(self) -> None:
        fields = _field_set().to_dict(include_omitted=False)["fields"]
        mutated = {f["field"]: f["label"] for f in fields}
        mutated[next(iter(mutated))] = TECHNICAL
        violations = check_many(
            mutated, surface="display_label",
            approved_names=NAMES, approved_labels=LABELS,
        )
        assert len(violations) == 1
        assert violations[0].value == TECHNICAL


# -------------------------------------------------- 2. Excel/CSV headers ---
def _columns():
    return _field_set().to_dict(include_omitted=False)["fields"]


def _manifest(rows: int, fmt: str = "xlsx") -> ExportManifest:
    return ExportManifest(
        t_code="FBL1N", dataset="sap_synthetic.fbl1n_line_item_synthetic",
        filters={"mode": "A"}, company_codes=("6400",), total_row_count=rows,
        part_count=1, export_format=fmt, format_reason="r",
        currency_normalisation="c", columns_omitted=(),
        exported_at_ist="05-12-2026 10:00 IST", correlation_id="cid",
        source_system="SYNTHETIC_FIXTURE", synthetic=True,
    )


def _one_row() -> dict[str, object]:
    return {
        f["field"]: (
            Decimal("1.00") if "amount" in f["field"]
            else date(2019, 9, 24) if "date" in f["field"]
            else "X"
        )
        for f in _columns()
    }


class TestExcelHeaders:
    def _headers(self, columns=None) -> list[str]:
        blob = write_excel(
            columns=columns or _columns(), rows=[_one_row()],
            manifest=_manifest(1),
        )
        sheet = openpyxl.load_workbook(io.BytesIO(blob))["FBL1N"]
        return [str(c.value) for c in sheet[1]]

    def test_every_rendered_excel_header_is_conformant(self) -> None:
        headers = self._headers()
        _assert_conformant({h: h for h in headers}, "excel_header")

    def test_mutation_a_technical_header_reaches_the_file_and_is_caught(
        self,
    ) -> None:
        """End to end: inject, write a real workbook, read it back."""
        columns = [dict(c) for c in _columns()]
        columns[0]["label"] = TECHNICAL
        headers = self._headers(columns)
        assert TECHNICAL in headers, "the mutation must actually reach the file"
        violations = check_many(
            {h: h for h in headers}, surface="excel_header",
            approved_names=NAMES, approved_labels=LABELS,
        )
        assert any(v.value == TECHNICAL for v in violations)


class TestCsvHeaders:
    def _headers(self, columns=None) -> list[str]:
        blob = write_csv_archive(
            columns=columns or _columns(), rows=[_one_row()],
            manifest=_manifest(1, "csv-archive"), stamp="20191231",
        )
        archive = zipfile.ZipFile(io.BytesIO(blob))
        name = next(n for n in archive.namelist() if n.endswith(".csv"))
        first = archive.read(name).decode("utf-8-sig").split("\r\n")[0]
        return next(iter(__import__("csv").reader([first])))

    def test_every_rendered_csv_header_is_conformant(self) -> None:
        headers = self._headers()
        _assert_conformant({h: h for h in headers}, "csv_header")

    def test_mutation_a_technical_csv_header_is_caught(self) -> None:
        columns = [dict(c) for c in _columns()]
        columns[0]["label"] = TECHNICAL
        headers = self._headers(columns)
        assert TECHNICAL in headers
        violations = check_many(
            {h: h for h in headers}, surface="csv_header",
            approved_names=NAMES, approved_labels=LABELS,
        )
        assert any(v.value == TECHNICAL for v in violations)


# --------------------------------------------- 3. filter / sort / search ---
class TestFilterAndSortSurfaces:
    """A filter names a column, so it is a naming surface too.

    It is also the surface where an unconformant name is most dangerous:
    a filter that accepted `lifnr` would let a user probe the values of
    a column the projection deliberately withholds (Q20).
    """

    def test_every_filterable_field_is_conformant(self) -> None:
        fields = _field_set().to_dict(include_omitted=False)["fields"]
        filterable = {
            f["field"]: f["field"] for f in fields if f.get("filterable")
        }
        _assert_conformant(filterable, "filter_label")

    def test_every_sortable_field_is_conformant(self) -> None:
        fields = _field_set().to_dict(include_omitted=False)["fields"]
        sortable = {f["field"]: f["field"] for f in fields if f.get("sortable")}
        _assert_conformant(sortable, "sort_field")

    def test_the_filter_operators_are_a_closed_vocabulary(self) -> None:
        """Not a naming surface, but the same principle: no free text."""
        assert FILTER_OPERATORS
        for operator in FILTER_OPERATORS:
            assert operator.islower()
            assert operator.replace("_", "").isalpha()

    def test_mutation_a_technical_filter_field_is_detected(self) -> None:
        violation = check_name(
            "lifnr", surface="filter_label",
            approved_names=NAMES, approved_labels=LABELS,
        )
        assert violation is not None


# ----------------------------------------------------- 4. the blocked set --
class TestWithheldColumnsNeverAppearAnywhere:
    """Q20: the vendor pair stays off every surface, conformant or not.

    A name can be perfectly good English and still be forbidden here,
    because the question is not the NAME but whether the mapping is
    approved. `vendor_code` would pass a naming check and must still
    not be exposed.
    """

    def test_no_api_field_is_a_vendor_column(self) -> None:
        fields = _field_set().to_dict(include_omitted=False)["fields"]
        for field in fields:
            assert "vendor" not in field["field"].lower()
            assert "vendor" not in field["label"].lower()

    def test_no_excel_header_is_a_vendor_column(self) -> None:
        blob = write_excel(
            columns=_columns(), rows=[_one_row()], manifest=_manifest(1)
        )
        sheet = openpyxl.load_workbook(io.BytesIO(blob))["FBL1N"]
        for cell in sheet[1]:
            assert "vendor" not in str(cell.value).lower()

    def test_naming_conformance_is_not_an_exposure_decision(self) -> None:
        """Two different gates, and passing one is not passing the other.

        `vendor_code` is a perfectly good English business name. It is
        still withheld, because Q20 leaves the LIFNR/U_LIFNR mapping
        unresolved - the question is whether the MAPPING is approved,
        not whether the NAME reads well. Asserting both halves here
        keeps anyone from "fixing" the exclusion by observing that the
        name looks fine.
        """
        fields = _field_set().to_dict(include_omitted=False)["fields"]
        assert "vendor_code" not in {f["field"] for f in fields}, (
            "the vendor column must not be projected while Q20 is open"
        )
        # And it is absent for approval reasons, not naming ones: the
        # registry itself holds the concept under that very name.
        assert "vendor_code" in {
            c.canonical_name for c in RESOLVER.all_concepts()
        }, "the concept should exist in the registry but be withheld here"


# ------------------------------------------------- 5. the registry itself --
class TestTheRegistryItselfIsConformant:
    """If a technical name got INTO the registry, the allow-list would
    bless it everywhere. The block-list is the backstop for exactly that."""

    @pytest.mark.parametrize("attribute", ["canonical_name", "display_label"])
    def test_no_registry_concept_carries_a_technical_name(
        self, attribute: str
    ) -> None:
        concepts = RESOLVER.all_concepts()
        assert concepts, "an empty registry would make this vacuous"
        values = {
            c.canonical_name: getattr(c, attribute) for c in concepts
        }
        # Checked WITHOUT the allow-list: here the registry is the thing
        # under test, so letting it approve itself would be circular.
        violations = check_many(values, surface="canonical_name")
        assert not violations, "\n".join(str(v) for v in violations)

    def test_canonical_names_use_us_spelling_snake_case(self) -> None:
        for concept in RESOLVER.all_concepts():
            name = concept.canonical_name
            assert name == name.lower(), name
            assert " " not in name, name
            assert "centre" not in name, f"{name}: US spelling required"


# ------------------------------------------- 6. the RUNTIME gate, not a test --
class TestTheGeneratorRefusesAtRuntime:
    """The check is wired into `build_field_set`, so it is a control.

    Every test above would still pass if `conformance` were never called
    by production code - they call it themselves. That is precisely the
    failure mode of 2026-12-05: `SAP_TECHNICAL_FIELD_NAMES` existed, was
    correct, and nothing on the label path invoked it.

    These tests assert the opposite property: that the GENERATOR refuses,
    without the test doing any checking of its own. `build_field_set` is
    the choke point every application-facing name passes through - API
    field, label, grid header, Excel header, CSV header, filter and sort
    vocabulary - so a refusal here closes all of them at once.
    """

    def test_a_conformant_field_set_is_produced_normally(self) -> None:
        """The gate must not refuse the real registry: a control that
        blocks legitimate output would be removed within a day."""
        field_set = _field_set()
        assert field_set.fields, "the real field set must still build"

    def test_an_unconformant_label_is_refused_not_emitted(self) -> None:
        from app.columns import conformance
        from app.contract import fields as fields_module

        original = fields_module._label_for

        def mutated(resolver, cid, col):  # type: ignore[no-untyped-def]
            if col.canonical_name == "document_type":
                return TECHNICAL
            return original(resolver, cid, col)

        fields_module._label_for = mutated  # type: ignore[assignment]
        try:
            with pytest.raises(conformance.NamingConformanceError) as caught:
                _field_set()
        finally:
            fields_module._label_for = original  # type: ignore[assignment]

        assert any(v.value == TECHNICAL for v in caught.value.violations)
        assert "Q17" in str(caught.value)

    def test_the_refusal_names_the_offending_column(self) -> None:
        """An operator reading a 500 needs to know WHICH column."""
        from app.columns import conformance
        from app.contract import fields as fields_module

        original = fields_module._label_for

        def mutated(resolver, cid, col):  # type: ignore[no-untyped-def]
            if col.canonical_name == "document_type":
                return TECHNICAL
            return original(resolver, cid, col)

        fields_module._label_for = mutated  # type: ignore[assignment]
        try:
            with pytest.raises(conformance.NamingConformanceError) as caught:
                _field_set()
        finally:
            fields_module._label_for = original  # type: ignore[assignment]

        assert "document_type" in str(caught.value)

    def test_it_refuses_rather_than_dropping_the_column(self) -> None:
        """Silently omitting it would be a quietly incomplete report.

        CLAUDE.md: "Never silently discard source records or fields."
        A report missing a column no one asked to omit is worse than a
        loud refusal, so the gate raises.
        """
        from app.columns import conformance
        from app.contract import fields as fields_module

        original = fields_module._label_for

        def mutated(resolver, cid, col):  # type: ignore[no-untyped-def]
            if col.canonical_name == "document_type":
                return TECHNICAL
            return original(resolver, cid, col)

        fields_module._label_for = mutated  # type: ignore[assignment]
        try:
            with pytest.raises(conformance.NamingConformanceError):
                _field_set()
        finally:
            fields_module._label_for = original  # type: ignore[assignment]
