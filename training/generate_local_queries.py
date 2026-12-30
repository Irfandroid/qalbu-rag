"""Generate synthetic Indonesian queries with a local Ollama model (free, no API)."""

from __future__ import annotations

import argparse
import asyncio
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import httpx

from training.data import (
    dedupe_query_rows,
    eligible_training_chunks,
    load_locked_parents,
    write_jsonl,
)
from training.generate_queries import (
    _build_row,
    _load_cache,
    _load_eval_queries,
    _save_cache,
    parse_queries_content,
    response_cache_key,
)
from training.prompts import (
    QUERY_PROMPT_VERSION,
    build_query_prompt,
    strip_chunk_heading,
)

_MAX_OUTPUT_TOKENS = 200
# shortcut: body cap fits the 2-core host (tafsir chunks reach 19k chars, minutes of prefill)
MAX_BODY_CHARS = 1200
# 3b model breaks the prompt contract (4-14 words, no copied 5-word span); those rows are dropped
_MIN_WORDS = 4
_MAX_WORDS = 14
_COPY_SPAN = 5
_WORD_RE = re.compile(r"\S+")


def _word_tokens(text: str) -> list[str]:
    return [token.casefold() for token in _WORD_RE.findall(text)]


def copies_source_span(query: str, source: str, span: int = _COPY_SPAN) -> bool:
    query_tokens = _word_tokens(query)
    source_tokens = _word_tokens(source)
    grams = {
        " ".join(source_tokens[i : i + span]) for i in range(len(source_tokens) - span + 1)
    }
    return any(
        " ".join(query_tokens[i : i + span]) in grams
        for i in range(len(query_tokens) - span + 1)
    )


def is_usable_query(query: str, positive_text: str) -> bool:
    words = _WORD_RE.findall(query)
    if not _MIN_WORDS <= len(words) <= _MAX_WORDS:
        return False
    return not copies_source_span(query, positive_text)


class LocalOllamaQueryGenerator:
    def __init__(
        self,
        model: str = "qwen2.5:3b",
        base_url: str = "http://localhost:11434",
        timeout_seconds: float = 300,
        max_retries: int = 2,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.client = client
        self.last_content: str | None = None

    async def generate(
        self, chunk_type: str, content: str, count: int
    ) -> tuple[list[str], dict[str, int]]:
        system, user = build_query_prompt(chunk_type, content, count)
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.4,
            "max_tokens": _MAX_OUTPUT_TOKENS,
            "response_format": {"type": "json_object"},
            "stream": False,
        }
        own_client = self.client is None
        client = self.client or httpx.AsyncClient(timeout=self.timeout_seconds)
        try:
            response: httpx.Response | None = None
            for attempt in range(self.max_retries):
                try:
                    response = await client.post(
                        f"{self.base_url}/v1/chat/completions", json=payload
                    )
                    response.raise_for_status()
                    break
                except httpx.HTTPError:
                    if attempt + 1 == self.max_retries:
                        raise
                    await asyncio.sleep(2**attempt)
            if response is None:
                raise RuntimeError("Ollama query request produced no response")
            try:
                body = response.json()
                content_text = body["choices"][0]["message"]["content"]
                if not isinstance(content_text, str):
                    raise TypeError("message content is not text")
                raw_usage = body.get("usage") or {}
                usage = {
                    "prompt_tokens": int(raw_usage.get("prompt_tokens", 0)),
                    "completion_tokens": int(raw_usage.get("completion_tokens", 0)),
                }
            except (KeyError, IndexError, TypeError, ValueError) as exc:
                raise ValueError("Ollama returned malformed query response") from exc
            self.last_content = content_text
            try:
                queries = parse_queries_content(content_text, count)
            except ValueError:
                queries = []
            return queries, usage
        finally:
            if own_client:
                await client.aclose()


def prompt_content(content: str, max_body_chars: int) -> str:
    """Return the stripped chunk body, truncated to ``max_body_chars``."""
    body = strip_chunk_heading(content)
    if max_body_chars <= 0 or len(body) <= max_body_chars:
        return body
    cut = body[:max_body_chars]
    space = cut.rfind(" ")
    return cut[:space] if space > max_body_chars // 2 else cut


def _queries_per_chunk(args: argparse.Namespace, chunk_type: str) -> int:
    if chunk_type == "translation":
        return args.per_translation
    if chunk_type == "themes":
        return args.per_themes
    return args.per_tafsir


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, default=Path("data/training/query_pairs_ollama.jsonl")
    )
    parser.add_argument(
        "--cache", type=Path, default=Path("data/training/query_cache_ollama.json")
    )
    parser.add_argument("--base-url", default="http://localhost:11434")
    parser.add_argument("--model", default="qwen2.5:3b")
    parser.add_argument(
        "--locked-test", type=Path, default=Path("evaluation/retrieval_cases.json")
    )
    parser.add_argument(
        "--locked-dev", type=Path, default=Path("evaluation/retrieval_dev_cases.json")
    )
    parser.add_argument("--per-translation", type=int, default=3)
    parser.add_argument("--per-tafsir", type=int, default=2)
    parser.add_argument("--per-themes", type=int, default=2)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--max-body-chars", type=int, default=MAX_BODY_CHARS)
    return parser.parse_args(argv)


async def _run(args: argparse.Namespace) -> int:
    from evaluation.retrieval_eval import load_corpus

    locked_paths = [args.locked_test, args.locked_dev]
    locked_parents = load_locked_parents(locked_paths)
    eval_queries = _load_eval_queries(locked_paths)

    _, chunks, _ = load_corpus()
    eligible = eligible_training_chunks(chunks, locked_parents)
    if args.limit > 0:
        eligible = eligible[: args.limit]
    cache = _load_cache(args.cache)
    totals = cache["totals"]
    rows: list[dict[str, Any]] = []
    parse_failures = 0

    async with httpx.AsyncClient(timeout=300) as client:
        generator = LocalOllamaQueryGenerator(args.model, args.base_url, client=client)
        for index, chunk in enumerate(eligible, start=1):
            chunk_type = chunk["chunk_type"]
            count = _queries_per_chunk(args, chunk_type)
            key = response_cache_key(
                args.model, QUERY_PROMPT_VERSION, chunk["id"], chunk_type, count
            )
            cached = cache["entries"].get(key)
            if isinstance(cached, dict):
                content = str(cached.get("content", ""))
                try:
                    queries = parse_queries_content(content, count)
                except ValueError:
                    queries = []
            else:
                content = prompt_content(chunk["content"], args.max_body_chars)
                # local model sometimes emits non-JSON or an empty list; one free retry
                for _ in range(2):
                    queries, usage = await generator.generate(chunk_type, content, count)
                    if queries:
                        break
                if not queries:
                    parse_failures += 1
                cache["entries"][key] = {
                    "content": generator.last_content or "",
                    "usage": usage,
                }
                totals["prompt_tokens"] = int(totals["prompt_tokens"]) + usage[
                    "prompt_tokens"
                ]
                totals["completion_tokens"] = int(
                    totals["completion_tokens"]
                ) + usage["completion_tokens"]
                _save_cache(args.cache, cache)
            for raw_query in queries:
                rows.append(_build_row(raw_query, chunk))
            print(
                f"[{index}/{len(eligible)}] {chunk['id']} queries={len(queries)} "
                f"total_rows={len(rows)} empty={parse_failures}",
                flush=True,
            )

    raw_count = len(rows)
    deduped = dedupe_query_rows(rows, eval_queries)
    rows = [row for row in deduped if is_usable_query(row["raw_query"], row["positive_text"])]
    write_jsonl(args.out, rows)
    print(
        f"chunks={len(eligible)} raw_rows={raw_count} after_dedupe={len(deduped)} "
        f"rows={len(rows)} dropped_by_quality={len(deduped) - len(rows)} "
        f"empty={parse_failures} cache_entries={len(cache['entries'])}"
    )
    print(f"saved: {args.out}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    return asyncio.run(_run(args))


if __name__ == "__main__":
    raise SystemExit(main())
