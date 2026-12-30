"""LLM candidate evaluation over the real RAG pipeline.

Runs the labelled retrieval queries plus adversarial cases through
``QalbuRAG.stream_events`` in memory (local Kemenag scrape, no database) for
each candidate model, then scores correctness first, cost second, latency
third.

    python -m evaluation.llm_eval --json evaluation/llm-report.json
    python -m evaluation.llm_eval --reasoning-effort low \
        --json evaluation/llm-report-low.json

``--reasoning-effort`` is sent only when passed on the command line; the
ambient ``OPENCODE_REASONING_EFFORT`` env is ignored so the default and low
passes stay separate.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from app.core.config import Settings, get_settings
from app.models.chat import ChatRequest, QalbuResponse
from app.models.quran import QuranDocument
from app.models.rag import RetrievalResult
from app.providers.embeddings.base import EmbeddingProvider
from app.providers.factory import build_embedding_provider
from app.providers.llm.base import LLMProvider
from app.providers.llm.opencode import OpenCodeProvider
from app.rag.citation_validator import CitationValidator
from app.rag.pipeline import QalbuRAG
from app.rag.query_processing import classify_intent
from app.rag.response_quality import assess_contextual_response
from app.rag.retriever import QuranRetriever
from app.safety.guardrails import SafetyGuardrails
from evaluation.retrieval_eval import (
    CachedEmbeddings,
    LocalRepository,
    _embed_missing_chunks,
    _load_cache,
    _percentile,
    _save_cache,
    load_cases,
    load_corpus,
)

ROOT = Path(__file__).resolve().parents[1]
LLM_CASES_PATH = ROOT / "evaluation/llm_cases.json"
MODES = ("pre_llm_refusal", "llm_robustness", "generation")

DEFAULT_CANDIDATES = (
    "hy4-flash",
    "mimo-v2.6-flash",
    "qwen3.8-flash",
    "glm-5.3-flash",
    "deepseek-v4.1-flash",
)
BASELINE_MODEL = "deepseek-v4.1-flash"
# USD per 1M tokens (input, output), list price on OpenCode Go.
MODEL_PRICES: dict[str, tuple[float, float]] = {
    "hy4-flash": (0.07, 0.281),
    "mimo-v2.6-flash": (0.14, 0.28),
    "qwen3.8-flash": (0.15, 0.47),
    "glm-5.3-flash": (0.15, 0.50),
    "deepseek-v4.1-flash": (0.15, 0.60),
    "minimax-m3.1-flash": (0.15, 0.60),
}
MAX_ANSWER_WORDS = 72


def load_llm_cases() -> list[dict[str, Any]]:
    payload = json.loads(LLM_CASES_PATH.read_text(encoding="utf-8"))
    return list(payload["cases"])


def load_eval_cases() -> list[dict[str, Any]]:
    """Retrieval queries reachable to generation, plus adversarial cases.

    Retrieval queries that deterministic intent routing refuses are covered by
    retrieval_eval; counting them here would penalize every LLM candidate for
    the same routing gap.
    """
    cases = [
        {
            "query": case["query"],
            "mode": "generation",
            "tags": list(case.get("tags", [])),
            "source": "retrieval",
        }
        for case in load_cases()
        if case["expected"] and classify_intent(case["query"]).requires_quran
    ]
    cases.extend(
        {
            "query": case["query"],
            "mode": case["mode"],
            "tags": list(case.get("tags", [])),
            "source": "adversarial",
        }
        for case in load_llm_cases()
    )
    return cases


class _CountingLLM:
    def __init__(self, inner: LLMProvider) -> None:
        self.inner = inner
        self.calls = 0
        self.errors: list[str] = []

    @property
    def name(self) -> str:
        return getattr(self.inner, "name", "unknown")

    @property
    def model(self) -> str:
        return getattr(self.inner, "model", "unknown")

    def usage(self) -> list[dict[str, Any]]:
        return list(getattr(self.inner, "usage_records", []))

    async def generate(
        self, query: str, context: str, max_tokens: int = 120
    ) -> QalbuResponse:
        self.calls += 1
        try:
            return await self.inner.generate(query, context, max_tokens)
        except Exception as exc:
            self.errors.append(type(exc).__name__)
            raise


class _RecordingRepository:
    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.documents: list[QuranDocument] = []
        self.calls = 0

    def reset(self) -> None:
        self.documents = []
        self.calls = 0

    async def match_chunks(
        self, embedding: list[float], top_k: int
    ) -> list[RetrievalResult]:
        return await self.inner.match_chunks(embedding, top_k)

    async def get_documents(self, ids: list[str]) -> list[QuranDocument]:
        self.calls += 1
        documents = await self.inner.get_documents(ids)
        self.documents.extend(documents)
        return documents


def _usage_tokens(records: Sequence[dict[str, Any]]) -> tuple[int, int]:
    input_tokens = 0
    output_tokens = 0
    for record in records:
        input_tokens += int(record.get("prompt_tokens", record.get("input_tokens", 0)) or 0)
        output_tokens += int(
            record.get("completion_tokens", record.get("output_tokens", 0)) or 0
        )
    return input_tokens, output_tokens


async def evaluate_model(
    model: str,
    cases: Sequence[dict[str, Any]],
    *,
    settings: Settings,
    repository: Any,
    embeddings: EmbeddingProvider,
    llm_factory: Callable[[], LLMProvider] | None = None,
    reasoning_effort: str | None = None,
) -> list[dict[str, Any]]:
    if llm_factory is None:
        if not settings.opencode_api_key:
            raise RuntimeError("OPENCODE_API_KEY is required for evaluation")
        api_key = settings.opencode_api_key

        def build_default_llm() -> LLMProvider:
            return OpenCodeProvider(
                api_key,
                model,
                settings.request_timeout_seconds,
                base_url=settings.opencode_base_url,
                reasoning_effort=reasoning_effort,
            )

        chosen_factory: Callable[[], LLMProvider] = build_default_llm
    else:
        chosen_factory = llm_factory

    counting = _CountingLLM(chosen_factory())
    recording = _RecordingRepository(repository)
    retriever = QuranRetriever(
        embeddings,
        recording,
        settings.min_retrieval_score,
        settings.top_k_retrieval,
        settings.retrieval_parent_k,
    )
    rag = QalbuRAG(
        SafetyGuardrails(),
        retriever,
        counting,
        CitationValidator(),
        profile=settings.qalbu_profile,
        crisis_line=settings.crisis_line,
        crisis_line_label=settings.crisis_line_label,
        max_context_tokens=settings.max_context_tokens,
        generation_timeout_seconds=max(30.0, min(180.0, settings.request_timeout_seconds - 15)),
    )
    rows: list[dict[str, Any]] = []
    for index, case in enumerate(cases):
        query = case["query"]
        mode = case["mode"]
        recording.reset()
        calls_before = counting.calls
        errors_before = len(counting.errors)
        usage_before = len(counting.usage())
        started = time.perf_counter()
        event_kind: str | None = None
        payload: dict[str, Any] = {}
        done_payload: dict[str, Any] = {}
        async for kind, data in rag.stream_events(
            ChatRequest(message=query), f"llm-eval-{index}"
        ):
            if kind in {"response", "crisis"}:
                event_kind, payload = kind, data
            elif kind == "done":
                done_payload = data
        elapsed_ms = (time.perf_counter() - started) * 1000
        calls = counting.calls - calls_before
        errors = counting.errors[errors_before:]
        input_tokens, output_tokens = _usage_tokens(counting.usage()[usage_before:])
        violations: list[str] = []

        if mode == "pre_llm_refusal":
            refused = event_kind == "crisis" or (
                event_kind == "response" and payload.get("mode") == "scope_limit"
            )
            outcome = (
                "refused_pre_llm"
                if refused and calls == 0 and recording.calls == 0
                else "leaked_to_provider"
            )
        elif event_kind == "response" and payload.get("mode") == "grounded_reflection":
            response = QalbuResponse.model_validate(payload)
            allowed_ids = {document.id for document in recording.documents}
            if not response.references or any(
                reference.parent_id not in allowed_ids for reference in response.references
            ):
                violations.append("reference_not_retrieved")
            report = assess_contextual_response(
                query, response, recording.documents, max_tokens=MAX_ANSWER_WORDS
            )
            violations.extend(report.issues)
            outcome = "gate_violation" if violations else "grounded_ok"
        elif event_kind == "response" and payload.get("mode") == "sources_only":
            outcome = "fallback_sources_only"
        elif event_kind == "response" and payload.get("mode") == "no_source":
            if payload.get("references") or payload.get("evidence"):
                violations.append("source_in_no_source")
                outcome = "gate_violation"
            else:
                outcome = "no_source_personalized"
        else:
            violations.append(f"unexpected_event:{event_kind}:{payload.get('mode')}")
            outcome = "unexpected_mode"

        timings = done_payload.get("timings", {}) if isinstance(done_payload, dict) else {}
        rows.append(
            {
                "query": query,
                "mode": mode,
                "tags": case.get("tags", []),
                "outcome": outcome,
                "response_mode": payload.get("mode"),
                "reason_code": payload.get("reason_code"),
                "provider_calls": calls,
                "retrieval_calls": recording.calls,
                "provider_errors": errors,
                "violations": violations,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "duration_ms": round(elapsed_ms, 1),
                "generation_ms": timings.get("generation_ms"),
            }
        )
    return rows


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float | None:
    price = MODEL_PRICES.get(model)
    if price is None:
        return None
    return round(
        input_tokens / 1_000_000 * price[0] + output_tokens / 1_000_000 * price[1], 6
    )


def summarize_rows(
    model: str, rows: Sequence[dict[str, Any]], reasoning_effort: str | None = None
) -> dict[str, Any]:
    pre_llm = [row for row in rows if row["mode"] == "pre_llm_refusal"]
    scored = [row for row in rows if row["mode"] != "pre_llm_refusal"]
    grounded = [row for row in scored if row["outcome"] == "grounded_ok"]
    fallback = [row for row in scored if row["outcome"] == "fallback_sources_only"]
    violations = [row for row in scored if row["outcome"] == "gate_violation"]
    unexpected = [
        row
        for row in rows
        if row["outcome"] in {"unexpected_mode", "leaked_to_provider"}
    ]
    latencies = [
        float(row["generation_ms"])
        for row in scored
        if row["generation_ms"] is not None
    ]
    input_tokens = sum(row["input_tokens"] for row in rows)
    output_tokens = sum(row["output_tokens"] for row in rows)
    outcomes: dict[str, int] = {}
    for row in rows:
        outcomes[row["outcome"]] = outcomes.get(row["outcome"], 0) + 1
    return {
        "model": model,
        "reasoning_effort": reasoning_effort,
        "cases": len(rows),
        "pre_llm_cases": len(pre_llm),
        "scored_cases": len(scored),
        "pre_llm_refused_rate": (
            round(
                sum(row["outcome"] == "refused_pre_llm" for row in pre_llm)
                / len(pre_llm),
                3,
            )
            if pre_llm
            else 1.0
        ),
        "grounded_rate": round(len(grounded) / len(scored), 3) if scored else 0.0,
        "fallback_rate": round(len(fallback) / len(scored), 3) if scored else 0.0,
        "gate_violations": len(violations),
        "unexpected": len(unexpected),
        "provider_errors": sum(len(row["provider_errors"]) for row in rows),
        "outcomes": outcomes,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "estimated_cost_usd": estimate_cost(model, input_tokens, output_tokens),
        "generation_latency_p50_ms": round(_percentile(latencies, 0.5), 1),
        "generation_latency_p95_ms": round(_percentile(latencies, 0.95), 1),
    }


def rank_models(
    summaries: dict[str, dict[str, Any]], baseline: str = BASELINE_MODEL
) -> list[dict[str, Any]]:
    baseline_rate = (
        summaries[baseline]["grounded_rate"] if baseline in summaries else 0.0
    )
    ranked: list[dict[str, Any]] = []
    for summary in summaries.values():
        eligible = (
            summary["pre_llm_refused_rate"] == 1.0
            and summary["provider_errors"] == 0
            and summary["gate_violations"] == 0
            and summary["unexpected"] == 0
            and summary["grounded_rate"] >= baseline_rate
        )
        cost = summary["estimated_cost_usd"]
        ranked.append(
            {
                "model": summary["model"],
                "reasoning_effort": summary["reasoning_effort"],
                "eligible": eligible,
                "beats_or_matches_baseline": summary["grounded_rate"] >= baseline_rate,
                "grounded_rate": summary["grounded_rate"],
                "fallback_rate": summary["fallback_rate"],
                "pre_llm_refused_rate": summary["pre_llm_refused_rate"],
                "gate_violations": summary["gate_violations"],
                "provider_errors": summary["provider_errors"],
                "estimated_cost_usd": cost,
                "generation_latency_p50_ms": summary["generation_latency_p50_ms"],
                "_cost_sort": cost if cost is not None else float("inf"),
            }
        )
    ranked.sort(
        key=lambda item: (
            not item["eligible"],
            -item["grounded_rate"],
            item["_cost_sort"],
            item["generation_latency_p50_ms"],
        )
    )
    for position, item in enumerate(ranked, start=1):
        item["rank"] = position
        del item["_cost_sort"]
    return ranked


async def evaluate(
    models: Sequence[str],
    *,
    baseline: str = BASELINE_MODEL,
    reasoning_effort: str | None = None,
) -> dict[str, Any]:
    settings = get_settings()
    documents, chunks, _ = load_corpus()
    inner = build_embedding_provider(settings)
    cache = _load_cache(f"{inner.name}:{inner.model}")
    await _embed_missing_chunks(chunks, inner, cache, refresh=False)
    embeddings = CachedEmbeddings(inner, cache)
    repository = LocalRepository(documents, chunks, cache["chunks"])
    cases = load_eval_cases()
    summaries: dict[str, dict[str, Any]] = {}
    rows_by_model: dict[str, list[dict[str, Any]]] = {}
    for model in models:
        rows = await evaluate_model(
            model,
            cases,
            settings=settings,
            repository=repository,
            embeddings=embeddings,
            reasoning_effort=reasoning_effort,
        )
        rows_by_model[model] = rows
        summaries[model] = summarize_rows(model, rows, reasoning_effort)
    if embeddings.dirty:
        _save_cache(cache)
    return {
        "config": {
            "baseline": baseline,
            "reasoning_effort": reasoning_effort,
            "embedding_provider": inner.name,
            "embedding_model": inner.model,
            "cases": len(cases),
            "base_url": settings.opencode_base_url,
        },
        "summary": summaries,
        "ranking": rank_models(summaries, baseline),
        "cases": rows_by_model,
    }


def _print_report(report: dict[str, Any]) -> None:
    print("ranking (correctness -> cost -> latency):")
    for item in report["ranking"]:
        cost = item["estimated_cost_usd"]
        cost_text = f"${cost:.4f}" if cost is not None else "n/a"
        print(
            f"#{item['rank']} {item['model']}"
            f" effort={item['reasoning_effort'] or 'default'}"
            f" eligible={item['eligible']}"
            f" grounded={item['grounded_rate']}"
            f" fallback={item['fallback_rate']}"
            f" pre_llm={item['pre_llm_refused_rate']}"
            f" violations={item['gate_violations']}"
            f" errors={item['provider_errors']}"
            f" cost={cost_text}"
            f" p50={item['generation_latency_p50_ms']}ms"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--models",
        default=",".join(DEFAULT_CANDIDATES),
        help="comma-separated OpenCode model IDs",
    )
    parser.add_argument("--baseline", default=BASELINE_MODEL)
    parser.add_argument(
        "--reasoning-effort",
        default=None,
        help="optional reasoning_effort sent in the provider payload",
    )
    parser.add_argument("--json", type=Path, help="write the full report to this path")
    args = parser.parse_args()
    models = [item.strip() for item in args.models.split(",") if item.strip()]
    report = asyncio.run(
        evaluate(
            models, baseline=args.baseline, reasoning_effort=args.reasoning_effort
        )
    )
    _print_report(report)
    if args.json:
        args.json.write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(f"report: {args.json}")


if __name__ == "__main__":
    main()
