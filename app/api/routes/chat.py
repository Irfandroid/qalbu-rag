"""Chat HTTP boundary: auth gate, rate limit, timeout, and SSE framing."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Mapping
from ipaddress import ip_address
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.api.dependencies import get_rag, require_user
from app.core.auth import AuthUser
from app.core.config import get_settings
from app.core.rate_limit import InMemoryRateLimiter
from app.models.chat import ChatRequest
from app.rag.pipeline import QalbuRAG
from app.safety.guardrails import SafetyGuardrails, SafetyLevel

router = APIRouter(tags=["chat"])
logger = logging.getLogger(__name__)
rate_limiter = InMemoryRateLimiter(get_settings().chat_rate_limit_per_minute)
safety = SafetyGuardrails()


def _client_ip(request: Request) -> str:
    """Rate-limit key: the proxy-appended client IP, never a client-supplied one."""
    if get_settings().trust_proxy_headers:
        forwarded = _forwarded_for(request.headers.get("forwarded"))
        if forwarded is not None:
            return forwarded
    return request.client.host if request.client else "unknown"


def _forwarded_for(header: str | None) -> str | None:
    """Rightmost valid ``for=`` from RFC 7239 ``Forwarded``; proxies append."""
    if not header:
        return None
    for element in reversed(header.split(",")):
        for parameter in element.split(";"):
            name, _, value = parameter.partition("=")
            if name.strip().lower() != "for":
                continue
            candidate = value.strip().strip('"')
            if candidate.startswith("["):
                candidate = candidate[1:].split("]", 1)[0]
            elif candidate.count(":") == 1:
                candidate = candidate.rsplit(":", 1)[0]
            try:
                return str(ip_address(candidate))
            except ValueError:
                continue
    return None


def _check_rate_limit(request: Request) -> None:
    if not rate_limiter.allow(_client_ip(request)):
        raise HTTPException(
            status_code=429,
            detail={"code": "RATE_LIMITED", "message": "Coba lagi dalam satu menit."},
        )


def _sse(event: str, payload: Mapping[str, object]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _error_event(code: str, message: str, request_id: str) -> str:
    return _sse("error", {"code": code, "message": message, "request_id": request_id})


def _done_event(request_id: str) -> str:
    return _sse(
        "done",
        {"request_id": request_id, "profile": get_settings().qalbu_profile},
    )


@router.post("/api/v1/chat", response_class=StreamingResponse)
async def stream_chat(
    request: ChatRequest,
    http_request: Request,
    _user: AuthUser | None = Depends(require_user),  # noqa: B008
    rag: QalbuRAG = Depends(get_rag),  # noqa: B008
) -> StreamingResponse:
    # Crisis messages must never be refused by quota; the gate is local and cheap.
    if safety.check(request.message).level != SafetyLevel.IMMEDIATE_DANGER:
        _check_rate_limit(http_request)
    request_id = str(uuid4())

    async def events() -> AsyncIterator[str]:
        try:
            async with asyncio.timeout(get_settings().request_timeout_seconds):
                async for event, payload in rag.stream_events(request, request_id):
                    yield _sse(event, payload)
        except TimeoutError:
            logger.warning("stream_chat_timeout request_id=%s", request_id)
            yield _error_event(
                "REQUEST_TIMEOUT",
                "Proses refleksi melewati batas waktu. Coba lagi.",
                request_id,
            )
            yield _done_event(request_id)
        except Exception:
            logger.exception("stream_chat_failed request_id=%s", request_id)
            yield _error_event(
                "RAG_UNAVAILABLE",
                "Layanan refleksi belum dapat dihubungi.",
                request_id,
            )
            yield _done_event(request_id)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-store",
            "X-Accel-Buffering": "no",
            "X-Request-ID": request_id,
        },
    )
