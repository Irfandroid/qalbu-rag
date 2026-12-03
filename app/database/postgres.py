"""PostgreSQL (pgvector) connection pool for local or Supabase databases."""

import asyncio
import json
import ssl
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import asyncpg

from app.core.config import Settings

_pool: asyncpg.Pool | None = None
_pool_lock = asyncio.Lock()

# Supabase signs database certificates with its own root CA.
SUPABASE_CA_PATH = Path(__file__).resolve().parents[2] / "certs" / "prod-ca-2021.crt"
# Supabase transaction pooler (port 6543) cannot reuse prepared statements.
TRANSACTION_POOLER_PORT = 6543


def _without_sslmode(dsn: str) -> str:
    parts = urlsplit(dsn)
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if key != "sslmode"
    ]
    return urlunsplit(parts._replace(query=urlencode(query)))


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
    if settings.requires_database_ssl:
        # asyncpg's sslmode=verify-full looks for ~/.postgresql/root.crt; pass
        # the trust store explicitly, including Supabase's private root CA.
        dsn = _without_sslmode(dsn)
        context = ssl.create_default_context()
        if SUPABASE_CA_PATH.exists():
            context.load_verify_locations(cafile=str(SUPABASE_CA_PATH))
        options["ssl"] = context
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
