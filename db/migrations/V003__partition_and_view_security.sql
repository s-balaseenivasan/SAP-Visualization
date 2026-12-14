-- ==========================================================================
-- V003 - SUPERSEDED BY ALEMBIC (Wave A1, 2026-12-05)
--
-- This file no longer defines anything. Alembic is the authoritative
-- schema migration mechanism; this file's former contents are owned by
--
--     backend/alembic/versions/0003_partition_view_matview_rls_bypass_preven.py
--     backend/alembic/versions/0012_reassert_revoke_partition_access.py
--
-- WHY IT WAS EMPTIED - THIS IS THE FILE THAT CAUSED R-52 TO REOPEN
--
-- This file defined sap_config.revoke_partition_access revoking from
-- `sap_app, sap_reporting` ONLY. The Alembic copy correctly revoked from
-- `sap_app, sap_reporting, sap_worker`.
--
-- tests/integration/test_provisioning.py applied this file directly on
-- every run, outside the migration checksum system and invisible to
-- `migrate_cli verify`. So the corrected Alembic definition was silently
-- replaced by this one, and the R-52 control - "application roles must
-- reach fact data through the partitioned parent, never a child partition
-- directly" - stopped working for the worker role.
--
-- It failed silently in the worst possible way: the function looped over
-- the partitions, returned the partition count, and revoked nothing. A
-- control that reports success without acting is worse than an absent
-- one, because it stops anyone from looking.
--
-- Measured 2026-12-05: with the correct definition the control takes a
-- worker's 4 direct partition grants to 0. With this file's definition it
-- returned 1 and left all 4 in place.
--
-- This file also duplicated apply_fact_rls_recursive,
-- enforce_view_security_invoker, revoke_matview_exposure,
-- v_matview_exposure and v_security_posture.
--
-- The original content is PRESERVED, not deleted, at
-- db/migrations/superseded/V003__partition_and_view_security.sql.
--
-- TO PROVISION A DATABASE
--
--     python -m alembic upgrade head
-- ==========================================================================

DO $superseded$
BEGIN
    RAISE EXCEPTION
        'WAVE_A1_LEGACY_MIGRATION_REFUSED: V003 is superseded by Alembic '
        'revisions 0003 and 0012. Run "python -m alembic upgrade head" '
        'instead. This file previously defined revoke_partition_access '
        'WITHOUT sap_worker and reopened R-52; the original SQL is '
        'preserved under db/migrations/superseded/ for reference only.';
END
$superseded$;
