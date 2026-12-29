"""Streamlit client for the Qalbu FastAPI RAG backend.

Streamlit Community Cloud cannot host the FastAPI backend; this is a thin UI
that calls a deployed Qalbu API (``QALBU_API_URL``).
"""

from __future__ import annotations

import html
import json
import os
from collections.abc import Iterable, Iterator
from typing import Any

import httpx
import streamlit as st

DEFAULT_API_URL = "http://127.0.0.1:8000"
MAX_HISTORY_MESSAGES = 6
REQUEST_TIMEOUT = 90.0


def _secret(key: str) -> str | None:
    value = os.getenv(key)
    try:
        value = st.secrets.get(key, value)
    except Exception:
        pass
    return value or None


def _api_url() -> str:
    return (_secret("QALBU_API_URL") or DEFAULT_API_URL).rstrip("/")


def _parse_sse(lines: Iterable[str]) -> Iterator[tuple[str, dict[str, Any]]]:
    event: str | None = None
    for raw in lines:
        line = raw.strip()
        if line.startswith("event:"):
            event = line[len("event:") :].strip()
        elif line.startswith("data:") and event:
            try:
                payload = json.loads(line[len("data:") :].strip())
            except json.JSONDecodeError:
                event = None
                continue
            if isinstance(payload, dict):
                yield event, payload
            event = None


def _error_detail(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text or f"HTTP {response.status_code}"
    detail = body.get("detail", body) if isinstance(body, dict) else body
    if isinstance(detail, dict):
        return str(detail.get("message") or detail.get("code") or detail)
    return str(detail or f"HTTP {response.status_code}")


def stream_events(
    url: str, message: str, history: list[dict[str, str]]
) -> Iterator[tuple[str, dict[str, Any]]]:
    cookie = _secret("QALBU_SESSION_COOKIE")
    headers = {"Cookie": f"qalbu_session={cookie}"} if cookie else None
    try:
        with httpx.Client(timeout=REQUEST_TIMEOUT) as client:
            with client.stream(
                "POST",
                f"{url}/api/v1/chat",
                json={"message": message, "history": history},
                headers=headers,
            ) as response:
                if response.status_code != 200:
                    response.read()
                    yield "error", {
                        "code": f"HTTP_{response.status_code}",
                        "message": _error_detail(response),
                    }
                    return
                yield from _parse_sse(response.iter_lines())
    except httpx.HTTPError as exc:
        yield "error", {"code": "CONNECTION_ERROR", "message": str(exc)}


def _history_for_api() -> list[dict[str, str]]:
    history = [
        {"role": item["role"], "content": item["content"]}
        for item in st.session_state.messages
        if item.get("content")
    ]
    return history[-MAX_HISTORY_MESSAGES:]


def _render_response(payload: dict[str, Any]) -> None:
    st.markdown(payload.get("answer", ""))
    if payload.get("safety_note"):
        st.info(payload["safety_note"])
    evidence = payload.get("evidence") or []
    references = payload.get("references") or []
    if evidence or references:
        with st.expander("Ayat dan tafsir untuk direnungkan", expanded=False):
            for source in evidence:
                surah = html.escape(str(source.get("surah_name") or ""))
                start = source.get("ayah_start")
                end = source.get("ayah_end")
                ayah = f"{start}" if start == end else f"{start}-{end}"
                st.markdown(f"**{surah} · Ayat {html.escape(str(ayah))}**")
                arabic = source.get("arabic_text")
                if arabic:
                    st.markdown(
                        "<div dir='rtl' lang='ar' style='font-size:1.5rem;line-height:2;'>"
                        f"{html.escape(arabic)}</div>",
                        unsafe_allow_html=True,
                    )
                translation = source.get("translation")
                if translation:
                    label = source.get("translation_name") or "Terjemahan"
                    st.caption(f"{label}: {translation}")
                if source.get("tafsir"):
                    st.caption(f"Tafsir: {source['tafsir']}")
                if source.get("source_status"):
                    st.caption(f"Sumber: {source['source_status']}")
            if not evidence:
                for reference in references:
                    st.markdown(
                        f"- {reference.get('surah_name') or reference.get('parent_id')} "
                        f"(ayat {reference.get('ayah_start')}-{reference.get('ayah_end')})"
                    )


def _render_crisis(payload: dict[str, Any]) -> None:
    st.error(payload.get("message", "Layanan darurat segera dihubungi."))
    tel = payload.get("tel")
    if tel:
        st.markdown(f"**{payload.get('crisis_line', 'Layanan darurat')}:** {tel}")


def _render_stored(item: dict[str, Any]) -> None:
    with st.chat_message(item["role"]):
        kind = item.get("kind", "response")
        if kind == "crisis":
            _render_crisis(item["payload"])
        elif kind == "error":
            st.error(item["payload"].get("message", "Terjadi kesalahan."))
        elif kind == "response":
            _render_response(item["payload"])
        else:
            st.markdown(item.get("content", ""))


def main() -> None:
    st.set_page_config(page_title="Qalbu", page_icon=":book:", layout="centered")
    st.title("Qalbu")
    st.caption("Refleksi berbasis ayat Al-Qur'an. Jawaban dapat keliru; sumber selalu ditampilkan.")
    url = _api_url()

    if "messages" not in st.session_state:
        st.session_state.messages = []

    for item in st.session_state.messages:
        _render_stored(item)

    message = st.chat_input("Apa yang sedang kamu renungkan?")
    if not message:
        return

    history = _history_for_api()
    st.session_state.messages.append({"role": "user", "content": message})
    with st.chat_message("user"):
        st.markdown(message)

    with st.chat_message("assistant"):
        with st.spinner("Menyusun refleksi..."):
            kind = "response"
            payload: dict[str, Any] | None = None
            for event, data in stream_events(url, message, history):
                if event in {"response", "crisis"}:
                    payload = data
                    kind = event
                elif event == "error":
                    payload = data
                    kind = "error"
            if payload is None:
                payload = {"message": "Layanan refleksi belum dapat dihubungi."}
                kind = "error"
        _render_stored({"role": "assistant", "kind": kind, "payload": payload})
        content = payload.get("answer") or payload.get("message") or ""
        st.session_state.messages.append(
            {
                "role": "assistant",
                "content": content,
                "kind": kind,
                "payload": payload,
            }
        )


if __name__ == "__main__":
    main()
