from collections.abc import AsyncIterator
from typing import Any

import pytest

from app.core.config import Settings
from app.models.chat import ChatHistoryItem, ChatRequest
from app.rag.pipeline import QalbuRAG
from app.rag.runtime import build_rag_pipeline
from scripts.telegram_bot import (
    MAX_QUERY_CHARS,
    allowed_chat_ids,
    answer_message,
    format_reply,
    split_message,
)


class FakeRAG:
    def __init__(self, events: list[tuple[str, dict[str, Any]]]) -> None:
        self.events = events
        self.requests: list[ChatRequest] = []

    async def stream_events(
        self, request: ChatRequest, request_id: str
    ) -> AsyncIterator[tuple[str, dict[str, Any]]]:
        self.requests.append(request)
        for event in self.events:
            yield event


def test_crisis_reply_keeps_message_and_phone_link():
    text = format_reply(
        "crisis",
        {
            "message": "Segera cari bantuan.",
            "crisis_line": "Layanan darurat",
            "tel": "tel:112",
        },
    )
    assert "Segera cari bantuan." in text
    assert "Layanan darurat: tel:112" in text


def test_grounded_reply_lists_sources_and_escapes_html():
    text = format_reply(
        "response",
        {
            "answer": "Rasa cemas <b>itu nyata</b>.",
            "evidence": [
                {
                    "parent_id": "p1",
                    "surah_name": "Al-Baqarah",
                    "ayah_start": 286,
                    "ayah_end": 286,
                    "translation": "Allah tidak membebani <seseorang>.",
                }
            ],
            "safety_note": "Bukan pengganti profesional.",
        },
    )
    assert "Rasa cemas &lt;b&gt;itu nyata&lt;/b&gt;." in text
    assert "<b>Sumber:</b>" in text
    assert "Ayah" not in text
    assert "Al-Baqarah 286: Allah tidak membebani &lt;seseorang&gt;." in text
    assert "Bukan pengganti profesional." in text


def test_split_message_respects_limit_on_line_boundaries():
    text = "\n".join(f"baris {index} " + "x" * 40 for index in range(30))
    chunks = split_message(text, limit=300)
    assert all(len(chunk) <= 300 for chunk in chunks)
    assert "\n".join(chunks).replace("\n", "") == text.replace("\n", "")


@pytest.mark.asyncio
async def test_answer_message_rejects_overlong_query_before_pipeline_call():
    history: list[ChatHistoryItem] = []
    reply = await answer_message(
        object(), "a" * (MAX_QUERY_CHARS + 1), "tg-test", history
    )  # type: ignore[arg-type]
    assert reply == f"Pesan maksimal {MAX_QUERY_CHARS} karakter."
    assert history == []


@pytest.mark.asyncio
async def test_answer_message_sends_and_records_history():
    rag = FakeRAG([("response", {"answer": "jawaban", "evidence": []}), ("done", {})])
    history: list[ChatHistoryItem] = []

    first = await answer_message(rag, "apa itu sabar", "tg-1", history)  # type: ignore[arg-type]
    assert first == "jawaban"
    assert [(item.role, item.content) for item in history] == [
        ("user", "apa itu sabar"),
        ("assistant", "jawaban"),
    ]

    second = await answer_message(rag, "lanjut", "tg-2", history)  # type: ignore[arg-type]
    assert second == "jawaban"
    assert rag.requests[0].history == []
    assert [(item.role, item.content) for item in rag.requests[1].history] == [
        ("user", "apa itu sabar"),
        ("assistant", "jawaban"),
    ]


@pytest.mark.asyncio
async def test_answer_message_caps_history_at_six_items():
    rag = FakeRAG([])
    history: list[ChatHistoryItem] = []
    for index in range(4):
        rag.events = [("response", {"answer": f"jawaban {index}"})]
        await answer_message(rag, f"tanya {index}", f"tg-{index}", history)  # type: ignore[arg-type]

    assert [item.content for item in history] == [
        "tanya 1",
        "jawaban 1",
        "tanya 2",
        "jawaban 2",
        "tanya 3",
        "jawaban 3",
    ]
    assert [item.content for item in rag.requests[-1].history] == [
        "tanya 0",
        "jawaban 0",
        "tanya 1",
        "jawaban 1",
        "tanya 2",
        "jawaban 2",
    ]


@pytest.mark.asyncio
async def test_answer_message_does_not_record_crisis_scope_or_missing_answer():
    history: list[ChatHistoryItem] = []

    crisis = FakeRAG(
        [("crisis", {"message": "Segera cari bantuan.", "tel": "tel:112"}), ("done", {})]
    )
    crisis_reply = await answer_message(
        crisis,  # type: ignore[arg-type]
        "ingin menyakiti diri",
        "tg-c",
        history,
    )
    assert "Segera cari bantuan." in crisis_reply
    assert history == []

    scope = FakeRAG(
        [("response", {"answer": "Di luar cakupan.", "mode": "scope_limit"}), ("done", {})]
    )
    scope_reply = await answer_message(
        scope,  # type: ignore[arg-type]
        "resep kue",
        "tg-s",
        history,
    )
    assert scope_reply == "Di luar cakupan."
    assert history == []

    empty = FakeRAG(
        [("response", {"answer": "", "mode": "grounded_reflection"}), ("done", {})]
    )
    await answer_message(empty, "apa itu sabar", "tg-e", history)  # type: ignore[arg-type]
    assert history == []


def test_shared_runtime_builds_full_pipeline():
    pipeline = build_rag_pipeline(
        Settings(_env_file=None, opencode_api_key="test-key"), object()
    )  # type: ignore[arg-type]
    assert isinstance(pipeline, QalbuRAG)


def test_allowed_chat_ids_parses_csv_and_rejects_malformed_values():
    settings = Settings(
        _env_file=None, telegram_allowed_chat_ids="123, -456, 789,"
    )
    assert allowed_chat_ids(settings) == {123, -456, 789}
    assert allowed_chat_ids(Settings(_env_file=None)) == set()
    for bad in ("abc", "@channel", "123, abc", " ", ","):
        with pytest.raises(ValueError):
            allowed_chat_ids(
                Settings(_env_file=None, telegram_allowed_chat_ids=bad)
            )


def test_split_message_does_not_cut_html_entities_or_tags():
    text = ("&amp;<b>" + "a" * 40) * 20
    chunks = split_message(text, limit=90)
    assert "".join(chunks) == text
    assert all(len(chunk) <= 90 for chunk in chunks)
    for chunk in chunks:
        assert not chunk.endswith(("&", "&a", "&am", "<", "<b"))
        assert chunk.count("<") == chunk.count(">")
