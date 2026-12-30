from app.rag.query_processing import enrich_query
from training.data import validate_triplet
from training.mine_negatives import mine_negatives


def _row(
    raw: str = "Aku merasa cemas dan gelisah",
    positive_id: str = "p1:tafsir",
    parent_id: str = "p1",
) -> dict[str, object]:
    return {
        "raw_query": raw,
        "processed_query": enrich_query(raw)[0],
        "positive_chunk_id": positive_id,
        "positive_text": "Teks positif.",
        "target_parent_id": parent_id,
        "source_chunk_type": "tafsir",
        "split": "train",
    }


def _chunk(chunk_id: str, parent_id: str, content: str) -> dict[str, object]:
    return {
        "id": chunk_id,
        "parent_id": parent_id,
        "chunk_type": chunk_id.rsplit(":", 1)[-1],
        "content": content,
        "metadata": {"verse_key": "39:53"},
    }


def test_mine_negatives_skips_same_parent_and_positive_chunk():
    row = _row()
    chunks = [
        _chunk("p1:tafsir", "p1", "Teks positif."),
        _chunk("p1:translation", "p1", "Teks saudara satu parent."),
        _chunk("p2:tafsir", "p2", "Teks ayat lain."),
    ]
    vectors = {
        "query: " + str(row["processed_query"]): [1.0, 0.0],
        "passage: Teks positif.": [0.99, 0.1],
        "passage: Teks saudara satu parent.": [1.0, 0.0],
        "passage: Teks ayat lain.": [0.8, 0.6],
    }

    def encode(texts: list[str]) -> list[list[float]]:
        return [vectors[text] for text in texts]

    triplets = mine_negatives([row], chunks, encode, negatives_per_query=1)

    assert len(triplets) == 1
    triplet = triplets[0]
    assert triplet["negative_chunk_id"] == "p2:tafsir"
    assert triplet["negative_parent_id"] == "p2"
    assert triplet["negative_text"] == "Teks ayat lain."
    assert triplet["positive_chunk_id"] == "p1:tafsir"
    assert triplet["processed_query"] == row["processed_query"]
    validate_triplet(triplet)


def test_mine_negatives_emits_requested_count_and_respects_candidate_limit():
    row = _row()
    chunks = [
        _chunk("p1:tafsir", "p1", "Teks positif."),
        _chunk("p2:tafsir", "p2", "Teks kedua."),
        _chunk("p3:tafsir", "p3", "Teks ketiga."),
    ]
    vectors = {
        "query: " + str(row["processed_query"]): [1.0, 0.0],
        "passage: Teks positif.": [1.0, 0.0],
        "passage: Teks kedua.": [0.9, 0.3],
        "passage: Teks ketiga.": [0.8, 0.6],
    }

    def encode(texts: list[str]) -> list[list[float]]:
        return [vectors[text] for text in texts]

    one = mine_negatives([row], chunks, encode, negatives_per_query=1)
    assert len(one) == 1
    assert one[0]["negative_chunk_id"] == "p2:tafsir"

    two = mine_negatives(
        [row], chunks, encode, negatives_per_query=2, candidate_top_k=3
    )
    assert [triplet["negative_chunk_id"] for triplet in two] == [
        "p2:tafsir",
        "p3:tafsir",
    ]

    limited = mine_negatives(
        [row], chunks, encode, negatives_per_query=2, candidate_top_k=1
    )
    assert limited == []


def test_mine_negatives_passes_e5_prefixes_to_encoder():
    row = _row()
    chunks = [
        _chunk("p1:tafsir", "p1", "Teks positif."),
        _chunk("p2:tafsir", "p2", "Teks negatif."),
    ]
    recorded: list[str] = []

    def encode(texts: list[str]) -> list[list[float]]:
        recorded.extend(texts)
        return [
            [1.0, 0.0] if text.startswith("query: ") else [0.5, 0.5]
            for text in texts
        ]

    triplets = mine_negatives([row], chunks, encode, negatives_per_query=1)

    assert len(triplets) == 1
    assert f"query: {row['processed_query']}" in recorded
    assert all(f"passage: {chunk['content']}" in recorded for chunk in chunks)
