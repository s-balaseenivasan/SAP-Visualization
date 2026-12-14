"""Migration safety: baseline verification, drift detection, security gate.

Three jobs the brief requires and stock Alembic does not do:
  1. Verify an EXISTING database really matches the baseline before
     adopting it - never blindly `alembic stamp`.
  2. Detect schema drift between expected and actual state.
  3. Reject insecure schema changes, so a future partition or table
     cannot silently reintroduce R-52 (partition leak) or R-53 (matview
     leak).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

EXPECTED_SCHEMAS: tuple[str, ...] = (
    "sap_config", "sap_security", "sap_audit", "sap_master", "sap_etl",
    "financial_accounting",
    # Renamed from the SAP module codes sap_co / sap_pca / sap_mm /
    # sap_ps / sap_qm / sap_aa by revision 0037: English business names,
    # never an SAP technical identifier (Q17). All six held ZERO objects
    # at rename time, measured in every database, so no data moved.
    # `financial_accounting` is NOT yet renamed - it holds the published fact table and
    # 267 code references, and needs the application changed in the same
    # step.
    "controlling", "profit_center_accounting", "materials_management",
    "project_system", "quality_management", "asset_accounting", "sales_distribution",
    "sap_analytics", "sap_archive",
    # Added by revision 0010.
    #   sap_auth      - local authentication: accounts, grants, sessions,
    #                   append-only audit trail.
    #   sap_synthetic - synthetic development fixtures, kept in their own
    #                   schema so a synthetic row can never be reached by a
    #                   query written against a business schema. The
    #                   separation is the safeguard, not the naming
    #                   convention alone.
    "sap_auth", "sap_synthetic",
    # Added by revision 0013.
    #   sap_staging - import staging ONLY: per-run UNLOGGED tables holding
    #                 rows mid-validation. It exists because the fact
    #                 table has FORCE ROW LEVEL SECURITY and no role holds
    #                 rolbypassrls, so `sap_worker` cannot COPY into it
    #                 directly (measured 2026-12-05: "new row violates
    #                 row-level security policy"). The alternatives -
    #                 granting BYPASSRLS, dropping FORCE, or a permissive
    #                 INSERT policy - would each reopen R-52.
    #                 sap_app and sap_reporting hold NO privileges here,
    #                 so partially imported data is unreachable through
    #                 the application.
    "sap_staging",
    # Added by revision 0044 (`purchasing`):
    #   purchasing.document_item  - ME2K, 122 business columns
    # `logistics` (0043) was emptied by 0060 and DROPPED by 0065.
    # ⚠ Both were MISSING from this literal until 2026-12-07 although the
    # database's own `sap_config.managed_schemas()` already derived them.
    # Nothing failed in between: the two lists disagreed silently, and
    # `test_exactly_the_expected_schemas_exist` is what finally reported
    # it. The database side was right; this literal was stale. Keep them
    # in step - a schema absent here is a schema several `verify` security
    # checks are told to ignore.
    "purchasing",
    # Added by revision 0055 (owner decision 2026-12-08, holds item COOIS-1):
    #   production.production_order - COOIS, 246 business columns. NOT `manufacturing`, which a
    #   package handover script creates with no RLS and which is never run.
    "production",
    # Added by revision 0060 (owner redesign brief, 2026-12-09): one table per T-Code, and
    # custom (Z) reports in their own schema. custom_reports.zfi114 was logistics.stock_transfer.
    # `purchasing` stays listed: purchasing.document_item (ME2K+ME2J) has not been split yet.
    "custom_reports",
)

EXPECTED_ROLES: tuple[str, ...] = (
    "sap_migration", "sap_app", "sap_worker", "sap_reporting",
)

EXPECTED_FUNCTIONS: tuple[str, ...] = (
    "apply_fact_rls", "apply_fact_rls_recursive", "apply_role_guards",
    "current_company_codes", "current_source_systems",
    "enforce_view_security_invoker", "revoke_matview_exposure",
    "revoke_partition_access",
)

SCHEMA_OWNER = "sap_migration"
APP_ROLES = ("sap_app", "sap_worker", "sap_reporting")

# Databases a migration must never target without an explicit override.
PROTECTED_DATABASES = frozenset({"sap_bench", "postgres", "template0", "template1"})


class Severity(str, Enum):
    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True)
class Finding:
    severity: Severity
    code: str
    detail: str


@dataclass
class VerificationResult:
    findings: list[Finding] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(f.severity is Severity.ERROR for f in self.findings)

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.severity is Severity.ERROR]

    def add(self, severity: Severity, code: str, detail: str) -> None:
        self.findings.append(Finding(severity, code, detail))

    def summary(self) -> str:
        if self.ok and not self.findings:
            return "baseline verified: no drift"
        lines = [f"[{f.severity.value}] {f.code}: {f.detail}" for f in self.findings]
        return "\n".join(lines)


def is_protected(database: str, *, allow_protected: bool = False) -> bool:
    return database in PROTECTED_DATABASES and not allow_protected


# ---------------------------------------------------------------- SQL ----

#: Every managed schema, as a SQL literal list for the security queries.
#:
#: These queries used a `nspname LIKE 'sap_%'` prefix pattern. Revision
#: 0037 renamed six schemas to English business names (`controlling`,
#: `asset_accounting`, `materials_management`,
#: `profit_center_accounting`, `project_system`, `quality_management`)
#: and that pattern STOPS MATCHING THEM - so `verify` would have gone
#: on reporting PASS while silently inspecting none of them for
#: insecure views, direct partition grants, runtime-owned relations or
#: SECURITY DEFINER functions. A security check that quietly narrows
#: its own scope is worse than one that fails loudly.
#:
#: Same defect class CLAUDE.md records for the cluster-wide REVOKE
#: driven by `LIKE 'sap_%'`: a name pattern is not a membership test.
#: Matching the explicit inventory means a future rename surfaces as a
#: MISSING_SCHEMA error rather than as an unexamined schema.
_SCHEMA_LITERALS = ", ".join(f"'{_n}'" for _n in EXPECTED_SCHEMAS)
Q_SCHEMAS = """
SELECT nspname, pg_get_userbyid(nspowner)
FROM pg_namespace WHERE nspname IN (__SCHEMAS__) ORDER BY nspname
"""

Q_ROLES = """
SELECT rolname, rolcanlogin, rolsuper, rolbypassrls, rolinherit
FROM pg_roles WHERE rolname = ANY(%(roles)s) ORDER BY rolname
"""

Q_FUNCTIONS = """
SELECT p.proname FROM pg_proc p
JOIN pg_namespace n ON n.oid = p.pronamespace
WHERE n.nspname = 'sap_config' ORDER BY p.proname
"""

Q_UNPROTECTED_FACTS = """
SELECT schema_name, table_name, rls_enabled, rls_forced, policy_count
FROM sap_config.v_rls_coverage
WHERE NOT rls_enabled OR NOT rls_forced OR policy_count = 0
"""

#: ⚠ EVERY TABLE OUTSIDE THE SYSTEM CATALOGUES, whatever its columns - added 2026-12-08 on the
#: owner's approval. `Q_UNPROTECTED_FACTS` inspects only what `v_rls_coverage` recognises as a
#: fact table (company_code + source_system + a version id). A handover script in `Data/`
#: (`Data/ME2M/schema/*.sql`) created `purchasing.me2m_document_item` with company_code and NO
#: provenance columns, filled it to 1,379,741 rows with RLS OFF, and `verify` reported PASS,
#: because the view never listed it. Classifying by columns lets a table opt out of the check by
#: what it lacks. This inventory is classified by SCHEMA instead; see `classify_tables`.
Q_TABLE_INVENTORY = """
SELECT n.nspname::text, c.relname::text, c.relrowsecurity, c.relforcerowsecurity,
       (SELECT count(*) FROM pg_policy p WHERE p.polrelid = c.oid),
       EXISTS (SELECT 1 FROM pg_attribute a
                WHERE a.attrelid = c.oid AND a.attname = 'company_code' AND NOT a.attisdropped)
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind IN ('r', 'p')
  AND n.nspname NOT IN ('pg_catalog', 'information_schema', 'pg_toast')
  AND n.nspname NOT LIKE 'pg\\_temp\\_%' AND n.nspname NOT LIKE 'pg\\_toast\\_temp\\_%'
ORDER BY 1, 2
"""

#: Schemas that hold CONFIGURATION, authorization or import machinery, named explicitly (a name
#: pattern is not a membership test). Every other baseline schema holds archive DATA, so each of
#: its tables must carry RLS, FORCE and a policy, whatever columns it has.
CONFIG_SCHEMAS: frozenset[str] = frozenset({
    "sap_config", "sap_security", "sap_audit", "sap_etl", "sap_auth",
    # Per-run UNLOGGED import tables: they DO carry company_code and have no RLS by design.
    # They are unreachable because sap_app and sap_reporting hold no USAGE on the schema
    # (revision 0013), which is the control there, not a policy.
    "sap_staging",
})

#: Configuration tables that carry `company_code` as the SUBJECT of a grant or catalogue entry,
#: not as the owner of an archived record, so they are legitimately without RLS.
#: Listed BY HAND: a new company-bearing config table must be added here deliberately.
#: (`group_scope_grant` and `user_company_grant` were dropped by revision 0065.)
GRANT_TABLES_WITH_COMPANY_CODE: frozenset[tuple[str, str]] = frozenset({
    ("sap_auth", "permission_change_log"),
    ("sap_config", "dataset"),
})


def classify_tables(inventory: list[tuple]) -> list[Finding]:
    """Findings for tables the column-keyed fact check cannot see. Pure: rows from Q_TABLE_INVENTORY.

    Three rules, each closing a measured gap:
      * TABLE_IN_UNMANAGED_SCHEMA - a table in a schema outside the baseline (the orphan
        `manufacturing` schema a COOIS handover script created) is inspected by nothing else.
      * DATA_TABLE_WITHOUT_RLS - in a DATA schema every table must be RLS-enabled, FORCED and
        have a policy, whatever its columns (the ME2M handover tables had no provenance columns).
      * COMPANY_TABLE_WITHOUT_RLS - in a CONFIG schema, a table carrying company_code must be
        protected or be one of the listed grant/catalogue tables.
    """
    out: list[Finding] = []
    for schema, table, rls, forced, policies, has_company in inventory:
        protected = bool(rls and forced and policies)
        name = f"{schema}.{table}"
        state = f"rls={rls} forced={forced} policies={policies}"
        if schema not in EXPECTED_SCHEMAS:
            out.append(Finding(Severity.ERROR, "TABLE_IN_UNMANAGED_SCHEMA",
                               f"{name} is in a schema outside the approved baseline ({state}) - "
                               f"no other check inspects it; was it created outside Alembic?"))
        elif schema not in CONFIG_SCHEMAS:
            if not protected:
                out.append(Finding(Severity.ERROR, "DATA_TABLE_WITHOUT_RLS",
                                   f"{name} is in data schema {schema} but {state}"))
        elif (has_company and not protected and schema != "sap_staging"
              and (schema, table) not in GRANT_TABLES_WITH_COMPANY_CODE):
            out.append(Finding(Severity.ERROR, "COMPANY_TABLE_WITHOUT_RLS",
                               f"{name} carries company_code but {state} and is not a listed "
                               f"grant/catalogue table"))
    return out


Q_INSECURE_VIEWS = """
SELECT n.nspname, c.relname
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind = 'v' AND n.nspname IN (__SCHEMAS__)
  AND NOT coalesce((SELECT option_value::boolean
                      FROM pg_options_to_table(c.reloptions)
                     WHERE option_name = 'security_invoker'), false)
  AND EXISTS (SELECT 1
                FROM aclexplode(coalesce(c.relacl, acldefault('r', c.relowner))) a
                JOIN pg_roles r ON r.oid = a.grantee
               WHERE r.rolname = ANY(%(app_roles)s) AND a.privilege_type = 'SELECT')
"""

Q_EXPOSED_MATVIEWS = """
SELECT schema_name, matview_name, granted_to FROM sap_config.v_matview_exposure
"""

Q_PARTITIONS_WITH_DIRECT_GRANTS = """
SELECT n.nspname, c.relname, r.rolname
FROM pg_inherits i
JOIN pg_class c      ON c.oid = i.inhrelid
JOIN pg_namespace n  ON n.oid = c.relnamespace
CROSS JOIN LATERAL aclexplode(coalesce(c.relacl, acldefault('r', c.relowner))) a
JOIN pg_roles r      ON r.oid = a.grantee
WHERE n.nspname IN (__SCHEMAS__)
  AND r.rolname = ANY(%(app_roles)s)
  AND a.privilege_type = 'SELECT'
"""

Q_OWNED_BY_RUNTIME = """
SELECT n.nspname, c.relname, pg_get_userbyid(c.relowner)
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname IN (__SCHEMAS__) AND c.relkind IN ('r','p','v','m')
  AND pg_get_userbyid(c.relowner) = ANY(%(app_roles)s)
"""

Q_CHECKSUMS = """
SELECT revision, filename, sha256 FROM sap_config.migration_checksum ORDER BY revision
"""

Q_MIGRATION_METADATA_GRANTS = """
SELECT grantee, table_name, privilege_type
FROM information_schema.role_table_grants
WHERE table_schema = 'sap_config'
  AND table_name IN ('migration_checksum', 'alembic_version')
  AND grantee = ANY(%(app_roles)s)
"""

Q_SECURITY_DEFINER = """
SELECT n.nspname, p.proname, pg_get_userbyid(p.proowner)
FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
WHERE n.nspname IN (__SCHEMAS__) AND p.prosecdef
"""


# Substitute the schema inventory into the five queries that need it.
# Done once at import, so no caller can forget: a query still holding the
# placeholder would be a syntax error at the database, not a silent pass.
Q_SCHEMAS = Q_SCHEMAS.replace("__SCHEMAS__", _SCHEMA_LITERALS)
Q_INSECURE_VIEWS = Q_INSECURE_VIEWS.replace("__SCHEMAS__", _SCHEMA_LITERALS)
Q_PARTITIONS_WITH_DIRECT_GRANTS = Q_PARTITIONS_WITH_DIRECT_GRANTS.replace(
    "__SCHEMAS__", _SCHEMA_LITERALS
)
Q_OWNED_BY_RUNTIME = Q_OWNED_BY_RUNTIME.replace("__SCHEMAS__", _SCHEMA_LITERALS)
Q_SECURITY_DEFINER = Q_SECURITY_DEFINER.replace("__SCHEMAS__", _SCHEMA_LITERALS)

assert "__SCHEMAS__" not in (
    Q_SCHEMAS + Q_INSECURE_VIEWS + Q_PARTITIONS_WITH_DIRECT_GRANTS
    + Q_OWNED_BY_RUNTIME + Q_SECURITY_DEFINER
), "a security query still carries the unsubstituted placeholder"


def verify_baseline(rows: dict[str, list[tuple]]) -> VerificationResult:
    """Compare observed database state against the expected baseline.

    `rows` maps a query key to its result rows, so this function stays
    pure and unit-testable without a live database.
    """
    res = VerificationResult()

    # --- schemas and ownership ---
    observed = {r[0]: r[1] for r in rows.get("schemas", [])}
    for s in EXPECTED_SCHEMAS:
        if s not in observed:
            res.add(Severity.ERROR, "MISSING_SCHEMA", f"schema {s} does not exist")
        elif observed[s] != SCHEMA_OWNER:
            res.add(Severity.ERROR, "WRONG_SCHEMA_OWNER",
                    f"schema {s} owned by {observed[s]!r}, expected {SCHEMA_OWNER!r}")
    for s in observed:
        if s not in EXPECTED_SCHEMAS:
            res.add(Severity.WARNING, "UNEXPECTED_SCHEMA",
                    f"schema {s} is not in the approved baseline")

    # --- roles ---
    role_rows = {r[0]: r for r in rows.get("roles", [])}
    for role in EXPECTED_ROLES:
        if role not in role_rows:
            res.add(Severity.ERROR, "MISSING_ROLE",
                    f"role {role} missing - run db/bootstrap/00_roles.sql")
            continue
        _, can_login, is_super, bypass, inherit = role_rows[role]
        if can_login:
            res.add(Severity.ERROR, "ROLE_CAN_LOGIN", f"group role {role} has LOGIN")
        if is_super:
            res.add(Severity.ERROR, "ROLE_IS_SUPERUSER", f"role {role} is SUPERUSER")
        if bypass:
            res.add(Severity.ERROR, "ROLE_BYPASSES_RLS", f"role {role} has BYPASSRLS")
        if inherit:
            res.add(Severity.ERROR, "ROLE_INHERITS",
                    f"group role {role} has INHERIT; membership could chain")

    # --- functions ---
    fns = {r[0] for r in rows.get("functions", [])}
    for f in EXPECTED_FUNCTIONS:
        if f not in fns:
            res.add(Severity.ERROR, "MISSING_FUNCTION", f"sap_config.{f} missing")

    # --- security invariants ---
    for r in rows.get("unprotected_facts", []):
        res.add(Severity.ERROR, "FACT_WITHOUT_RLS",
                f"{r[0]}.{r[1]} has bukrs but rls={r[2]} forced={r[3]} policies={r[4]}")
    res.findings.extend(classify_tables(rows.get("table_inventory", [])))
    for r in rows.get("insecure_views", []):
        res.add(Severity.ERROR, "VIEW_WITHOUT_SECURITY_INVOKER",
                f"{r[0]}.{r[1]} is readable by an app role without security_invoker")
    for r in rows.get("exposed_matviews", []):
        res.add(Severity.ERROR, "MATVIEW_EXPOSED",
                f"{r[0]}.{r[1]} granted to {r[2]} - matviews cannot enforce RLS (R-53)")
    for r in rows.get("partition_grants", []):
        res.add(Severity.ERROR, "PARTITION_DIRECT_GRANT",
                f"{r[0]}.{r[1]} granted directly to {r[2]} - reopens R-52")
    for r in rows.get("runtime_owned", []):
        res.add(Severity.ERROR, "RUNTIME_ROLE_OWNS_OBJECT",
                f"{r[0]}.{r[1]} owned by runtime role {r[2]}")
    # --- migration immutability (docs/migration-immutability-policy.md) ---
    for rev, fn, recorded, actual in rows.get("checksum_mismatches", []):
        res.add(Severity.ERROR, "MIGRATION_AMENDED",
                f"revision {rev} ({fn}) was applied with sha256 {recorded[:12]}... "
                f"but the file now hashes to {actual[:12]}... - an applied "
                f"revision has been edited")
    for rev, fn in rows.get("checksum_missing_file", []):
        res.add(Severity.ERROR, "MIGRATION_FILE_MISSING",
                f"revision {rev} ({fn}) was applied here but its file is absent")

    for r in rows.get("migration_metadata_grants", []):
        res.add(Severity.ERROR, "MIGRATION_METADATA_EXPOSED",
                f"runtime role {r[0]} has {r[2]} on sap_config.{r[1]} - "
                f"the integrity record must not be writable by the runtime")

    for r in rows.get("security_definer", []):
        res.add(Severity.WARNING, "SECURITY_DEFINER_FUNCTION",
                f"{r[0]}.{r[1]} is SECURITY DEFINER (owner {r[2]}) - justify explicitly")

    return res
