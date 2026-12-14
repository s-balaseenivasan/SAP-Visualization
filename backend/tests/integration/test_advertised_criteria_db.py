"""Every selection criterion the catalogue ADVERTISES must actually
filter.

The defect this pins, measured 2026-12-06 on the running application
against production `historical_data`:

`GET /api/v1/catalogue/FBL1N@1885/columns` published
``"filterable": true`` for **16** criteria while the grid served
**14**, and six of them were refused by the query builder with
*"cannot filter on 'clearing_date': it is not a column of this
report."* A user filling in a filter the screen offered got a message
saying the archive has no such column - when the truth was that *this
dataset* has no mapping for it. Those are different facts.

Cause: `catalogue_routes.output_columns` dispatched on
``entry.t_code == "FBL1N"`` and built the field set from the
**SYNTHETIC** dataset - the same hardcoded exemption that had already
been removed from `retrieval_routes._prepare`, surviving in a second
route. FBL3N@1885 and FBL5N@1885 were unaffected, because no `t_code`
exemption named them: they advertised 11 and all 11 worked.

**None of the 3,035 passing tests caught it**, because none drove an
advertised criterion through the query builder. Reading the two code
paths would not have caught it either - each was self-consistent.
"""
from __future__ import annotations

import pytest

pytestmark = [
    pytest.mark.integration, pytest.mark.database, pytest.mark.api,
    pytest.mark.usefixtures("seeded"),
]

pytest.importorskip("psycopg")

from app.contract.catalogue import CATALOGUE  # noqa: E402
from app.datasets.execution_class import (  # noqa: E402
    ExecutionClass,
    classify,
)
from tests.integration.test_retrieval_api_db import (  # noqa: E402
    _analyst,
    _csrf,
    seeded,  # noqa: F401 - a fixture, used by name
)

#: A probe value per declared type. The point is never the row count -
#: it is whether the query builder ACCEPTS the criterion at all, so a
#: value matching nothing is ideal: it cannot pass by accident.
_PROBE: dict[str, tuple[str, object]] = {
    "text": ("eq", "ZZZ-no-such-value"),
    "integer": ("eq", 999999),
    "date": ("eq", "1999-01-01"),
    "amount": ("gt", "0"),
}

#: Keys whose dataset can actually run a report. A BLOCKED dataset
#: refuses before any filter is considered, so it has nothing to prove
#: here - its refusal is pinned in `test_q20_refusal_api.py`.
_EXECUTABLE = sorted(
    key for key, entry in CATALOGUE.items()
    if classify(entry.dataset_id) in (
        ExecutionClass.REAL_APPROVED, ExecutionClass.SYNTHETIC_FIXTURE
    )
)


def _window(key: str) -> dict[str, str]:
    """A window wide enough to span any dataset's coverage."""
    return {
        "mode": "A", "start_date": "2009-01-01", "end_date": "2024-12-31",
    }


def _advertised(client, key: str) -> list[dict]:
    r = client.get(f"/api/v1/catalogue/{key}/columns")
    assert r.status_code == 200, r.text
    return [
        f for f in r.json()["data"]["fields"] if f.get("filterable")
    ]


#: Why a key turned out to be unreachable, so the SKIP states the real
#: cause. Two very different reasons share one code path, and a skip
#: naming the wrong one sends the next reader to the wrong place:
#: `AUTHZ_*` is a scope decision, `SEL_008` is "not published in THIS
#: database". A skip that measures nothing is bad; a skip that explains
#: itself wrongly is worse.
_UNREACHABLE_BECAUSE: dict[str, str] = {}


def _reachable(client, key: str) -> bool:
    """Can this account EXECUTE this key at all?

    `archive_analyst` holds company 1885 only for FBL3N/FBL5N (§9
    per-T-Code narrowing), so `FBL1N@1885` answers `403 AUTHZ_002`
    before any filter is considered. Without this check the suite
    reported *"11 of 11 criteria are refused"* for a key the account
    simply cannot reach - an authorization refusal dressed up as a
    filter defect.

    `SEL_008` is the other legitimate "not reachable here": the dataset
    is executable and granted, but **this database** holds no published
    version of it. Added 2026-12-07 when `FBL1N_6400` became executable
    - it is PUBLISHED in `historical_data` and absent from
    `sap_provision_test`, which these suites run against. Treating that
    as a filter defect reported *"an UNFILTERED request failed"* for a
    dataset whose filters are fine; scope a published-version check to
    its database exactly as you would scope a count.

    Checked by an UNFILTERED request, so a filter can never be the
    reason it returns False.
    """
    r = client.post(
        f"/api/v1/reports/{key}/execute",
        json=_window(key) | {"page_size": 1},
        headers=_csrf(client),
    )
    if r.status_code == 200:
        return True
    code = r.json().get("code")
    if code in ("AUTHZ_002", "AUTHZ_004", "AUTHZ_005"):
        _UNREACHABLE_BECAUSE[key] = (
            f"archive_analyst cannot execute it ({code}, §9 per-T-Code "
            "scope narrowing)"
        )
        return False
    if code == "SEL_008":
        _UNREACHABLE_BECAUSE[key] = (
            "this database holds no PUBLISHED version of it (SEL_008) - "
            "it is published in `historical_data`, not in the test "
            "database these suites run against"
        )
        return False
    pytest.fail(
        f"{key} is executable and granted, yet an UNFILTERED request "
        f"failed: {r.status_code} {r.json().get('code')} "
        f"{str(r.json().get('detail'))[:120]}"
    )


def _filter(client, key: str, field: str, operator: str, value: object):
    body = _window(key) | {
        "page_size": 1,
        "filters": [
            {"field": field, "operator": operator, "value": value}
        ],
    }
    # `_csrf` already returns the complete header MAPPING, not a
    # token. Passing it as a header VALUE raised
    # `TypeError: Header value must be str or bytes, not <class 'dict'>`
    # inside httpx - before the request reached the app - so all 8
    # parametrisations failed identically, including the two datasets
    # measured as CORRECT over real HTTP. A suite that fails everywhere
    # is measuring its own harness.
    return client.post(
        f"/api/v1/reports/{key}/execute", json=body, headers=_csrf(client),
    )


class TestTheScreenOffersOnlyWhatTheQueryBuilderAccepts:
    def test_there_is_at_least_one_executable_dataset_to_check(self) -> None:
        """Guard: an empty parametrisation would pass vacuously."""
        assert _EXECUTABLE, "no executable dataset - this suite proves nothing"

    @pytest.mark.parametrize("key", _EXECUTABLE)
    def test_every_advertised_criterion_can_filter(self, key: str) -> None:
        with _analyst() as c:
            if not _reachable(c, key):
                pytest.skip(
                    f"{key}: {_UNREACHABLE_BECAUSE[key]}; nothing to "
                    "say about its filters"
                )
            fields = _advertised(c, key)
            if not fields:
                pytest.fail(
                    f"{key} advertises no filterable criterion at all; "
                    "the screen would offer nothing"
                )
            broken: list[str] = []
            for f in fields:
                operator, value = _PROBE.get(f["type"], ("eq", "ZZZ"))
                r = _filter(c, key, f["field"], operator, value)
                if r.status_code != 200:
                    broken.append(
                        f"{f['field']} ({f['type']}): "
                        f"{r.status_code} {r.json().get('code')} "
                        f"{str(r.json().get('detail'))[:90]}"
                    )
        assert not broken, (
            f"{key} advertises {len(fields)} filterable criteria; "
            f"{len(broken)} are refused when used:\n  "
            + "\n  ".join(broken)
        )

    @pytest.mark.parametrize("key", _EXECUTABLE)
    def test_every_advertised_criterion_is_a_column_of_the_grid(
        self, key: str
    ) -> None:
        """The stronger statement, and the one a user experiences.

        A criterion the grid does not return is one the user cannot see
        the effect of, even where the filter is accepted.
        """
        with _analyst() as c:
            if not _reachable(c, key):
                pytest.skip(
                    f"{key}: {_UNREACHABLE_BECAUSE[key]}; its grid is "
                    "not observable here"
                )
            advertised = {f["field"] for f in _advertised(c, key)}
            r = c.post(
                f"/api/v1/reports/{key}/execute",
                json=_window(key) | {"page_size": 1},
                headers=_csrf(c),
            )
            assert r.status_code == 200, r.text
            rows = r.json()["data"]
            assert rows, f"{key} returned no row, so the grid is unknown"
            grid = set(rows[0])
        missing = sorted(advertised - grid)
        assert not missing, (
            f"{key} advertises these filterable criteria that are not "
            f"columns of its grid: {missing}"
        )


class TestANonExecutableDatasetAdvertisesNoCriterion:
    """A BLOCKED dataset must not advertise the synthetic slice's
    columns - that is how the defect above reached the UI."""

    def test_a_blocked_dataset_does_not_borrow_synthetic_columns(
        self,
    ) -> None:
        blocked = sorted(
            k for k, e in CATALOGUE.items()
            if classify(e.dataset_id) is ExecutionClass.BLOCKED
        )
        assert blocked, "no BLOCKED dataset - nothing to prove"
        with _analyst() as c:
            for key in blocked:
                r = c.get(f"/api/v1/catalogue/{key}/columns")
                if r.status_code != 200:
                    continue  # not granted to this account; fine
                fields = r.json()["data"]["fields"]
                assert not fields, (
                    f"{key} is BLOCKED yet advertises "
                    f"{len(fields)} columns: "
                    f"{[f['field'] for f in fields][:6]}"
                )


class TestTheAdvertisedListIsTheDatasetsOwn:
    """The defect was in what `/columns` ADVERTISES, and that is
    observable without execute scope.

    `test_every_advertised_criterion_can_filter` skips `FBL1N@1885`,
    because no development account holds `1885/FBL1N`: it is
    deliberately absent from `archive_analyst` (`app/auth/store.py`),
    being the exact pair that once exposed **777.00 INR** inside an
    FBL1N total. Adding it would weaken that regression fixture - so
    the regression is pinned here instead, where no execute grant is
    needed.

    Measured before the fix: `FBL1N@1885` advertised **16** filterable
    criteria (the SYNTHETIC fixture's field set, reached through a
    hardcoded `entry.t_code == "FBL1N"` branch) against a grid of
    **14**. After: **11**, the same count its real siblings advertise.
    """

    def _advertised_for(self, key: str) -> set[str]:
        with _analyst() as c:
            r = c.get(f"/api/v1/catalogue/{key}/columns")
            assert r.status_code == 200, r.text
            return {
                f["field"] for f in r.json()["data"]["fields"]
                if f.get("filterable")
            }

    def test_fbl1n_1885_does_not_advertise_the_synthetic_field_set(
        self,
    ) -> None:
        real = self._advertised_for("FBL1N@1885")
        synthetic = self._advertised_for("FBL1N@6400-SYNTHETIC")
        assert real != synthetic, (
            "FBL1N@1885 advertises the SYNTHETIC fixture's criteria - "
            "the hardcoded t_code branch is back"
        )
        # The six that were offered and refused. Named individually so a
        # regression says WHICH one returned.
        for field in (
            "line_item_number", "assignment_reference",
            "amount_transaction_currency", "transaction_currency_code",
            "clearing_status", "clearing_date",
        ):
            assert field not in real, (
                f"FBL1N@1885 advertises {field!r}, which its mapping "
                "cannot resolve - the UI would offer a filter that is "
                "then refused as 'not a column of this report'"
            )

    def test_the_three_real_fi_datasets_advertise_the_same_criteria(
        self,
    ) -> None:
        """They share one mapping shape, so they must agree.

        Divergence here means one of them is being resolved against a
        different dataset - which is how the defect arose.
        """
        sets = {
            key: self._advertised_for(key)
            for key in ("FBL1N@1885", "FBL3N@1885", "FBL5N@1885")
        }
        counts = {k: len(v) for k, v in sets.items()}
        assert len(set(map(frozenset, sets.values()))) == 1, (
            f"the three real FI datasets advertise different criteria: "
            f"{counts}"
        )
        # ⚠ WAS A BARE `== 11`, WHICH SAID NOTHING ABOUT WHY. It went
        # stale on 2026-12-07 when R-48 was lifted for these three
        # datasets: `fiscal_year` and `fiscal_period` became filterable,
        # taking the set from 11 to 13. Measured - those two are the ONLY
        # additions, and all three datasets still agree, so the invariant
        # above held throughout.
        #
        # Naming the two fields means the next change to this number has
        # to say which criterion moved, instead of being a number bumped
        # until the test passes.
        assert counts["FBL1N@1885"] == 13, counts
        for field in ("fiscal_year", "fiscal_period"):
            assert field in sets["FBL1N@1885"], (
                f"{field} is no longer advertised as filterable. These "
                "datasets' fiscal calendars were measured on 2026-12-07 "
                "(docs/reports/fiscal-profile-company-1885-2026-12-07.md); "
                "if the gate was reinstated, correct that report first."
            )
