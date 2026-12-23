"""Process-local fixed-window rate limiter."""

import time
from collections import defaultdict, deque
from ipaddress import IPv6Address, ip_address
from threading import Lock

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
    """Sliding-window IP limiter for one FastAPI process.

    Keeps timestamps of accepted requests, so it enforces at most
    ``max_requests`` per ``window_seconds`` per key. Deploy behind a shared
    store/rate limiter before running multiple API replicas.
    """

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
