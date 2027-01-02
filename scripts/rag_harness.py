"""CLI observability harness for the real Qalbu RAG pipeline.

Runs one or more prompts through QalbuRAG with the configured database,
embedding provider, and LLM, recording safety, intent, retrieval, generation,
quality-gate logs, final response, and timings.

    python -m scripts.rag_harness "Aku sedih dan capek"
    python -m scripts.rag_harness --cases prompts.json --json trace.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from app.core.config import Settings, get_settings
from app.database.postgres import close_pool, get_pool
from app.database.queries import PostgresQuranRepository
from app.models.chat import ChatRequest
from app.models.quran import QuranDocument
from app.models.rag import RetrievalResult
from app.providers.factory import embedding_identity
from app.rag.citation_validator import source_status
from app.rag.pipeline import (
    QalbuRAG,
    build_retrieval_query,
    extract_verse_references,
)
from app.rag.query_processing import classify_intent, understand_query
from app.rag.runtime import build_rag_pipeline

_RAG_LOGGERS = ("app.rag.pipeline", "app.rag.retriever")
_PREVIEW_CHARS = 140


def _preview(value: str | None, limit: int = _PREVIEW_CHARS) -> str | None:
    if not value:
        return None
    text = " ".join(value.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _document_summary(document: QuranDocument) -> dict[str, Any]:
    return {
        "id": document.id,
        "surah_number": document.surah_number,
        "surah_name": document.surah_name,
        "ayah_start": document.ayah_start,
        "ayah_end": document.ayah_end,
        "source_status": source_status(document),
        "source_provider": document.metadata.get("source_provider"),
        "translation_chars": len(document.translation or ""),
        "tafsir_chars": len(document.tafsir or ""),
        "translation_preview": _preview(document.translation),
        "tafsir_preview": _preview(document.tafsir),
        "themes": list(document.themes),
    }


def _match_summary(result: RetrievalResult) -> dict[str, Any]:
    return {
        "child_id": result.child_id,
        "parent_id": result.parent_id,
        "chunk_type": result.chunk_type,
        "score": result.score,
        "cosine_score": result.cosine_score,
        "lexical_score": result.lexical_score,
        "surah_number": result.surah_number,
        "surah_name": result.surah_name,
        "ayah_start": result.ayah_start,
        "ayah_end": result.ayah_end,
    }


class TracingRepository:
    """Forward repository calls while recording every retrieval boundary."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.reset()

    def reset(self) -> None:
        self.match_calls: list[dict[str, Any]] = []
        self.document_fetches: list[dict[str, Any]] = []
        self.documents: list[dict[str, Any]] = []
        self._seen_document_ids: set[str] = set()

    def _record_documents(self, documents: list[QuranDocument]) -> None:
        for document in documents:
            if document.id in self._seen_document_ids:
                continue
            self._seen_document_ids.add(document.id)
            self.documents.append(_document_summary(document))

    async def match_chunks(
        self, embedding: list[float], top_k: int
    ) -> list[RetrievalResult]:
        results = await self.inner.match_chunks(embedding, top_k)
        self.match_calls.append(
            {
                "mode": "vector",
                "query": None,
                "top_k": top_k,
                "results": [_match_summary(result) for result in results],
            }
        )
        return results

    async def match_chunks_hybrid(
        self, embedding: list[float], query_text: str, top_k: int
    ) -> list[RetrievalResult]:
        results = await self.inner.match_chunks_hybrid(embedding, query_text, top_k)
        self.match_calls.append(
            {
                "mode": "hybrid",
                "query": query_text,
                "top_k": top_k,
                "results": [_match_summary(result) for result in results],
            }
        )
        return results

    async def get_documents(self, ids: list[str]) -> list[QuranDocument]:
        documents = await self.inner.get_documents(ids)
        self.document_fetches.append(
            {"requested_ids": list(ids), "returned_ids": [doc.id for doc in documents]}
        )
        self._record_documents(documents)
        return documents

    async def get_verse_documents(self, verse_keys: list[str]) -> list[QuranDocument]:
        getter = getattr(self.inner, "get_verse_documents", None)
        documents = await getter(verse_keys) if getter is not None else []
        self.document_fetches.append(
            {
                "requested_verse_keys": list(verse_keys),
                "returned_ids": [doc.id for doc in documents],
            }
        )
        self._record_documents(documents)
        return documents

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)


class TracingLLM:
    """Forward LLM calls while recording prompts, context, answers, and timing."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.reset()

    def reset(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def generate(
        self,
        query: str,
        context: str,
        max_tokens: int = 120,
        system_prompt: str | None = None,
    ) -> Any:
        entry: dict[str, Any] = {
            "system_prompt_kind": "custom" if system_prompt else "default",
            "query": query,
            "context": context,
            "max_tokens": max_tokens,
        }
        started = time.perf_counter()
        try:
            if system_prompt is None:
                response = await self.inner.generate(query, context, max_tokens)
            else:
                response = await self.inner.generate(
                    query, context, max_tokens, system_prompt=system_prompt
                )
            entry["answer"] = response.answer
            entry["references"] = [
                reference.parent_id for reference in response.references
            ]
            entry["safety_note"] = response.safety_note
            return response
        except Exception as exc:
            entry["error"] = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            entry["duration_ms"] = round(
                (time.perf_counter() - started) * 1000, 2
            )
            self.calls.append(entry)

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)


class _LogCapture(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.INFO)
        self.records: list[dict[str, Any]] = []

    def reset(self) -> None:
        self.records.clear()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = record.getMessage()
        except Exception:
            message = str(record.msg)
        self.records.append(
            {
                "level": record.levelname,
                "logger": record.name,
                "message": message,
            }
        )


async def run_case(
    rag: QalbuRAG,
    repository: TracingRepository,
    llm: TracingLLM,
    request: ChatRequest,
    request_id: str,
) -> dict[str, Any]:
    """Run one request and return a JSON-serializable pipeline trace."""
    repository.reset()
    llm.reset()
    capture = _LogCapture()
    loggers = [logging.getLogger(name) for name in _RAG_LOGGERS]
    previous_levels = [logger.level for logger in loggers]
    for logger in loggers:
        if logger.level == logging.NOTSET or logger.level > logging.INFO:
            logger.setLevel(logging.INFO)
        logger.addHandler(capture)

    events: list[dict[str, Any]] = []
    try:
        safety = rag.safety.check(request.message)
        intent = classify_intent(request.message)
        understanding = understand_query(request.message)
        intent_trace = intent.model_dump(mode="json")
        intent_trace["themes"] = list(understanding.possible_themes)
        retrieval_query = build_retrieval_query(request.message, request.history)
        async for event, payload in rag.stream_events(request, request_id):
            events.append({"event": event, "payload": payload})
    finally:
        for logger, level in zip(loggers, previous_levels, strict=True):
            logger.removeHandler(capture)
            logger.setLevel(level)

    response_event = next(
        (event for event in events if event["event"] == "response"), None
    )
    crisis_event = next(
        (event for event in events if event["event"] == "crisis"), None
    )
    done_event = next((event for event in events if event["event"] == "done"), None)
    response_payload = response_event["payload"] if response_event else None
    crisis_payload = crisis_event["payload"] if crisis_event else None
    done_payload = done_event["payload"] if done_event else {}
    final: dict[str, Any] = {
        "event": "response" if response_event else ("crisis" if crisis_event else None),
        "mode": response_payload.get("mode") if response_payload else None,
        "reason_code": response_payload.get("reason_code") if response_payload else None,
        "answer": (
            response_payload.get("answer")
            if response_payload
            else crisis_payload.get("message") if crisis_payload else None
        ),
        "references": (
            response_payload.get("references", []) if response_payload else []
        ),
        "hadiths": response_payload.get("hadiths", []) if response_payload else [],
        "safety_note": (
            response_payload.get("safety_note") if response_payload else None
        ),
        "timings": done_payload.get("timings"),
    }
    return {
        "request_id": request_id,
        "message": request.message,
        "history": [item.model_dump(mode="json") for item in request.history],
        "safety": {
            "level": safety.level.value,
            "category": safety.category,
            "pattern_id": safety.pattern_id,
        },
        "intent": intent_trace,
        "retrieval": {
            "query": retrieval_query,
            "verse_references": extract_verse_references(request.message),
            "match_calls": repository.match_calls,
            "document_fetches": repository.document_fetches,
            "documents": repository.documents,
        },
        "generation": {"calls": llm.calls},
        "logs": capture.records,
        "events": events,
        "final": final,
    }


def _llm_model(settings: Settings) -> str:
    if settings.llm_provider == "opencode":
        return settings.opencode_model
    if settings.llm_provider == "gemini":
        return settings.gemini_model
    return settings.ollama_model


def _config_summary(settings: Settings) -> dict[str, Any]:
    return {
        "corpus": settings.quran_corpus,
        "retrieval_mode": settings.retrieval_mode,
        "min_retrieval_score": settings.min_retrieval_score,
        "min_hadith_score": settings.min_hadith_score,
        "top_k_retrieval": settings.top_k_retrieval,
        "retrieval_parent_k": settings.retrieval_parent_k,
        "llm_provider": settings.llm_provider,
        "llm_model": _llm_model(settings),
        "embedding": ":".join(embedding_identity(settings)),
        "profile": settings.qalbu_profile,
    }


async def run_batch(
    requests: Sequence[ChatRequest],
    settings: Settings,
) -> dict[str, Any]:
    if not settings.configured_for_rag:
        raise RuntimeError("DATABASE_URL atau SUPABASE_DB_URL wajib dikonfigurasi")
    pool = await get_pool(settings)
    try:
        repository = PostgresQuranRepository(pool, settings.quran_corpus)
        traced_repository = TracingRepository(repository)
        rag = build_rag_pipeline(settings, traced_repository)
        traced_llm = TracingLLM(rag.llm)
        rag.llm = traced_llm
        cases = []
        for index, request in enumerate(requests, start=1):
            cases.append(
                await run_case(
                    rag,
                    traced_repository,
                    traced_llm,
                    request,
                    f"harness-{index}",
                )
            )
        return {"config": _config_summary(settings), "cases": cases}
    finally:
        await close_pool()


def load_cases(path: Path) -> list[ChatRequest]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, dict):
        payload = payload.get("cases", payload.get("messages"))
    if not isinstance(payload, list):
        raise ValueError("file cases harus berisi list pesan atau {cases|messages: [...]}")
    requests: list[ChatRequest] = []
    for index, item in enumerate(payload, start=1):
        if isinstance(item, str):
            requests.append(ChatRequest(message=item))
            continue
        if not isinstance(item, dict):
            raise ValueError(f"case #{index} harus string atau object")
        message = item.get("message", item.get("query"))
        if not isinstance(message, str):
            raise ValueError(f"case #{index} tidak punya message/query string")
        data: dict[str, Any] = {"message": message}
        if "history" in item:
            data["history"] = item["history"]
        requests.append(ChatRequest.model_validate(data))
    return requests


def _format_number(value: float | None) -> str:
    return "-" if value is None else f"{value:.3f}"


def _format_retrieval(retrieval: dict[str, Any], lines: list[str]) -> None:
    lines.append(f"retrieval query: {retrieval['query']}")
    if retrieval["verse_references"]:
        lines.append(f"direct verse refs: {', '.join(retrieval['verse_references'])}")
    for call in retrieval["match_calls"]:
        lines.append(
            f"match {call['mode']} top_k={call['top_k']} results={len(call['results'])}"
        )
        for position, result in enumerate(call["results"], start=1):
            lines.append(
                f"  {position}. {result['parent_id']} ({result['chunk_type']}) "
                f"score={_format_number(result['score'])} "
                f"cos={_format_number(result['cosine_score'])} "
                f"lex={_format_number(result['lexical_score'])}"
            )
    for fetch in retrieval["document_fetches"]:
        keys = fetch.get("requested_verse_keys", fetch.get("requested_ids", []))
        lines.append(
            f"fetch documents requested={list(keys)} returned={fetch['returned_ids']}"
        )
    if retrieval["documents"]:
        lines.append(f"documents used ({len(retrieval['documents'])}):")
        for document in retrieval["documents"]:
            lines.append(
                f"  - {document['id']} | {document['surah_name']} "
                f"{document['ayah_start']}-{document['ayah_end']} | "
                f"{document['source_status']} | {document['translation_preview'] or ''}"
            )


def _format_generation(case: dict[str, Any], lines: list[str]) -> None:
    calls = case["generation"]["calls"]
    lines.append(f"llm calls: {len(calls)}")
    for position, call in enumerate(calls, start=1):
        lines.append(
            f"  {position}. prompt={call['system_prompt_kind']} "
            f"max_tokens={call['max_tokens']} context_chars={len(call['context'])} "
            f"refs={call['references'] if 'references' in call else 'error'} "
            f"duration_ms={call['duration_ms']}"
        )
        if call.get("error"):
            lines.append(f"     error: {call['error']}")


def format_case(index: int, case: dict[str, Any]) -> str:
    lines: list[str] = [f"\n=== [{index}] {case['message']} ==="]
    safety = case["safety"]
    lines.append(
        f"safety: {safety['level']} category={safety['category']} "
        f"pattern={safety['pattern_id']}"
    )
    intent = case["intent"]
    lines.append(
        f"intent: {intent['primary_intent']} requires_quran={intent['requires_quran']} "
        f"clarify={intent['needs_clarification']} confidence={intent['confidence']} "
        f"themes={intent['themes']}"
    )
    _format_retrieval(case["retrieval"], lines)
    _format_generation(case, lines)
    warnings = [
        record
        for record in case["logs"]
        if record["level"] in {"WARNING", "ERROR", "CRITICAL"}
    ]
    if warnings:
        lines.append(f"logs ({len(warnings)} warning/error):")
        for record in warnings:
            lines.append(f"  - {record['level']} {record['logger']}: {record['message']}")
    final = case["final"]
    lines.append(
        f"final: event={final['event']} mode={final['mode']} "
        f"reason_code={final['reason_code']} "
        f"references={len(final['references'])} hadiths={len(final['hadiths'])}"
    )
    if final["answer"]:
        lines.append(f"answer: {final['answer']}")
    if final["safety_note"]:
        lines.append(f"safety_note: {final['safety_note']}")
    if final["timings"]:
        lines.append(f"timings: {final['timings']}")
    return "\n".join(lines)


def format_report(report: dict[str, Any]) -> str:
    lines = [f"config: {json.dumps(report['config'], ensure_ascii=False)}"]
    for index, case in enumerate(report["cases"], start=1):
        lines.append(format_case(index, case))
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "messages",
        nargs="*",
        help="satu atau lebih pesan; tiap argumen dianggap satu kasus",
    )
    parser.add_argument(
        "--cases",
        type=Path,
        default=None,
        help="file JSON berisi list string atau object {message|query, history?}",
    )
    parser.add_argument(
        "--json",
        type=Path,
        default=None,
        help="tulis report lengkap ke path JSON",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.messages and args.cases:
        parser.error("pilih pesan posisional atau --cases, bukan keduanya")
    if not args.messages and args.cases is None:
        parser.error("berikan minimal satu pesan atau --cases")
    try:
        requests = (
            load_cases(args.cases)
            if args.cases is not None
            else [ChatRequest(message=message) for message in args.messages]
        )
    except Exception as exc:
        parser.error(str(exc))
    settings = get_settings()
    try:
        report = asyncio.run(run_batch(requests, settings))
    except Exception as exc:
        print(f"harness gagal: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(format_report(report))
    if args.json is not None:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"report: {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
