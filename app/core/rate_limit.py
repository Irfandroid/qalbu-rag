"""Rate limiter: in-memory sliding window, or shared Redis fixed window."""

from __future__ import annotations

import logging
import os
import time
from collections import defaultdict, deque
from ipaddress import IPv6Address, ip_address
from threading import Lock
from typing import Any

logger = logging.getLogger(__name__)
MAX_TRACKED_KEYS = 10_000


def rate_limit_key(value: str) -> str:
    """Collapse an IPv6 client to its /64 so rotating addresses cannot bypass limits."""
    try:
        address = ip_address(value)
    except ValueError:
        return value
    if isinstance(address, IPv6Address):
        if address.ipv4_mapped:
            return str(address.ipv4_mapped)
        return f"{IPv6Address(int(address) >> 64 << 64)}/64"
    return str(address)


class InMemoryRateLimiter:
    """Sliding-window IP limiter for one FastAPI process."""

    def __init__(
        self,
        max_requests: int,
        window_seconds: int = 60,
        max_tracked_keys: int = MAX_TRACKED_KEYS,
    ) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._max_tracked_keys = max_tracked_keys
        self._requests: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def allow(self, key: str, now: float | None = None) -> bool:
        current = now if now is not None else time.monotonic()
        bucket = rate_limit_key(key)
        with self._lock:
            # shortcut: full sweep only above the cap; move to Redis if replicas share state.
            if len(self._requests) > self._max_tracked_keys:
                cutoff = current - self.window_seconds
                for stale_key in [
                    key
                    for key, times in self._requests.items()
                    if not times or times[-1] <= cutoff
                ]:
                    del self._requests[stale_key]
            recent = self._requests[bucket]
            while recent and current - recent[0] >= self.window_seconds:
                recent.popleft()
            if len(recent) >= self.max_requests:
                return False
            recent.append(current)
            return True


class RedisRateLimiter:
    """Shared fixed-window limiter for multiple API replicas.

    shortcut: fixed window (burst at boundary up to 2x limit), switch to a Lua
    sliding window if boundary bursts matter.
    """

    def __init__(
        self,
        max_requests: int,
        window_seconds: int = 60,
        *,
        client: Any | None = None,
        prefix: str | None = None,
        url: str | None = None,
    ) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._fallback = InMemoryRateLimiter(max_requests, window_seconds)
        if client is not None:
            self._client = client
            self._prefix = prefix or "qalbu:"
        else:
            resolved_url = url or os.getenv("REDIS_URL")
            if not resolved_url:
                raise RuntimeError("REDIS_URL is not configured")
            import redis

            self._client = redis.Redis.from_url(
                resolved_url, socket_timeout=1.5, socket_connect_timeout=1.5
            )
            self._prefix = prefix or os.getenv("REDIS_PREFIX") or "qalbu:"

    def allow(self, key: str, now: float | None = None) -> bool:
        current = time.time() if now is None else now
        bucket = rate_limit_key(key)
        window_id = int(current // self.window_seconds)
        redis_key = f"{self._prefix}rate:{bucket}:{window_id}"
        try:
            pipe = self._client.pipeline()
            pipe.incr(redis_key)
            pipe.expire(redis_key, self.window_seconds + 1)
            count, _ = pipe.execute()
            return int(count) <= self.max_requests
        except Exception:
            logger.warning("redis_rate_limit_fallback")
            return self._fallback.allow(key, now)


def build_rate_limiter(max_requests: int, window_seconds: int = 60) -> Any:
    try:
        from app.core.config import get_settings

        settings = get_settings()
        url, prefix = settings.redis_url, settings.redis_prefix
    except Exception:
        url, prefix = os.getenv("REDIS_URL"), os.getenv("REDIS_PREFIX", "qalbu:")
    if url:
        try:
            return RedisRateLimiter(
                max_requests, window_seconds, prefix=prefix, url=url
            )
        except Exception:
            logger.warning("redis_rate_limit_init_fallback")
    return InMemoryRateLimiter(max_requests, window_seconds)
