import asyncio

import pytest

from app.llm.prompts import LISTENING_SYSTEM_PROMPT
from app.models.chat import ChatRequest, QalbuResponse, QuranReference
from app.models.quran import QuranDocument
from app.models.rag import RetrievalResult
from app.rag.citation_validator import CitationValidator
from app.rag.pipeline import QalbuRAG, extract_verse_references
from app.rag.query_processing import classify_intent
from app.safety.guardrails import SafetyGuardrails, SafetyLevel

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


class Repository:
    def __init__(self) -> None:
        self.document = source()

    async def get_documents(self, identifiers: list[str]) -> list[QuranDocument]:
        return [self.document for identifier in identifiers if identifier == SOURCE_ID]


class VectorRetriever:
    parent_k = 3

    def __init__(self, repository: Repository) -> None:
        self.repository = repository

    async def search(
        self, query: str, request_id: str | None = None
    ) -> list[RetrievalResult]:
        return [
            RetrievalResult(
                child_id="child:13:28",
                parent_id=SOURCE_ID,
                score=0.9,
                chunk_type="ayah",
                surah_number=13,
                surah_name="Ar-Ra'd",
                ayah_start=28,
                ayah_end=28,
            )
        ]


class SequenceLLM:
    def __init__(self, responses: list[QalbuResponse]) -> None:
        self.responses = responses
        self.calls = 0

    async def generate(self, query: str, context: str, max_tokens: int = 120):
        response = self.responses[self.calls]
        self.calls += 1
        return response


class FailingLLM:
    async def generate(self, query: str, context: str, max_tokens: int = 120):
        raise RuntimeError("provider down")


class EmptyRetriever:
    parent_k = 3

    def __init__(self, repository: Repository) -> None:
        self.repository = repository

    async def search(self, query: str, request_id: str | None = None):
        return []


class ListeningLLM:
    def __init__(self, responses: list[QalbuResponse]) -> None:
        self.responses = responses
        self.prompts: list[str | None] = []
        self.queries: list[str] = []

    async def generate(
        self,
        query: str,
        context: str,
        max_tokens: int = 120,
        system_prompt: str | None = None,
    ):
        self.prompts.append(system_prompt)
        self.queries.append(query)
        return self.responses[len(self.prompts) - 1]


class SlowLLM:
    async def generate(self, query: str, context: str, max_tokens: int = 120):
        await asyncio.sleep(5)
        raise AssertionError("generation timeout must cancel this call")


class ExplodingRetriever:
    parent_k = 3

    async def search(self, query: str, request_id: str | None = None):
        raise AssertionError("out-of-scope query must not call external retrieval")


def build_rag(retriever, llm) -> QalbuRAG:
    return QalbuRAG(
        SafetyGuardrails(),
        retriever,
        llm,
        CitationValidator(),
    )


async def first_response(rag: QalbuRAG, message: str) -> dict:
    events = [
        payload
        async for event, payload in rag.stream_events(ChatRequest(message=message), "test")
        if event == "response"
    ]
    return events[0]


@pytest.mark.asyncio
async def test_retrieval_returns_vector_parents():
    repository = Repository()
    rag = build_rag(VectorRetriever(repository), FailingLLM())

    query = "Aku bingung dengan tujuan hidup"
    results, documents = await rag._retrieve(query, "test", classify_intent(query))

    assert results[0].parent_id == SOURCE_ID
    assert [document.id for document in documents] == [SOURCE_ID]


@pytest.mark.asyncio
async def test_generation_retries_once_when_first_draft_ignores_context():
    reference = [QuranReference(parent_id=SOURCE_ID)]
    llm = SequenceLLM(
        [
            QalbuResponse(answer="Jawaban umum.", references=reference),
            QalbuResponse(
                answer=(
                    "Rasa cemas bisa terasa berat. Ayat ini mengajak hati mencari ketenteraman. "
                    "Dalam tafsir yang tersedia, zikir mencakup tasbih dan tahmid."
                ),
                references=reference,
            ),
        ]
    )
    rag = build_rag(VectorRetriever(Repository()), llm)

    response = await rag._generate_validated(
        user_query="Aku merasa cemas",
        generation_query="Pesan pengguna: Aku merasa cemas",
        documents=[source()],
        max_tokens=72,
        request_id="test",
    )

    assert response is not None
    assert "cemas" in response.answer
    assert llm.calls == 2


@pytest.mark.asyncio
async def test_generator_failure_returns_retrieved_sources():
    rag = build_rag(VectorRetriever(Repository()), FailingLLM())

    result = await first_response(rag, "Aku merasa hidup berat")

    assert "Refleksi AI sedang tidak tersedia" in result["answer"]
    assert result["references"][0]["parent_id"] == SOURCE_ID
    assert result["evidence"]


@pytest.mark.asyncio
async def test_missing_empathy_is_patched_without_second_generation():
    answer = (
        "Ayat ini mengajak hati mencari ketenteraman. "
        "Dalam tafsir yang tersedia, zikir mencakup tasbih dan tahmid."
    )
    llm = SequenceLLM(
        [QalbuResponse(answer=answer, references=[QuranReference(parent_id=SOURCE_ID)])]
    )
    rag = build_rag(VectorRetriever(Repository()), llm)

    response = await rag._generate_validated(
        user_query="Aku merasa hampa",
        generation_query="Pesan pengguna: Aku merasa hampa",
        documents=[source()],
        max_tokens=72,
        request_id="test-empathy",
    )

    assert response is not None
    assert response.answer.startswith("Aku mendengar ini bisa terasa berat.")
    assert llm.calls == 1


@pytest.mark.asyncio
async def test_embedded_quotation_is_cleaned_without_second_generation():
    answer = (
        'Rasa hampa itu bisa terasa berat. Ayat ini mengajak hati mengingat "Allah". '
        "Dalam tafsir yang tersedia, zikir mencakup tasbih dan tahmid."
    )
    llm = SequenceLLM(
        [QalbuResponse(answer=answer, references=[QuranReference(parent_id=SOURCE_ID)])]
    )
    rag = build_rag(VectorRetriever(Repository()), llm)

    response = await rag._generate_validated(
        user_query="Aku merasa hampa",
        generation_query="Pesan pengguna: Aku merasa hampa",
        documents=[source()],
        max_tokens=72,
        request_id="test-quotation",
    )

    assert response is not None
    assert '"' not in response.answer
    assert llm.calls == 1


@pytest.mark.asyncio
async def test_generation_timeout_returns_retrieved_sources():
    rag = QalbuRAG(
        SafetyGuardrails(),
        VectorRetriever(Repository()),
        SlowLLM(),
        CitationValidator(),
        generation_timeout_seconds=0.01,
    )

    result = await first_response(rag, "Aku merasa hidup berat")

    assert result["mode"] == "sources_only"
    assert result["reason_code"] == "generation_unavailable"
    assert result["references"][0]["parent_id"] == SOURCE_ID


@pytest.mark.asyncio
async def test_grounded_empathic_response_is_not_rejected_for_missing_exact_query_words():
    answer = (
        "Perasaan seperti ini bisa terasa berat. Ayat ini mengajak hati mencari ketenteraman. "
        "Dalam tafsir yang tersedia, zikir mencakup tasbih dan tahmid."
    )
    llm = SequenceLLM(
        [QalbuResponse(answer=answer, references=[QuranReference(parent_id=SOURCE_ID)])] * 2
    )
    rag = build_rag(VectorRetriever(Repository()), llm)

    response = await rag._generate_validated(
        user_query="Aku merasa hidup tidak bermakna",
        generation_query="Pesan pengguna: Aku merasa hidup tidak bermakna",
        documents=[source()],
        max_tokens=72,
        request_id="test-quality-gate",
    )

    assert response is not None
    assert response.answer == answer
    assert llm.calls == 1


@pytest.mark.asyncio
async def test_out_of_scope_query_is_rejected_before_external_retrieval():
    rag = build_rag(ExplodingRetriever(), FailingLLM())  # type: ignore[arg-type]

    result = await first_response(rag, "Berapa harga Bitcoin besok?")

    assert "di luar ruang refleksi" in result["answer"]
    assert result["references"] == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "query",
    [
        "Jelaskan recursion di Python",
        "Bagaimana membuat anggaran keuangan bulanan?",
    ],
)
async def test_non_quran_intents_do_not_call_external_retrieval(query):
    rag = build_rag(ExplodingRetriever(), FailingLLM())  # type: ignore[arg-type]

    result = await first_response(rag, query)

    assert result["references"] == []
    assert "ruang refleksi" in result["answer"]
    assert result["mode"] == "scope_limit"
    assert result["reason_code"] == "scope_limit"


def test_high_distress_adds_human_support_note():
    response = QalbuRAG._with_distress_note(
        QalbuResponse(answer="Refleksi", references=[]),
        SafetyLevel.HIGH_DISTRESS,
    )
    assert "orang tepercaya" in (response.safety_note or "")


PERSONAL_ANSWER = (
    "Kedengarannya kamu sedang bingung soal karier dan pilihan resign. "
    "Bagian mana yang paling bikin kamu ragu?"
)


@pytest.mark.asyncio
async def test_no_context_uses_personalised_no_source_without_citations():
    good = QalbuResponse(
        answer=PERSONAL_ANSWER,
        references=[QuranReference(parent_id=SOURCE_ID)],
    )
    llm = ListeningLLM([good])
    rag = build_rag(EmptyRetriever(Repository()), llm)

    result = await first_response(rag, "Aku bingung soal karier, mau resign atau tidak")

    assert result["mode"] == "no_source"
    assert result["reason_code"] == "personalized_no_source"
    assert result["references"] == []
    assert result["evidence"] == []
    assert "karier" in result["answer"]
    assert result["answer"].count("?") == 1
    assert llm.prompts == [LISTENING_SYSTEM_PROMPT]


@pytest.mark.asyncio
async def test_no_context_repairs_answer_that_mentions_source():
    bad = QalbuResponse(
        answer="Ayat tentang sabar bisa cocok dengan kariermu. Mau cerita lebih lanjut?",
        references=[],
    )
    good = QalbuResponse(answer=PERSONAL_ANSWER, references=[])
    llm = ListeningLLM([bad, good])
    rag = build_rag(EmptyRetriever(Repository()), llm)

    result = await first_response(rag, "Aku bingung soal karier, mau resign atau tidak")

    assert result["reason_code"] == "personalized_no_source"
    assert result["references"] == []
    assert len(llm.prompts) == 2
    assert "DRAF SEBELUMNYA GAGAL VALIDASI" in llm.queries[1]
    assert result["answer"] == PERSONAL_ANSWER


@pytest.mark.asyncio
async def test_no_context_provider_failure_returns_template_without_sources():
    rag = build_rag(EmptyRetriever(Repository()), FailingLLM())

    result = await first_response(rag, "Aku bingung soal karier, mau resign atau tidak")

    assert result["mode"] == "no_source"
    assert result["reason_code"] == "no_relevant_context"
    assert result["references"] == []
    assert result["evidence"] == []
    assert "belum menemukan ayat" in result["answer"]


@pytest.mark.asyncio
async def test_hadith_query_returns_exact_hadeethenc_text_without_llm():
    class FakeEmbeddings:
        async def embed_query(self, text: str) -> list[float]:
            return [0.1, 0.2, 0.3]

    class HadithRepository(Repository):
        async def match_hadiths(self, embedding, top_k=3, language="id"):
            assert language == "id"
            return [
                {
                    "hadith_id": "66535",
                    "title": "Judul hadis",
                    "hadeeth": "Teks hadis persis dari API.",
                    "explanation": "Penjelasan persis.",
                    "grade": "Hadis sahih.",
                    "attribution": "Riwayat sahih.",
                    "source_url": "https://hadeethenc.com/id/browse/hadith/66535",
                    "score": 0.9,
                }
            ]

    class HadithRetriever(VectorRetriever):
        embeddings = FakeEmbeddings()

    rag = build_rag(HadithRetriever(HadithRepository()), FailingLLM())

    result = await first_response(rag, "Apa hadis tentang sabar?")

    assert result["mode"] == "hadith"
    assert result["references"] == []
    assert result["hadiths"][0]["text"] == "Teks hadis persis dari API."
    assert result["hadiths"][0]["source_status"] == "Sumber: HadeethEnc.com"
    assert result["hadiths"][0]["source_url"].endswith("/66535")


@pytest.mark.asyncio
async def test_no_context_keeps_high_distress_note_without_sources():
    answer = (
        "Kedengarannya kamu sedang merasa putus asa sekali. "
        "Apa yang paling membuatmu lelah belakangan ini?"
    )
    llm = ListeningLLM([QalbuResponse(answer=answer, references=[])])
    rag = build_rag(EmptyRetriever(Repository()), llm)

    result = await first_response(rag, "Aku putus asa")

    assert result["mode"] == "no_source"
    assert result["references"] == []
    assert "orang tepercaya" in (result["safety_note"] or "")


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Ayat 39:53 terjemahannya apa?", ["39:53"]),
        ("QS 2:286 dan surah 94 ayat 5", ["2:286", "94:5"]),
        ("Aku cemas jam 20:30 malam ini", []),
        ("Surah 115 ayat 1", []),
    ],
)
def test_extract_verse_references_parses_explicit_lookups(message, expected):
    assert extract_verse_references(message) == expected


@pytest.mark.asyncio
async def test_direct_verse_lookup_wins_over_semantic_drift():
    class VerseRepository(Repository):
        def __init__(self) -> None:
            super().__init__()
            self.requested: list[str] = []

        async def get_verse_documents(self, verse_keys: list[str]):
            self.requested = verse_keys
            return [self.document]

    repository = VerseRepository()
    rag = build_rag(VectorRetriever(repository), FailingLLM())

    _, documents = await rag._retrieve(
        "Ayat 39:53 terjemahannya apa?",
        "test",
        classify_intent("Ayat 39:53 terjemahannya apa?"),
    )

    assert repository.requested == ["39:53"]
    assert [document.id for document in documents] == [SOURCE_ID]


@pytest.mark.asyncio
async def test_low_score_companion_hadith_is_not_attached():
    class WeakHadithRepository(Repository):
        async def match_hadiths(self, embedding, top_k=3, language="id"):
            return [
                {
                    "hadith_id": "weak",
                    "title": "Hadis jauh",
                    "hadeeth": "Teks hadis.",
                    "score": 0.2,
                }
            ]

    class FakeEmbeddings:
        async def embed_query(self, text: str) -> list[float]:
            return [0.1, 0.2, 0.3]

    class HadithRetriever(VectorRetriever):
        embeddings = FakeEmbeddings()

    llm = SequenceLLM(
        [
            QalbuResponse(
                answer=(
                    "Rasa hampa itu bisa terasa berat. Ayat ini mengajak hati mengingat Allah. "
                    "Dalam tafsir yang tersedia, zikir mencakup tasbih dan tahmid."
                ),
                references=[QuranReference(parent_id=SOURCE_ID)],
            )
        ]
    )
    rag = build_rag(HadithRetriever(WeakHadithRepository()), llm)

    result = await first_response(rag, "Aku merasa hampa")

    assert result["mode"] == "grounded_reflection"
    assert result["hadiths"] == []
