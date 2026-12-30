-- Arabic originals for HadeethEnc translation rows (display side-by-side).
alter table public.islamhouse_hadiths
  add column if not exists ar_hadeeth text,
  add column if not exists ar_explanation text,
  add column if not exists ar_hints jsonb not null default '[]'::jsonb;
