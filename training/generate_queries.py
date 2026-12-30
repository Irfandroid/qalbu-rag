"""Generate synthetic Indonesian queries for training via the OpenCode API."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import re
from collections.abc import Sequence
from hashlib import sha256
from pathlib import Path
from typing import Any

import httpx

from app.rag.query_processing import enrich_query
from training.data import (
    dedupe_query_rows,
    eligible_training_chunks,
    load_locked_parents,
    validate_query_row,
    write_jsonl,
)
from training.prompts import QUERY_PROMPT_VERSION, build_query_prompt

_CITATION_RE = re.compile(
    r"\b\d+:\d+\b|\bsurah\b|\bsurat\b|\bayat\b|\bqs\b", re.IGNORECASE
)
_MAX_OUTPUT_TOKENS = 400
CACHE_VERSION = 1


def response_cache_key(
    model: str,
    version: str,
    chunk_id: str,
    chunk_type: str,
    count: int,
) -> str:
    source = f"{version}:{model}:{chunk_id}:{chunk_type}:{count}"
    return sha256(source.encode()).hexdigest()


def parse_queries_content(content: str, count: int) -> list[str]:
    """Parse the model JSON, dropping blank, cited, and duplicate queries."""
    text = content.strip()
    if text.startswith("```"):
        _, _, text = text.partition("\n")
        text = text.rsplit("```", 1)[0].strip()
    payload = json.loads(text)
    if not isinstance(payload, dict):
        raise ValueError("OpenCode query response must be a JSON object")
    items = payload.get("queries")
    if not isinstance(items, list):
        raise ValueError("OpenCode query response must contain a queries list")
    if count <= 0:
        return []
    queries: list[str] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, str):
            continue
        query = item.strip()
        if not query or _CITATION_RE.search(query):
            continue
        normalized = query.casefold()
        if normalized in seen:
            continue
        seen.add(normalized)
        queries.append(query)
        if len(queries) == count:
            break
    return queries


def estimate_cost_usd(
    prompt_tokens: int,
    completion_tokens: int,
    input_price_per_million: float,
    output_price_per_million: float,
) -> float:
    return (
        prompt_tokens * input_price_per_million
        + completion_tokens * output_price_per_million
    ) / 1_000_000


class OpenCodeQueryGenerator:
    def __init__(
        self,
        api_key: str,
        model: str = "deepseek-v4.1-flash",
        base_url: str = "https://opencode.ai/inference",
        timeout_seconds: float = 120,
        max_retries: int = 3,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.api_key = api_key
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
                        f"{self.base_url}/openai/v1/chat/completions",
                        headers={
                            "Authorization": f"Bearer {self.api_key}",
                            "User-Agent": "qalbu/0.1",
                            "x-opencode-session": "ses_qalbu",
                        },
                        json=payload,
                    )
                    response.raise_for_status()
                    break
                except httpx.HTTPError:
                    if attempt + 1 == self.max_retries:
                        raise
                    await asyncio.sleep(2**attempt)
            if response is None:
                raise RuntimeError("OpenCode query request produced no response")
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
                raise ValueError("OpenCode returned malformed query response") from exc
            self.last_content = content_text
            return parse_queries_content(content_text, count), usage
        finally:
            if own_client:
                await client.aclose()


def _default_cache() -> dict[str, Any]:
    return {
        "version": CACHE_VERSION,
        "entries": {},
        "totals": {"prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0.0},
    }


def _load_cache(path: Path) -> dict[str, Any]:
    if not path.exists():
        return _default_cache()
    loaded = json.loads(path.read_text(encoding="utf-8"))
    cache = _default_cache()
    if isinstance(loaded.get("entries"), dict):
        cache["entries"] = loaded["entries"]
    totals = loaded.get("totals")
    if isinstance(totals, dict):
        cache["totals"]["prompt_tokens"] = int(totals.get("prompt_tokens", 0))
        cache["totals"]["completion_tokens"] = int(totals.get("completion_tokens", 0))
        cache["totals"]["cost_usd"] = float(totals.get("cost_usd", 0.0))
    return cache


def _save_cache(path: Path, cache: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")


def _load_eval_queries(paths: Sequence[Path]) -> list[str]:
    queries: list[str] = []
    for path in paths:
        payload = json.loads(path.read_text(encoding="utf-8"))
        for case in payload.get("cases", []):
            query = case.get("query")
            if isinstance(query, str):
                queries.append(query)
    return queries


def _estimated_call_cost(
    system: str,
    user: str,
    input_price_per_million: float,
    output_price_per_million: float,
) -> float:
    # One token per character is a deliberately conservative upper bound.
    prompt_tokens = max(1, math.ceil(len(system) + len(user)))
    return estimate_cost_usd(
        prompt_tokens,
        _MAX_OUTPUT_TOKENS,
        input_price_per_million,
        output_price_per_million,
    )


def _build_row(raw_query: str, chunk: dict[str, Any]) -> dict[str, Any]:
    row = {
        "raw_query": raw_query,
        "processed_query": enrich_query(raw_query)[0],
        "positive_chunk_id": chunk["id"],
        "positive_text": chunk["content"],
        "target_parent_id": chunk["parent_id"],
        "source_chunk_type": chunk["chunk_type"],
        "split": "train",
    }
    validate_query_row(row)
    return row


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, default=Path("data/training/query_pairs.jsonl")
    )
    parser.add_argument(
        "--cache", type=Path, default=Path("data/training/query_cache.json")
    )
    parser.add_argument(
        "--locked-test",
        type=Path,
        default=Path("evaluation/retrieval_cases.json"),
    )
    parser.add_argument(
        "--locked-dev",
        type=Path,
        default=Path("evaluation/retrieval_dev_cases.json"),
    )
    parser.add_argument("--per-translation", type=int, default=3)
    parser.add_argument("--per-tafsir", type=int, default=4)
    parser.add_argument("--per-themes", type=int, default=4)
    parser.add_argument("--max-cost-usd", type=float, default=5.0)
    parser.add_argument("--input-price-per-million", type=float, default=0.15)
    parser.add_argument("--output-price-per-million", type=float, default=0.60)
    return parser.parse_args(argv)


async def _run(args: argparse.Namespace) -> int:
    from app.core.config import get_settings
    from evaluation.retrieval_eval import load_corpus

    settings = get_settings()
    api_key = settings.opencode_api_key
    if not api_key or not api_key.strip():
        raise RuntimeError("OPENCODE_API_KEY is required to generate training queries")

    locked_paths = [args.locked_test, args.locked_dev]
    locked_parents = load_locked_parents(locked_paths)
    eval_queries = _load_eval_queries(locked_paths)

    _, chunks, _ = load_corpus()
    eligible = eligible_training_chunks(chunks, locked_parents)
    cache = _load_cache(args.cache)
    totals = cache["totals"]
    rows: list[dict[str, Any]] = []
    cap_hit = False

    async with httpx.AsyncClient(timeout=120) as client:
        generator = OpenCodeQueryGenerator(
            api_key,
            model=settings.opencode_model,
            base_url=settings.opencode_base_url,
            client=client,
        )
        for index, chunk in enumerate(eligible, start=1):
            chunk_type = chunk["chunk_type"]
            if chunk_type == "translation":
                count = args.per_translation
            elif chunk_type == "themes":
                count = args.per_themes
            else:
                count = args.per_tafsir
            key = response_cache_key(
                settings.opencode_model,
                QUERY_PROMPT_VERSION,
                chunk["id"],
                chunk_type,
                count,
            )
            cached = cache["entries"].get(key)
            if isinstance(cached, dict):
                content = str(cached.get("content", ""))
                queries = parse_queries_content(content, count)
            else:
                system, user = build_query_prompt(chunk_type, chunk["content"], count)
                estimated = _estimated_call_cost(
                    system,
                    user,
                    args.input_price_per_million,
                    args.output_price_per_million,
                )
                if float(totals["cost_usd"]) + estimated > args.max_cost_usd:
                    cap_hit = True
                    print(
                        f"budget cap reached before chunk {chunk['id']} "
                        f"(cost=${totals['cost_usd']:.4f})"
                    )
                    break
                queries, usage = await generator.generate(
                    chunk_type, chunk["content"], count
                )
                cache["entries"][key] = {
                    "content": generator.last_content or "",
                    "usage": usage,
                }
                prompt_tokens = int(usage.get("prompt_tokens", 0))
                completion_tokens = int(usage.get("completion_tokens", 0))
                totals["prompt_tokens"] = (
                    int(totals["prompt_tokens"]) + prompt_tokens
                )
                totals["completion_tokens"] = (
                    int(totals["completion_tokens"]) + completion_tokens
                )
                totals["cost_usd"] = float(totals["cost_usd"]) + estimate_cost_usd(
                    prompt_tokens,
                    completion_tokens,
                    args.input_price_per_million,
                    args.output_price_per_million,
                )
                _save_cache(args.cache, cache)
            for raw_query in queries:
                rows.append(_build_row(raw_query, chunk))
            print(
                f"[{index}/{len(eligible)}] {chunk['id']} queries={len(queries)} "
                f"cost=${totals['cost_usd']:.4f}"
            )

    rows = dedupe_query_rows(rows, eval_queries)
    write_jsonl(args.out, rows)
    print(
        f"tokens prompt={totals['prompt_tokens']} "
        f"completion={totals['completion_tokens']} "
        f"cost=${totals['cost_usd']:.4f} rows={len(rows)}"
    )
    print(f"saved: {args.out}")
    return 1 if cap_hit else 0


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    return asyncio.run(_run(args))


if __name__ == "__main__":
    raise SystemExit(main())
