"""Mine hard negatives for training triplets with an E5 encoder."""

from __future__ import annotations

import argparse
import math
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from training.data import read_jsonl, validate_triplet, write_jsonl


def _cosine(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right):
        raise ValueError("Embedding vectors must have the same length")
    dot = sum(float(a) * float(b) for a, b in zip(left, right, strict=True))
    left_norm = math.sqrt(sum(float(a) * float(a) for a in left))
    right_norm = math.sqrt(sum(float(b) * float(b) for b in right))
    if not left_norm or not right_norm:
        return 0.0
    return dot / (left_norm * right_norm)


def mine_negatives(
    rows: Sequence[dict[str, Any]],
    chunks: Sequence[dict[str, Any]],
    encode: Callable[[list[str]], list[list[float]]],
    *,
    negatives_per_query: int = 2,
    candidate_top_k: int = 50,
) -> list[dict[str, Any]]:
    """Return one validated triplet row per selected hard negative."""
    if not rows or negatives_per_query <= 0:
        return []
    query_vectors = encode([f"query: {row['processed_query']}" for row in rows])
    if len(query_vectors) != len(rows):
        raise ValueError("Encoder returned the wrong number of query vectors")
    chunk_vectors = (
        encode([f"passage: {chunk['content']}" for chunk in chunks])
        if chunks
        else []
    )
    if len(chunk_vectors) != len(chunks):
        raise ValueError("Encoder returned the wrong number of passage vectors")

    triplets: list[dict[str, Any]] = []
    for row, query_vector in zip(rows, query_vectors, strict=True):
        scored = sorted(
            (
                (_cosine(query_vector, chunk_vector), chunk)
                for chunk, chunk_vector in zip(chunks, chunk_vectors, strict=True)
            ),
            key=lambda item: item[0],
            reverse=True,
        )[:candidate_top_k]
        selected = 0
        for _, chunk in scored:
            if chunk["id"] == row["positive_chunk_id"]:
                continue
            if chunk["parent_id"] == row["target_parent_id"]:
                continue
            triplet = {
                **row,
                "negative_chunk_id": chunk["id"],
                "negative_text": chunk["content"],
                "negative_parent_id": chunk["parent_id"],
            }
            validate_triplet(triplet)
            triplets.append(triplet)
            selected += 1
            if selected >= negatives_per_query:
                break
    return triplets


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pairs", type=Path, default=Path("data/training/query_pairs.jsonl")
    )
    parser.add_argument(
        "--out", type=Path, default=Path("data/training/triplets.jsonl")
    )
    parser.add_argument("--base-model", default="intfloat/multilingual-e5-base")
    parser.add_argument("--negatives", type=int, default=2)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    # Lazy imports: training dependencies stay out of runtime and unit test imports.
    from sentence_transformers import SentenceTransformer

    from evaluation.retrieval_eval import load_corpus

    rows = read_jsonl(args.pairs)
    _, chunks, _ = load_corpus()
    model = SentenceTransformer(args.base_model)

    def encode(texts: list[str]) -> list[list[float]]:
        vectors = model.encode(
            texts, batch_size=32, normalize_embeddings=True
        )
        return [[float(value) for value in vector] for vector in vectors]

    triplets = mine_negatives(
        rows, chunks, encode, negatives_per_query=args.negatives
    )
    mined = {
        (triplet["raw_query"], triplet["positive_chunk_id"]) for triplet in triplets
    }
    dropped = sum(
        1
        for row in rows
        if (row["raw_query"], row["positive_chunk_id"]) not in mined
    )
    print(f"dropped rows without valid negatives: {dropped}")
    if not triplets:
        print("no triplets mined; refusing to write an empty dataset")
        return 1
    write_jsonl(args.out, triplets)
    print(f"saved {len(triplets)} triplets: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
