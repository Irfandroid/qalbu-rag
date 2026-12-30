from app.models.quran import QuranDocument
from app.rag.citation_validator import source_status, translation_name
from app.rag.context_builder import build_context
from scripts.islamhouse.hadeethenc import normalize_hadith
from scripts.islamhouse.quranenc import build_rows

TRANSLATION = {
    "key": "indonesian_affairs",
    "title": "Indonesian Translation - Ministry of Religious Affairs",
    "version": "1.0.1",
    "language_iso_code": "id",
    "last_update": 1750665512,
}


def test_quranenc_rows_keep_exact_text_and_attribution_metadata():
    ayat = [
        {
            "id": "1",
            "sura": "1",
            "aya": "1",
            "arabic_text": "ARABIC AS PUBLISHED",
            "translation": "  Teks terjemahan persis dari API.  ",
            "footnotes": "",
        }
    ]

    rows = build_rows(TRANSLATION, {"1": "Al-Fatihah"}, ayat, "qalbu-quranenc-id-v1")

    document, chunks = rows[0]
    assert document["translation"] == "  Teks terjemahan persis dari API.  "
    metadata = document["metadata"]
    assert metadata["source_provider"] == "quranenc"
    assert metadata["attribution"] == "Sumber: QuranEnc.com"
    assert metadata["translation_name"] == TRANSLATION["title"]
    assert metadata["translation_version"] == "1.0.1"
    assert metadata["islamhouse_source"] is True
    assert {chunk["chunk_type"] for chunk in chunks} == {"arabic", "translation"}
    assert all(chunk["metadata"]["islamhouse_source"] is True for chunk in chunks)


def test_quranenc_source_status_and_translation_name_include_version():
    document = QuranDocument(
        id="qalbu-quranenc-id-v1-001-001",
        surah_number=1,
        surah_name="Al-Fatihah",
        ayah_start=1,
        ayah_end=1,
        translation="Teks terjemahan.",
        source={"quran": "QuranEnc.com", "translation": TRANSLATION["title"]},
        metadata={
            "source_provider": "quranenc",
            "source_authority": "QuranEnc.com",
            "translation_name": TRANSLATION["title"],
            "translation_version": "1.0.1",
        },
    )

    assert source_status(document) == "Sumber: QuranEnc.com"
    assert translation_name(document.metadata) == f"{TRANSLATION['title']} (versi 1.0.1)"
    context = build_context([document])
    assert "SUMBER: QuranEnc.com" in context
    assert "versi: 1.0.1" in context
    assert "dilarang menerjemahkan, meringkas, atau menjelaskan" in context


def test_hadeethenc_normalization_keeps_exact_text_and_attribution():
    payload = {
        "id": "66535",
        "title": "Judul hadis persis",
        "hadeeth": "Teks hadis persis dari API.",
        "explanation": "Penjelasan persis.",
        "grade": "Hadis sahih.",
        "attribution": "Kami meriwayatkannya.",
        "hints": ["Faedah satu"],
        "categories": ["5"],
    }

    row = normalize_hadith(payload, "id")

    assert row["hadeeth"] == payload["hadeeth"]
    assert row["explanation"] == payload["explanation"]
    assert row["source"] == "HadeethEnc.com"
    assert row["metadata"]["source_attribution"] == "Sumber: HadeethEnc.com"
    assert row["metadata"]["source_provider"] == "hadeethenc"
    assert row["source_url"] == "https://hadeethenc.com/id/browse/hadith/66535"


def test_hadeethenc_source_status():
    document = QuranDocument(
        id="hadeethenc-id-66535",
        surah_number=1,
        surah_name="Hadis",
        ayah_start=1,
        ayah_end=1,
        translation="Teks hadis.",
        source={"quran": "HadeethEnc.com"},
        metadata={"source_provider": "hadeethenc", "source_authority": "HadeethEnc.com"},
    )

    assert source_status(document) == "Sumber: HadeethEnc.com"
