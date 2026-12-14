"""Read-only inventory and integrity verification of the source archive.

Owner instruction 2026-12-05 Phase B. The archive is the one asset that
cannot be regenerated, so everything here is strictly read-only: the
modules open files for reading, never for writing, and the inventory
itself is stored OUTSIDE the source directories.
"""
