-- Embedding/search support for HadeethEnc cache.
alter table public.islamhouse_hadiths
  add column if not exists embedding vector(768),
  add column if not exists embedding_provider text,
  add column if not exists embedding_model text,
  add column if not exists embedding_fingerprint text;

create index if not exists islamhouse_hadiths_embedding_hnsw_idx
  on public.islamhouse_hadiths using hnsw (embedding vector_cosine_ops)
  with (m = 16, ef_construction = 64);

create or replace function public.match_islamhouse_hadiths(
  query_embedding vector(768),
  match_count integer,
  language_filter text default 'id'
)
returns table(
  id text,
  hadith_id text,
  title text,
  hadeeth text,
  explanation text,
  grade text,
  attribution text,
  source_url text,
  score float
)
language sql stable
as $$
  select h.id, h.hadith_id, h.title, h.hadeeth, h.explanation, h.grade,
         h.attribution, h.source_url,
         (1 - (h.embedding <=> query_embedding))::float as score
  from public.islamhouse_hadiths h
  where h.language = language_filter and h.embedding is not null
  order by h.embedding <=> query_embedding
  limit match_count;
$$;

grant execute on function public.match_islamhouse_hadiths(vector, integer, text)
  to service_role;
