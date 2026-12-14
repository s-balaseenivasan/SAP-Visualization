"""The synthetic table's columns must BE the registry's names.

This test exists because the drift it checks for actually happened:
migration 0010 created `gl_account` while the registry's canonical name
is `gl_account_code`. Nothing caught it until a real query hit PostgreSQL
and failed with `column "gl_account_code" does not exist` - at the last
possible moment, in the one place a user would see a 500.

Reading the DDL text rather than connecting to a database keeps this in
the fast unit tier, so the mismatch is caught before anything is applied.

The effective shape is `CREATE TABLE` in 0010 PLUS every later
`RENAME COLUMN`. Reading 0010 alone was correct until 0011 existed; now it
would report `gl_account_code` missing when the applied database has
exactly that column. A test that reads one migration of a sequence is
testing a draft, not the schema.
"""
from __future__ import annotations

import re
from pathlib import Path

from app.columns.registry_seed import (
    FBL1N_SYNTHETIC_COLUMNS,
    SYNTHETIC_DATASET_ID,
    synthetic_resolver,
)
from app.synthetic.fbl1n import COLUMNS

VERSIONS = Path(__file__).resolve().parents[2] / "alembic" / "versions"
MIGRATION = VERSIONS / "0010_auth_and_synthetic_pilot.py"

RESOLVER = synthetic_resolver()


def _registry_names() -> list[str]:
    return [
        RESOLVER.resolve(
            business_column_id=cid, dataset_id=SYNTHETIC_DATASET_ID
        ).physical_column
        for cid in FBL1N_SYNTHETIC_COLUMNS
    ]


def _ddl_columns() -> list[str]:
    """Column names from the CREATE TABLE block in the migration."""
    text = MIGRATION.read_text(encoding="utf-8")
    match = re.search(
        r"CREATE TABLE IF NOT EXISTS sap_synthetic\.fbl1n_line_item_synthetic\s*\((.*?)\n\);",
        text,
        re.DOTALL,
    )
    assert match, "the synthetic table DDL was not found in migration 0010"
    body = match.group(1)
    names: list[str] = []
    for raw in body.splitlines():
        line = raw.strip()
        if not line or line.startswith("--"):
            continue
        if re.match(r"(?i)^(PRIMARY KEY|CONSTRAINT|CHECK|UNIQUE|FOREIGN)", line):
            continue
        token = line.split()[0]
        if re.fullmatch(r"[a-z_][a-z0-9_]*", token):
            names.append(token)
    return _apply_later_renames(names)


#: `ALTER TABLE <the pilot table> RENAME COLUMN <from> TO <to>`.
_RENAME = re.compile(
    r"ALTER\s+TABLE\s+sap_synthetic\.fbl1n_line_item_synthetic\s+"
    r"RENAME\s+COLUMN\s+([a-z_][a-z0-9_]*)\s+TO\s+([a-z_][a-z0-9_]*)",
    re.IGNORECASE,
)


def _apply_later_renames(names: list[str]) -> list[str]:
    """Replay every rename from revisions AFTER the one that creates it.

    Only forward revisions, and only the UPGRADE direction: a downgrade
    block renames the column back, and counting it would cancel the
    rename out and silently restore the stale expectation.
    """
    for path in sorted(VERSIONS.glob("[0-9]*.py")):
        if path.name <= MIGRATION.name:
            continue
        text = path.read_text(encoding="utf-8")
        upgrade_only = text.split("DOWNGRADE_SQL", 1)[0]
        for old_name, new_name in _RENAME.findall(upgrade_only):
            names = [new_name if n == old_name else n for n in names]
    return names




class TestTheTableMatchesTheRegistry:
    def test_every_registry_column_exists_in_the_ddl(self) -> None:
        ddl = set(_ddl_columns())
        missing = [n for n in _registry_names() if n not in ddl]
        assert not missing, (
            f"migration 0010 is missing registry columns: {missing}. "
            f"The registry is the naming authority - rename the COLUMN, "
            f"not the concept."
        )

    def test_the_generator_matches_the_registry_exactly(self) -> None:
        """Order matters: `as_tuple()` is zipped against COLUMNS."""
        assert list(COLUMNS[:1]) == ["company_code"]
        generated = [c for c in COLUMNS if c != "source_system"]
        assert generated == _registry_names()

    def test_the_generator_matches_the_ddl(self) -> None:
        ddl = set(_ddl_columns())
        missing = [c for c in COLUMNS if c not in ddl]
        assert not missing, f"generator emits columns the table lacks: {missing}"

    def test_the_ddl_carries_the_rls_scope_columns(self) -> None:
        """Both are required by `apply_business_fact_rls`; without them the
        policy cannot be created and the table would be unprotected."""
        ddl = set(_ddl_columns())
        assert "company_code" in ddl
        assert "source_system" in ddl

    def test_no_sap_technical_name_in_the_fact_table(self) -> None:
        """Owner section 9: a NEW business fact table must not carry SAP
        technical names, not even where an existing config table does."""
        from app.columns.validation import SAP_TECHNICAL_FIELD_NAMES

        for name in _ddl_columns():
            assert name.lower() not in SAP_TECHNICAL_FIELD_NAMES, name

    def test_the_table_exposes_no_vendor_column(self) -> None:
        """Q20: LIFNR/U_LIFNR unresolved, so FBL1N@6400 has no vendor."""
        for name in _ddl_columns():
            assert "vendor" not in name
            assert "lifnr" not in name.lower()
