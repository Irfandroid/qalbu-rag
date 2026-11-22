from app.models.quran import QuranDocument
from app.rag.context_builder import TRUNCATION_MARKER, build_context


def source(identifier: str, tafsir: str) -> QuranDocument:
    return QuranDocument(
        id=identifier,
        surah_number=2,
        surah_name="Al-Baqarah",
        ayah_start=286,
        ayah_end=286,
        translation="Allah tidak membebani seseorang melampaui kemampuannya.",
        tafsir=tafsir,
        themes=["capacity"],
        source={"quran": "Kemenag"},
        metadata={"translation_language": "id", "translation_name": "Kemenag"},
    )


def test_context_is_bounded_and_marks_truncation():
    context = build_context(
        [source("first", "kata " * 200), source("second", "tafsir kedua")],
        max_context_tokens=120,
    )

    assert "SOURCE 1" in context and "SOURCE 2" in context
    assert "PARENT_ID: first" in context
    assert TRUNCATION_MARKER in context
    assert "do not quote" in context
