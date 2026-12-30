"""HadeethEnc client and sync into PostgreSQL/Supabase.

Hadith texts are fetched from the API and stored only in the database, never
as repository files. Every displayed record must keep the "Sumber: HadeethEnc.com"
attribution and exact published wording.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from typing import Any

import httpx

from app.core.config import get_settings
from app.database.postgres import close_pool, get_pool
from app.providers.factory import build_embedding_provider
from scripts.islamhouse.config import (
    HADEETHENC_BASE_URL,
    HADEETHENC_LANGUAGE,
    HADEETHENC_SOURCE,
)

ATTRIBUTION = f"Sumber: {HADEETHENC_SOURCE}"
_UPSERT_SQL = """
insert into public.islamhouse_hadiths
  (id, language, hadith_id, title, hadeeth, explanation, grade, attribution,
   hints, categories, source_url, source, metadata,
   embedding, embedding_provider, embedding_model, embedding_fingerprint,
   ar_hadeeth, ar_explanation, ar_hints)
values
  ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14::vector,
   $15, $16, $17, $18, $19, $20)
on conflict (language, hadith_id) do update set
  title = excluded.title,
  hadeeth = excluded.hadeeth,
  explanation = excluded.explanation,
  grade = excluded.grade,
  attribution = excluded.attribution,
  hints = excluded.hints,
  categories = excluded.categories,
  source_url = excluded.source_url,
  metadata = excluded.metadata,
  embedding = excluded.embedding,
  embedding_provider = excluded.embedding_provider,
  embedding_model = excluded.embedding_model,
  embedding_fingerprint = excluded.embedding_fingerprint,
  ar_hadeeth = excluded.ar_hadeeth,
  ar_explanation = excluded.ar_explanation,
  ar_hints = excluded.ar_hints,
  fetched_at = now()
"""


def _client() -> httpx.Client:
    return httpx.Client(
        timeout=60,
        headers={"User-Agent": "qalbu/0.1 (IslamHouse permitted source)"},
    )


def fetch_categories(
    language: str = HADEETHENC_LANGUAGE, client: httpx.Client | None = None
) -> list[dict[str, Any]]:
    own = client is None
    client = client or _client()
    try:
        response = client.get(
            f"{HADEETHENC_BASE_URL}/categories/list/", params={"language": language}
        )
        if response.status_code == 404:
            return []
        response.raise_for_status()
        return list(response.json())
    finally:
        if own:
            client.close()


def fetch_hadith(
    hadith_id: str,
    language: str = HADEETHENC_LANGUAGE,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    own = client is None
    client = client or _client()
    try:
        response = client.get(
            f"{HADEETHENC_BASE_URL}/hadeeths/one/",
            params={"id": hadith_id, "language": language},
        )
        if response.status_code == 404:
            raise RuntimeError(f"Hadis {hadith_id} tidak tersedia untuk bahasa {language}")
        response.raise_for_status()
        return dict(response.json())
    finally:
        if own:
            client.close()


def fetch_hadiths(
    hadith_ids: list[str],
    language: str = HADEETHENC_LANGUAGE,
    client: httpx.Client | None = None,
) -> list[dict[str, Any]]:
    own = client is None
    client = client or _client()
    try:
        response = client.get(
            f"{HADEETHENC_BASE_URL}/hadeeths/multiple/",
            params={"ids": ",".join(hadith_ids), "language": language},
        )
        if response.status_code == 404:
            return []
        response.raise_for_status()
        return list(response.json())
    finally:
        if own:
            client.close()


def normalize_hadith(
    payload: dict[str, Any], language: str = HADEETHENC_LANGUAGE
) -> dict[str, Any]:
    """Keep API text fields untouched and attach required attribution metadata."""
    hadith_id = str(payload["id"])
    return {
        "id": f"hadeethenc-{language}-{hadith_id}",
        "language": language,
        "hadith_id": hadith_id,
        "title": payload.get("title"),
        "hadeeth": payload.get("hadeeth"),
        "explanation": payload.get("explanation"),
        "grade": payload.get("grade"),
        "attribution": payload.get("attribution"),
        "hints": payload.get("hints") or [],
        "ar_hadeeth": payload.get("hadeeth_ar"),
        "ar_explanation": payload.get("explanation_ar"),
        "ar_hints": payload.get("hints_ar") or [],
        "categories": payload.get("categories") or [],
        "source_url": f"https://hadeethenc.com/{language}/browse/hadith/{hadith_id}",
        "source": HADEETHENC_SOURCE,
        "metadata": {
            "source_provider": "hadeethenc",
            "source_authority": HADEETHENC_SOURCE,
            "islamhouse_source": True,
            "source_attribution": ATTRIBUTION,
            "language": language,
            "api_fields": sorted(payload.keys()),
        },
    }


async def _upsert(pool: Any, rows: list[dict[str, Any]]) -> None:
    await pool.executemany(
        _UPSERT_SQL,
        [
            (
                row["id"],
                row["language"],
                row["hadith_id"],
                row["title"],
                row["hadeeth"],
                row["explanation"],
                row["grade"],
                row["attribution"],
                row["hints"],
                row["categories"],
                row["source_url"],
                row["source"],
                row["metadata"],
                row["embedding_literal"],
                row["embedding_provider"],
                row["embedding_model"],
                row["embedding_fingerprint"],
                row["ar_hadeeth"],
                row["ar_explanation"],
                row["ar_hints"],
            )
            for row in rows
        ],
    )


async def _embed_rows(rows: list[dict[str, Any]], settings: Any) -> None:
    provider = build_embedding_provider(settings)
    for start in range(0, len(rows), 32):
        batch = rows[start : start + 32]
        texts = [
            "\n".join(
                part
                for part in (row["title"], row["hadeeth"], row["explanation"])
                if part
            )
            for row in batch
        ]
        vectors = await provider.embed_documents(texts)
        for row, text, vector in zip(batch, texts, vectors, strict=True):
            row["embedding_literal"] = "[" + ",".join(f"{v:.8g}" for v in vector) + "]"
            row["embedding_provider"] = provider.name
            row["embedding_model"] = provider.model
            row["embedding_fingerprint"] = provider.fingerprint(text)


async def sync(
    language: str = HADEETHENC_LANGUAGE,
    category_ids: list[str] | None = None,
    limit: int | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    categories = fetch_categories(language)
    selected = category_ids or [str(item["id"]) for item in categories]
    rows: list[dict[str, Any]] = []
    ids: list[str] = []
    seen: set[str] = set()
    with _client() as client:
        for category_id in selected:
            page = 1
            while True:
                response = client.get(
                    f"{HADEETHENC_BASE_URL}/hadeeths/list/",
                    params={
                        "language": language,
                        "category_id": category_id,
                        "page": page,
                        "per_page": 50,
                    },
                )
                if response.status_code == 404:
                    break
                response.raise_for_status()
                body = response.json()
                items = body.get("data") or []
                for item in items:
                    hadith_id = str(item["id"])
                    if hadith_id in seen:
                        continue
                    seen.add(hadith_id)
                    ids.append(hadith_id)
                    if limit is not None and len(ids) >= limit:
                        break
                if limit is not None and len(ids) >= limit:
                    break
                meta = body.get("meta") or {}
                if page >= int(meta.get("last_page", page)):
                    break
                page += 1
            if limit is not None and len(ids) >= limit:
                break
        for start in range(0, len(ids), 50):
            batch_ids = ids[start : start + 50]
            payloads = fetch_hadiths(batch_ids, language, client)
            rows.extend(normalize_hadith(item, language) for item in payloads)
    summary = {
        "language": language,
        "categories": len(selected),
        "hadiths": len(rows),
        "attribution": ATTRIBUTION,
        "dry_run": dry_run,
    }
    if dry_run:
        return summary
    settings = get_settings()
    if not settings.database_dsn:
        raise RuntimeError("DATABASE_URL atau SUPABASE_DB_URL wajib dikonfigurasi")
    await _embed_rows(rows, settings)
    pool = await get_pool(settings)
    try:
        await _upsert(pool, rows)
    finally:
        await close_pool()
    return summary


def main() -> None:
    import os

    parser = argparse.ArgumentParser(description="Sync HadeethEnc content into database")
    parser.add_argument(
        "--language", default=os.getenv("HADEETHENC_LANGUAGE", HADEETHENC_LANGUAGE)
    )
    parser.add_argument("--category", action="append", default=None)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    result = asyncio.run(
        sync(
            language=args.language,
            category_ids=args.category,
            limit=args.limit,
            dry_run=args.dry_run,
        )
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
