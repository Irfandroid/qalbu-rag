-- Optional second keep-alive layer: pg_cron writes a heartbeat inside Postgres.
-- GitHub Actions is the primary scheduler; pg_cron only helps while the DB is up.
-- Run this after 20261203120000_qalbu_sync_state.sql.

create extension if not exists pg_cron;

select cron.schedule(
  'qalbu-heartbeat',
  '5 3 * * *',
  $$insert into public.qalbu_sync_state (id, last_heartbeat_at)
    values ('kemenag', now())
    on conflict (id) do update set last_heartbeat_at = now();$$
);
