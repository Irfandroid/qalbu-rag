from __future__ import annotations

import pytest

from scripts import post_threads


class _FakeResponse:
    def __init__(self, status_code: int, payload: dict) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self) -> dict:
        return self._payload


def test_post_thread_text(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("THREADS_USER_ID", "123")
    monkeypatch.setenv("THREADS_ACCESS_TOKEN", "tok")
    calls: list[tuple[str, dict]] = []

    def fake_post(url: str, data: dict, timeout: float) -> _FakeResponse:
        calls.append((url, data))
        if url.endswith("/threads"):
            return _FakeResponse(200, {"id": "c1"})
        return _FakeResponse(200, {"id": "p1"})

    monkeypatch.setattr(post_threads.httpx, "post", fake_post)

    assert post_threads.post_thread("Halo") == "p1"
    assert calls[0][1]["media_type"] == "TEXT"
    assert calls[1][1]["creation_id"] == "c1"


def test_post_thread_rejects_long_text(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("THREADS_USER_ID", "123")
    monkeypatch.setenv("THREADS_ACCESS_TOKEN", "tok")
    monkeypatch.setattr(
        post_threads.httpx, "post", lambda *a, **k: _FakeResponse(200, {"id": "x"})
    )

    with pytest.raises(ValueError):
        post_threads.post_thread("x" * (post_threads.MAX_TEXT_CHARS + 1))


def test_post_thread_image_waits_for_finished(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("THREADS_USER_ID", "123")
    monkeypatch.setenv("THREADS_ACCESS_TOKEN", "tok")
    monkeypatch.setattr(post_threads.time, "sleep", lambda _: None)
    statuses = iter([{"status": "IN_PROGRESS"}, {"status": "FINISHED"}])

    def fake_post(url: str, data: dict, timeout: float) -> _FakeResponse:
        return _FakeResponse(200, {"id": "p1"})

    def fake_get(url: str, params: dict, timeout: float) -> _FakeResponse:
        return _FakeResponse(200, next(statuses))

    monkeypatch.setattr(post_threads.httpx, "post", fake_post)
    monkeypatch.setattr(post_threads.httpx, "get", fake_get)

    assert post_threads.post_thread("Caption", image_url="https://e.com/i.jpg") == "p1"
