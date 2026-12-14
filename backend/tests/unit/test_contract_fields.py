"""Field metadata must be GENERATED from the registry, never hand-written.

The point of these tests is that the frontend cannot acquire a name the
registry did not authorise, and cannot be handed a column the backend
would refuse to query.
"""
from __future__ import annotations

from datetime import date

import pytest

from app.columns.registry_seed import (
    BLOCKED_FOR_FBL1N_6400,
    FBL1N_KEY_COLUMNS,
    FBL1N_SYNTHETIC_COLUMNS,
    SYNTHETIC_DATASET_ID,
    VENDOR_CODE,
    synthetic_resolver,
)
from app.columns.validation import SAP_TECHNICAL_FIELD_NAMES
from app.contract.catalogue import CATALOGUE
from app.contract.fields import (
    build_field_set,
    display_type_for,
    selection_descriptor,
    supported_modes_doc,
)
from app.datasets.real_fi_report import EXECUTABLE_REAL_DATASETS
from app.selection import registry as selection_registry

RESOLVER = synthetic_resolver()


def _fields() -> object:
    return build_field_set(
        resolver=RESOLVER,
        dataset_id=SYNTHETIC_DATASET_ID,
        concept_ids=FBL1N_SYNTHETIC_COLUMNS,
        identifier_ids=FBL1N_KEY_COLUMNS,
    )


class TestNamesComeFromTheRegistry:
    def test_every_field_is_an_english_business_name(self) -> None:
        fs = _fields()
        for name in fs.field_names:  # type: ignore[attr-defined]
            assert name.islower()
            assert " " not in name
            assert name not in SAP_TECHNICAL_FIELD_NAMES

    def test_no_sap_technical_name_is_emitted_anywhere(self) -> None:
        """Q17 at the contract boundary, including labels."""
        body = _fields().to_dict(include_omitted=True)  # type: ignore[attr-defined]
        for f in body["fields"]:
            assert f["field"].lower() not in SAP_TECHNICAL_FIELD_NAMES
            assert "sap_field_name" not in f
            assert "sap_field" not in f

    def test_display_order_is_the_registry_order(self) -> None:
        """The report column order is a business decision, not alphabetical."""
        fs = _fields()
        expected = [
            RESOLVER.resolve(
                business_column_id=cid, dataset_id=SYNTHETIC_DATASET_ID
            ).canonical_name
            for cid in FBL1N_SYNTHETIC_COLUMNS
        ]
        assert list(fs.field_names) == expected  # type: ignore[attr-defined]

    def test_each_field_carries_its_stable_registry_id(self) -> None:
        body = _fields().to_dict(include_omitted=False)  # type: ignore[attr-defined]
        for f in body["fields"]:
            assert isinstance(f["business_column_id"], int)
            assert f["business_column_id"] > 0


class TestBlockedColumnsNeverReachTheFrontend:
    def test_the_unresolved_vendor_pair_is_absent(self) -> None:
        """Q20: FBL1N@6400 must expose no vendor column."""
        fs = build_field_set(
            resolver=RESOLVER,
            dataset_id=SYNTHETIC_DATASET_ID,
            concept_ids=(*FBL1N_SYNTHETIC_COLUMNS, VENDOR_CODE),
        )
        assert "vendor_code" not in fs.field_names
        assert VENDOR_CODE in BLOCKED_FOR_FBL1N_6400

    def test_an_unresolvable_concept_is_reported_not_dropped(self) -> None:
        fs = build_field_set(
            resolver=RESOLVER,
            dataset_id=SYNTHETIC_DATASET_ID,
            concept_ids=(*FBL1N_SYNTHETIC_COLUMNS, VENDOR_CODE),
        )
        assert any(cid == VENDOR_CODE for cid, _ in fs.omitted)

    def test_omissions_are_hidden_from_ordinary_users(self) -> None:
        """The refusal reason is administrator evidence, not user text."""
        fs = build_field_set(
            resolver=RESOLVER, dataset_id=SYNTHETIC_DATASET_ID,
            concept_ids=(*FBL1N_SYNTHETIC_COLUMNS, VENDOR_CODE),
        )
        assert "omitted" not in fs.to_dict(include_omitted=False)
        assert "omitted" in fs.to_dict(include_omitted=True)

    def test_an_unprofiled_dataset_yields_no_fields_at_all(self) -> None:
        """Fail closed: an unknown dataset must not produce a usable grid."""
        fs = build_field_set(
            resolver=RESOLVER, dataset_id="NOT_A_DATASET",
            concept_ids=FBL1N_SYNTHETIC_COLUMNS,
        )
        assert fs.fields == ()
        assert len(fs.omitted) == len(FBL1N_SYNTHETIC_COLUMNS)


class TestAmountsTravelWithTheirCurrency:
    def test_an_amount_field_names_its_basis_field(self) -> None:
        fs = _fields()
        amounts = [
            f for f in fs.fields  # type: ignore[attr-defined]
            if f.display_type == "amount"
        ]
        assert amounts, "the synthetic slice must contain an amount"
        for a in amounts:
            assert a.basis_field, f"{a.field} has no currency basis"

    def test_the_basis_field_is_itself_present_in_the_field_set(self) -> None:
        """A grid cannot render 'INR' from a column it was not sent."""
        fs = _fields()
        names = set(fs.field_names)  # type: ignore[attr-defined]
        for f in fs.fields:  # type: ignore[attr-defined]
            if f.basis_field:
                assert f.basis_field in names

    def test_amount_is_decided_structurally_not_by_name(self) -> None:
        assert display_type_for("text", is_amount=True, is_quantity=False) == "amount"
        assert display_type_for(
            "numeric(23,3)", is_amount=False, is_quantity=True
        ) == "quantity"

    def test_dates_and_text_map_to_their_display_types(self) -> None:
        assert display_type_for("date", is_amount=False, is_quantity=False) == "date"
        assert display_type_for(
            "timestamptz", is_amount=False, is_quantity=False
        ) == "timestamp"
        assert display_type_for("text", is_amount=False, is_quantity=False) == "text"


class TestIdentifiersAreMarked:
    def test_key_columns_are_flagged_as_identifiers(self) -> None:
        fs = _fields()
        flagged = {
            f.field for f in fs.fields if f.is_identifier  # type: ignore[attr-defined]
        }
        expected = {
            RESOLVER.resolve(
                business_column_id=cid, dataset_id=SYNTHETIC_DATASET_ID
            ).canonical_name
            for cid in FBL1N_KEY_COLUMNS
        }
        assert flagged == expected


class TestSelectionScreenIsGenerated:
    def test_me2n_hides_fiscal_fields(self) -> None:
        """'Do not force date or fiscal fields onto master datasets.'"""
        cfg = selection_registry.get("ME2N", "ME2N_6400")
        d = selection_descriptor(cfg)
        assert d["fiscal"]["state"] == "hidden"
        assert d["date"]["state"] == "mandatory"

    def test_fbl1n_offers_all_three_modes(self) -> None:
        cfg = selection_registry.get("FBL1N", "FBL1N_6400")
        d = selection_descriptor(cfg)
        assert set(d["modes"]) == {"A", "B", "C"}
        assert d["fiscal"]["enabled"] is True
        assert d["fiscal"]["disabled_reason"] is None

    def test_an_unprofiled_dataset_explains_why_fiscal_is_off(self) -> None:
        """R-48: the field may be visible while filtering stays gated.

        Subject moved from FBL3N@1885 to CJI3@6400 on 2026-12-07, when
        company 1885's three FI datasets were profiled over their whole
        populations and legitimately enabled. The requirement is about an
        UNPROFILED dataset, so it needs a dataset that still is one.
        """
        cfg = selection_registry.get("CJI3", "CJI3_6400")
        d = selection_descriptor(cfg)
        assert d["fiscal"]["enabled"] is False
        assert d["fiscal"]["disabled_reason"]
        assert "not yet verified" in d["fiscal"]["disabled_reason"]

    def test_a_profiled_dataset_advertises_fiscal_as_usable(self) -> None:
        """The counterpart, and the owner's actual complaint.

        FBL3N@1885 answered `enabled: false` with a *"not yet verified"*
        reason while its 126,874 rows obey one fiscal rule exactly. The
        screen told the user the capability was pending when the only
        thing missing was the measurement.
        """
        cfg = selection_registry.get("FBL3N", "FBL3N_1885")
        d = selection_descriptor(cfg)
        assert d["fiscal"]["enabled"] is True
        assert d["fiscal"]["disabled_reason"] is None
        assert d["fiscal"]["state"] == "optional"

    def test_special_periods_are_advertised_where_the_data_holds_them(
        self,
    ) -> None:
        """FBL3N@1885 holds 26 rows in period 13; the contract must say so.

        Advertised and accepted have to agree: `validate` admits period
        13 for this dataset, so a descriptor claiming otherwise would
        have the selection screen refuse input the backend accepts.
        """
        fbl3n = selection_descriptor(
            selection_registry.get("FBL3N", "FBL3N_1885")
        )
        fbl1n = selection_descriptor(
            selection_registry.get("FBL1N", "FBL1N_1885")
        )
        assert fbl3n["fiscal"]["supports_special_periods"] is True
        assert fbl1n["fiscal"]["supports_special_periods"] is False

    def test_field_state_and_enabled_are_separate_facts(self) -> None:
        """A visible field can still be unusable; both must be reported."""
        cfg = selection_registry.get("CJI3", "CJI3_6400")
        d = selection_descriptor(cfg)
        assert "state" in d["fiscal"]
        assert "enabled" in d["fiscal"]

    def test_coverage_dates_are_iso_for_the_api(self) -> None:
        """API dates are YYYY-MM-DD; DD-MM-YYYY is a DISPLAY rule."""
        cfg = selection_registry.get("FBL1N", "FBL1N_6400")
        d = selection_descriptor(cfg)
        assert d["date"]["coverage_from"] == "2009-07-01"
        assert d["date"]["coverage_to"] == "2024-03-31"

    @pytest.mark.parametrize("key", list(selection_registry.SEED))
    def test_every_seeded_tcode_produces_a_valid_descriptor(
        self, key: str
    ) -> None:
        cfg = selection_registry.SEED[key]
        d = selection_descriptor(cfg)
        assert d["default_mode"] in d["modes"]
        assert d["date"]["state"] in {
            "mandatory", "optional", "hidden", "disabled"
        }
        assert d["fiscal"]["state"] in {
            "mandatory", "optional", "hidden", "disabled"
        }


class TestModeDocumentation:
    def test_combined_mode_explains_and_logic(self) -> None:
        """Users read 'and' as 'or' unless told; this bit them in testing."""
        combined = next(m for m in supported_modes_doc() if m["mode"] == "C")
        assert "AND" in combined["description"]

    def test_every_mode_has_a_label_and_description(self) -> None:
        for m in supported_modes_doc():
            assert m["label"].strip()
            assert m["description"].strip()


class TestTheDisplayLabelIsAlsoApplicationFacing:
    """Q17 covers the LABEL, not only the canonical name.

    Found by mutation testing on 2026-12-05: making `_label_for` return
    `"BLART"` for `document_type` left all 1,412 backend tests passing
    while the browser rendered an SAP technical field name as a column
    header. `SAP_TECHNICAL_FIELD_NAMES` was enforced against
    `canonical_name` only, so the label was an unguarded second path to
    exactly the surface Q17 closes:

        "no SAP technical field name may be exposed as an
         application-facing column name - ... UI headers, reports,
         dashboards, exports, filters and search fields."

    The Playwright journey suite caught it; these assertions make the
    backend catch it too, because a browser test cannot run in the
    quality gate's unit phase.
    """

    def _labels(self) -> list[str]:
        field_set = build_field_set(
            resolver=RESOLVER,
            dataset_id=SYNTHETIC_DATASET_ID,
            concept_ids=FBL1N_SYNTHETIC_COLUMNS,
            identifier_ids=FBL1N_KEY_COLUMNS,
        )
        return [f.label for f in field_set.fields]

    def test_there_is_something_to_check(self) -> None:
        """Guards the guard: an empty list would pass every assertion."""
        assert len(self._labels()) > 1

    def test_no_label_is_an_sap_technical_field_name(self) -> None:
        for label in self._labels():
            normalised = label.strip().lower()
            assert normalised not in SAP_TECHNICAL_FIELD_NAMES, (
                f"label {label!r} is an SAP technical field name; Q17 "
                "forbids it on any application-facing surface"
            )

    def test_no_label_is_an_sap_name_with_punctuation_stripped(self) -> None:
        """`BLART`, `B L A R T` and `blart.` are the same leak."""
        for label in self._labels():
            squashed = "".join(c for c in label.lower() if c.isalnum())
            assert squashed not in SAP_TECHNICAL_FIELD_NAMES, (
                f"label {label!r} normalises to the SAP field "
                f"{squashed!r}"
            )

    def test_labels_read_as_english_business_names(self) -> None:
        """An ALL-CAPS single token is the shape every SAP field has.

        Not proof of English, but it refuses the specific shape the
        mutation produced, and no legitimate label in this registry is
        a bare uppercase token.
        """
        for label in self._labels():
            token = label.strip()
            assert not (
                token.isupper() and token.isalpha() and " " not in token
            ), f"label {token!r} has the shape of an SAP technical name"


class TestEveryExecutableDatasetIsReachable:
    """A dataset that cannot be SELECTED cannot be retrieved, however
    completely it was imported.

    Measured 2026-12-06 from the running application: the company
    dropdown on the FBL1N selection screen offered **6400 only**, and
    6400 is the one FBL1N dataset that is NOT in
    `EXECUTABLE_REAL_DATASETS` (its header is `LABEL_ONLY`, Q20). So the
    screen offered exactly the inverse of what works - the company that
    cannot serve a real row was the only one selectable, and the company
    serving 11,688 published real rows was absent.

    Nothing failed: FBL1N_1885 was imported, reconciled cent-exact,
    published, and granted to the user. The gap was in the CATALOGUE,
    which is what the dropdown is built from, so every layer below it
    was correct and unreachable.
    """

    def test_every_executable_real_dataset_has_a_catalogue_entry(self) -> None:
        catalogued = {e.dataset_id for e in CATALOGUE.values()}
        missing = sorted(EXECUTABLE_REAL_DATASETS - catalogued)
        assert missing == [], (
            f"executable but unreachable from the UI: {missing}. "
            "A dataset absent from CATALOGUE has no selection screen, so "
            "it cannot be chosen however completely it was imported."
        )

    def test_every_catalogue_entry_has_a_selection_configuration(self) -> None:
        """`/catalogue` tolerates a missing config (`cfg = None`), so the
        omission is invisible there and only surfaces on the selection
        screen itself."""
        from app.selection import registry as selection_registry

        missing = []
        for key, entry in sorted(CATALOGUE.items()):
            try:
                selection_registry.get(entry.t_code, entry.dataset_id)
            except KeyError:
                missing.append(key)
        assert missing == [], f"catalogued with no selection config: {missing}"

    def test_fbl1n_offers_both_delivered_companies(self) -> None:
        """The owner's literal ask: the FBL1N dropdown shows 6400 AND 1885.

        Pinned as a concrete example because the general rule above would
        still pass if BOTH companies vanished from the catalogue.
        """
        from app.datasets.execution_class import ExecutionClass, classify

        # Mirrors the UI filter in `App.tsx`: entries sharing the
        # T-Code, EXCLUDING the development fixture. The fixture shares
        # company 6400 with the real FBL1N@6400, so counting it renders
        # "6400" twice - two options, one visible label, no way to tell
        # them apart. Caught by this test when the fixture entry was
        # added.
        companies = sorted(
            e.company_code
            for e in CATALOGUE.values()
            if e.t_code == "FBL1N"
            and classify(e.dataset_id) is not ExecutionClass.SYNTHETIC_FIXTURE
        )
        assert companies == ["1885", "6400"], companies

    def test_fbl1n_1885_coverage_is_not_copied_from_6400(self) -> None:
        """Coverage was MEASURED over the 11,688 published rows, not
        inherited from the sibling: 6400 starts 2009-07-01 and 1885
        starts 2010-12-31. Copying would advertise 18 months that do not
        exist."""
        from app.selection import registry as selection_registry

        c1885 = selection_registry.get("FBL1N", "FBL1N_1885")
        c6400 = selection_registry.get("FBL1N", "FBL1N_6400")
        assert c1885.coverage_from != c6400.coverage_from
        assert c1885.coverage_from == date(2010, 12, 31)
        assert c1885.coverage_to == date(2024, 3, 31)

    def test_fbl1n_1885_period_filtering_rests_on_its_own_measurement(
        self,
    ) -> None:
        """R-48, restated once the dataset was actually profiled.

        ⚠ THIS ASSERTED `sap_period_filtering_enabled is False`, with the
        reason *"6400's verified Oct-Sep calendar is a fact about 6400"*.
        That reason is still correct and still binding - what changed on
        2026-12-07 is that 1885's calendar was measured from 1885's OWN
        11,688 rows: 0 unexplained, 0 NULL periods, and FY2017 observed as
        a nine-month stub ending 2017-09-30 in this company's postings
        rather than assumed from the sibling's.

        Flipping the boolean to `True` would leave nothing asserting the
        original requirement, so this now pins the thing that distinguishes
        a measured profile from an inherited one: its own coverage bounds
        and its own fiscal bounds. See
        `docs/reports/fiscal-profile-company-1885-2026-12-07.md`.
        """
        from app.selection import registry as selection_registry

        cfg = selection_registry.get("FBL1N", "FBL1N_1885")
        six = selection_registry.get("FBL1N", "FBL1N_6400")
        assert cfg.sap_period_filtering_enabled is True
        assert cfg.fiscal_coverage_from == 201012, (
            "fiscal coverage must be this dataset's own measured minimum "
            "fiscal_year*100+posting_period, not a sibling's"
        )
        assert cfg.fiscal_coverage_from != six.fiscal_coverage_from, (
            "FBL1N@1885 carries FBL1N@6400's fiscal bounds - that is what "
            "inheriting the 6400 profile looks like"
        )
