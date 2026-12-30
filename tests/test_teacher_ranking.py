import asyncio
import sys
from typing import Any

import pytest

from app.rag.query_processing import enrich_query
from training.distill_margins import EMBED_BATCH
from training.teacher_ranking import (
    _embed_with_retry,
    _print_stats,
    compute_teacher_rankings,
    parse_args,
    rank_teacher_chunks,
)


class FakeEmbed:
    def __init__(self, vectors: dict[str, list[float]]) -> None:
        self.vectors = vectors
        self.calls: list[list[str]] = []

    async def __call__(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [self.vectors[text] for text in texts]


def _row(raw: str, positive: str, parent: str = "parent-pos") -> dict[str, Any]:
    return {
        "raw_query": raw,
        "processed_query": enrich_query(raw)[0],
        "positive_chunk_id": positive,
        "positive_text": "teks positif",
        "target_parent_id": parent,
        "source_chunk_type": "translation",
        "split": "train",
    }


def _chunk(chunk_id: str, content: str, parent: str = "parent-pos") -> dict[str, Any]:
    return {
        "id": chunk_id,
        "content": content,
        "parent_id": parent,
        "chunk_type": "translation",
    }


def test_rank_teacher_chunks_orders_by_cosine_and_truncates():
    chunks = [
        ("c_far", [10.0, 5.0]),
        ("c_near", [0.2, 0.0]),
        ("c_side", [0.0, 3.0]),
        ("c_mid", [1.0, 1.0]),
    ]

    ranked = rank_teacher_chunks(
        [[1.0, 0.0]],
        [chunk_id for chunk_id, _ in chunks],
        [vector for _, vector in chunks],
        top_k=2,
    )

    assert [chunk_id for chunk_id, _ in ranked[0]] == ["c_near", "c_far"]
    assert ranked[0][0][1] == pytest.approx(1.0)
    assert ranked[0][1][1] == pytest.approx(10 / (125**0.5))

    full = rank_teacher_chunks(
        [[1.0, 0.0]],
        [chunk_id for chunk_id, _ in chunks],
        [vector for _, vector in chunks],
        top_k=10,
    )
    assert [chunk_id for chunk_id, _ in full[0]] == [
        "c_near",
        "c_far",
        "c_mid",
        "c_side",
    ]

    single = rank_teacher_chunks(
        [[1.0, 0.0]],
        [chunk_id for chunk_id, _ in chunks],
        [vector for _, vector in chunks],
        top_k=1,
    )
    assert len(single[0]) == 1


def test_rank_teacher_chunks_handles_empty_and_bad_vectors():
    assert rank_teacher_chunks([], ["c1"], [[1.0, 0.0]], top_k=1) == []
    assert rank_teacher_chunks([[1.0, 0.0]], [], [], top_k=1) == [[]]
    with pytest.raises(ValueError, match="top_k"):
        rank_teacher_chunks([[1.0, 0.0]], ["c1"], [[1.0, 0.0]], top_k=0)
    with pytest.raises(ValueError, match="same length"):
        rank_teacher_chunks([[1.0, 0.0]], ["c1"], [[1.0, 0.0, 0.0]], top_k=1)
    with pytest.raises(ValueError, match="zero norm"):
        rank_teacher_chunks([[0.0, 0.0]], ["c1"], [[1.0, 0.0]], top_k=1)
    with pytest.raises(ValueError, match="unique"):
        rank_teacher_chunks(
            [[1.0, 0.0]], ["c1", "c1"], [[1.0, 0.0], [0.0, 1.0]], top_k=1
        )
    with pytest.raises(ValueError, match="same length"):
        rank_teacher_chunks([[1.0, 0.0]], ["c1"], [], top_k=1)


def test_compute_teacher_rankings_positive_rank_spans_full_corpus():
    rows = [_row("Aku merasa hampa", positive="c3", parent="parent-3")]
    chunks = [
        _chunk("c1", "teks satu", "parent-1"),
        _chunk("c2", "teks dua", "parent-2"),
        _chunk("c3", "teks tiga", "parent-3"),
        _chunk("c4", "teks empat", "parent-4"),
    ]
    query = rows[0]["processed_query"]
    fake = FakeEmbed(
        {
            query: [1.0, 0.0],
            "teks satu": [1.0, 0.0],
            "teks dua": [0.8, 0.6],
            "teks tiga": [0.6, 0.8],
            "teks empat": [0.0, 1.0],
        }
    )

    rankings = asyncio.run(compute_teacher_rankings(rows, chunks, fake, top_k=1))

    assert len(rankings) == 1
    ranking = rankings[0]
    assert ranking["raw_query"] == "Aku merasa hampa"
    assert ranking["positive_chunk_id"] == "c3"
    assert ranking["target_parent_id"] == "parent-3"
    assert ranking["positive_rank"] == 3
    assert ranking["positive_in_topk"] is False
    assert ranking["teacher_positive_cosine"] == pytest.approx(0.6)
    assert ranking["topk"] == [
        {"chunk_id": "c1", "parent_id": "parent-1", "cosine": pytest.approx(1.0)}
    ]

    wide = asyncio.run(compute_teacher_rankings(rows, chunks, fake, top_k=8))
    assert wide[0]["positive_in_topk"] is True
    assert [hit["chunk_id"] for hit in wide[0]["topk"]] == ["c1", "c2", "c3", "c4"]


def test_compute_teacher_rankings_dedupes_texts_and_batches_16():
    rows = [_row(f"Aku cemas nomor {index}", f"c_pos_{index}") for index in range(20)]
    chunks = [
        _chunk(f"c_pos_{index}", f"teks {index}") for index in range(20)
    ]
    chunks.append(_chunk("c_dup_a", "teks sama"))
    chunks.append(_chunk("c_dup_b", "teks sama"))
    vectors: dict[str, list[float]] = {"teks sama": [0.0, 1.0]}
    for index, row in enumerate(rows):
        vectors[row["processed_query"]] = [1.0, float(index)]
        vectors[f"teks {index}"] = [1.0, 1.0]
    fake = FakeEmbed(vectors)

    rankings = asyncio.run(compute_teacher_rankings(rows, chunks, fake, top_k=3))

    assert len(rankings) == 20
    assert all(len(call) <= EMBED_BATCH for call in fake.calls)
    assert [len(call) for call in fake.calls] == [16, 4, 16, 5]
    embedded = [text for call in fake.calls for text in call]
    assert embedded.count("teks sama") == 1
    assert embedded.count(rows[0]["processed_query"]) == 1


def test_compute_teacher_rankings_rejects_missing_chunk_and_bad_row():
    fake = FakeEmbed({})
    with pytest.raises(ValueError, match="Missing chunk missing"):
        asyncio.run(
            compute_teacher_rankings(
                [_row("Aku cemas", "missing")],
                [_chunk("c1", "teks")],
                fake,
            )
        )
    with pytest.raises(ValueError, match="missing required fields"):
        asyncio.run(
            compute_teacher_rankings(
                [{"raw_query": "Aku cemas"}],
                [_chunk("c1", "teks")],
                fake,
            )
        )
    assert fake.calls == []

    rows = [_row("Aku cemas", "c1")]

    class ShortEmbed:
        async def __call__(self, texts: list[str]) -> list[list[float]]:
            return []

    with pytest.raises(ValueError, match="wrong number of vectors"):
        asyncio.run(
            compute_teacher_rankings(
                rows,
                [_chunk("c1", "teks")],
                ShortEmbed(),
                top_k=1,
            )
        )
    with pytest.raises(ValueError, match="no chunks"):
        asyncio.run(compute_teacher_rankings(rows, [], fake))


def test_compute_teacher_rankings_empty_rows_skips_embedding():
    fake = FakeEmbed({})
    assert asyncio.run(compute_teacher_rankings([], [_chunk("c1", "teks")], fake)) == []
    assert fake.calls == []


def test_embed_with_retry_retries_runtime_error_then_succeeds(monkeypatch):
    slept: list[float] = []

    async def fake_sleep(delay: float) -> None:
        slept.append(delay)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    attempts = {"count": 0}

    async def flaky(texts: list[str]) -> list[list[float]]:
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise RuntimeError("overloaded")
        return [[1.0, 0.0] for _ in texts]

    assert asyncio.run(_embed_with_retry(flaky, ["x"], attempts=4)) == [[1.0, 0.0]]
    assert attempts["count"] == 3
    assert slept == [2, 4]


def test_embed_with_retry_gives_up_after_four_attempts(monkeypatch):
    async def fake_sleep(delay: float) -> None:
        return None

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    attempts = {"count": 0}

    async def broken(texts: list[str]) -> list[list[float]]:
        attempts["count"] += 1
        raise RuntimeError("down")

    with pytest.raises(RuntimeError, match="down"):
        asyncio.run(_embed_with_retry(broken, ["x"], attempts=4))
    assert attempts["count"] == 4


def test_parse_args_defaults_and_override():
    args = parse_args([])
    assert args.pairs.name == "query_pairs_v2.jsonl"
    assert args.out.name == "teacher_topk_v2.jsonl"
    assert args.top_k == 8
    assert parse_args(["--top-k", "3"]).top_k == 3
    with pytest.raises(SystemExit):
        parse_args(["--top-k", "0"])


def test_print_stats_reports_topk_containment(capsys):
    rankings = [
        {
            "positive_rank": 1,
            "target_parent_id": "p1",
            "topk": [{"parent_id": "p1"}],
        },
        {
            "positive_rank": 3,
            "target_parent_id": "p2",
            "topk": [{"parent_id": "p9"}],
        },
    ]

    _print_stats(rankings)

    out = capsys.readouterr().out
    assert "rows: 2" in out
    assert "mean positive_rank: 2.00" in out
    assert "median positive_rank: 2.00" in out
    assert "positive in top-1: 1 (50.0%)" in out
    assert "positive in top-8: 2 (100.0%)" in out
    assert "top-1 parent == target_parent_id: 1 (50.0%)" in out


def test_teacher_ranking_imports_without_torch():
    import training.teacher_ranking

    assert training.teacher_ranking is not None
    assert "torch" not in sys.modules
    assert "sentence_transformers" not in sys.modules
