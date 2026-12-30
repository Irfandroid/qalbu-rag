-- Lexical + dense hybrid retrieval (Reciprocal Rank Fusion) for Qalbu on Supabase.
-- Apply after 20261203090000_qalbu_cloud_corpus.sql. Idempotent.
-- Leaves public.match_quran_chunks (vector-only) untouched for rollback via RETRIEVAL_MODE=vector.

-- Lexical arm expression index. Must match to_tsvector('simple', content) in the
-- function exactly; stock PostgreSQL has no Indonesian text-search config, so
-- 'simple' is used for both index and query.
create index if not exists quran_chunks_content_fts_idx
  on public.quran_chunks using gin (to_tsvector('simple', content));

-- Dense + lexical fusion with Reciprocal Rank Fusion.
-- Terms are OR-joined plain lexemes from the query text: plainto_tsquery ANDs
-- terms and returns zero rows for sentence-shaped Indonesian queries.
-- Tokens shorter than 3 characters are dropped to keep particles such as
-- "di"/"ke"/"ya" from matching nearly every translation, and a literal
-- Indonesian function-word stoplist is excluded because the 'simple' config
-- has no stopword list of its own. A stopword-only query yields tsq NULL.
-- score = sum over arms of 1 / (rrf_k + rank_in_arm); cosine_score and
-- lexical_score are the raw per-arm values, NULL when a child missed that arm.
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
        + coalesce(1.0 / (p.rrf_k + l.arm_rank), 0.0)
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

revoke all on function public.match_quran_chunks_hybrid(
  vector, text, integer, text, integer
) from public, anon, authenticated;
grant execute on function public.match_quran_chunks_hybrid(
  vector, text, integer, text, integer
) to service_role;
