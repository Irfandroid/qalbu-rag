"""Teacher margins for MarginMSE distillation of the E5 student."""

from __future__ import annotations

import argparse
import asyncio
import math
from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path
from typing import Any

from training.data import read_jsonl, validate_triplet, write_jsonl

EMBED_BATCH = 16
REQUIRED_ROW_FIELDS = (
    "raw_query",
    "processed_query",
    "positive_chunk_id",
    "negative_chunk_id",
)


def _normalize(vector: Sequence[float]) -> list[float]:
    norm = math.sqrt(sum(float(value) * float(value) for value in vector))
    if not norm:
        raise ValueError("Embedding vector has zero norm")
    return [float(value) / norm for value in vector]


def _dot(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right):
        raise ValueError("Embedding vectors must have the same length")
    return sum(a * b for a, b in zip(left, right, strict=True))


async def _embed_unit_vectors(
    texts: Sequence[str],
    embed: Callable[[list[str]], Awaitable[list[list[float]]]],
) -> list[list[float]]:
    vectors: list[list[float]] = []
    for start in range(0, len(texts), EMBED_BATCH):
        batch = list(texts[start : start + EMBED_BATCH])
        embedded = await embed(batch)
        if len(embedded) != len(batch):
            raise ValueError("Embedder returned the wrong number of vectors")
        vectors.extend(_normalize(vector) for vector in embedded)
    return vectors


def _validate_row(row: dict[str, Any]) -> None:
    for field in REQUIRED_ROW_FIELDS:
        value = row.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Triplet row has invalid {field}")


def _referenced_chunk_texts(
    rows: Sequence[dict[str, Any]], chunk_texts: dict[str, str]
) -> list[str]:
    contents: list[str] = []
    seen: set[str] = set()
    for row in rows:
        for field in ("positive_chunk_id", "negative_chunk_id"):
            chunk_id = row[field]
            content = chunk_texts.get(chunk_id)
            if not isinstance(content, str) or not content.strip():
                raise ValueError(f"Missing chunk content for {chunk_id}")
            if content not in seen:
                seen.add(content)
                contents.append(content)
    return contents


async def compute_teacher_margins(
    rows: Sequence[dict[str, Any]],
    chunk_texts: dict[str, str],
    embed: Callable[[list[str]], Awaitable[list[list[float]]]],
) -> list[dict[str, Any]]:
    """Return one margin row per triplet, without filtering any row out."""
    for row in rows:
        _validate_row(row)
    queries = list(dict.fromkeys(row["processed_query"] for row in rows))
    contents = _referenced_chunk_texts(rows, chunk_texts)

    query_vectors = dict(
        zip(queries, await _embed_unit_vectors(queries, embed), strict=True)
    )
    content_vectors = dict(
        zip(contents, await _embed_unit_vectors(contents, embed), strict=True)
    )

    margins: list[dict[str, Any]] = []
    for row in rows:
        query_vector = query_vectors[row["processed_query"]]
        positive_vector = content_vectors[chunk_texts[row["positive_chunk_id"]]]
        negative_vector = content_vectors[chunk_texts[row["negative_chunk_id"]]]
        cos_positive = _dot(query_vector, positive_vector)
        cos_negative = _dot(query_vector, negative_vector)
        margins.append(
            {
                "raw_query": row["raw_query"],
                "processed_query": row["processed_query"],
                "positive_chunk_id": row["positive_chunk_id"],
                "negative_chunk_id": row["negative_chunk_id"],
                "teacher_cos_positive": cos_positive,
                "teacher_cos_negative": cos_negative,
                "margin": cos_positive - cos_negative,
            }
        )
    return margins


def _percentile(values: Sequence[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, round(fraction * (len(ordered) - 1)))
    return ordered[index]


async def _embed_with_retry(
    embed: Callable[[list[str]], Awaitable[list[list[float]]]],
    texts: list[str],
    attempts: int = 4,
) -> list[list[float]]:
    for attempt in range(attempts):
        try:
            return await embed(texts)
        except RuntimeError:
            if attempt + 1 == attempts:
                raise
            delay = 2 ** (attempt + 1)
            print(f"teacher embedding failed; retrying in {delay}s")
            await asyncio.sleep(delay)
    raise RuntimeError("Teacher embedding retries exhausted")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--triplets", type=Path, default=Path("data/training/triplets_v2.jsonl")
    )
    parser.add_argument("--out", type=Path, default=Path("data/training/margins_v2.jsonl"))
    return parser.parse_args(argv)


def _print_stats(
    rows: Sequence[dict[str, Any]],
    margins: Sequence[dict[str, Any]],
    chunk_ids: set[str],
    chunk_count: int,
) -> None:
    values = [float(row["margin"]) for row in margins]
    non_positive = sum(1 for value in values if value <= 0)
    print(f"rows: {len(margins)}")
    print(f"unique queries: {len({row['processed_query'] for row in rows})}")
    print(f"unique referenced chunks: {len(chunk_ids)}")
    print(f"unique chunk texts embedded: {chunk_count}")
    print(
        f"margin <= 0: {non_positive} ({non_positive / len(values):.1%})"
        f" | p25: {_percentile(values, 0.25):.4f}"
        f" | median: {_percentile(values, 0.5):.4f}"
        f" | p75: {_percentile(values, 0.75):.4f}"
    )


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    # Lazy imports: provider and corpus loading stay out of unit test imports.
    from app.core.config import get_settings
    from app.providers.factory import build_embedding_provider
    from evaluation.retrieval_eval import load_corpus

    rows = read_jsonl(args.triplets)
    if not rows:
        print("no triplet rows; refusing to write an empty margins file")
        return 1
    for row in rows:
        validate_triplet(row)

    _, chunks, _ = load_corpus()
    chunk_texts = {chunk["id"]: chunk["content"] for chunk in chunks}
    provider = build_embedding_provider(get_settings())
    progress = {"texts": 0, "batches": 0}

    async def embed(texts: list[str]) -> list[list[float]]:
        vectors = await _embed_with_retry(provider.embed_documents, texts)
        progress["texts"] += len(texts)
        progress["batches"] += 1
        print(f"embedded {progress['texts']} texts in {progress['batches']} batches")
        return vectors

    margins = asyncio.run(compute_teacher_margins(rows, chunk_texts, embed))
    chunk_ids = {
        row[field]
        for row in rows
        for field in ("positive_chunk_id", "negative_chunk_id")
    }
    chunk_count = len(
        {chunk_texts[chunk_id] for chunk_id in chunk_ids}
    )
    _print_stats(rows, margins, chunk_ids, chunk_count)
    write_jsonl(args.out, margins)
    print(f"saved {len(margins)} margins: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
