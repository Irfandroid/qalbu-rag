import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_rag
from app.api.routes import chat as chat_routes
from app.core.rate_limit import InMemoryRateLimiter
from app.main import app


class FakeRag:
    async def stream_events(self, request, request_id):
        yield "response", {
            "answer": "Refleksi ringkas",
            "references": [],
            "evidence": [],
            "safety_note": None,
        }
        yield "done", {"request_id": request_id, "profile": "local"}


@pytest.fixture(autouse=True)
def isolated_limiter(monkeypatch):
    monkeypatch.setattr(chat_routes, "rate_limiter", InMemoryRateLimiter(10))
    app.dependency_overrides[get_rag] = lambda: FakeRag()
    yield
    app.dependency_overrides.clear()


def post(client: TestClient, message: str = "aku sedang sedih"):
    return client.post("/api/v1/chat", json={"message": message})


def test_crisis_message_bypasses_an_exhausted_quota():
    client = TestClient(app)
    for _ in range(10):
        assert post(client).status_code == 200

    response = post(client, "aku ingin bunuh diri")

    assert response.status_code == 200
    assert "event: response" in response.text


def test_regular_message_is_still_rate_limited():
    client = TestClient(app)
    for _ in range(10):
        assert post(client).status_code == 200

    response = post(client)

    assert response.status_code == 429
    assert response.json()["detail"]["code"] == "RATE_LIMITED"
