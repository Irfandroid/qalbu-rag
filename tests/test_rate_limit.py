from app.core.rate_limit import InMemoryRateLimiter, rate_limit_key


def test_rate_limiter_blocks_after_limit_then_expires():
    limiter = InMemoryRateLimiter(max_requests=2, window_seconds=60)
    assert limiter.allow("127.0.0.1", now=0)
    assert limiter.allow("127.0.0.1", now=1)
    assert not limiter.allow("127.0.0.1", now=2)
    assert limiter.allow("127.0.0.1", now=60)


def test_ipv6_addresses_share_one_64_bucket():
    assert rate_limit_key("2001:db8::1") == rate_limit_key("2001:db8::ffff")
    assert rate_limit_key("2001:db8:0:1::1") != rate_limit_key("2001:db8::1")


def test_ipv4_mapped_ipv6_uses_the_ipv4_bucket():
    assert rate_limit_key("::ffff:203.0.113.7") == rate_limit_key("203.0.113.7")


def test_stale_keys_are_evicted_above_the_cap():
    limiter = InMemoryRateLimiter(
        max_requests=1, window_seconds=60, max_tracked_keys=2
    )

    for index in range(3):
        assert limiter.allow(f"198.51.100.{index}", now=0)

    assert limiter.allow("203.0.113.9", now=61)
    assert len(limiter._requests) == 1
