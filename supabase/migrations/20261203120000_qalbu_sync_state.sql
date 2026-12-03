-- Sync state and heartbeat for the scheduled Kemenag -> Supabase sync.
-- The daily write is real SQL activity, which is what Supabase's free-plan
-- inactivity check looks for.

create table if not exists public.qalbu_sync_state (
  id text primary key,
  last_heartbeat_at timestamptz,
  last_attempt_at timestamptz,
  last_success_at timestamptz,
  checked_count integer not null default 0,
  updated_count integer not null default 0,
  manifest_version text,
  error text
);

alter table public.qalbu_sync_state enable row level security;

revoke all on table public.qalbu_sync_state from anon, authenticated, public;
grant select, insert, update, delete on table public.qalbu_sync_state to service_role;

drop policy if exists "Qalbu backend manages sync state" on public.qalbu_sync_state;
create policy "Qalbu backend manages sync state"
  on public.qalbu_sync_state for all to service_role
  using (true) with check (true);
