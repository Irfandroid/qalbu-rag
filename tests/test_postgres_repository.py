import ssl
from pathlib import Path

import pytest

from app.core.config import Settings
from app.database.postgres import connection_options
from app.database.queries import PostgresQuranRepository, vector_literal

ROOT = Path(__file__).resolve().parents[1]
HYBRID_MIGRATION = ROOT / "supabase/migrations/20261227090000_qalbu_hybrid_retrieval.sql"
HYBRID_WEIGHT_MIGRATION = (
    ROOT / "supabase/migrations/20270101090000_qalbu_hybrid_dense_weight.sql"
)


class Pool:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[object, ...]]] = []

    async def fetch(self, sql: str, *args: object) -> list[dict]:
        self.calls.append((sql, args))
        if "match_quran_chunks_hybrid" in sql:
            return [
                {
                    "child_id": "child-1",
                    "parent_id": "parent-1",
                    "score": 0.032787,
                    "cosine_score": 0.81,
                    "lexical_score": None,
                    "chunk_type": "translation",
                    "surah_number": 13,
                    "surah_name": "Ar-Ra'd",
                    "ayah_start": 28,
                    "ayah_end": 28,
                },
                {
                    "child_id": "child-2",
                    "parent_id": "parent-2",
                    "score": 0.016393,
                    "cosine_score": None,
                    "lexical_score": 0.24,
                    "chunk_type": "tafsir",
                    "surah_number": 2,
                    "surah_name": "Al-Baqarah",
                    "ayah_start": 153,
                    "ayah_end": 153,
                },
            ]
        if "match_quran_chunks" in sql:
            return [
                {
                    "child_id": "child-1",
                    "parent_id": "parent-1",
                    "score": 0.81,
                    "chunk_type": "translation",
                    "surah_number": 13,
                    "surah_name": "Ar-Ra'd",
                    "ayah_start": 28,
                    "ayah_end": 28,
                }
            ]
        return [
            {
                "id": "parent-1",
                "surah_number": 13,
                "surah_name": "Ar-Ra'd",
                "ayah_start": 28,
                "ayah_end": 28,
                "arabic_text": "عربي",
                "translation": "terjemahan",
                "tafsir": None,
                "themes": [],
                "source": {"quran": "Quran Kemenag"},
                "metadata": {"source_provider": "official_portal"},
            }
        ]


@pytest.mark.asyncio
async def test_repository_maps_vector_search_rows():
    pool = Pool()
    repository = PostgresQuranRepository(pool, "qalbu-seed-v1")  # type: ignore[arg-type]
    results = await repository.match_chunks([0.1, 0.2], 5)
    assert results[0].parent_id == "parent-1"
    assert results[0].cosine_score is None
    assert results[0].lexical_score is None
    assert pool.calls[0][1] == ("[0.1,0.2]", 5, "qalbu-seed-v1")


@pytest.mark.asyncio
async def test_repository_maps_hybrid_search_rows_and_passes_query_text():
    pool = Pool()
    repository = PostgresQuranRepository(pool, "qalbu-seed-v1")  # type: ignore[arg-type]
    results = await repository.match_chunks_hybrid([0.1, 0.2], "apa itu sabar?", 5)
    sql, args = pool.calls[0]
    assert "from public.match_quran_chunks_hybrid($1::vector, $2::text, $3, $4)" in sql
    assert args == ("[0.1,0.2]", "apa itu sabar?", 5, "qalbu-seed-v1")
    assert results[0].score == pytest.approx(0.032787)
    assert results[0].cosine_score == 0.81
    assert results[0].lexical_score is None
    assert results[1].cosine_score is None
    assert results[1].lexical_score == 0.24


@pytest.mark.asyncio
async def test_repository_preserves_requested_document_order():
    pool = Pool()
    repository = PostgresQuranRepository(pool, "qalbu-seed-v1")  # type: ignore[arg-type]
    documents = await repository.get_documents(["parent-1", "missing"])
    assert [document.id for document in documents] == ["parent-1"]


def test_vector_literal_is_pgvector_text_format():
    assert vector_literal([0.5, -0.25]) == "[0.5,-0.25]"


def test_hybrid_sql_defines_rrf_function_and_lexical_index():
    migration = HYBRID_MIGRATION.read_text(encoding="utf-8")
    init = (ROOT / "db/init/001_schema.sql").read_text(encoding="utf-8")
    for sql in (init, migration):
        assert "create or replace function public.match_quran_chunks_hybrid(" in sql
        assert "query_embedding vector(768)" in sql
        assert "query_text text" in sql
        assert "rrf_k integer default 60" in sql
        assert "security invoker" in sql
        assert "set search_path = public" in sql
        assert "create index if not exists quran_chunks_content_fts_idx" in sql
        assert "using gin (to_tsvector('simple', content))" in sql
        assert "string_agg(token, ' | ' order by token)" in sql
        assert "as stopwords" in sql
        assert "'tidak'" in sql and "'yang'" in sql and "'bagaimana'" in sql
        assert "where length(term) >= 3" in sql
        assert "and not (lower(term) = any(p.stopwords))" in sql
        assert "to_tsvector('simple', c.content) @@ p.tsq" in sql
        assert "full outer join lexical_arm l on l.child_id = v.child_id" in sql
        assert "1.0 / (p.rrf_k + v.arm_rank)" in sql
    assert "1.0 / (p.rrf_k + l.arm_rank)" in migration
    # Vector-only function stays untouched and the migration does not replace it.
    assert "create or replace function public.match_quran_chunks(" in init
    assert "create or replace function public.match_quran_chunks(" not in migration
    assert "grant execute on function public.match_quran_chunks_hybrid(" in migration


def test_hybrid_sql_caps_lexical_arm_weight_below_dense():
    migration = HYBRID_WEIGHT_MIGRATION.read_text(encoding="utf-8")
    init = (ROOT / "db/init/001_schema.sql").read_text(encoding="utf-8")
    for sql in (init, migration):
        assert "0.25::double precision as lexical_weight" in sql
        assert "coalesce(p.lexical_weight / (p.rrf_k + l.arm_rank), 0.0)" in sql


def test_supabase_session_pooler_uses_verified_tls():
    current = Settings(
        _env_file=None,
        supabase_db_url=(
            "postgresql://postgres.ref:pw@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres"
        ),
    )
    dsn, options = connection_options(current)
    assert "sslmode" not in dsn
    assert isinstance(options["ssl"], ssl.SSLContext)
    assert options["ssl"].check_hostname is True
    assert "statement_cache_size" not in options


def test_supabase_transaction_pooler_disables_prepared_statements():
    current = Settings(
        _env_file=None,
        supabase_db_url=(
            "postgresql://postgres.ref:pw@aws-0-ap-southeast-1.pooler.supabase.com:6543/postgres"
        ),
    )
    _dsn, options = connection_options(current)
    assert options["statement_cache_size"] == 0
    assert isinstance(options["ssl"], ssl.SSLContext)
