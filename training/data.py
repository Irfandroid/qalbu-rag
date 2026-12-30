"""Dataset helpers, splits, dedupe, and validation for training rows."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from app.rag.query_processing import enrich_query

REQUIRED_QUERY_FIELDS = {
    "raw_query",
    "processed_query",
    "positive_chunk_id",
    "positive_text",
    "target_parent_id",
    "source_chunk_type",
    "split",
}
REQUIRED_TRIPLET_FIELDS = REQUIRED_QUERY_FIELDS | {
    "negative_chunk_id",
    "negative_text",
    "negative_parent_id",
}

_WHITESPACE_RE = re.compile(r"\s+")
_NGRAM_SIZE = 5


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def write_jsonl(path: Path, rows: Sequence[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def load_locked_parents(paths: Sequence[Path]) -> set[str]:
    locked: set[str] = set()
    for path in paths:
        payload = json.loads(path.read_text(encoding="utf-8"))
        for case in payload.get("cases", []):
            locked.update(case.get("expected", []))
    return locked


def eligible_training_chunks(
    chunks: Sequence[dict[str, Any]], locked_verse_keys: set[str]
) -> list[dict[str, Any]]:
    eligible: list[dict[str, Any]] = []
    for chunk in chunks:
        if chunk.get("chunk_type") not in {"translation", "tafsir", "themes"}:
            continue
        verse_key = chunk.get("metadata", {}).get("verse_key")
        if verse_key in locked_verse_keys:
            continue
        eligible.append(chunk)
    return eligible


def _normalize(text: str) -> str:
    return _WHITESPACE_RE.sub(" ", text.casefold()).strip()


def _char_ngrams(text: str) -> set[str]:
    if len(text) < _NGRAM_SIZE:
        return set()
    return {text[index : index + _NGRAM_SIZE] for index in range(len(text) - _NGRAM_SIZE + 1)}


def is_near_duplicate(a: str, b: str, threshold: float = 0.8) -> bool:
    left = _normalize(a)
    right = _normalize(b)
    if left == right:
        return True
    left_grams = _char_ngrams(left)
    right_grams = _char_ngrams(right)
    union = left_grams | right_grams
    if not union:
        return False
    return len(left_grams & right_grams) / len(union) >= threshold


def dedupe_query_rows(
    rows: Sequence[dict[str, Any]],
    eval_queries: Sequence[str],
    threshold: float = 0.8,
) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []
    kept_queries: list[str] = []
    for row in rows:
        query = str(row.get("raw_query") or row.get("processed_query") or "")
        if any(is_near_duplicate(query, other, threshold) for other in eval_queries):
            continue
        if any(is_near_duplicate(query, previous, threshold) for previous in kept_queries):
            continue
        kept.append(row)
        kept_queries.append(query)
    return kept


def _require_fields(row: dict[str, Any], required: set[str]) -> None:
    missing = sorted(required - set(row))
    if missing:
        raise ValueError(f"Training row is missing required fields: {', '.join(missing)}")


def validate_query_row(row: dict[str, Any]) -> None:
    _require_fields(row, REQUIRED_QUERY_FIELDS)
    raw = row["raw_query"]
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("raw_query must be a non-empty string")
    expected_processed = enrich_query(raw)[0]
    if row["processed_query"] != expected_processed:
        raise ValueError("processed_query must equal enrich_query(raw_query)[0]")
    for field in (
        "positive_chunk_id",
        "positive_text",
        "target_parent_id",
        "source_chunk_type",
        "split",
    ):
        value = row[field]
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} must be a non-empty string")


def validate_triplet(row: dict[str, Any]) -> None:
    _require_fields(row, REQUIRED_TRIPLET_FIELDS)
    validate_query_row(row)
    if row["negative_chunk_id"] == row["positive_chunk_id"]:
        raise ValueError("negative_chunk_id must differ from positive_chunk_id")
    if row["negative_parent_id"] == row["target_parent_id"]:
        raise ValueError("negative_parent_id must differ from target_parent_id")
    for field in ("negative_chunk_id", "negative_text", "negative_parent_id"):
        value = row[field]
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} must be a non-empty string")
