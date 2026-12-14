-- ==========================================================================
-- V002 - SUPERSEDED BY ALEMBIC (Wave A1, 2026-12-05)
--
-- This file no longer defines anything. Alembic is the authoritative
-- schema migration mechanism; this file's former contents are owned by
--
--     backend/alembic/versions/0002_rls_scope_helpers_policy_template_role_g.py
--
-- WHY IT WAS EMPTIED
--
-- The project carried two migration systems writing the SAME objects.
-- Measured 2026-12-05 by extracting every CREATE/GRANT/REVOKE target from
-- both sets: 16 duplicate object definitions and 17 shared privilege
-- targets. This file alone duplicated four functions
-- (current_company_codes, current_source_systems, apply_role_guards,
-- apply_fact_rls), one policy (p_company_source) and one view
-- (v_rls_coverage).
--
-- `CREATE OR REPLACE` has no conflict detection, so whichever system ran
-- last silently won. R-52 reopened for sap_worker through exactly this
-- path: the legacy copy of revoke_partition_access (in V003) omitted
-- sap_worker, and every provisioning-test run overwrote the corrected
-- Alembic definition with a security control that returned the partition
-- count while revoking nothing.
--
-- The original content is PRESERVED, not deleted, at
-- db/migrations/superseded/V002__rls_and_guards.sql - it is the record of
-- how the database was first built, and the owner instruction forbids
-- deleting historical SQL.
--
-- TO PROVISION A DATABASE
--
--     python -m alembic upgrade head
--
-- Roles are the ONLY legitimate cluster-level prerequisite, and they are
-- created by V001. Roles are cluster-wide rather than per-database, so
-- Alembic cannot create them from inside the database it is migrating.
-- ==========================================================================

DO $superseded$
BEGIN
    RAISE EXCEPTION
        'WAVE_A1_LEGACY_MIGRATION_REFUSED: V002 is superseded by Alembic '
        'revision 0002. Run "python -m alembic upgrade head" instead. The '
        'original SQL is preserved under db/migrations/superseded/ for '
        'reference only.';
END
$superseded$;
