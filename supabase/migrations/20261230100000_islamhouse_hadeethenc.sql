-- HadeethEnc source cache. Texts are synced from the API and never committed
-- as repository data files. Attribution: Sumber: HadeethEnc.com.
create table if not exists public.islamhouse_hadiths (
  id text primary key,
  language text not null,
  hadith_id text not null,
  title text,
  hadeeth text,
  explanation text,
  grade text,
  attribution text,
  hints jsonb not null default '[]'::jsonb,
  categories jsonb not null default '[]'::jsonb,
  source_url text,
  source text not null default 'HadeethEnc.com',
  metadata jsonb not null default '{}'::jsonb,
  fetched_at timestamptz not null default now(),
  unique (language, hadith_id)
);

alter table public.islamhouse_hadiths enable row level security;
revoke all on table public.islamhouse_hadiths from anon, authenticated, public;
grant select, insert, update, delete on table public.islamhouse_hadiths to service_role;
