"""PostgreSQL-backed Mem0 history & message manager (replaces SQLiteManager)."""

from __future__ import annotations

import logging
import threading
import uuid
from datetime import UTC, datetime
from typing import Any

import psycopg
from psycopg.rows import tuple_row

logger = logging.getLogger(__name__)

HISTORY_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS public.mem0_history (
    id          TEXT PRIMARY KEY,
    memory_id   TEXT,
    old_memory  TEXT,
    new_memory  TEXT,
    event       TEXT,
    created_at  TIMESTAMPTZ,
    updated_at  TIMESTAMPTZ,
    is_deleted  INTEGER DEFAULT 0,
    actor_id    TEXT,
    role        TEXT
)
"""

HISTORY_INDEX_DDL = """
CREATE INDEX IF NOT EXISTS ix_mem0_history_memory_id
ON public.mem0_history (memory_id)
"""

MESSAGES_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS public.mem0_messages (
    id            TEXT PRIMARY KEY,
    session_scope TEXT,
    role          TEXT,
    content       TEXT,
    name          TEXT,
    created_at    TIMESTAMPTZ
)
"""

MESSAGES_INDEX_DDL = """
CREATE INDEX IF NOT EXISTS ix_mem0_messages_scope_created
ON public.mem0_messages (session_scope, created_at DESC)
"""


def _now_iso() -> str:
    return datetime.now(tz=UTC).isoformat()


class PostgresHistoryManager:
    """Drop-in replacement for mem0's SQLiteManager backed by Supabase / Docker Postgres.

    Uses psycopg v3 with prepare_threshold=0 so it works identically against Supabase
    poolers and local pgvector/pgvector:pg17 without creating any SQLite file on disk.
    """

    def __init__(self, conninfo: str) -> None:
        self.conninfo = conninfo
        self._lock = threading.Lock()
        self.connection: psycopg.Connection[Any] | None = None
        self._ensure_tables()

    def _connect(self) -> psycopg.Connection[Any]:
        return psycopg.connect(
            self.conninfo,
            autocommit=True,
            prepare_threshold=0,
            row_factory=tuple_row,
        )

    def _ensure_conn(self) -> psycopg.Connection[Any]:
        if self.connection is None or self.connection.closed:
            self.connection = self._connect()
        return self.connection

    def _ensure_tables(self) -> None:
        with self._lock:
            conn = self._ensure_conn()
            with conn.cursor() as cur:
                cur.execute(HISTORY_TABLE_DDL)
                cur.execute(HISTORY_INDEX_DDL)
                cur.execute(MESSAGES_TABLE_DDL)
                cur.execute(MESSAGES_INDEX_DDL)

    def add_history(
        self,
        memory_id: str,
        old_memory: str | None,
        new_memory: str | None,
        event: str,
        *,
        created_at: str | None = None,
        updated_at: str | None = None,
        is_deleted: int = 0,
        actor_id: str | None = None,
        role: str | None = None,
    ) -> None:
        now = _now_iso()
        with self._lock:
            conn = self._ensure_conn()
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO public.mem0_history (
                        id, memory_id, old_memory, new_memory, event,
                        created_at, updated_at, is_deleted, actor_id, role
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        str(uuid.uuid4()),
                        memory_id,
                        old_memory,
                        new_memory,
                        event,
                        created_at or now,
                        updated_at or now,
                        int(bool(is_deleted)),
                        actor_id,
                        role,
                    ),
                )

    def batch_add_history(self, records: list[dict[str, Any]]) -> None:
        if not records:
            return
        now = _now_iso()
        rows = [
            (
                str(uuid.uuid4()),
                rec["memory_id"],
                rec.get("old_memory"),
                rec.get("new_memory"),
                rec["event"],
                rec.get("created_at") or now,
                rec.get("updated_at") or now,
                int(bool(rec.get("is_deleted", 0))),
                rec.get("actor_id"),
                rec.get("role"),
            )
            for rec in records
        ]
        with self._lock:
            conn = self._ensure_conn()
            with conn.cursor() as cur:
                cur.executemany(
                    """
                    INSERT INTO public.mem0_history (
                        id, memory_id, old_memory, new_memory, event,
                        created_at, updated_at, is_deleted, actor_id, role
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    rows,
                )

    def get_history(self, memory_id: str) -> list[dict[str, Any]]:
        with self._lock:
            conn = self._ensure_conn()
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, memory_id, old_memory, new_memory, event,
                           created_at, updated_at, is_deleted, actor_id, role
                    FROM public.mem0_history
                    WHERE memory_id = %s
                    ORDER BY created_at ASC, updated_at ASC
                    """,
                    (memory_id,),
                )
                rows = cur.fetchall()

        return [
            {
                "id": r[0],
                "memory_id": r[1],
                "old_memory": r[2],
                "new_memory": r[3],
                "event": r[4],
                "created_at": r[5].isoformat() if hasattr(r[5], "isoformat") else r[5],
                "updated_at": r[6].isoformat() if hasattr(r[6], "isoformat") else r[6],
                "is_deleted": bool(r[7]),
                "actor_id": r[8],
                "role": r[9],
            }
            for r in rows
        ]

    def save_messages(self, messages: list[dict[str, Any]], session_scope: str) -> None:
        if not messages:
            return
        now = _now_iso()
        with self._lock:
            conn = self._ensure_conn()
            with conn.cursor() as cur:
                cur.executemany(
                    """
                    INSERT INTO public.mem0_messages (
                        id, session_scope, role, content, name, created_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    [
                        (
                            str(uuid.uuid4()),
                            session_scope,
                            msg.get("role"),
                            msg.get("content"),
                            msg.get("name"),
                            now,
                        )
                        for msg in messages
                    ],
                )
                # Keep only the most recent 10 messages per session scope.
                cur.execute(
                    """
                    DELETE FROM public.mem0_messages
                    WHERE session_scope = %s AND id NOT IN (
                        SELECT id FROM public.mem0_messages
                        WHERE session_scope = %s
                        ORDER BY created_at DESC
                        LIMIT 10
                    )
                    """,
                    (session_scope, session_scope),
                )

    def get_last_messages(self, session_scope: str, limit: int = 10) -> list[dict[str, Any]]:
        with self._lock:
            conn = self._ensure_conn()
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT role, content, name, created_at FROM (
                        SELECT role, content, name, created_at
                        FROM public.mem0_messages
                        WHERE session_scope = %s
                        ORDER BY created_at DESC
                        LIMIT %s
                    ) AS recent
                    ORDER BY created_at ASC
                    """,
                    (session_scope, limit),
                )
                rows = cur.fetchall()

        return [
            {
                "role": r[0],
                "content": r[1],
                "name": r[2],
                "created_at": r[3].isoformat() if hasattr(r[3], "isoformat") else r[3],
            }
            for r in rows
        ]

    def reset(self) -> None:
        with self._lock:
            conn = self._ensure_conn()
            with conn.cursor() as cur:
                cur.execute("DELETE FROM public.mem0_history")
                cur.execute("DELETE FROM public.mem0_messages")

    def close(self) -> None:
        with self._lock:
            if self.connection is not None and not self.connection.closed:
                self.connection.close()
            self.connection = None
