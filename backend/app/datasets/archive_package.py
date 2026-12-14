"""Declarations for verified, versioned archive packages."""
from dataclasses import dataclass


@dataclass(frozen=True)
class PackageTable:
    table: str
    path: str
    rows: int
    sha256: str


@dataclass(frozen=True)
class ArchivePackage:
    t_code: str
    dataset_id: str
    company_code: str
    source_system: str
    schema: str
    mapping_version: str
    title: str
    module: str
    tables: tuple[PackageTable, ...]
