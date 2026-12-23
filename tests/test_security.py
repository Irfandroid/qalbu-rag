from fastapi.testclient import TestClient

from app.api.dependencies import get_rag
from app.api.routes import chat as chat_routes
from app.core.rate_limit import InMemoryRateLimiter
from app.main import MAX_REQUEST_BYTES, app


class FakeRag:
    async def stream_events(self, request, request_id):
        yield "response", {
            "answer": "Refleksi ringkas",
            "references": [],
            "evidence": [],
            "safety_note": None,
        }
        yield "done", {"profile": "local", "request_id": request_id}


def test_security_headers_on_frontend_and_api():
    client = TestClient(app)
    for path in ("/", "/api/health"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-frame-options"] == "DENY"
        assert response.headers["referrer-policy"] == "no-referrer"
        assert "frame-ancestors 'none'" in response.headers[
            "content-security-policy"
        ]
        assert "script-src 'self'" in response.headers["content-security-policy"]
        assert "camera=()" in response.headers["permissions-policy"]
        assert response.headers["cross-origin-opener-policy"] == "same-origin"
        assert "strict-transport-security" not in response.headers


def test_hsts_is_sent_only_over_https():
    response = TestClient(app, base_url="https://testserver").get("/api/health")
    assert response.headers["strict-transport-security"] == (
        "max-age=31536000; includeSubDomains"
    )


def test_oversized_request_is_rejected_before_parsing():
    client = TestClient(app)
    body = b'{"message":"' + b"a" * MAX_REQUEST_BYTES + b'"}'
    response = client.post(
        "/api/v1/chat",
        content=body,
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413
    assert response.json()["detail"]["code"] == "REQUEST_TOO_LARGE"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_invalid_content_length_is_rejected():
    client = TestClient(app)
    response = client.post(
        "/api/v1/chat",
        content=b"{}",
        headers={"Content-Type": "application/json", "Content-Length": "nope"},
    )
    assert response.status_code == 413


def test_chat_response_is_not_cacheable(monkeypatch):
    monkeypatch.setattr(chat_routes, "rate_limiter", InMemoryRateLimiter(10))
    app.dependency_overrides[get_rag] = lambda: FakeRag()
    try:
        response = TestClient(app).post(
            "/api/v1/chat", json={"message": "Aku sedang sedih"}
        )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
