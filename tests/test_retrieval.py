import pytest

from app.core.config import Settings
from app.models.rag import RetrievalResult
from app.rag.retriever import QuranRetriever
from app.rag.runtime import build_rag_pipeline
from tests.conftest import FakeEmbeddings, FakeRepository


class MultiResultRepository(FakeRepository):
    def __init__(self, results: list[RetrievalResult]) -> None:
        self.results = results
        self.requested_top_k: int | None = None

    async def match_chunks(self, embedding: list[float], top_k: int) -> list[RetrievalResult]:
        self.requested_top_k = top_k
        return self.results[:top_k]


class HybridRepository(MultiResultRepository):
    def __init__(self, results: list[RetrievalResult]) -> None:
        super().__init__(results)
        self.vector_calls = 0
        self.hybrid_calls: list[tuple[list[float], str, int]] = []

    async def match_chunks(self, embedding: list[float], top_k: int) -> list[RetrievalResult]:
        self.vector_calls += 1
        return await super().match_chunks(embedding, top_k)

    async def match_chunks_hybrid(
        self, embedding: list[float], query_text: str, top_k: int
    ) -> list[RetrievalResult]:
        self.hybrid_calls.append((embedding, query_text, top_k))
        return self.results[:top_k]


def retrieval_result(
    parent_id: str,
    score: float,
    *,
    cosine_score: float | None = None,
    lexical_score: float | None = None,
) -> RetrievalResult:
    return RetrievalResult(
        child_id=f"{parent_id}:{score}",
        parent_id=parent_id,
        score=score,
        chunk_type="ayah",
        surah_number=2,
        surah_name="Al-Baqarah",
        ayah_start=286,
        ayah_end=286,
        cosine_score=cosine_score,
        lexical_score=lexical_score,
    )


@pytest.mark.asyncio
async def test_retrieval_returns_vector_parent():
    results = await QuranRetriever(FakeEmbeddings(), FakeRepository()).search("hidup berat")
    assert results[0].parent_id == "al-baqarah-286"


@pytest.mark.asyncio
async def test_low_score_results_are_refused():
    results = await QuranRetriever(
        FakeEmbeddings(), FakeRepository(), min_score=0.95
    ).search("aku sedang sedih")
    assert results == []


@pytest.mark.asyncio
async def test_retrieval_deduplicates_parent_and_limits_results():
    repo = MultiResultRepository(
        [
            retrieval_result("al-baqarah-286", 0.91),
            retrieval_result("al-baqarah-286", 0.88),
            retrieval_result("al-balad-4", 0.90),
            retrieval_result("yusuf-87", 0.89),
        ]
    )
    results = await QuranRetriever(FakeEmbeddings(), repo, candidate_k=12, parent_k=2).search(
        "aku sedang berat"
    )
    assert [item.parent_id for item in results] == ["al-baqarah-286", "al-balad-4"]


@pytest.mark.asyncio
async def test_retrieval_oversamples_children_for_parent_coverage():
    repo = MultiResultRepository([retrieval_result("al-baqarah-286", 0.91)])

    await QuranRetriever(FakeEmbeddings(), repo, candidate_k=3, parent_k=4).search(
        "aku sedang berat"
    )

    assert repo.requested_top_k == 16


@pytest.mark.asyncio
async def test_hybrid_mode_calls_hybrid_rpc_with_raw_query():
    repo = HybridRepository(
        [retrieval_result("al-baqarah-153", 0.032, cosine_score=0.61, lexical_score=0.2)]
    )
    retriever = QuranRetriever(
        FakeEmbeddings(), repo, candidate_k=4, parent_k=4, retrieval_mode="hybrid"
    )

    results = await retriever.search("apa itu sabar")

    assert repo.hybrid_calls == [([0.1, 0.2], "apa itu sabar", 16)]
    assert repo.vector_calls == 0
    assert [item.parent_id for item in results] == ["al-baqarah-153"]


@pytest.mark.asyncio
async def test_vector_mode_calls_match_chunks_only():
    repo = HybridRepository([retrieval_result("al-baqarah-286", 0.81, cosine_score=0.81)])
    retriever = QuranRetriever(
        FakeEmbeddings(), repo, candidate_k=3, parent_k=4, retrieval_mode="vector"
    )

    results = await retriever.search("aku sedang berat")

    assert repo.vector_calls == 1
    assert repo.hybrid_calls == []
    assert repo.requested_top_k == 16
    assert [item.parent_id for item in results] == ["al-baqarah-286"]


@pytest.mark.asyncio
async def test_hybrid_threshold_gates_dense_arm_but_admits_lexical_hits():
    repo = HybridRepository(
        [
            retrieval_result("dense-strong", 0.032, cosine_score=0.9),
            retrieval_result("dense-weak", 0.016, cosine_score=0.2),
            retrieval_result("lexical-only", 0.016, lexical_score=0.4),
            retrieval_result(
                "weak-cosine-with-lexical", 0.016, cosine_score=0.1, lexical_score=0.3
            ),
        ]
    )
    retriever = QuranRetriever(
        FakeEmbeddings(), repo, min_score=0.32, parent_k=10, retrieval_mode="hybrid"
    )

    results = await retriever.search("taubat")

    assert [item.parent_id for item in results] == [
        "dense-strong",
        "lexical-only",
        "weak-cosine-with-lexical",
    ]


@pytest.mark.asyncio
async def test_hybrid_stopword_only_query_still_returns_vector_rows():
    repo = HybridRepository(
        [retrieval_result("al-baqarah-286", 0.016, cosine_score=0.55, lexical_score=None)]
    )
    retriever = QuranRetriever(
        FakeEmbeddings(), repo, min_score=0.32, candidate_k=4, parent_k=4, retrieval_mode="hybrid"
    )

    results = await retriever.search("yang dan itu ingin bagi aku")

    assert repo.hybrid_calls == [([0.1, 0.2], "yang dan itu ingin bagi aku", 16)]
    assert [item.parent_id for item in results] == ["al-baqarah-286"]


@pytest.mark.asyncio
async def test_hybrid_parent_dedupe_keeps_strongest_child_and_bounds_parents():
    repo = HybridRepository(
        [
            retrieval_result("al-baqarah-153", 0.0328, cosine_score=0.7, lexical_score=0.5),
            retrieval_result("al-baqarah-153", 0.0164, cosine_score=0.4, lexical_score=None),
            retrieval_result("al-balad-4", 0.0164, lexical_score=0.3),
            retrieval_result("yusuf-87", 0.0161, cosine_score=0.2, lexical_score=None),
            retrieval_result("az-zumar-53", 0.0161, lexical_score=0.2),
        ]
    )
    retriever = QuranRetriever(
        FakeEmbeddings(), repo, min_score=0.32, parent_k=2, retrieval_mode="hybrid"
    )

    results = await retriever.search("sabar")

    assert [item.parent_id for item in results] == ["al-baqarah-153", "al-balad-4"]
    assert results[0].child_id == "al-baqarah-153:0.0328"


def test_retrieval_mode_setting_defaults_hybrid_and_reads_env(monkeypatch):
    assert Settings(_env_file=None).retrieval_mode == "hybrid"
    monkeypatch.setenv("RETRIEVAL_MODE", "vector")
    assert Settings(_env_file=None).retrieval_mode == "vector"


def test_runtime_passes_retrieval_mode_from_settings():
    hybrid = build_rag_pipeline(
        Settings(_env_file=None, opencode_api_key="test-key"), object()  # type: ignore[arg-type]
    )
    assert hybrid.retriever.retrieval_mode == "hybrid"

    vector = build_rag_pipeline(
        Settings(_env_file=None, opencode_api_key="test-key", retrieval_mode="vector"),
        object(),  # type: ignore[arg-type]
    )
    assert vector.retriever.retrieval_mode == "vector"
