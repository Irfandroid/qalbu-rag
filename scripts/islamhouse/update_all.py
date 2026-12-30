"""Sync latest IslamHouse sources into the database (run before release/schedule)."""

from __future__ import annotations

import argparse
import asyncio
import json

from scripts.islamhouse import hadeethenc, quranenc


async def run(language: str, translation: str, dry_run: bool) -> dict:
    quran = await quranenc.sync(
        translation_key=translation, dry_run=dry_run
    )
    hadith = await hadeethenc.sync(language=language, dry_run=dry_run)
    return {"quranenc": quran, "hadeethenc": hadith}


def main() -> None:
    import os

    parser = argparse.ArgumentParser(description="Sync QuranEnc + HadeethEnc latest content")
    parser.add_argument("--language", default=os.getenv("HADEETHENC_LANGUAGE", "id"))
    parser.add_argument(
        "--translation", default=os.getenv("QURANENC_TRANSLATION_KEY", "indonesian_affairs")
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    result = asyncio.run(run(args.language, args.translation, args.dry_run))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
