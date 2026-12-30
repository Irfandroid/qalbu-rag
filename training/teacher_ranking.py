"""Teacher top-K chunk rankings as ranking soft labels for E5 distillation."""

from __future__ import annotations

import argparse
import asyncio
from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from training.data import read_jsonl, validate_query_row, write_jsonl
from training.distill_margins import _embed_unit_vectors, _embed_with_retry

TOP_K_THRESHOLDS = (1, 5, 8, 20)


def _unit_matrix(vectors: Sequence[Sequence[float]], label: str) -> np.ndarray:
    if not vectors:
        return np.zeros((0, 0), dtype=np.float64)
    matrix = np.asarray(vectors, dtype=np.float64)
    if matrix.ndim != 2:
        raise ValueError(f"{label} must be a 2D vector matrix")
    norms = np.linalg.norm(matrix, axis=1)
    if bool(np.any(norms == 0)):
        raise ValueError("Embedding vector has zero norm")
    return matrix / norms[:, None]


def _sorted_chunk_indices(scores: np.ndarray, chunk_ids: Sequence[str]) -> np.ndarray:
    return np.lexsort((np.asarray(chunk_ids), -scores))


def rank_teacher_chunks(
    query_vectors: Sequence[Sequence[float]],
    chunk_ids: Sequence[str],
    chunk_vectors: Sequence[Sequence[float]],
    top_k: int,
) -> list[list[tuple[str, float]]]:
    """Cosine-normalize vectors and return each query's top-k (chunk_id, cosine)."""
    if top_k < 1:
        raise ValueError("top_k must be positive")
    if len(chunk_ids) != len(chunk_vectors):
        raise ValueError("chunk_ids and chunk_vectors must have the same length")
    if len(set(chunk_ids)) != len(chunk_ids):
        raise ValueError("chunk_ids must be unique")
    if not query_vectors:
        return []
    query_matrix = _unit_matrix(query_vectors, "query_vectors")
    if not chunk_vectors:
        return [[] for _ in range(query_matrix.shape[0])]
    chunk_matrix = _unit_matrix(chunk_vectors, "chunk_vectors")
    if query_matrix.shape[1] != chunk_matrix.shape[1]:
        raise ValueError("Embedding vectors must have the same length")
    scores = query_matrix @ chunk_matrix.T
    rankings: list[list[tuple[str, float]]] = []
    for row_scores in scores:
        order = _sorted_chunk_indices(row_scores, chunk_ids)[:top_k]
        rankings.append(
            [(chunk_ids[int(index)], float(row_scores[int(index)])) for index in order]
        )
    return rankings


async def compute_teacher_rankings(
    rows: Sequence[dict[str, Any]],
    chunks: Sequence[dict[str, Any]],
    embed: Callable[[list[str]], Awaitable[list[list[float]]]],
    top_k: int = 8,
) -> list[dict[str, Any]]:
    """Return one ranking row per query row, with the positive ranked over all chunks."""
    if top_k < 1:
        raise ValueError("top_k must be positive")
    if not rows:
        return []
    for row in rows:
        validate_query_row(row)
    if not chunks:
        raise ValueError("Corpus has no chunks")
    chunk_ids = [str(chunk["id"]) for chunk in chunks]
    if len(set(chunk_ids)) != len(chunk_ids):
        raise ValueError("Corpus chunk ids must be unique")
    chunk_parents = {str(chunk["id"]): str(chunk["parent_id"]) for chunk in chunks}
    chunk_index = {chunk_id: index for index, chunk_id in enumerate(chunk_ids)}
    for row in rows:
        if row["positive_chunk_id"] not in chunk_index:
            raise ValueError(f"Missing chunk {row['positive_chunk_id']} in corpus")

    query_texts = list(dict.fromkeys(row["processed_query"] for row in rows))
    chunk_contents = [str(chunk["content"]) for chunk in chunks]
    unique_contents = list(dict.fromkeys(chunk_contents))

    query_vectors = await _embed_unit_vectors(query_texts, embed)
    content_vectors = dict(
        zip(unique_contents, await _embed_unit_vectors(unique_contents, embed), strict=True)
    )
    chunk_vectors = [content_vectors[content] for content in chunk_contents]

    query_matrix = _unit_matrix(query_vectors, "query_vectors")
    chunk_matrix = _unit_matrix(chunk_vectors, "chunk_vectors")
    if query_matrix.shape[1] != chunk_matrix.shape[1]:
        raise ValueError("Embedding vectors must have the same length")
    scores = query_matrix @ chunk_matrix.T
    query_row_index = {text: index for index, text in enumerate(query_texts)}

    rankings: list[dict[str, Any]] = []
    for row in rows:
        row_scores = scores[query_row_index[row["processed_query"]]]
        order = _sorted_chunk_indices(row_scores, chunk_ids)
        positive_index = chunk_index[row["positive_chunk_id"]]
        positive_rank = int(np.flatnonzero(order == positive_index)[0]) + 1
        rankings.append(
            {
                "raw_query": row["raw_query"],
                "processed_query": row["processed_query"],
                "positive_chunk_id": row["positive_chunk_id"],
                "target_parent_id": row["target_parent_id"],
                "teacher_positive_cosine": round(float(row_scores[positive_index]), 6),
                "positive_rank": positive_rank,
                "positive_in_topk": positive_rank <= top_k,
                "topk": [
                    {
                        "chunk_id": chunk_ids[int(index)],
                        "parent_id": chunk_parents[chunk_ids[int(index)]],
                        "cosine": round(float(row_scores[int(index)]), 6),
                    }
                    for index in order[:top_k]
                ],
            }
        )
    return rankings


def _median(values: Sequence[int]) -> float:
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return float(ordered[middle])
    return (ordered[middle - 1] + ordered[middle]) / 2


def _fraction(count: int, total: int, label: str) -> str:
    return f"{label}: {count} ({count / total:.1%})"


def _print_stats(rankings: Sequence[dict[str, Any]]) -> None:
    total = len(rankings)
    ranks = [int(row["positive_rank"]) for row in rankings]
    top_parent_matches = sum(
        1 for row in rankings if row["topk"][0]["parent_id"] == row["target_parent_id"]
    )
    print(f"rows: {total}")
    print(f"mean positive_rank: {sum(ranks) / total:.2f}")
    print(f"median positive_rank: {_median(ranks):.2f}")
    for threshold in TOP_K_THRESHOLDS:
        hits = sum(1 for rank in ranks if rank <= threshold)
        print(_fraction(hits, total, f"positive in top-{threshold}"))
    print(_fraction(top_parent_matches, total, "top-1 parent == target_parent_id"))


def _positive_int(raw: str) -> int:
    try:
        value = int(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Invalid integer: {raw!r}") from exc
    if value < 1:
        raise argparse.ArgumentTypeError("top-k must be positive")
    return value


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pairs", type=Path, default=Path("data/training/query_pairs_v2.jsonl")
    )
    parser.add_argument(
        "--out", type=Path, default=Path("data/training/teacher_topk_v2.jsonl")
    )
    parser.add_argument("--top-k", type=_positive_int, default=8)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    # Lazy imports: provider and corpus loading stay out of unit test imports.
    from app.core.config import get_settings
    from app.providers.factory import build_embedding_provider
    from evaluation.retrieval_eval import load_corpus

    rows = read_jsonl(args.pairs)
    if not rows:
        print("no query pairs; refusing to write an empty ranking file")
        return 1
    _, chunks, _ = load_corpus()
    provider = build_embedding_provider(get_settings())
    progress = {"texts": 0, "batches": 0}

    async def embed(texts: list[str]) -> list[list[float]]:
        vectors = await _embed_with_retry(provider.embed_documents, texts)
        progress["texts"] += len(texts)
        progress["batches"] += 1
        print(f"embedded {progress['texts']} texts in {progress['batches']} batches")
        return vectors

    rankings = asyncio.run(compute_teacher_rankings(rows, chunks, embed, args.top_k))
    _print_stats(rankings)
    write_jsonl(args.out, rankings)
    print(f"saved {len(rankings)} ranking rows: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
