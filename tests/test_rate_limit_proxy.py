"""Rate limiting must follow the client IP appended by the trusted proxy."""

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_rag
from app.api.routes import chat as chat_routes
from app.api.routes.chat import _forwarded_for
from app.core.config import get_settings
from app.core.rate_limit import InMemoryRateLimiter
from app.main import app

PROXY_PEER = ("172.18.0.4", 50000)


class FakeRag:
    async def stream_events(self, request, request_id):
        yield "response", {
            "answer": "Refleksi ringkas",
            "references": [],
            "evidence": [],
            "safety_note": None,
        }
        yield "done", {"profile": "local", "request_id": request_id}


@pytest.fixture(autouse=True)
def isolated_limiter(monkeypatch):
    monkeypatch.setattr(chat_routes, "rate_limiter", InMemoryRateLimiter(10))
    app.dependency_overrides[get_rag] = lambda: FakeRag()
    yield
    app.dependency_overrides.clear()
    get_settings.cache_clear()


def use_proxy_headers(monkeypatch, enabled: bool = True) -> None:
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "1" if enabled else "0")
    get_settings.cache_clear()


def chat(client: TestClient, forwarded: str | None = None):
    headers = {"Forwarded": forwarded} if forwarded else {}
    return client.post(
        "/api/v1/chat", json={"message": "Aku sedang sedih"}, headers=headers
    )


def test_spoofed_forwarded_is_ignored_by_default(monkeypatch):
    use_proxy_headers(monkeypatch, enabled=False)
    client = TestClient(app, client=PROXY_PEER)

    for index in range(10):
        assert chat(client, f"for=198.51.100.{index}").status_code == 200

    response = chat(client, "for=203.0.113.9")
    assert response.status_code == 429
    assert response.json()["detail"]["code"] == "RATE_LIMITED"


def test_forwarded_clients_get_separate_buckets(monkeypatch):
    use_proxy_headers(monkeypatch)
    client = TestClient(app, client=PROXY_PEER)

    for _ in range(10):
        assert chat(client, "for=203.0.113.7").status_code == 200

    assert chat(client, "for=203.0.113.7").status_code == 429
    assert chat(client, "for=203.0.113.8").status_code == 200


def test_leftmost_spoof_cannot_escape_the_appended_client_bucket(monkeypatch):
    use_proxy_headers(monkeypatch)
    client = TestClient(app, client=PROXY_PEER)

    for index in range(10):
        assert (
            chat(client, f"for=198.51.100.{index}, for=203.0.113.7").status_code == 200
        )

    assert chat(client, "for=192.0.2.1, for=203.0.113.7").status_code == 429


def test_invalid_or_missing_forwarded_falls_back_to_peer(monkeypatch):
    use_proxy_headers(monkeypatch)
    client = TestClient(app, client=PROXY_PEER)

    for _ in range(10):
        assert chat(client).status_code == 200

    assert chat(client, "for=_hidden").status_code == 429


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("for=203.0.113.7", "203.0.113.7"),
        ('For="[2001:db8::1]:4711"', "2001:db8::1"),
        ("for=192.0.2.1:1234;proto=https", "192.0.2.1"),
        ("for=9.9.9.9, for=203.0.113.7", "203.0.113.7"),
        ('by=203.0.113.43;for="203.0.113.7"', "203.0.113.7"),
        ("for=_hidden", None),
        ("proto=https", None),
        (None, None),
    ],
)
def test_forwarded_for_parser(header, expected):
    assert _forwarded_for(header) == expected
