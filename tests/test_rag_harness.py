import json

import pytest

from app.models.chat import ChatRequest, QalbuResponse, QuranReference
from app.models.quran import QuranDocument
from app.models.rag import RetrievalResult
from app.rag.citation_validator import CitationValidator
from app.rag.pipeline import QalbuRAG
from app.rag.retriever import QuranRetriever
from app.safety.guardrails import SafetyGuardrails
from scripts.rag_harness import (
    TracingLLM,
    TracingRepository,
    format_report,
    load_cases,
    run_case,
)

SOURCE_ID = "qalbu-seed-013-028"


def source() -> QuranDocument:
    return QuranDocument(
        id=SOURCE_ID,
        surah_number=13,
        surah_name="Ar-Ra'd",
        ayah_start=28,
        ayah_end=28,
        translation="Hanya dengan mengingat Allah hati menjadi tenteram.",
        tafsir="Tafsir menjelaskan zikir sebagai tasbih, tahmid, dan membaca Al-Qur'an.",
        source={"quran": "Kemenag"},
    )


class FakeEmbeddings:
    async def embed_query(self, text: str) -> list[float]:
        return [0.1, 0.2]


class FakeRepository:
    def __init__(self, document: QuranDocument) -> None:
        self.document = document

    async def match_chunks(
        self, embedding: list[float], top_k: int
    ) -> list[RetrievalResult]:
        return [
            RetrievalResult(
                child_id="child:13:28",
                parent_id=self.document.id,
                score=0.81,
                chunk_type="translation",
                surah_number=13,
                surah_name="Ar-Ra'd",
                ayah_start=28,
                ayah_end=28,
            )
        ]

    async def get_documents(self, ids: list[str]) -> list[QuranDocument]:
        return [self.document for identifier in ids if identifier == self.document.id]


class FakeLLM:
    async def generate(self, query: str, context: str, max_tokens: int = 120):
        return QalbuResponse(
            answer=(
                "Rasa hampa itu bisa terasa berat. Ayat ini mengajak hati mengingat Allah. "
                "Dalam tafsir yang tersedia, zikir mencakup tasbih dan tahmid."
            ),
            references=[QuranReference(parent_id=SOURCE_ID)],
        )


@pytest.mark.asyncio
async def test_run_case_records_pipeline_stages_and_final_response():
    traced_repository = TracingRepository(FakeRepository(source()))
    retriever = QuranRetriever(
        FakeEmbeddings(),
        traced_repository,
        min_score=0.32,
        candidate_k=15,
        parent_k=4,
        retrieval_mode="vector",
    )
    llm = TracingLLM(FakeLLM())
    rag = QalbuRAG(
        SafetyGuardrails(),
        retriever,
        llm,
        CitationValidator(),
    )

    report = await run_case(
        rag,
        traced_repository,
        llm,
        ChatRequest(message="Aku merasa hampa"),
        "harness-test",
    )

    assert report["safety"]["level"] == "normal"
    assert report["intent"]["primary_intent"] == "emotional_reflection"
    assert report["intent"]["requires_quran"] is True
    assert report["retrieval"]["match_calls"][0]["mode"] == "vector"
    assert report["retrieval"]["match_calls"][0]["results"][0]["parent_id"] == SOURCE_ID
    assert report["retrieval"]["documents"][0]["id"] == SOURCE_ID
    assert report["generation"]["calls"][0]["answer"].startswith("Rasa hampa")
    assert report["final"]["event"] == "response"
    assert report["final"]["mode"] == "grounded_reflection"
    assert report["final"]["references"][0]["parent_id"] == SOURCE_ID
    assert report["final"]["timings"]["total_ms"] >= 0

    rendered = format_report({"config": {"corpus": "test"}, "cases": [report]})
    assert "safety: normal" in rendered
    assert "match vector" in rendered
    assert "final: event=response" in rendered


def test_load_cases_accepts_eval_style_queries_and_history(tmp_path):
    path = tmp_path / "cases.json"
    path.write_text(
        json.dumps(
            {
                "cases": [
                    {"query": "Aku cemas"},
                    {
                        "message": "Aku sedih",
                        "history": [{"role": "user", "content": "Aku capek"}],
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    cases = load_cases(path)

    assert [case.message for case in cases] == ["Aku cemas", "Aku sedih"]
    assert cases[1].history[0].content == "Aku capek"


def test_load_cases_rejects_invalid_payload(tmp_path):
    path = tmp_path / "cases.json"
    path.write_text(json.dumps({"cases": [42]}), encoding="utf-8")

    with pytest.raises(ValueError):
        load_cases(path)
