-- Qalbu Quran corpus on Supabase (PostgreSQL + pgvector).
-- Idempotent: safe for a fresh project and for the older Qalbu Supabase schema.

create extension if not exists vector;

create table if not exists public.quran_documents (
  id text primary key,
  surah_number smallint not null check (surah_number between 1 and 114),
  surah_name text not null,
  ayah_start smallint not null check (ayah_start > 0),
  ayah_end smallint not null check (ayah_end >= ayah_start),
  arabic_text text,
  translation text,
  tafsir text,
  themes jsonb not null default '[]'::jsonb,
  source jsonb not null,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.quran_chunks (
  id text primary key,
  parent_id text not null
    references public.quran_documents(id) on delete cascade,
  chunk_type text not null
    check (chunk_type in ('arabic', 'translation', 'tafsir', 'themes')),
  content text not null check (length(trim(content)) > 0),
  embedding vector(768) not null,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

alter table public.quran_documents
  add column if not exists corpus text not null default 'qalbu-kemenag-v1'
    check (length(trim(corpus)) > 0);
alter table public.quran_documents
  add column if not exists created_at timestamptz not null default now();
alter table public.quran_documents
  add column if not exists updated_at timestamptz not null default now();

alter table public.quran_chunks
  add column if not exists corpus text not null default 'qalbu-kemenag-v1'
    check (length(trim(corpus)) > 0);
alter table public.quran_chunks
  add column if not exists embedding_provider text;
alter table public.quran_chunks
  add column if not exists embedding_model text;
alter table public.quran_chunks
  add column if not exists embedding_version text;
alter table public.quran_chunks
  add column if not exists embedding_dimensions integer;
alter table public.quran_chunks
  add column if not exists embedding_fingerprint text;
alter table public.quran_chunks
  add column if not exists created_at timestamptz not null default now();

-- Older installations enforced one chunk per type; the current ingestion keeps
-- ids stable but no longer depends on that constraint.
alter table public.quran_chunks
  drop constraint if exists quran_chunks_parent_id_chunk_type_key;

drop index if exists public.quran_chunks_embedding_idx;
create index if not exists quran_chunks_embedding_hnsw_idx
  on public.quran_chunks using hnsw (embedding vector_cosine_ops)
  with (m = 16, ef_construction = 64);

create index if not exists quran_documents_corpus_idx
  on public.quran_documents (corpus, id);
create index if not exists quran_chunks_corpus_parent_idx
  on public.quran_chunks (corpus, parent_id);
create index if not exists quran_chunks_parent_id_idx
  on public.quran_chunks (parent_id);
create index if not exists quran_chunks_parent_type_idx
  on public.quran_chunks (parent_id, chunk_type);

drop function if exists public.match_quran_chunks(vector, integer);

create or replace function public.match_quran_chunks(
  query_embedding vector(768),
  match_count integer,
  corpus_filter text default 'qalbu-kemenag-v1'
)
returns table(
  child_id text,
  parent_id text,
  score float,
  chunk_type text,
  surah_number smallint,
  surah_name text,
  ayah_start smallint,
  ayah_end smallint
)
language sql
stable
set search_path = public
set hnsw.ef_search = 100
as $$
  select
    c.id,
    c.parent_id,
    1 - (c.embedding <=> query_embedding),
    c.chunk_type,
    d.surah_number,
    d.surah_name,
    d.ayah_start,
    d.ayah_end
  from public.quran_chunks c
  join public.quran_documents d on d.id = c.parent_id
  where c.corpus = corpus_filter
    and d.corpus = corpus_filter
  order by c.embedding <=> query_embedding
  limit least(greatest(match_count, 1), 100);
$$;

-- The FastAPI backend connects with the Postgres role, not the Data API.
-- Keep the corpus and RPC unreachable from anon/authenticated keys anyway.
revoke all on function public.match_quran_chunks(vector, integer, text)
  from public, anon, authenticated;
grant execute on function public.match_quran_chunks(vector, integer, text)
  to service_role;

alter table public.quran_documents enable row level security;
alter table public.quran_chunks enable row level security;

revoke all on table public.quran_documents from anon, authenticated, public;
revoke all on table public.quran_chunks from anon, authenticated, public;

grant select, insert, update, delete on table public.quran_documents to service_role;
grant select, insert, update, delete on table public.quran_chunks to service_role;

drop policy if exists "Qalbu backend manages Quran documents" on public.quran_documents;
create policy "Qalbu backend manages Quran documents"
  on public.quran_documents for all to service_role
  using (true) with check (true);

drop policy if exists "Qalbu backend manages Quran chunks" on public.quran_chunks;
create policy "Qalbu backend manages Quran chunks"
  on public.quran_chunks for all to service_role
  using (true) with check (true);
