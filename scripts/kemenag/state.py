"""Sync state and heartbeat writes against ``qalbu_sync_state``."""

import asyncpg

SYNC_ID = "kemenag"


async def record_heartbeat(pool: asyncpg.Pool) -> None:
    """Touch the DB with a real write so a free Supabase project stays active."""
    await pool.execute(
        """
        insert into public.qalbu_sync_state (id, last_heartbeat_at)
        values ($1, now())
        on conflict (id) do update set last_heartbeat_at = now()
        """,
        SYNC_ID,
    )


async def record_sync(
    pool: asyncpg.Pool,
    *,
    checked: int,
    updated: int,
    manifest_version: str | None,
    error: str | None,
) -> None:
    """Record one sync attempt; ``error=None`` also marks a success."""
    await pool.execute(
        """
        insert into public.qalbu_sync_state
          (id, last_attempt_at, last_success_at, checked_count, updated_count,
           manifest_version, error)
        values ($1, now(), case when $5::text is null then now() end,
                $2, $3, $4, $5)
        on conflict (id) do update set
          last_attempt_at = now(),
          last_success_at = case
            when $5::text is null then now()
            else qalbu_sync_state.last_success_at
          end,
          checked_count = $2,
          updated_count = $3,
          manifest_version = $4,
          error = $5
        """,
        SYNC_ID,
        checked,
        updated,
        manifest_version,
        error,
    )
