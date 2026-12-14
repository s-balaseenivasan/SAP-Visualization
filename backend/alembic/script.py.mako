"""${message}

Revision ID: ${up_revision}
Revises: ${down_revision | comma,n}
Created: ${create_date}

Reversibility: REVERSIBLE | FORWARD-FIX-ONLY | IRREVERSIBLE
Large-table impact: none | lock:<level> duration:<est> wal:<est>
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision: str = ${repr(up_revision)}
down_revision: str | None = ${repr(down_revision)}
branch_labels = None
depends_on = None


def upgrade() -> None:
    raise NotImplementedError


def downgrade() -> None:
    raise NotImplementedError
