"""Global Business Column Registry: discovery, matching, validation.

One logical registry (docs/architecture/global-business-column-registry.md)
across four physical tables. This package PROPOSES mappings; it cannot
approve them - approval is a privileged operation enforced by database
grants and a lifecycle trigger in migration 0009.
"""
from __future__ import annotations

__all__ = ["discovery", "matching", "validation"]
