from urllib.parse import parse_qs, quote, urlsplit

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.dependencies import get_rag
from app.api.routes import auth as auth_routes
from app.core.auth import safe_next_path
from app.core.config import Settings, get_settings
from app.main import app

CLIENT_ID = "qalbu-test.apps.googleusercontent.com"
CLIENT_SECRET = "test-client-secret"
SESSION_SECRET = "s" * 40
PROFILE = {
    "sub": "117000000000000000001",
    "email": "mirfana141@gmail.com",
    "email_verified": True,
    "name": "Muhamad Irfan Afriyansyah",
    "picture": "https://lh3.googleusercontent.com/a/test",
}


class FakeRag:
    async def stream_events(self, request, request_id):
        yield "response", {
            "answer": "Refleksi ringkas",
            "references": [],
            "evidence": [],
            "safety_note": None,
        }
        yield "done", {"profile": "local", "request_id": request_id}


@pytest.fixture
def auth_env(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", CLIENT_ID)
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", CLIENT_SECRET)
    monkeypatch.setenv("SESSION_SECRET", SESSION_SECRET)
    monkeypatch.setenv(
        "GOOGLE_REDIRECT_URI", "http://testserver/api/v1/auth/google/callback"
    )
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def login(client: TestClient, monkeypatch, next_path: str = "/") -> str:
    start = client.get(
        f"/api/v1/auth/google/start?next={quote(next_path)}",
        follow_redirects=False,
    )
    assert start.status_code == 302
    location = urlsplit(start.headers["location"])
    assert location.netloc == "accounts.google.com"
    state = parse_qs(location.query)["state"][0]

    async def fake_profile(settings, code, redirect_uri):
        return PROFILE

    monkeypatch.setattr(auth_routes, "_fetch_profile", fake_profile)
    callback = client.get(
        f"/api/v1/auth/google/callback?code=test-code&state={state}",
        follow_redirects=False,
    )
    assert callback.status_code == 302
    return callback.headers["location"]


def test_auth_disabled_keeps_chat_open():
    app.dependency_overrides[get_rag] = lambda: FakeRag()
    try:
        client = TestClient(app)
        assert client.get("/api/v1/auth/me").json() == {"enabled": False, "user": None}
        response = client.post("/api/v1/chat", json={"message": "Aku sedang sedih"})
        assert response.status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_chat_requires_login_when_google_auth_enabled(auth_env):
    app.dependency_overrides[get_rag] = lambda: FakeRag()
    try:
        client = TestClient(app)
        response = client.post("/api/v1/chat", json={"message": "Aku sedang sedih"})
        assert response.status_code == 401
        assert response.json()["detail"]["code"] == "AUTH_REQUIRED"
        assert client.get("/api/v1/auth/me").json() == {"enabled": True, "user": None}
    finally:
        app.dependency_overrides.clear()


def test_google_login_sets_session_and_returns_to_next(auth_env, monkeypatch):
    client = TestClient(app)
    assert login(client, monkeypatch, "/dataset") == "/dataset"

    me = client.get("/api/v1/auth/me").json()
    assert me["enabled"] is True
    assert me["user"] == {
        "email": PROFILE["email"],
        "name": PROFILE["name"],
        "picture": PROFILE["picture"],
    }

    app.dependency_overrides[get_rag] = lambda: FakeRag()
    try:
        response = client.post("/api/v1/chat", json={"message": "Aku sedang sedih"})
        assert response.status_code == 200
        assert "Refleksi ringkas" in response.text
    finally:
        app.dependency_overrides.clear()


def test_login_rejects_mismatched_state(auth_env):
    client = TestClient(app)
    start = client.get("/api/v1/auth/google/start", follow_redirects=False)
    assert start.status_code == 302

    callback = client.get(
        "/api/v1/auth/google/callback?code=test-code&state=wrong",
        follow_redirects=False,
    )
    assert callback.headers["location"] == "/?auth_error=state"
    assert client.get("/api/v1/auth/me").json()["user"] is None


def test_unverified_google_email_is_rejected(auth_env, monkeypatch):
    client = TestClient(app)
    start = client.get("/api/v1/auth/google/start", follow_redirects=False)
    state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]

    async def fake_profile(settings, code, redirect_uri):
        return {**PROFILE, "email_verified": False}

    monkeypatch.setattr(auth_routes, "_fetch_profile", fake_profile)
    callback = client.get(
        f"/api/v1/auth/google/callback?code=test-code&state={state}",
        follow_redirects=False,
    )
    assert callback.headers["location"] == "/?auth_error=email"
    assert client.get("/api/v1/auth/me").json()["user"] is None


def test_tampered_session_cookie_is_rejected(auth_env):
    client = TestClient(app)
    client.cookies.set("qalbu_session", "tampered.signature")
    assert client.get("/api/v1/auth/me").json()["user"] is None
    response = client.post("/api/v1/chat", json={"message": "Aku sedang sedih"})
    assert response.status_code == 401


def test_logout_clears_session(auth_env, monkeypatch):
    client = TestClient(app)
    login(client, monkeypatch)
    assert client.get("/api/v1/auth/me").json()["user"] is not None

    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.get("/api/v1/auth/me").json()["user"] is None


def test_cookie_secure_flag_follows_redirect_scheme(auth_env, monkeypatch):
    monkeypatch.setenv(
        "GOOGLE_REDIRECT_URI", "https://qalbu.example/api/v1/auth/google/callback"
    )
    get_settings.cache_clear()
    https_start = TestClient(app).get(
        "/api/v1/auth/google/start", follow_redirects=False
    )
    assert "Secure" in https_start.headers["set-cookie"]

    monkeypatch.setenv(
        "GOOGLE_REDIRECT_URI", "http://testserver/api/v1/auth/google/callback"
    )
    get_settings.cache_clear()
    http_start = TestClient(app).get(
        "/api/v1/auth/google/start", follow_redirects=False
    )
    assert "Secure" not in http_start.headers["set-cookie"]


def test_safe_next_path_blocks_open_redirects():
    assert safe_next_path("/dataset?verse=1") == "/dataset?verse=1"
    assert safe_next_path("//evil.example") == "/"
    assert safe_next_path("https://evil.example") == "/"
    assert safe_next_path("/\\evil.example") == "/"
    assert safe_next_path(None) == "/"


def test_auth_config_must_be_complete():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, google_client_id=CLIENT_ID)
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            google_client_id=CLIENT_ID,
            google_client_secret=CLIENT_SECRET,
            session_secret="short",
        )
