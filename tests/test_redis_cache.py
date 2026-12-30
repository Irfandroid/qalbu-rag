from app.core.cache import RedisTTLCache
from app.core.rate_limit import RedisRateLimiter


class FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, object] = {}
        self.ttls: dict[str, int] = {}

    def get(self, key: str):
        return self.store.get(key)

    def setex(self, key: str, ttl: int, value: str) -> None:
        self.store[key] = value
        self.ttls[key] = ttl


class BrokenRedis:
    def get(self, key: str):
        raise RuntimeError("redis down")

    def setex(self, key: str, ttl: int, value: str) -> None:
        raise RuntimeError("redis down")

    def pipeline(self):
        raise RuntimeError("redis down")


def test_redis_cache_roundtrip_with_namespace_and_ttl():
    fake = FakeRedis()
    cache = RedisTTLCache(60, 10, "embed", client=fake, prefix="qalbu:")

    cache.set("abc", [0.1, 0.2, 0.3])

    assert "qalbu:embed:abc" in fake.store
    assert fake.ttls["qalbu:embed:abc"] == 60
    assert cache.get("abc") == [0.1, 0.2, 0.3]


def test_redis_cache_falls_back_to_local_memory_on_error():
    cache = RedisTTLCache(60, 10, "llm", client=BrokenRedis())

    cache.set("key", {"answer": "ok"})

    assert cache.get("key") == {"answer": "ok"}


class FakePipeline:
    def __init__(self, redis: "FakeCountRedis") -> None:
        self.redis = redis
        self.key = ""
        self.ttl = 0

    def incr(self, key: str) -> None:
        self.key = key
        self.redis.counts[key] = self.redis.counts.get(key, 0) + 1

    def expire(self, key: str, ttl: int) -> None:
        self.ttl = ttl

    def execute(self) -> tuple[int, bool]:
        return self.redis.counts[self.key], True


class FakeCountRedis:
    def __init__(self) -> None:
        self.counts: dict[str, int] = {}

    def pipeline(self) -> FakePipeline:
        return FakePipeline(self)


def test_redis_rate_limiter_blocks_over_limit_per_window():
    fake = FakeCountRedis()
    limiter = RedisRateLimiter(2, 60, client=fake, prefix="qalbu:")

    assert limiter.allow("203.0.113.7", now=0)
    assert limiter.allow("203.0.113.7", now=10)
    assert not limiter.allow("203.0.113.7", now=20)
    assert limiter.allow("203.0.113.7", now=60)


def test_redis_rate_limiter_falls_back_when_redis_fails():
    limiter = RedisRateLimiter(1, 60, client=BrokenRedis())

    assert limiter.allow("203.0.113.7", now=0)
    assert not limiter.allow("203.0.113.7", now=1)
