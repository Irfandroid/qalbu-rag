-- Local PostgreSQL + pgvector schema for the Qalbu Quran corpus.
-- Mounted into the postgres container's docker-entrypoint-initdb.d, so it
-- runs once when the data volume is first created.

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
  corpus text not null default 'qalbu-kemenag-v1'
    check (length(trim(corpus)) > 0),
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
  corpus text not null default 'qalbu-kemenag-v1'
    check (length(trim(corpus)) > 0),
  embedding_provider text,
  embedding_model text,
  embedding_version text,
  embedding_dimensions integer,
  embedding_fingerprint text,
  created_at timestamptz not null default now()
);

create index if not exists quran_documents_corpus_idx
  on public.quran_documents (corpus, id);

create index if not exists quran_chunks_corpus_parent_idx
  on public.quran_chunks (corpus, parent_id);

create index if not exists quran_chunks_parent_id_idx
  on public.quran_chunks (parent_id);

create index if not exists quran_chunks_parent_type_idx
  on public.quran_chunks (parent_id, chunk_type);

create index if not exists quran_chunks_embedding_hnsw_idx
  on public.quran_chunks using hnsw (embedding vector_cosine_ops)
  with (m = 16, ef_construction = 64);

-- Lexical arm for hybrid retrieval. Must match to_tsvector('simple', content)
-- used by match_quran_chunks_hybrid exactly.
create index if not exists quran_chunks_content_fts_idx
  on public.quran_chunks using gin (to_tsvector('simple', content));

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

-- Dense + lexical fusion with Reciprocal Rank Fusion.
-- Lexical arm uses the 'simple' config (no Indonesian dictionary in stock PG),
-- so terms are OR-joined plain lexemes from the query text: plainto_tsquery ANDs
-- terms and returns zero rows for sentence-shaped Indonesian queries.
-- Tokens shorter than 3 characters are dropped to keep particles such as
-- "di"/"ke"/"ya" from matching nearly every translation, and a literal
-- Indonesian function-word stoplist is excluded because the 'simple' config
-- has no stopword list of its own. A stopword-only query yields tsq NULL.
-- score = dense 1/(rrf_k+rank) + 0.25 * lexical 1/(rrf_k+rank); cosine_score and
-- lexical_score are the raw per-arm values, NULL when a child missed that arm.
-- The lexical weight is deliberately below 1 so one literal word match cannot
-- outrank a strong semantic match in this sensitive domain.
create or replace function public.match_quran_chunks_hybrid(
  query_embedding vector(768),
  query_text text,
  match_count integer,
  corpus_filter text default 'qalbu-kemenag-v1',
  rrf_k integer default 60
)
returns table(
  child_id text,
  parent_id text,
  score double precision,
  cosine_score double precision,
  lexical_score double precision,
  chunk_type text,
  surah_number smallint,
  surah_name text,
  ayah_start smallint,
  ayah_end smallint
)
language sql
stable
security invoker
set search_path = public
set hnsw.ef_search = 100
as $$
  with params as (
    select
      greatest(rrf_k, 1) as rrf_k,
      0.25::double precision as lexical_weight,
      array[
        'ada', 'adalah', 'agar', 'agak', 'akan', 'aku', 'amat', 'anda',
        'apa', 'apabila', 'apakah', 'atau', 'bagaimana', 'bahwa', 'bahkan',
        'banyak', 'beberapa', 'begitu', 'belum', 'berapa', 'bila', 'bisa',
        'boleh', 'bukan', 'cukup', 'dalam', 'dan', 'dapat', 'dari',
        'demikian', 'dengan', 'dia', 'dimana', 'engkau', 'hal', 'hanya',
        'harus', 'hendak', 'hingga', 'ia', 'ialah', 'ini', 'ingin', 'itu',
        'jadi', 'jika', 'juga', 'kalau', 'kami', 'kamu', 'kan', 'karena',
        'kepada', 'ketika', 'kita', 'lagi', 'lain', 'lainnya', 'lalu',
        'maka', 'mana', 'masih', 'mau', 'melalui', 'mereka', 'merupakan',
        'meskipun', 'namun', 'nanti', 'nya', 'oleh', 'pada', 'paling',
        'para', 'pernah', 'pula', 'saat', 'saja', 'sama', 'sampai',
        'sangat', 'saya', 'sebab', 'sebagai', 'sebelum', 'sedang',
        'sedikit', 'sehingga', 'sejak', 'sekali', 'selain', 'selama',
        'seluruh', 'semua', 'sementara', 'seperti', 'serta', 'setelah',
        'setiap', 'siapa', 'sudah', 'supaya', 'tanpa', 'tapi', 'telah',
        'tentang', 'tersebut', 'tetapi', 'terhadap', 'tidak', 'tiap',
        'untuk', 'yaitu', 'yakni', 'yang'
      ]::text[] as stopwords
  ),
  arm_query as (
    select
      p.rrf_k,
      p.lexical_weight,
      case
        when q.tsquery_text is null then null
        else to_tsquery('simple', q.tsquery_text)
      end as tsq
    from params p
    cross join lateral (
      select string_agg(token, ' | ' order by token) as tsquery_text
      from (
        select distinct lower(term) as token
        from regexp_split_to_table(
          coalesce(query_text, ''), '[^[:alnum:]]+'
        ) as tokens(term)
        where length(term) >= 3
          and not (lower(term) = any(p.stopwords))
      ) words
    ) q
  ),
  vector_arm as (
    select
      child_id,
      cosine_score,
      row_number() over (order by cosine_score desc, child_id) as arm_rank
    from (
      select
        c.id as child_id,
        (1 - (c.embedding <=> query_embedding))::double precision as cosine_score
      from public.quran_chunks c
      join public.quran_documents d on d.id = c.parent_id
      where c.corpus = corpus_filter
        and d.corpus = corpus_filter
      order by c.embedding <=> query_embedding
      limit least(greatest(match_count, 1) * 4, 400)
    ) nearest
  ),
  lexical_arm as (
    select
      child_id,
      lexical_score,
      row_number() over (order by lexical_score desc, child_id) as arm_rank
    from (
      select
        c.id as child_id,
        ts_rank_cd(
          to_tsvector('simple', c.content), p.tsq
        )::double precision as lexical_score
      from public.quran_chunks c
      join public.quran_documents d on d.id = c.parent_id
      cross join arm_query p
      where p.tsq is not null
        and c.corpus = corpus_filter
        and d.corpus = corpus_filter
        and to_tsvector('simple', c.content) @@ p.tsq
      order by lexical_score desc, c.id
      limit least(greatest(match_count, 1) * 4, 400)
    ) matched
  ),
  fused as (
    select
      coalesce(v.child_id, l.child_id) as child_id,
      (
        coalesce(1.0 / (p.rrf_k + v.arm_rank), 0.0)
        + coalesce(p.lexical_weight / (p.rrf_k + l.arm_rank), 0.0)
      )::double precision as score,
      v.cosine_score,
      l.lexical_score
    from vector_arm v
    full outer join lexical_arm l on l.child_id = v.child_id
    cross join arm_query p
  )
  select
    f.child_id,
    c.parent_id,
    f.score,
    f.cosine_score,
    f.lexical_score,
    c.chunk_type,
    d.surah_number,
    d.surah_name,
    d.ayah_start,
    d.ayah_end
  from fused f
  join public.quran_chunks c on c.id = f.child_id
  join public.quran_documents d on d.id = c.parent_id
  order by f.score desc, f.child_id
  limit least(greatest(match_count, 1), 100);
$$;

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

-- HadeethEnc source cache (synced from API, not stored in repository files).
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
