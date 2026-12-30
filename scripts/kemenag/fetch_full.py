"""Fetch every Kemenag verse and tafsir into a resumable raw cache.

    python -m scripts.kemenag.fetch_full
"""

import argparse
import json
import time
from pathlib import Path
from typing import Any

from app.core.config import Settings, get_settings
from scripts.kemenag.cache import load_cache
from scripts.kemenag.config import ROOT
from scripts.kemenag.parsing import number, text
from scripts.kemenag.public_api import PublicQuranClient

DEFAULT_OUTPUT = ROOT / "data/raw/kemenag_full_scrape.json"
SURAH_COUNT = 114
TOTAL_VERSES = 6236
SURAH_AYAH_COUNTS = (
    7, 286, 200, 176, 120, 165, 206, 75, 129, 109, 123, 111,
    43, 52, 99, 128, 111, 110, 98, 135, 112, 78, 118, 64, 77,
    227, 93, 88, 69, 60, 34, 30, 73, 54, 45, 83, 182, 88, 75,
    85, 54, 53, 89, 59, 37, 35, 38, 29, 18, 45, 60, 49, 62,
    55, 78, 96, 29, 22, 24, 13, 14, 11, 11, 18, 12, 12, 30,
    52, 52, 44, 28, 28, 20, 56, 40, 31, 50, 40, 46, 42, 29,
    19, 36, 25, 22, 17, 19, 26, 30, 20, 15, 21, 11, 8, 8, 19,
    5, 8, 8, 11, 11, 8, 3, 9, 5, 4, 7, 3, 6, 3, 5, 4, 5, 6,
)


def _save(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(
            {
                "provider": "Quran Kemenag",
                "authority": "LPMQ Kementerian Agama RI",
                "manifest": "full-quran",
                "responses": rows,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    tmp.replace(path)


def _sorted_rows(cache: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        cache[key]
        for key in sorted(
            cache, key=lambda value: tuple(int(part) for part in value.split(":"))
        )
    ]


def validate_cache(cache: dict[str, dict[str, Any]]) -> None:
    """Reject incomplete, gapped, or cross-keyed caches before corpus use."""
    if len(cache) != TOTAL_VERSES or sum(SURAH_AYAH_COUNTS) != TOTAL_VERSES:
        raise RuntimeError(f"Expected {TOTAL_VERSES} verses, got {len(cache)}")
    for surah, expected in enumerate(SURAH_AYAH_COUNTS, start=1):
        for ayah in range(1, expected + 1):
            key = f"{surah}:{ayah}"
            row = cache.get(key)
            if row is None:
                raise RuntimeError(f"Missing verse {key}")
            payload = row.get("surah_payload") or {}
            tafsir = row.get("tafsir_payload") or {}
            if row.get("verse_key") != key:
                raise RuntimeError(f"{key} has mismatched verse_key")
            if number(payload, "Surah ID", "surah", "surah_id") != surah:
                raise RuntimeError(f"{key} has mismatched surah number")
            if number(payload, "No Ayat", "Ayat ID", "ayah") != ayah:
                raise RuntimeError(f"{key} has mismatched ayah number")
            if not text(payload, "Text MSI Usmani"):
                raise RuntimeError(f"{key} missing Arabic text")
            if not text(payload, "Terjemahan"):
                raise RuntimeError(f"{key} missing translation")
            if not (text(tafsir, "Tafsir Ringkas") or text(tafsir, "Tafsir Tahlili")):
                raise RuntimeError(f"{key} missing tafsir")


def _new_client(settings: Settings) -> PublicQuranClient:
    # The authenticated portal enforces a daily request quota; the public
    # official site API serves the same Kemenag corpus without login.
    return PublicQuranClient(settings.request_timeout_seconds)


def _call(settings: Settings, state: dict[str, Any], action: Any) -> Any:
    last: Exception | None = None
    for attempt in range(3):
        client = state.get("client")
        if client is None:
            client = _new_client(settings)
            state["client"] = client
        try:
            return action(client)
        except Exception as exc:
            last = exc
            client.close()
            state["client"] = None
            if attempt < 2:
                time.sleep(3 * (attempt + 1))
    raise RuntimeError("Kemenag request failed after 3 attempts") from last


def fetch_all(output: Path, limit: int | None = None) -> dict[str, dict[str, Any]]:
    settings = get_settings()
    cache = load_cache(output)
    state: dict[str, Any] = {}
    try:
        for surah in range(1, SURAH_COUNT + 1):
            if limit is not None and surah > limit:
                break
            records = _call(settings, state, lambda c, s=surah: c.get_ayat(s))
            for record in records:
                ayah = number(record, "No Ayat", "Ayat ID", "ayah")
                key = f"{surah}:{ayah}"
                if key in cache:
                    continue
                ayat_id = str(number(record, "Ayat ID", "No Ayat", "ayah") or ayah)
                tafsir = _call(
                    settings, state, lambda c, i=ayat_id: c.get_tafsir(i)
                )
                cache[key] = {
                    "verse_key": key,
                    "surah_payload": record,
                    "tafsir_payload": tafsir,
                }
            _save(_sorted_rows(cache), output)
            print(
                f"Surah {surah:3d}: {len(records):3d} ayat, "
                f"cache total {len(cache)}",
                flush=True,
            )
    finally:
        client = state.get("client")
        if client is not None:
            client.close()
    return cache


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()
    cache = fetch_all(args.output, args.limit)
    if args.limit is None:
        validate_cache(cache)
        print(f"Validated {len(cache)} ayat across {SURAH_COUNT} surahs.")


if __name__ == "__main__":
    main()
