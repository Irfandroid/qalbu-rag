import pytest

from app.core.cache import RedisTTLCache, llm_response_cache, query_embedding_cache
from app.core.config import get_settings
from app.models.quran import QuranDocument
from app.models.rag import RetrievalResult


@pytest.fixture(autouse=True)
def clear_shared_caches():
    """Local Redis must not leak cached embeddings across test runs."""
    for cache in (query_embedding_cache, llm_response_cache):
        if isinstance(cache, RedisTTLCache):
            try:
                keys = list(
                    cache._client.scan_iter(
                        match=f"{cache._prefix}{cache.namespace}:*", count=100
                    )
                )
                if keys:
                    cache._client.delete(*keys)
            except Exception:
                pass
    yield


@pytest.fixture(autouse=True)
def google_auth_off(monkeypatch):
    """Keep tests deterministic even when the developer's .env enables login."""
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "")
    monkeypatch.setenv("SESSION_SECRET", "")
    monkeypatch.setenv("GOOGLE_REDIRECT_URI", "")
    monkeypatch.setenv("OLLAMA_WARMUP", "0")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def document() -> QuranDocument:
    return QuranDocument(
        id="al-baqarah-286",
        surah_number=2,
        surah_name="Al-Baqarah",
        ayah_start=286,
        ayah_end=286,
        themes=["capacity", "burden"],
        source={"quran": "[TEMPORARY SOURCE]"},
        metadata={"temporary": True},
    )


class FakeEmbeddings:
    async def embed_query(self, text: str) -> list[float]:
        return [0.1, 0.2]

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[0.1, 0.2] for _ in texts]


class FakeRepository:
    async def match_chunks(self, embedding: list[float], top_k: int) -> list[RetrievalResult]:
        return [
            RetrievalResult(
                child_id="al-baqarah-286:themes",
                parent_id="al-baqarah-286",
                score=0.9,
                chunk_type="themes",
                surah_number=2,
                surah_name="Al-Baqarah",
                ayah_start=286,
                ayah_end=286,
            )
        ]

    async def get_documents(self, ids: list[str]) -> list[QuranDocument]:
        return [document() for _ in ids]
