"""Write a real SQL heartbeat so a free Supabase project stays active."""

import asyncio

import asyncpg

from app.core.config import get_settings
from app.database.postgres import close_pool, get_pool
from scripts.kemenag.state import record_heartbeat


async def main() -> None:
    settings = get_settings()
    if not settings.database_dsn:
        raise RuntimeError("DATABASE_URL atau SUPABASE_DB_URL wajib dikonfigurasi")
    pool = await get_pool(settings)
    try:
        try:
            await record_heartbeat(pool)
            print("Supabase heartbeat written")
        except asyncpg.UndefinedTableError:
            # Still a real query; run the sync-state migration to enable the write.
            await pool.execute("select 1")
            print("qalbu_sync_state missing; SELECT 1 fallback used")
    finally:
        await close_pool()


if __name__ == "__main__":
    asyncio.run(main())
