"""Local authentication and authorisation (B2).

Pure domain logic: no FastAPI, no database driver. Stores sit behind small
Protocols so the HTTP layer and the tests can inject their own.

Authorisation here is FAIL-CLOSED throughout: an empty grant tuple means
access to NOTHING, never "all". See `authorization.py`.
"""
from __future__ import annotations
