"""Store sessions in PostgreSQL using a digest of the browser's bearer token."""
from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any

from .sessions import Session


def _token_digest(session_id: str) -> str:
    return hashlib.sha256(session_id.encode("utf-8")).hexdigest()


class PostgresSessionStore:
    """Reuse the existing session table without exposing usable login cookies."""

    def __init__(self, pool: Any) -> None:
        self._pool = pool

    def get(self, session_id: str) -> Session | None:
        with self._pool.connection() as conn:
            row = conn.execute(
                """
                SELECT user_id::text, created_at, last_seen_at, expires_at, ip_hash, user_agent_hash
                  FROM sap_auth.user_session
                 WHERE session_id = %s AND revoked_at IS NULL
                """,
                (_token_digest(session_id),),
            ).fetchone()
        if row is None:
            return None
        return Session(session_id, *row)

    def put(self, session: Session) -> None:
        with self._pool.connection() as conn:
            conn.execute(
                "DELETE FROM sap_auth.user_session WHERE expires_at <= %s",
                (session.created_at,),
            )
            conn.execute(
                """
                INSERT INTO sap_auth.user_session
                    (session_id, user_id, created_at, last_seen_at, expires_at, ip_hash, user_agent_hash)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    _token_digest(session.session_id), session.user_id, session.created_at,
                    session.last_seen_at, session.expires_at, session.ip_hash, session.user_agent_hash,
                ),
            )

    def record_activity(self, session_id: str, now: datetime) -> datetime | None:
        # An update cannot recreate a session deleted by a concurrent logout
        # or password reset, and out-of-order requests cannot move the clock back.
        with self._pool.connection() as conn:
            row = conn.execute(
                """
                UPDATE sap_auth.user_session
                   SET last_seen_at = GREATEST(last_seen_at, %s)
                 WHERE session_id = %s AND revoked_at IS NULL
                RETURNING last_seen_at
                """,
                (now, _token_digest(session_id)),
            ).fetchone()
        return row[0] if row is not None else None

    def delete(self, session_id: str) -> bool:
        with self._pool.connection() as conn:
            return conn.execute(
                "DELETE FROM sap_auth.user_session WHERE session_id = %s AND revoked_at IS NULL",
                (_token_digest(session_id),),
            ).rowcount > 0

    def delete_for_user(self, user_id: str) -> int:
        with self._pool.connection() as conn:
            return conn.execute(
                "DELETE FROM sap_auth.user_session WHERE user_id = %s AND revoked_at IS NULL",
                (user_id,),
            ).rowcount
