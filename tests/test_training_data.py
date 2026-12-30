import json
import tempfile
from pathlib import Path

import pytest

from app.rag.query_processing import enrich_query
from training.data import (
    dedupe_query_rows,
    eligible_training_chunks,
    is_near_duplicate,
    load_locked_parents,
    read_jsonl,
    validate_query_row,
    validate_triplet,
    write_jsonl,
)
from training.prompts import (
    QUERY_PROMPT_VERSION,
    SYNTHETIC_QUERY_SYSTEM_PROMPT,
    build_query_prompt,
    strip_chunk_heading,
)


def _row(raw: str = "Aku merasa cemas dan gelisah") -> dict[str, object]:
    return {
        "raw_query": raw,
        "processed_query": enrich_query(raw)[0],
        "positive_chunk_id": "parent-1:tafsir",
        "positive_text": "Isi chunk positif.",
        "target_parent_id": "parent-1",
        "source_chunk_type": "tafsir",
        "split": "train",
    }


def _triplet(raw: str = "Aku merasa cemas dan gelisah") -> dict[str, object]:
    return {
        **_row(raw),
        "negative_chunk_id": "parent-2:tafsir",
        "negative_text": "Isi chunk negatif.",
        "negative_parent_id": "parent-2",
    }


def test_strip_chunk_heading_handles_named_and_legacy_headings():
    legacy = "Surah 39, ayat 53\nTafsir Kemenag:\nJangan berputus asa dari rahmat Allah."
    named = (
        "Surah Al-Baqarah (2), ayat 45\nTerjemahan Kemenag:\n"
        "Mohonlah pertolongan dengan sabar dan salat."
    )
    themes = "Surah Al-Baqarah (2), ayat 45\nKategori kesehatan mental: kecemasan"

    stripped_legacy = strip_chunk_heading(legacy)
    stripped_named = strip_chunk_heading(named)

    assert "Jangan berputus asa" in stripped_legacy
    assert "Surah" not in stripped_legacy
    assert "39:53" not in stripped_legacy
    assert "Tafsir Kemenag:" not in stripped_legacy
    assert stripped_named == "Mohonlah pertolongan dengan sabar dan salat."
    assert strip_chunk_heading(themes) == "kecemasan"


def test_prompt_strips_surah_heading_and_requires_no_numbers():
    content = (
        "Surah 39, ayat 53\nTafsir Kemenag:\n"
        "Allah melarang hamba-Nya berputus asa dari rahmat-Nya."
    )

    system, user = build_query_prompt("tafsir", content, 3)

    assert system == SYNTHETIC_QUERY_SYSTEM_PROMPT
    assert "Indonesia" in system
    assert "orang pertama" in system
    assert "nomor surah" in system and "nomor ayat" in system
    assert "Allah melarang hamba-Nya" in user
    assert "Surah" not in user
    assert "39:53" not in user
    assert "Tafsir Kemenag:" not in user
    assert '"queries"' in user
    assert "3" in user


def test_query_prompt_v2_tightens_user_voice_and_no_verse_rules():
    assert QUERY_PROMPT_VERSION == "qalbu-query-gen-v2"
    assert "4-14 kata" in SYNTHETIC_QUERY_SYSTEM_PROMPT
    assert "orang pertama" in SYNTHETIC_QUERY_SYSTEM_PROMPT
    assert "nomor surah" in SYNTHETIC_QUERY_SYSTEM_PROMPT
    assert "nomor ayat" in SYNTHETIC_QUERY_SYSTEM_PROMPT
    assert "diagnosis medis" in SYNTHETIC_QUERY_SYSTEM_PROMPT
    assert "lebih dari empat kata" in SYNTHETIC_QUERY_SYSTEM_PROMPT


def test_themes_prompt_uses_mental_health_categories_without_heading():
    content = (
        "Surah Al-Baqarah (2), ayat 45\n"
        "Kategori kesehatan mental: doa_pertolongan, syukur_nikmat"
    )

    system, user = build_query_prompt("themes", content, 4)

    assert system == SYNTHETIC_QUERY_SYSTEM_PROMPT
    assert "doa pertolongan" in user and "syukur nikmat" in user
    assert "kategori kesehatan mental" in user
    assert "Surah" not in user
    assert "2:45" not in user
    assert "4" in user
    assert '"queries"' in user


def test_eligible_chunks_includes_themes_and_excludes_locked_parents():
    chunks = [
        {
            "id": "p1:translation",
            "parent_id": "p1",
            "chunk_type": "translation",
            "content": "Terjemahan satu",
            "metadata": {"verse_key": "2:45"},
        },
        {
            "id": "p1:tafsir",
            "parent_id": "p1",
            "chunk_type": "tafsir",
            "content": "Tafsir satu",
            "metadata": {"verse_key": "2:45"},
        },
        {
            "id": "p1:themes",
            "parent_id": "p1",
            "chunk_type": "themes",
            "content": "Tema satu",
            "metadata": {"verse_key": "2:45"},
        },
        {
            "id": "p2:translation",
            "parent_id": "p2",
            "chunk_type": "translation",
            "content": "Terjemahan dua",
            "metadata": {"verse_key": "39:53"},
        },
        {
            "id": "p2:arabic",
            "parent_id": "p2",
            "chunk_type": "arabic",
            "content": "Arab dua",
            "metadata": {"verse_key": "39:53"},
        },
        {
            "id": "p3:themes",
            "parent_id": "p3",
            "chunk_type": "themes",
            "content": "Tema tiga",
            "metadata": {"verse_key": "13:28"},
        },
        {
            "id": "p4:tafsir",
            "parent_id": "p4",
            "chunk_type": "tafsir",
            "content": "Tafsir empat",
            "metadata": {"verse_key": "13:28"},
        },
    ]

    eligible = eligible_training_chunks(chunks, {"2:45"})

    assert [chunk["id"] for chunk in eligible] == [
        "p2:translation",
        "p3:themes",
        "p4:tafsir",
    ]


def test_dedupe_drops_exact_near_duplicate_and_eval_duplicate():
    rows = [
        {"raw_query": "Aku merasa sangat cemas hari ini", "processed_query": "p1"},
        {"raw_query": "aku   MERASA sangat cemas hari ini", "processed_query": "p2"},
        {
            "raw_query": "Aku merasa hampa dan kehilangan arah hidupku",
            "processed_query": "p3",
        },
        {
            "raw_query": "Aku merasa hampa dan kehilangan arah hidup",
            "processed_query": "p4",
        },
        {"raw_query": "Aku capek sekali dan ingin menyerah", "processed_query": "p5"},
        {"raw_query": "Aku ingin bertaubat dari dosaku", "processed_query": "p6"},
    ]

    assert is_near_duplicate("Aku Cemas  Sekali", "aku cemas sekali")
    assert is_near_duplicate(
        "Aku merasa hampa dan kehilangan arah hidup",
        "Aku merasa hampa dan kehilangan arah hidupku",
    )
    assert not is_near_duplicate("Aku cemas", "Aku ingin bertaubat")

    kept = dedupe_query_rows(rows, ["Aku ingin bertaubat dari dosaku"])

    kept_queries = [row["raw_query"] for row in kept]
    assert kept_queries == [
        "Aku merasa sangat cemas hari ini",
        "Aku merasa hampa dan kehilangan arah hidupku",
        "Aku capek sekali dan ingin menyerah",
    ]


def test_validate_query_row_requires_processed_query_from_enrich():
    valid = _row()
    validate_query_row(valid)

    with pytest.raises(ValueError):
        validate_query_row({**valid, "processed_query": "aku merasa cemas dan gelisah"})
    with pytest.raises(ValueError):
        validate_query_row({key: value for key, value in valid.items() if key != "split"})


def test_validate_triplet_rejects_negative_same_chunk_or_parent():
    valid = _triplet()
    validate_triplet(valid)

    with pytest.raises(ValueError):
        validate_triplet({**valid, "negative_chunk_id": valid["positive_chunk_id"]})
    with pytest.raises(ValueError):
        validate_triplet({**valid, "negative_parent_id": valid["target_parent_id"]})
    with pytest.raises(ValueError):
        validate_triplet(
            {key: value for key, value in valid.items() if key != "negative_text"}
        )


def test_read_write_jsonl_and_load_locked_parents():
    with tempfile.TemporaryDirectory() as directory:
        tmp_path = Path(directory)
        path = tmp_path / "rows.jsonl"
        rows = [{"a": 1, "teks": "aya"}, {"a": 2, "teks": "b"}]

        write_jsonl(path, rows)

        assert read_jsonl(path) == rows
        assert path.read_text(encoding="utf-8").splitlines() == [
            json.dumps(row, ensure_ascii=False) for row in rows
        ]

        locked_a = tmp_path / "a.json"
        locked_b = tmp_path / "b.json"
        locked_a.write_text(
            json.dumps({"cases": [{"query": "q", "expected": ["39:53"]}]}),
            encoding="utf-8",
        )
        locked_b.write_text(
            json.dumps(
                {
                    "cases": [
                        {"query": "r", "expected": ["2:45", "2:153"]},
                        {"expected": []},
                    ]
                }
            ),
            encoding="utf-8",
        )
        assert load_locked_parents([locked_a, locked_b]) == {"39:53", "2:45", "2:153"}
