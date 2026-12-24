"""Repeatable setup for pgvector, LangGraph PostgresSaver, Mem0 table, and Supabase RLS.

Run from backend/:
    uv run python -m scripts.setup_agent_db

Works identically on local Docker (pgvector/pgvector:pg17) and Supabase Postgres
(session pooler connection string). Safe to re-run at any time.
"""

from __future__ import annotations

import asyncio
import sys
from typing import Any

import psycopg
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg import sql
from psycopg_pool import AsyncConnectionPool

from app.agent.mem0_pg_history import (
    HISTORY_INDEX_DDL,
    HISTORY_TABLE_DDL,
    MESSAGES_INDEX_DDL,
    MESSAGES_TABLE_DDL,
)
from app.core.config import settings


def _mem0_ddl_statements(collection_name: str, dims: int) -> list[sql.Composed]:
    col = sql.Identifier(collection_name)
    hnsw_idx = sql.Identifier(f"{collection_name}_hnsw_idx")
    gin_idx = sql.Identifier(f"{collection_name}_text_lemmatized_idx")
    return [
        sql.SQL(
            """
            CREATE TABLE IF NOT EXISTS public.{table} (
                id UUID PRIMARY KEY,
                vector vector({dims}),
                payload JSONB
            )
            """
        ).format(table=col, dims=sql.Literal(dims)),
        sql.SQL(
            """
            CREATE INDEX IF NOT EXISTS {idx} ON public.{table}
            USING hnsw (vector vector_cosine_ops)
            """
        ).format(idx=hnsw_idx, table=col),
        sql.SQL(
            """
            CREATE INDEX IF NOT EXISTS {idx} ON public.{table}
            USING gin (to_tsvector('simple', payload->>'text_lemmatized'))
            """
        ).format(idx=gin_idx, table=col),
    ]


async def enable_rls_on_public_tables(conn: psycopg.AsyncConnection[Any]) -> list[str]:
    """Enable Row Level Security on every BASE TABLE in public (incl. library-created tables)."""
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT tablename
            FROM pg_tables
            WHERE schemaname = 'public'
            ORDER BY tablename
            """
        )
        rows = await cur.fetchall()
        enabled: list[str] = []
        for (table_name,) in rows:
            stmt = sql.SQL("ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY").format(
                table=sql.Identifier(table_name)
            )
            await cur.execute(stmt)
            enabled.append(table_name)
        return enabled


async def setup_agent_database(
    *,
    conninfo: str | None = None,
    collection_name: str | None = None,
    embedding_dims: int | None = None,
) -> dict[str, Any]:
    """Idempotently initialize vector extension, LangGraph checkpoints, Mem0 table, and RLS."""
    dsn = conninfo or settings.agent_database_url
    col_name = collection_name or settings.mem0_collection_name
    dims = embedding_dims or settings.mem0_embedding_dims

    pool: AsyncConnectionPool[Any] = AsyncConnectionPool(
        conninfo=dsn,
        min_size=1,
        max_size=2,
        kwargs={"autocommit": True, "prepare_threshold": 0},
        open=False,
    )
    await pool.open()
    try:
        async with pool.connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute("CREATE EXTENSION IF NOT EXISTS vector")

        # 1. Create LangGraph PostgresSaver checkpoint tables.
        saver = AsyncPostgresSaver(pool)
        await saver.setup()

        # 2. Ensure Mem0 pgvector collection table, indexes, and Postgres history tables exist.
        async with pool.connection() as conn:
            async with conn.cursor() as cur:
                for stmt in _mem0_ddl_statements(col_name, dims):
                    await cur.execute(stmt)
                for raw_ddl in (
                    HISTORY_TABLE_DDL,
                    HISTORY_INDEX_DDL,
                    MESSAGES_TABLE_DDL,
                    MESSAGES_INDEX_DDL,
                ):
                    await cur.execute(raw_ddl)

            # 3. Enable RLS on EVERY table in public (app + LangGraph + Mem0).
            rls_tables = await enable_rls_on_public_tables(conn)

        return {
            "collection_name": col_name,
            "embedding_dims": dims,
            "rls_enabled_tables": rls_tables,
        }
    finally:
        await pool.close()


def main() -> int:
    summary = asyncio.run(setup_agent_database())
    print(f"vector extension ready; Mem0 table: {summary['collection_name']} "
          f"({summary['embedding_dims']} dims)")
    print(f"RLS enabled on {len(summary['rls_enabled_tables'])} public tables: "
          f"{', '.join(summary['rls_enabled_tables'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
