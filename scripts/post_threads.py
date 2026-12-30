"""Post to Meta Threads via the official Threads API.

Requires env vars THREADS_USER_ID and THREADS_ACCESS_TOKEN (Meta developer app
with threads_basic / threads_content_publish permissions).

    python scripts/post_threads.py "Halo Threads"
    python scripts/post_threads.py "Caption" --image-url https://example.com/img.jpg
    python scripts/post_threads.py --text-file post.txt
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path
from typing import Any

import httpx

API_BASE = "https://graph.threads.net/v1.0"
MAX_TEXT_CHARS = 500
POLL_INTERVAL_SECONDS = 2.0
POLL_TIMEOUT_SECONDS = 60.0


def _require_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ValueError(f"Missing env var {name}")
    return value


def _parse(response: httpx.Response) -> dict[str, Any]:
    try:
        payload = response.json()
    except ValueError:
        payload = {}
    if response.status_code >= 400:
        raise RuntimeError(f"Threads API error {response.status_code}: {payload}")
    return payload if isinstance(payload, dict) else {}


def _post(path: str, data: dict[str, Any]) -> dict[str, Any]:
    return _parse(httpx.post(f"{API_BASE}/{path}", data=data, timeout=30.0))


def _wait_until_ready(creation_id: str, token: str) -> None:
    deadline = time.monotonic() + POLL_TIMEOUT_SECONDS
    while True:
        response = httpx.get(
            f"{API_BASE}/{creation_id}",
            params={"fields": "status", "access_token": token},
            timeout=30.0,
        )
        status = _parse(response).get("status")
        if status == "FINISHED":
            return
        if status in {"ERROR", "EXPIRED"}:
            raise RuntimeError(f"Media container {status}")
        if time.monotonic() >= deadline:
            raise RuntimeError(f"Media container not ready after {POLL_TIMEOUT_SECONDS:.0f}s")
        time.sleep(POLL_INTERVAL_SECONDS)


def post_thread(text: str, image_url: str | None = None) -> str:
    """Publish one Threads post and return its id."""
    text = text.strip()
    if not text:
        raise ValueError("Text must not be empty")
    if len(text) > MAX_TEXT_CHARS:
        raise ValueError(f"Text too long: {len(text)} > {MAX_TEXT_CHARS} chars")

    user_id = _require_env("THREADS_USER_ID")
    token = _require_env("THREADS_ACCESS_TOKEN")

    data: dict[str, Any] = {
        "media_type": "IMAGE" if image_url else "TEXT",
        "text": text,
        "access_token": token,
    }
    if image_url:
        data["image_url"] = image_url

    created = _post(f"{user_id}/threads", data)
    creation_id = created.get("id")
    if not creation_id:
        raise RuntimeError(f"No creation id in response: {created}")
    if image_url:
        _wait_until_ready(str(creation_id), token)

    published = _post(
        f"{user_id}/threads_publish",
        {"creation_id": creation_id, "access_token": token},
    )
    post_id = published.get("id")
    if not post_id:
        raise RuntimeError(f"No post id in response: {published}")
    return str(post_id)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Post to Threads via Meta Threads API.")
    parser.add_argument("text", nargs="?", help="Post text (max 500 chars)")
    parser.add_argument("--text-file", help="Read post text from UTF-8 file")
    parser.add_argument("--image-url", help="Public image URL to attach")
    args = parser.parse_args(argv)

    if args.text is None and args.text_file is None:
        parser.error("text or --text-file required")
    text = args.text if args.text is not None else Path(args.text_file).read_text("utf-8")

    try:
        post_id = post_thread(text, image_url=args.image_url)
    except (ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Posted: {post_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
