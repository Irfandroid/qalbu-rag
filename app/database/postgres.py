"""PostgreSQL (pgvector) connection pool for local or Supabase databases."""

import asyncio
import json
from urllib.parse import urlsplit

import asyncpg

from app.core.config import Settings

_pool: asyncpg.Pool | None = None
_pool_lock = asyncio.Lock()

# Supabase transaction pooler (port 6543) cannot reuse prepared statements.
TRANSACTION_POOLER_PORT = 6543


async def _init_connection(connection: asyncpg.Connection) -> None:
    # asyncpg returns json/jsonb as text unless a codec is registered.
    for type_name in ("json", "jsonb"):
        await connection.set_type_codec(
            type_name,
            encoder=json.dumps,
            decoder=json.loads,
            schema="pg_catalog",
        )


def connection_options(settings: Settings) -> tuple[str, dict[str, object]]:
    """Return the DSN plus asyncpg options for the configured database."""
    dsn = settings.database_dsn
    if not dsn:
        raise RuntimeError("DATABASE_URL or SUPABASE_DB_URL is not configured")
    options: dict[str, object] = {}
    if settings.requires_database_ssl and "sslmode=" not in dsn:
        dsn += ("&" if "?" in dsn else "?") + "sslmode=verify-full"
    if urlsplit(dsn).port == TRANSACTION_POOLER_PORT:
        options["statement_cache_size"] = 0
    return dsn, options


async def get_pool(settings: Settings) -> asyncpg.Pool:
    global _pool
    if _pool is not None:
        return _pool
    async with _pool_lock:
        if _pool is None:
            dsn, options = connection_options(settings)
            _pool = await asyncpg.create_pool(
                dsn=dsn,
                min_size=1,
                max_size=5,
                timeout=10,
                command_timeout=settings.request_timeout_seconds,
                init=_init_connection,
                **options,
            )
    return _pool


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None
