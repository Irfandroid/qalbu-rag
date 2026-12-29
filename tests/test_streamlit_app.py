"""Smoke tests for the Streamlit thin client's SSE parsing."""

from __future__ import annotations

import importlib.util
from pathlib import Path

APP_PATH = Path(__file__).resolve().parents[1] / "deploy" / "streamlit" / "streamlit_app.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("qalbu_streamlit_app", APP_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_parse_sse_yields_events_and_skips_bad_json():
    module = _load_module()
    lines = [
        "event: response",
        'data: {"answer": "Sabar", "references": [], "evidence": []}',
        "",
        "event: done",
        'data: {"request_id": "abc"}',
        "",
        "event: error",
        "data: not-json",
        "",
        "data: {\"ignored\": true}",
    ]
    events = list(module._parse_sse(lines))
    assert events == [
        ("response", {"answer": "Sabar", "references": [], "evidence": []}),
        ("done", {"request_id": "abc"}),
    ]


def test_error_detail_reads_nested_detail():
    module = _load_module()

    class FakeResponse:
        status_code = 429

        def json(self):
            return {"detail": {"code": "RATE_LIMITED", "message": "Coba lagi dalam satu menit."}}

    assert module._error_detail(FakeResponse()) == "Coba lagi dalam satu menit."
