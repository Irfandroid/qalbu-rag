"""Bounded TTL/LRU cache with optional shared Redis backend.

Without REDIS_URL the caches stay process-local. With REDIS_URL the same
JSON-serializable values (embedding vectors, validated LLM responses) are
shared across instances with TTL. Keys are hashes, never raw prompts.
"""

from __future__ import annotations

import json
import logging
import os
from collections import OrderedDict
from dataclasses import dataclass
from threading import Lock
from time import monotonic
from typing import Any, Generic, TypeVar, cast

logger = logging.getLogger(__name__)
T = TypeVar("T")


@dataclass
class CacheEntry(Generic[T]):
    value: T
    expires_at: float


class TTLCache(Generic[T]):
    """Small process-local LRU cache. Never persists user prompts to disk."""

    def __init__(self, ttl_seconds: int, max_entries: int) -> None:
        self.ttl_seconds = ttl_seconds
        self.max_entries = max_entries
        self._entries: OrderedDict[str, CacheEntry[T]] = OrderedDict()
        self._lock = Lock()

    def get(self, key: str) -> T | None:
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            if entry.expires_at <= monotonic():
                del self._entries[key]
                return None
            self._entries.move_to_end(key)
            return entry.value

    def set(self, key: str, value: T) -> None:
        with self._lock:
            self._entries[key] = CacheEntry(value, monotonic() + self.ttl_seconds)
            self._entries.move_to_end(key)
            while len(self._entries) > self.max_entries:
                self._entries.popitem(last=False)


def _redis_config() -> tuple[str | None, str]:
    try:
        from app.core.config import get_settings

        settings = get_settings()
        return settings.redis_url, settings.redis_prefix
    except Exception:
        return os.getenv("REDIS_URL"), os.getenv("REDIS_PREFIX", "qalbu:")


class RedisTTLCache(Generic[T]):
    """Redis-backed TTL cache with local LRU fallback when Redis is unavailable."""

    def __init__(
        self,
        ttl_seconds: int,
        max_entries: int,
        namespace: str,
        *,
        client: Any | None = None,
        prefix: str | None = None,
    ) -> None:
        self.ttl_seconds = ttl_seconds
        self.max_entries = max_entries
        self.namespace = namespace
        self._fallback: TTLCache[T] = TTLCache(ttl_seconds, max_entries)
        if client is not None:
            self._client = client
            self._prefix = prefix or "qalbu:"
        else:
            url, default_prefix = _redis_config()
            if not url:
                raise RuntimeError("REDIS_URL is not configured")
            import redis

            self._client = redis.Redis.from_url(
                url, socket_timeout=1.5, socket_connect_timeout=1.5
            )
            self._prefix = prefix or default_prefix

    def _key(self, key: str) -> str:
        return f"{self._prefix}{self.namespace}:{key}"

    def get(self, key: str) -> T | None:
        try:
            raw = self._client.get(self._key(key))
            if raw is None:
                return None
            if isinstance(raw, bytes):
                raw = raw.decode("utf-8")
            return cast(T, json.loads(raw))
        except Exception:
            logger.warning("redis_cache_get_fallback namespace=%s", self.namespace)
            return self._fallback.get(key)

    def set(self, key: str, value: T) -> None:
        try:
            payload = json.dumps(value, separators=(",", ":"))
            self._client.setex(self._key(key), self.ttl_seconds, payload)
        except Exception:
            logger.warning("redis_cache_set_fallback namespace=%s", self.namespace)
            self._fallback.set(key, value)


def build_cache(
    ttl_seconds: int, max_entries: int, namespace: str
) -> TTLCache[Any] | RedisTTLCache[Any]:
    url, prefix = _redis_config()
    if url:
        try:
            return RedisTTLCache(
                ttl_seconds, max_entries, namespace, prefix=prefix
            )
        except Exception:
            logger.warning("redis_cache_init_fallback namespace=%s", namespace)
    return TTLCache(ttl_seconds, max_entries)


query_embedding_cache: TTLCache[list[float]] | RedisTTLCache[list[float]] = cast(
    Any, build_cache(ttl_seconds=900, max_entries=500, namespace="embed")
)
llm_response_cache: TTLCache[dict[str, object]] | RedisTTLCache[dict[str, object]] = cast(
    Any, build_cache(ttl_seconds=3600, max_entries=500, namespace="llm")
)
