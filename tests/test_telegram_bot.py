import pytest

from app.core.config import Settings
from app.rag.pipeline import QalbuRAG
from app.rag.runtime import build_rag_pipeline
from scripts.telegram_bot import (
    allowed_chat_ids,
    answer_message,
    format_reply,
    split_message,
)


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
    reply = await answer_message(object(), "a" * 501, "tg-test")  # type: ignore[arg-type]
    assert reply == "Pesan maksimal 500 karakter."


def test_shared_runtime_builds_full_pipeline():
    pipeline = build_rag_pipeline(Settings(_env_file=None), object())  # type: ignore[arg-type]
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
