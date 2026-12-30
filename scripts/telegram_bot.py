"""Telegram long-polling front end for Qalbu.

Runs on the same machine as the API with no inbound port, webhook, or public
URL. Messages go through Telegram servers and the configured LLM/embedding
providers; the bot process keeps only a bounded in-memory per-chat history that
is lost on restart.

    python -m scripts.telegram_bot
"""

from __future__ import annotations

import asyncio
import html
import logging
import time
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.database.postgres import close_pool, get_pool
from app.database.queries import PostgresQuranRepository
from app.models.chat import (
    MAX_HISTORY_CONTENT,
    MAX_HISTORY_MESSAGES,
    MAX_MESSAGE_CHARS,
    ChatHistoryItem,
    ChatRequest,
)
from app.rag.pipeline import QalbuRAG
from app.rag.runtime import build_rag_pipeline

logger = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)

TELEGRAM_API = "https://api.telegram.org"
MAX_TELEGRAM_CHARS = 3900
MAX_QUERY_CHARS = MAX_MESSAGE_CHARS
POLL_TIMEOUT_SECONDS = 25


def _escape(value: str) -> str:
    return html.escape(value, quote=False)


def _format_label(item: dict[str, Any]) -> str:
    name = str(item.get("surah_name") or item.get("parent_id") or "Sumber")
    start = item.get("ayah_start")
    end = item.get("ayah_end")
    if start is None:
        return name
    suffix = f"{start}" if end in (None, start) else f"{start}-{end}"
    return f"{name} {suffix}"


def format_reply(kind: str, payload: dict[str, Any]) -> str:
    """Render one pipeline event payload as Telegram HTML."""
    if kind == "crisis":
        message = _escape(str(payload.get("message") or ""))
        tel = payload.get("tel")
        label = payload.get("crisis_line") or "Layanan darurat setempat"
        if isinstance(tel, str) and tel.startswith("tel:"):
            return f"{message}\n\n{_escape(str(label))}: {_escape(tel)}"
        return message

    lines = [_escape(str(payload.get("answer") or ""))]
    evidence = payload.get("evidence") or []
    if isinstance(evidence, list) and evidence:
        lines.append("<b>Sumber:</b>")
        for item in evidence[:4]:
            if not isinstance(item, dict):
                continue
            line = f"- {_escape(_format_label(item))}"
            translation = item.get("translation")
            if isinstance(translation, str) and translation:
                line += f": {_escape(translation[:300])}"
            lines.append(line)
    note = payload.get("safety_note")
    if isinstance(note, str) and note:
        lines.append(_escape(note))
    return "\n\n".join(part for part in lines if part)


def _safe_cut(text: str, limit: int) -> int:
    if len(text) <= limit:
        return len(text)
    cut = limit
    while cut > 0:
        prefix = text[:cut]
        if prefix.rfind("<") > prefix.rfind(">"):
            cut = prefix.rfind("<")
            continue
        amp = prefix.rfind("&")
        if amp > prefix.rfind(";"):
            end = text.find(";", amp + 1, min(len(text), amp + 12))
            if end == -1 or end >= cut:
                cut = amp
                continue
        return cut
    return limit


def split_message(text: str, limit: int = MAX_TELEGRAM_CHARS) -> list[str]:
    """Split into valid Telegram HTML chunks without cutting tags or entities."""
    chunks: list[str] = []
    remaining = text
    while len(remaining) > limit:
        cut = _safe_cut(remaining, limit)
        newline = remaining.rfind("\n", 0, cut)
        if newline > limit // 2:
            cut = newline + 1
        chunks.append(remaining[:cut])
        remaining = remaining[cut:]
    if remaining:
        chunks.append(remaining)
    return [chunk for chunk in chunks if chunk]


async def answer_message(
    rag: QalbuRAG,
    text: str,
    request_id: str,
    history: list[ChatHistoryItem] | None = None,
) -> str:
    try:
        request = ChatRequest(message=text, history=list(history or []))
    except ValueError:
        return f"Pesan maksimal {MAX_QUERY_CHARS} karakter."
    kind: str | None = None
    payload: dict[str, Any] = {}
    async for event_kind, event_payload in rag.stream_events(request, request_id):
        if event_kind in {"response", "crisis"}:
            kind, payload = event_kind, event_payload
    if kind is None:
        return "Maaf, belum ada jawaban yang bisa kukirim. Coba lagi sebentar."
    answer = payload.get("answer")
    if (
        history is not None
        and kind == "response"
        and payload.get("mode") != "scope_limit"
        and isinstance(answer, str)
        and answer
    ):
        history.extend(
            (
                ChatHistoryItem(role="user", content=text[:MAX_HISTORY_CONTENT]),
                ChatHistoryItem(
                    role="assistant", content=answer[:MAX_HISTORY_CONTENT]
                ),
            )
        )
        del history[:-MAX_HISTORY_MESSAGES]
    return format_reply(kind, payload)


async def _get_updates(
    client: httpx.AsyncClient, token: str, offset: int, timeout: int
) -> list[dict[str, Any]]:
    response = await client.get(
        f"{TELEGRAM_API}/bot{token}/getUpdates",
        params={"offset": offset, "timeout": timeout, "allowed_updates": '["message"]'},
        timeout=timeout + 15,
    )
    response.raise_for_status()
    body = response.json()
    if not body.get("ok"):
        raise RuntimeError("Telegram getUpdates returned ok=false")
    return list(body.get("result", []))


async def _send_message(
    client: httpx.AsyncClient, token: str, chat_id: int, text: str
) -> None:
    for chunk in split_message(text):
        response = await client.post(
            f"{TELEGRAM_API}/bot{token}/sendMessage",
            json={
                "chat_id": chat_id,
                "text": chunk,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
            timeout=60,
        )
        response.raise_for_status()


def allowed_chat_ids(settings: Settings) -> set[int]:
    raw = settings.telegram_allowed_chat_ids
    if raw is None:
        return set()
    items = [item.strip() for item in raw.split(",") if item.strip()]
    if not items:
        raise ValueError("TELEGRAM_ALLOWED_CHAT_IDS is set but empty")
    allowed: set[int] = set()
    for item in items:
        if not item.lstrip("-").isdigit():
            raise ValueError("TELEGRAM_ALLOWED_CHAT_IDS contains invalid chat id")
        allowed.add(int(item))
    return allowed


async def run(settings: Settings | None = None) -> None:
    settings = settings or get_settings()
    token = settings.telegram_bot_token
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN wajib diisi")
    if not settings.configured_for_rag:
        raise RuntimeError("DATABASE_URL atau SUPABASE_DB_URL wajib dikonfigurasi")
    allowed = allowed_chat_ids(settings)
    pool = await get_pool(settings)
    try:
        rag = build_rag_pipeline(
            settings, PostgresQuranRepository(pool, settings.quran_corpus)
        )
        async with httpx.AsyncClient() as client:
            offset = 0
            histories: dict[int, list[ChatHistoryItem]] = {}
            try:
                for update in await _get_updates(client, token, offset, timeout=0):
                    offset = int(update.get("update_id", offset)) + 1
            except (httpx.HTTPError, RuntimeError) as exc:
                logger.warning("telegram_startup_poll_failed error=%s", type(exc).__name__)
            while True:
                try:
                    updates = await _get_updates(
                        client, token, offset, POLL_TIMEOUT_SECONDS
                    )
                except (httpx.HTTPError, RuntimeError) as exc:
                    logger.warning("telegram_poll_failed error=%s", type(exc).__name__)
                    await asyncio.sleep(3)
                    continue
                for update in updates:
                    offset = int(update.get("update_id", offset)) + 1
                    message = update.get("message") or {}
                    chat_id = (message.get("chat") or {}).get("id")
                    text = message.get("text")
                    if not isinstance(chat_id, int) or not isinstance(text, str):
                        continue
                    if not text.strip():
                        continue
                    if allowed and chat_id not in allowed:
                        continue
                    try:
                        reply = await answer_message(
                            rag,
                            text.strip(),
                            f"tg-{time.time_ns()}",
                            histories.setdefault(chat_id, []),
                        )
                        await _send_message(client, token, chat_id, reply)
                    except Exception as exc:
                        logger.warning(
                            "telegram_message_failed error=%s", type(exc).__name__
                        )
                        try:
                            await _send_message(
                                client,
                                token,
                                chat_id,
                                "Maaf, terjadi kendala saat memproses pesan.",
                            )
                        except (httpx.HTTPError, RuntimeError) as send_exc:
                            logger.warning(
                                "telegram_fallback_failed error=%s",
                                type(send_exc).__name__,
                            )
    finally:
        await close_pool()


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(run())


if __name__ == "__main__":
    main()
