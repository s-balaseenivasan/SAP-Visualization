"""Wave 5.1 registry resolution, against SYNTHETIC fixtures only.

Every fixture here is explicitly synthetic: ids, names and physical columns
are invented for the test. No real approved mapping exists yet, so a test
that passed by using one would be testing something that must not exist.

The rejection cases are the substance. A resolver that resolves is easy;
the requirement is that it refuses an unapproved mapping, a dataset the
concept was never mapped for, a SAP technical field name on a public
filter, an unprofiled dataset, and an unverified layout.
"""
from __future__ import annotations

import pytest

from app.columns.resolution import (
    BusinessColumn,
    ColumnMapping,
    MappingStatus,
    RegistryResolver,
    ResolutionError,
    ResolutionRefusal,
    ResolutionSource,
)

# ---------------------------------------------------------------- fixtures
# SYNTHETIC. Ids 9000+ to make it obvious these are not real registry rows.
SYN_COMPANY = BusinessColumn(
    business_column_id=9001,
    canonical_name="company_code",
    display_label="Company Code",
    data_type="text",
    is_identifier=True,
)
SYN_POSTING_DATE = BusinessColumn(
    business_column_id=9002,
    canonical_name="posting_date",
    display_label="Posting Date",
    data_type="date",
)
SYN_AMOUNT = BusinessColumn(
    business_column_id=9003,
    canonical_name="local_currency_amount",
    display_label="Amount in Local Currency",
    data_type="numeric(23,2)",
    currency_basis_column="local_currency_code",
)
SYN_VENDOR = BusinessColumn(
    business_column_id=9004,
    canonical_name="vendor_code",
    display_label="Vendor",
    data_type="text",
    is_identifier=True,
)
SYN_QTY = BusinessColumn(
    business_column_id=9005,
    canonical_name="posted_quantity",
    display_label="Quantity",
    data_type="numeric(23,3)",
    quantity_basis_column="base_unit_of_measure",
)

SYN_DS = "SYNTHETIC_DS_A"
SYN_DS_B = "SYNTHETIC_DS_B"


def _mapping(col, ds=SYN_DS, *, status=MappingStatus.APPROVED,
             physical=None, blocked=None, position=1):
    # `physical is None` rather than falsy: an empty-string physical column
    # is a case under test, and `physical or ...` would silently replace it.
    return ColumnMapping(
        business_column_id=col.business_column_id,
        dataset_id=ds,
        physical_column=col.canonical_name if physical is None else physical,
        source_position=position,
        source_header="Synthetic Header",
        sap_field_name="SYNTH",
        status=status,
        provenance="synthetic_fixture",
        blocked_by=blocked,
    )


def _resolver(columns, mappings, *, profiled=None, verified=None):
    ds = profiled if profiled is not None else frozenset({SYN_DS, SYN_DS_B})
    return RegistryResolver(
        columns={c.business_column_id: c for c in columns},
        mappings=mappings,
        profiled_datasets=ds,
        source=ResolutionSource.SYNTHETIC_FIXTURE,
        verified_layouts=verified,
    )


# ------------------------------------------------------------ happy path
class TestResolution:
    def test_resolves_an_approved_mapping(self):
        r = _resolver([SYN_COMPANY], [_mapping(SYN_COMPANY)])
        got = r.resolve(business_column_id=9001, dataset_id=SYN_DS)
        assert got.physical_column == "company_code"
        assert got.canonical_name == "company_code"
        assert got.source is ResolutionSource.SYNTHETIC_FIXTURE

    def test_source_is_marked_synthetic(self):
        """So no report can describe fixture output as real data."""
        r = _resolver([SYN_COMPANY], [_mapping(SYN_COMPANY)])
        assert r.source is ResolutionSource.SYNTHETIC_FIXTURE

    def test_resolves_by_canonical_name(self):
        r = _resolver([SYN_POSTING_DATE], [_mapping(SYN_POSTING_DATE)])
        got = r.resolve_by_name(canonical_name="posting_date", dataset_id=SYN_DS)
        assert got.physical_column == "posting_date"

    def test_currency_basis_travels_with_the_amount(self):
        """An amount without its currency basis is forbidden."""
        r = _resolver([SYN_AMOUNT], [_mapping(SYN_AMOUNT)])
        got = r.resolve(business_column_id=9003, dataset_id=SYN_DS)
        assert got.currency_basis_column == "local_currency_code"

    def test_quantity_basis_travels_with_the_quantity(self):
        r = _resolver([SYN_QTY], [_mapping(SYN_QTY)])
        got = r.resolve(business_column_id=9005, dataset_id=SYN_DS)
        assert got.quantity_basis_column == "base_unit_of_measure"

    def test_same_concept_resolves_per_dataset(self):
        """One concept, two datasets, different physical columns - the
        point of a registry rather than a per-module convention."""
        r = _resolver(
            [SYN_COMPANY],
            [
                _mapping(SYN_COMPANY, SYN_DS, physical="company_code"),
                _mapping(SYN_COMPANY, SYN_DS_B, physical="company_code"),
            ],
        )
        a = r.resolve(business_column_id=9001, dataset_id=SYN_DS)
        b = r.resolve(business_column_id=9001, dataset_id=SYN_DS_B)
        assert a.dataset_id != b.dataset_id
        assert a.canonical_name == b.canonical_name


# ------------------------------------------------------------- refusals
class TestRefusals:
    def test_unknown_business_column(self):
        r = _resolver([], [])
        with pytest.raises(ResolutionError) as exc:
            r.resolve(business_column_id=424242, dataset_id=SYN_DS)
        assert exc.value.refusal is ResolutionRefusal.UNKNOWN_BUSINESS_COLUMN

    def test_valid_id_does_not_authorize_an_unmapped_dataset(self):
        """Phase 5 §6: 'A valid global business column ID alone must not
        authorize its use for an unrelated dataset.'"""
        r = _resolver([SYN_COMPANY], [_mapping(SYN_COMPANY, SYN_DS)])
        with pytest.raises(ResolutionError) as exc:
            r.resolve(business_column_id=9001, dataset_id=SYN_DS_B)
        assert exc.value.refusal is ResolutionRefusal.NOT_MAPPED_FOR_DATASET

    @pytest.mark.parametrize(
        "status", [MappingStatus.PROVISIONAL, MappingStatus.PENDING,
                   MappingStatus.REJECTED]
    )
    def test_unapproved_mapping_is_refused(self, status):
        """A proposal is not a mapping. The 16 batch-1 names are
        PROVISIONAL and must not resolve."""
        r = _resolver([SYN_COMPANY], [_mapping(SYN_COMPANY, status=status)])
        with pytest.raises(ResolutionError) as exc:
            r.resolve(business_column_id=9001, dataset_id=SYN_DS)
        assert exc.value.refusal is ResolutionRefusal.MAPPING_NOT_APPROVED

    def test_excluded_mapping_is_refused_distinctly(self):
        """Class E exclusion is not the same as 'not approved': the caller
        must be able to tell a deliberate exclusion from a pending one."""
        r = _resolver(
            [SYN_COMPANY],
            [_mapping(SYN_COMPANY, status=MappingStatus.EXCLUDED)],
        )
        with pytest.raises(ResolutionError) as exc:
            r.resolve(business_column_id=9001, dataset_id=SYN_DS)
        assert exc.value.refusal is ResolutionRefusal.MAPPING_EXCLUDED

    def test_blocked_by_open_question_is_refused(self):
        """Q20 blocks vendor identity in FBL1N@6400."""
        r = _resolver([SYN_VENDOR], [_mapping(SYN_VENDOR, blocked="Q20")])
        with pytest.raises(ResolutionError) as exc:
            r.resolve(business_column_id=9004, dataset_id=SYN_DS)
        assert exc.value.refusal is ResolutionRefusal.BLOCKED_PENDING_QUESTION
        assert "Q20" in exc.value.detail

    def test_unprofiled_dataset_is_refused(self):
        """R-48: fiscal semantics unprofiled for 6 of 8 datasets."""
        r = _resolver(
            [SYN_COMPANY], [_mapping(SYN_COMPANY)],
            profiled=frozenset({SYN_DS_B}),
        )
        with pytest.raises(ResolutionError) as exc:
            r.resolve(business_column_id=9001, dataset_id=SYN_DS)
        assert exc.value.refusal is ResolutionRefusal.DATASET_NOT_PROFILED

    def test_unverified_layout_is_refused(self):
        """The KSB1_1885 defect: a mapping against an unverified layout
        cannot be trusted even when the concept and dataset are known."""
        r = _resolver(
            [SYN_COMPANY], [_mapping(SYN_COMPANY)],
            profiled=frozenset({SYN_DS}), verified=frozenset(),
        )
        with pytest.raises(ResolutionError) as exc:
            r.resolve(business_column_id=9001, dataset_id=SYN_DS)
        assert exc.value.refusal is ResolutionRefusal.LAYOUT_UNVERIFIED

    @pytest.mark.parametrize(
        "name",
        # Upper, lower and mixed case, plus padding. The blocklist is stored
        # lowercase; an earlier `.upper()` comparison matched NOTHING, so a
        # `bukrs` filter would have reached the registry lookup instead of
        # being refused under Q17. Case variants are the regression.
        ["BUKRS", "bukrs", "BuKrS", "  lifnr  ", "LIFNR", "BUDAT", "budat",
         "KOSTL", "WERKS", "werks"],
    )
    def test_sap_technical_field_name_is_rejected_on_public_filter(self, name):
        """Q17: no SAP technical field name application-facing."""
        r = _resolver([SYN_COMPANY], [_mapping(SYN_COMPANY)])
        with pytest.raises(ResolutionError) as exc:
            r.resolve_by_name(canonical_name=name, dataset_id=SYN_DS)
        assert exc.value.refusal is ResolutionRefusal.SAP_FIELD_NAME_REJECTED

    def test_a_business_name_that_is_not_a_sap_field_still_resolves(self):
        """The blocklist must not swallow legitimate English names."""
        r = _resolver([SYN_COMPANY], [_mapping(SYN_COMPANY)])
        got = r.resolve_by_name(canonical_name="company_code", dataset_id=SYN_DS)
        assert got.physical_column == "company_code"

    def test_unsafe_physical_identifier_is_never_emitted(self):
        """Defence against registry text reaching SQL construction."""
        bad = _mapping(SYN_COMPANY, physical='company_code"; drop table x --')
        r = _resolver([SYN_COMPANY], [bad])
        with pytest.raises(ResolutionError) as exc:
            r.resolve(business_column_id=9001, dataset_id=SYN_DS)
        assert exc.value.refusal is ResolutionRefusal.UNSAFE_IDENTIFIER

    @pytest.mark.parametrize(
        "physical",
        ["Company_Code", "1company", "company code", "company;code",
         "a" * 64, "", "company_code()"],
    )
    def test_identifier_shape_is_enforced(self, physical):
        r = _resolver([SYN_COMPANY], [_mapping(SYN_COMPANY, physical=physical)])
        with pytest.raises(ResolutionError) as exc:
            r.resolve(business_column_id=9001, dataset_id=SYN_DS)
        assert exc.value.refusal is ResolutionRefusal.UNSAFE_IDENTIFIER

    def test_unknown_name_is_refused(self):
        r = _resolver([SYN_COMPANY], [_mapping(SYN_COMPANY)])
        with pytest.raises(ResolutionError) as exc:
            r.resolve_by_name(canonical_name="not_a_column", dataset_id=SYN_DS)
        assert exc.value.refusal is ResolutionRefusal.UNKNOWN_BUSINESS_COLUMN

    def test_every_refusal_reason_is_distinguishable(self):
        """A caller that cannot tell two failures apart retries the wrong
        one, so the reasons must not collapse."""
        assert len({r.value for r in ResolutionRefusal}) == len(ResolutionRefusal)


class TestDuplicateMappingsRefused:
    def test_two_mappings_for_one_concept_and_dataset_is_an_error(self):
        """A concept must bind to exactly one physical column per dataset,
        or a report could show the same concept twice with different
        values."""
        with pytest.raises(ValueError, match="duplicate mapping"):
            _resolver(
                [SYN_COMPANY],
                [
                    _mapping(SYN_COMPANY, physical="company_code", position=1),
                    _mapping(SYN_COMPANY, physical="bukrs_alt", position=2),
                ],
            )


class TestCompletenessReporting:
    """A report that cannot be complete must say so, never omit silently."""

    def test_approved_columns_exclude_blocked_ones(self):
        r = _resolver(
            [SYN_COMPANY, SYN_VENDOR],
            [_mapping(SYN_COMPANY), _mapping(SYN_VENDOR, blocked="Q20")],
        )
        names = [c.canonical_name for c in r.approved_columns_for(SYN_DS)]
        assert names == ["company_code"]

    def test_blocked_columns_are_reported_with_a_reason(self):
        r = _resolver(
            [SYN_COMPANY, SYN_VENDOR],
            [_mapping(SYN_COMPANY), _mapping(SYN_VENDOR, blocked="Q20")],
        )
        blocked = dict(r.blocked_columns_for(SYN_DS))
        assert blocked["vendor_code"] == "BLOCKED_PENDING_QUESTION"

    def test_approved_and_blocked_together_account_for_every_mapping(self):
        """The invariant that makes silent omission detectable."""
        r = _resolver(
            [SYN_COMPANY, SYN_VENDOR, SYN_AMOUNT],
            [
                _mapping(SYN_COMPANY),
                _mapping(SYN_VENDOR, blocked="Q20"),
                _mapping(SYN_AMOUNT, status=MappingStatus.EXCLUDED),
            ],
        )
        n = len(r.approved_columns_for(SYN_DS)) + len(r.blocked_columns_for(SYN_DS))
        assert n == 3

    def test_approved_columns_are_name_ordered(self):
        r = _resolver(
            [SYN_COMPANY, SYN_AMOUNT],
            [_mapping(SYN_COMPANY), _mapping(SYN_AMOUNT)],
        )
        names = [c.canonical_name for c in r.approved_columns_for(SYN_DS)]
        assert names == sorted(names)
