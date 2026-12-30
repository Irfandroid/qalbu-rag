"""QuranEnc client and sync into PostgreSQL/Supabase corpus tables.

Texts are always fetched from the API at sync time and only stored in the
database. Never write fetched verses into repository files.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from typing import Any

import httpx

from app.core.config import get_settings
from app.database.postgres import close_pool, get_pool
from app.providers.embeddings.base import EmbeddingProvider
from app.providers.factory import build_embedding_provider, embedding_identity
from app.quran.catalog import child_id, parent_id
from scripts.islamhouse.config import (
    EMBEDDING_BATCH_SIZE,
    QURANENC_BASE_URL,
    QURANENC_DEFAULT_CORPUS,
    QURANENC_SOURCE,
    QURANENC_TEMPLATE_VERSION,
    QURANENC_TRANSLATION_KEY,
)
from scripts.kemenag.db import upsert_chunks, upsert_documents

ATTRIBUTION = f"Sumber: {QURANENC_SOURCE}"


def _client() -> httpx.Client:
    return httpx.Client(
        timeout=60,
        headers={"User-Agent": "qalbu/0.1 (IslamHouse permitted source)"},
    )


def list_translations(
    language: str = "id", client: httpx.Client | None = None
) -> list[dict[str, Any]]:
    own = client is None
    client = client or _client()
    try:
        response = client.get(f"{QURANENC_BASE_URL}/translations/list/{language}")
        response.raise_for_status()
        return list(response.json().get("translations") or [])
    finally:
        if own:
            client.close()


def fetch_translation_info(
    translation_key: str = QURANENC_TRANSLATION_KEY,
    language: str = "id",
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Resolve translation title, version, and metadata from QuranEnc API."""
    own = client is None
    client = client or _client()
    try:
        response = client.get(
            f"{QURANENC_BASE_URL}/translations/list/{language}",
            params={"localization": "en"},
        )
        response.raise_for_status()
        items = response.json().get("translations") or []
        for item in items:
            if item.get("key") == translation_key:
                return dict(item)
        raise RuntimeError(
            f"Terjemahan '{translation_key}' tidak tersedia untuk bahasa '{language}'"
        )
    finally:
        if own:
            client.close()


def fetch_sura_names(language: str = "id", client: httpx.Client | None = None) -> dict[str, str]:
    own = client is None
    client = client or _client()
    try:
        response = client.get(
            f"{QURANENC_BASE_URL}/translations/sowar_names",
            params={"iso_code": language},
        )
        response.raise_for_status()
        return {str(key): str(value) for key, value in response.json().items()}
    finally:
        if own:
            client.close()


def check_latest(
    translation_key: str = QURANENC_TRANSLATION_KEY,
    language: str = "id",
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    info = fetch_translation_info(translation_key, language, client)
    return {
        "key": info.get("key"),
        "title": info.get("title"),
        "version": info.get("version"),
        "last_update": info.get("last_update"),
    }


def report_note(
    translation_key: str,
    sura: int,
    aya: int,
    note: str,
    version: str | None = None,
    email: str | None = None,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Kirim laporan kesalahan terjemahan lewat endpoint catatan QuranEnc."""
    own = client is None
    client = client or _client()
    try:
        payload: dict[str, Any] = {
            "translation_key": translation_key,
            "sura": sura,
            "aya": aya,
            "note": note,
            "source": "qalbu-rag",
        }
        if version:
            payload["version"] = version
        if email:
            payload["email"] = email
        response = client.post(f"{QURANENC_BASE_URL}/translations/note", json=payload)
        response.raise_for_status()
        return dict(response.json())
    finally:
        if own:
            client.close()


def fetch_sura(
    translation_key: str, surah: int, client: httpx.Client | None = None
) -> list[dict[str, Any]]:
    own = client is None
    client = client or _client()
    try:
        response = client.get(f"{QURANENC_BASE_URL}/translation/sura/{translation_key}/{surah}")
        if response.status_code == 404:
            raise RuntimeError(f"Surah {surah} atau terjemahan '{translation_key}' tidak ditemukan")
        response.raise_for_status()
        return list(response.json().get("result") or [])
    finally:
        if own:
            client.close()


def _surah_header(surah_name: str, surah: int, ayah: int) -> str:
    return f"Surah {surah_name} ({surah}), ayat {ayah}"


def build_rows(
    translation: dict[str, Any],
    surah_names: dict[str, str],
    ayat: list[dict[str, Any]],
    corpus: str = QURANENC_DEFAULT_CORPUS,
) -> list[tuple[dict[str, Any], list[dict[str, Any]]]]:
    """Build parent/chunk rows with exact API text untouched."""
    rows: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
    for item in ayat:
        surah = int(item["sura"])
        ayah = int(item["aya"])
        key = f"{surah}:{ayah}"
        surah_name = surah_names.get(str(surah), f"Surah {surah}")
        translation_text = item.get("translation")
        arabic_text = item.get("arabic_text")
        document_id = parent_id(corpus, key)
        metadata = {
            "corpus": corpus,
            "verse_keys": [key],
            "source_provider": "quranenc",
            "source_authority": QURANENC_SOURCE,
            "source_url": f"https://quranenc.com/en/browse/{translation['key']}",
            "islamhouse_source": True,
            "attribution": ATTRIBUTION,
            "translation_key": translation["key"],
            "translation_name": str(translation["title"]),
            "translation_version": str(translation["version"]),
            "translation_language": str(translation.get("language_iso_code", "id")),
            "translation_verified_source": True,
            "translation_provenance_status": "quranenc",
            "source_last_update": translation.get("last_update"),
        }
        document = {
            "id": document_id,
            "surah_number": surah,
            "surah_name": surah_name,
            "ayah_start": ayah,
            "ayah_end": ayah,
            "arabic_text": arabic_text,
            "translation": translation_text,
            "tafsir": None,
            "themes": [],
            "source": {
                "quran": QURANENC_SOURCE,
                "translation": str(translation["title"]),
            },
            "metadata": metadata,
            "corpus": corpus,
        }
        heading = _surah_header(surah_name, surah, ayah)
        chunk_specs = {
            "arabic": f"{heading}\nArab:\n{arabic_text}" if arabic_text else "",
            "translation": (
                f"{heading}\nTerjemahan {translation['title']} (versi {translation['version']}):\n"
                f"{translation_text}"
                if translation_text
                else ""
            ),
        }
        chunks = [
            {
                "id": child_id(document_id, chunk_type),
                "parent_id": document_id,
                "chunk_type": chunk_type,
                "content": content,
                "metadata": {
                    **metadata,
                    "chunk_type": chunk_type,
                    "embedding_template": QURANENC_TEMPLATE_VERSION,
                },
                "corpus": corpus,
            }
            for chunk_type, content in chunk_specs.items()
            if content and content.split(":\n", 1)[-1].strip()
        ]
        rows.append((document, chunks))
    return rows


async def _embed_chunks(
    chunks: list[dict[str, Any]], provider: EmbeddingProvider, template_version: str
) -> None:
    for start in range(0, len(chunks), EMBEDDING_BATCH_SIZE):
        batch = chunks[start : start + EMBEDDING_BATCH_SIZE]
        vectors = await provider.embed_documents([chunk["content"] for chunk in batch])
        for chunk, vector in zip(batch, vectors, strict=True):
            chunk.update(
                {
                    "embedding": vector,
                    "embedding_provider": provider.name,
                    "embedding_model": provider.model,
                    "embedding_version": template_version,
                    "embedding_dimensions": provider.dimensions,
                    "embedding_fingerprint": provider.fingerprint(chunk["content"]),
                }
            )


async def sync(
    translation_key: str = QURANENC_TRANSLATION_KEY,
    corpus: str = QURANENC_DEFAULT_CORPUS,
    surah: int | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    with _client() as client:
        translation = fetch_translation_info(translation_key, "id", client)
        surah_names = fetch_sura_names("id", client)
        surahs = [surah] if surah else list(range(1, 115))
        rows: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
        for number in surahs:
            ayat = fetch_sura(translation_key, number, client)
            rows.extend(build_rows(translation, surah_names, ayat, corpus))
    total_chunks = sum(len(chunks) for _, chunks in rows)
    summary = {
        "translation_key": translation_key,
        "translation_name": translation["title"],
        "translation_version": translation["version"],
        "corpus": corpus,
        "parents": len(rows),
        "chunks": total_chunks,
        "attribution": ATTRIBUTION,
        "dry_run": dry_run,
    }
    if dry_run:
        return summary
    settings = get_settings()
    if not settings.database_dsn:
        raise RuntimeError("DATABASE_URL atau SUPABASE_DB_URL wajib dikonfigurasi")
    provider = build_embedding_provider(settings)
    pool = await get_pool(settings)
    try:
        documents = [document for document, _ in rows]
        chunks = [chunk for _, row_chunks in rows for chunk in row_chunks]
        await _embed_chunks(chunks, provider, QURANENC_TEMPLATE_VERSION)
        await upsert_documents(pool, documents)
        await upsert_chunks(pool, chunks)
    finally:
        await close_pool()
    summary["embedding"] = ":".join(embedding_identity(settings))
    return summary


def main() -> None:
    import os

    parser = argparse.ArgumentParser(description="Sync QuranEnc translation into database corpus")
    parser.add_argument(
        "--translation",
        default=os.getenv("QURANENC_TRANSLATION_KEY", QURANENC_TRANSLATION_KEY),
    )
    parser.add_argument("--corpus", default=QURANENC_DEFAULT_CORPUS)
    parser.add_argument("--sura", type=int, default=None)
    parser.add_argument("--aya", type=int, default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--check-version", action="store_true")
    parser.add_argument("--report-note", default=None)
    parser.add_argument("--email", default=None)
    args = parser.parse_args()
    if args.check_version:
        print(json.dumps(check_latest(args.translation), ensure_ascii=False, indent=2))
        return
    if args.report_note:
        if args.sura is None or args.aya is None:
            parser.error("--report-note membutuhkan --sura dan --aya")
        print(
            json.dumps(
                report_note(
                    args.translation,
                    args.sura,
                    args.aya,
                    args.report_note,
                    email=args.email,
                ),
                ensure_ascii=False,
                indent=2,
            )
        )
        return
    result = asyncio.run(
        sync(
            translation_key=args.translation,
            corpus=args.corpus,
            surah=args.sura,
            dry_run=args.dry_run,
        )
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
