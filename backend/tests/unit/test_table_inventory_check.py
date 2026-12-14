"""`verify` inspects every table by SCHEMA, not only what `v_rls_coverage` recognises.

Pinned because the measured gap was a table opting out by what it LACKED: the ME2M handover
script created `purchasing.me2m_document_item` with company_code, no provenance columns and RLS
OFF, and `verify` passed (2026-12-07/08). Each rule is tested in both directions.
"""
from __future__ import annotations

from app.db.migration_safety import (
    GRANT_TABLES_WITH_COMPANY_CODE,
    classify_tables,
    verify_baseline,
)

PROTECTED = (True, True, 2)
OPEN = (False, False, 0)


def codes(rows: list[tuple]) -> list[str]:
    return [f.code for f in classify_tables(rows)]


def test_the_measured_handover_table_is_caught() -> None:
    # Exactly the shape that passed: data schema, company_code, no RLS.
    assert codes([("purchasing", "me2m_document_item", *OPEN, True)]) == ["DATA_TABLE_WITHOUT_RLS"]


def test_a_data_table_without_company_code_is_still_caught() -> None:
    # Columns are not the criterion: lacking company_code must not opt a table out.
    assert codes([("purchasing", "me2m_schedule_line", *OPEN, False)]) == ["DATA_TABLE_WITHOUT_RLS"]


def test_rls_enabled_but_not_forced_is_not_protection() -> None:
    assert codes([("controlling", "x", True, False, 2, True)]) == ["DATA_TABLE_WITHOUT_RLS"]
    assert codes([("controlling", "x", True, True, 0, True)]) == ["DATA_TABLE_WITHOUT_RLS"]


def test_protected_data_tables_pass() -> None:
    assert codes([("financial_accounting", "fbl1n", *PROTECTED, True),
                  ("sap_synthetic", "fbl1n_line_item_synthetic", *PROTECTED, True)]) == []


def test_an_unmanaged_schema_is_caught_even_when_protected() -> None:
    # The orphan `manufacturing` schema: nothing else inspects it at all.
    assert codes([("manufacturing", "production_order", *PROTECTED, True)]) == [
        "TABLE_IN_UNMANAGED_SCHEMA"]
    assert codes([("public", "t", *OPEN, False)]) == ["TABLE_IN_UNMANAGED_SCHEMA"]


def test_config_tables_without_company_code_pass() -> None:
    assert codes([("sap_config", "import_run_claim", *OPEN, False),
                  ("sap_auth", "user_account", *OPEN, False)]) == []


def test_listed_grant_tables_pass_and_an_unlisted_one_is_caught() -> None:
    listed = [(s, t, *OPEN, True) for s, t in sorted(GRANT_TABLES_WITH_COMPANY_CODE)]
    assert codes(listed) == []
    assert codes([("sap_config", "me2m_document_item", *OPEN, True)]) == [
        "COMPANY_TABLE_WITHOUT_RLS"]


def test_staging_is_exempt_by_schema_privilege_not_by_policy() -> None:
    assert codes([("sap_staging", "stg_run_abc", *OPEN, True)]) == []


def test_the_grant_list_is_exactly_the_two_measured_tables() -> None:
    # Pinned by equality: growing the exemption list must be a deliberate, reviewed edit.
    # `group_scope_grant` and `user_company_grant` left it when revision 0065 dropped them.
    assert sorted(GRANT_TABLES_WITH_COMPANY_CODE) == [
        ("sap_auth", "permission_change_log"), ("sap_config", "dataset")]


def test_verify_baseline_fails_on_an_inventory_finding() -> None:
    res = verify_baseline({"table_inventory": [("purchasing", "me2m_document_item", *OPEN, True)]})
    assert "DATA_TABLE_WITHOUT_RLS" in [f.code for f in res.errors]
