import asyncio

import pytest

from training.distill_margins import (
    EMBED_BATCH,
    _embed_with_retry,
    compute_teacher_margins,
    parse_args,
)


def _row(
    processed_query: str,
    positive: str = "pos",
    negative: str = "neg",
    raw: str | None = None,
) -> dict[str, object]:
    return {
        "raw_query": raw if raw is not None else processed_query,
        "processed_query": processed_query,
        "positive_chunk_id": positive,
        "negative_chunk_id": negative,
    }


class FakeEmbed:
    def __init__(self, vectors: dict[str, list[float]]) -> None:
        self.vectors = vectors
        self.calls: list[list[str]] = []

    async def __call__(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [self.vectors[text] for text in texts]


def test_compute_teacher_margins_dedupes_and_returns_every_row():
    rows = [
        _row("q1", positive="c_pos", negative="c_neg"),
        _row("q1", positive="c_pos", negative="c_other"),
    ]
    chunk_texts = {
        "c_pos": "teks positif",
        "c_neg": "teks negatif",
        "c_other": "teks lain",
        "c_unused": "tidak dirujuk",
    }
    fake = FakeEmbed(
        {
            "q1": [2.0, 0.0],
            "teks positif": [3.0, 0.0],
            "teks negatif": [0.0, 4.0],
            "teks lain": [1.0, 1.0],
        }
    )

    margins = asyncio.run(compute_teacher_margins(rows, chunk_texts, fake))

    embedded = [text for call in fake.calls for text in call]
    assert embedded.count("q1") == 1
    assert embedded.count("teks positif") == 1
    assert "tidak dirujuk" not in embedded
    assert len(margins) == 2
    first, second = margins
    assert first == {
        "raw_query": "q1",
        "processed_query": "q1",
        "positive_chunk_id": "c_pos",
        "negative_chunk_id": "c_neg",
        "teacher_cos_positive": pytest.approx(1.0),
        "teacher_cos_negative": pytest.approx(0.0),
        "margin": pytest.approx(1.0),
    }
    assert second["negative_chunk_id"] == "c_other"
    assert second["teacher_cos_negative"] == pytest.approx(1 / 2**0.5)
    assert second["margin"] == pytest.approx(1.0 - 1 / 2**0.5)


def test_compute_teacher_margins_dedupes_identical_chunk_texts_and_batches_16():
    rows = [
        _row(f"q{index}", positive=f"c_pos_{index}", negative="c_dup_a")
        for index in range(20)
    ]
    chunk_texts = {f"c_pos_{index}": f"teks {index}" for index in range(20)}
    chunk_texts["c_dup_a"] = "teks sama"
    chunk_texts["c_dup_b"] = "teks sama"
    rows.append(_row("q0", positive="c_pos_0", negative="c_dup_b"))
    fake = FakeEmbed(
        {"teks sama": [1.0, 0.0]}
        | {f"q{index}": [1.0, 0.0] for index in range(20)}
        | {f"teks {index}": [1.0, 0.0] for index in range(20)}
    )

    margins = asyncio.run(compute_teacher_margins(rows, chunk_texts, fake))

    assert len(margins) == 21
    assert all(len(call) <= EMBED_BATCH for call in fake.calls)
    embedded = [text for call in fake.calls for text in call]
    assert embedded.count("teks sama") == 1
    assert embedded.count("q0") == 1
    assert [len(call) for call in fake.calls] == [16, 4, 16, 5]


def test_compute_teacher_margins_rejects_missing_chunk_and_bad_rows():
    fake = FakeEmbed({})
    with pytest.raises(ValueError, match="Missing chunk content for missing"):
        asyncio.run(
            compute_teacher_margins([_row("q", positive="missing")], {}, fake)
        )
    with pytest.raises(ValueError, match="invalid processed_query"):
        asyncio.run(
            compute_teacher_margins(
                [_row("", positive="p", negative="n", raw="q")],
                {"p": "a", "n": "b"},
                fake,
            )
        )
    assert fake.calls == []


def test_compute_teacher_margins_rejects_wrong_vector_count_and_dimensions():
    class ShortEmbed:
        async def __call__(self, texts: list[str]) -> list[list[float]]:
            return [[1.0, 0.0]]

    with pytest.raises(ValueError, match="wrong number of vectors"):
        asyncio.run(
            compute_teacher_margins(
                [_row("q", positive="p", negative="n")],
                {"p": "a", "n": "b"},
                ShortEmbed(),
            )
        )

    fake = FakeEmbed({"q": [1.0, 0.0, 0.0], "a": [1.0, 0.0], "b": [0.0, 1.0]})
    with pytest.raises(ValueError, match="same length"):
        asyncio.run(
            compute_teacher_margins(
                [_row("q", positive="p", negative="n")],
                {"p": "a", "n": "b"},
                fake,
            )
        )


def test_compute_teacher_margins_empty_rows_skips_embedding():
    fake = FakeEmbed({})
    assert asyncio.run(compute_teacher_margins([], {}, fake)) == []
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

    result = asyncio.run(_embed_with_retry(flaky, ["x"], attempts=4))

    assert result == [[1.0, 0.0]]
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


def test_parse_args_defaults():
    args = parse_args([])
    assert args.triplets.name == "triplets_v2.jsonl"
    assert args.out.name == "margins_v2.jsonl"
