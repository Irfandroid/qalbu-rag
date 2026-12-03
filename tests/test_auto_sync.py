from typing import Any

from scripts.kemenag.auto_sync import keys_with_changes


class Provider:
    name = "jina"
    model = "jina-test"

    def fingerprint(self, content: str) -> str:
        return f"fp:{content}"


def document(translation: str = "Terjemahan") -> dict[str, Any]:
    return {
        "id": "qalbu-kemenag-v1-001-001",
        "surah_number": 1,
        "surah_name": "Al-Fatihah",
        "ayah_start": 1,
        "ayah_end": 1,
        "arabic_text": "بسم الله",
        "translation": translation,
        "tafsir": "Tafsir",
        "themes": ["harapan"],
        "source": {"quran": "Quran Kemenag"},
        "metadata": {"source_provider": "official_portal", "mental_health_categories": []},
        "corpus": "qalbu-kemenag-v1",
    }


def chunk() -> dict[str, Any]:
    return {
        "id": "qalbu-kemenag-v1-001-001:translation",
        "parent_id": "qalbu-kemenag-v1-001-001",
        "chunk_type": "translation",
        "content": "Terjemahan",
        "embedding_provider": "jina",
        "embedding_model": "jina-test",
        "embedding_fingerprint": "fp:Terjemahan",
    }


def changed(rows, documents, chunks) -> list[str]:
    return keys_with_changes(rows, documents, chunks, Provider())


def test_unchanged_verse_needs_no_update():
    assert changed([("1:1", document(), [chunk()])], [document()], [chunk()]) == []


def test_extra_stored_metadata_does_not_force_an_update():
    stored = document()
    stored["metadata"] = {
        **stored["metadata"],
        "category_manifest_version": "v2",
    }
    assert changed([("1:1", document(), [chunk()])], [stored], [chunk()]) == []


def test_changed_translation_forces_an_update():
    assert changed(
        [("1:1", document("Terjemahan baru"), [chunk()])],
        [document()],
        [chunk()],
    ) == ["1:1"]


def test_changed_chunk_content_forces_an_update():
    stored = chunk()
    stored["content"] = "Terjemahan lama"
    stored["embedding_fingerprint"] = "fp:Terjemahan lama"
    assert changed(
        [("1:1", document(), [chunk()])],
        [document()],
        [stored],
    ) == ["1:1"]


def test_stale_fingerprint_forces_an_update():
    stored = chunk()
    stored["embedding_fingerprint"] = "fp:model-lama"
    assert changed(
        [("1:1", document(), [chunk()])],
        [document()],
        [stored],
    ) == ["1:1"]


def test_missing_chunk_or_document_forces_an_update():
    assert changed([("1:1", document(), [chunk()])], [document()], []) == ["1:1"]
    assert changed([("1:1", document(), [chunk()])], [], [chunk()]) == ["1:1"]


def test_old_embedding_model_forces_an_update():
    stored = chunk()
    stored["embedding_model"] = "old-model"
    assert changed(
        [("1:1", document(), [chunk()])],
        [document()],
        [stored],
    ) == ["1:1"]
