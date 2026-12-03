"""Daily direct Kemenag API -> Supabase sync.

Fetches every manifest verse from the Kemenag portal, builds the same
parent/child rows as the manual sync, and writes only verses whose text or
vector metadata changed. The attempt is recorded in ``qalbu_sync_state`` even
when the API fails, so the scheduled job also acts as the Supabase keep-alive.

    python -m scripts.kemenag.auto_sync --dry-run
    python -m scripts.kemenag.auto_sync
"""

import argparse
import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Any

from app.core.config import Settings, get_settings
from app.database.postgres import close_pool, get_pool
from app.providers.embeddings.base import EmbeddingProvider
from app.providers.factory import build_embedding_provider
from app.quran.catalog import expand_ranges
from scripts.kemenag.categories import category_index, load_category_manifest
from scripts.kemenag.config import ROOT
from scripts.kemenag.db import corpus_rows, upsert_chunks, upsert_documents
from scripts.kemenag.documents import (
    payload_to_document,
    validate_chunk_rows,
)
from scripts.kemenag.portal import KemenagPortalClient
from scripts.kemenag.state import record_sync
from scripts.kemenag.sync import (
    _delete_stale_rows,
    _embed_chunks,
    _fetch_verses_by_surah,
)

logger = logging.getLogger(__name__)

CORPUS_MANIFEST = ROOT / "data/manifests/kemenag_corpus_verses.json"
DOCUMENT_COLUMNS = (
    "id,surah_number,surah_name,ayah_start,ayah_end,arabic_text,translation,"
    "tafsir,themes,source,metadata,corpus"
)
CHUNK_COLUMNS = (
    "id,parent_id,chunk_type,content,embedding_provider,embedding_model,"
    "embedding_fingerprint"
)
DOCUMENT_FIELDS = (
    "surah_number",
    "surah_name",
    "ayah_start",
    "ayah_end",
    "arabic_text",
    "translation",
    "tafsir",
    "themes",
    "source",
    "corpus",
)


def _document_changed(expected: dict[str, Any], stored: dict[str, Any]) -> bool:
    for field in DOCUMENT_FIELDS:
        if expected.get(field) != stored.get(field):
            return True
    expected_metadata = expected.get("metadata") or {}
    stored_metadata = stored.get("metadata") or {}
    # Extra keys (for example category_manifest_version) are allowed; every
    # expected key still has to match.
    return any(
        stored_metadata.get(key) != value
        for key, value in expected_metadata.items()
    )


def _chunks_changed(
    expected: list[dict[str, Any]],
    stored: list[dict[str, Any]],
    provider: EmbeddingProvider,
) -> bool:
    expected_by_id = {chunk["id"]: chunk for chunk in expected}
    stored_by_id = {chunk["id"]: chunk for chunk in stored}
    if set(expected_by_id) != set(stored_by_id):
        return True
    for chunk_id, chunk in expected_by_id.items():
        current = stored_by_id[chunk_id]
        if current.get("content") != chunk["content"]:
            return True
        if (
            current.get("embedding_provider") != provider.name
            or current.get("embedding_model") != provider.model
        ):
            return True
        if current.get("embedding_fingerprint") != provider.fingerprint(
            chunk["content"]
        ):
            return True
    return False


def keys_with_changes(
    rows: list[tuple[str, dict[str, Any], list[dict[str, Any]]]],
    existing_documents: list[dict[str, Any]],
    existing_chunks: list[dict[str, Any]],
    provider: EmbeddingProvider,
) -> list[str]:
    """Return verse keys whose parent text or child vectors are out of date."""
    documents_by_id = {document["id"]: document for document in existing_documents}
    chunks_by_parent: dict[str, list[dict[str, Any]]] = {}
    for chunk in existing_chunks:
        chunks_by_parent.setdefault(chunk["parent_id"], []).append(chunk)

    changed: list[str] = []
    for key, document, chunks in rows:
        stored_document = documents_by_id.get(document["id"])
        if (
            stored_document is None
            or _document_changed(document, stored_document)
            or _chunks_changed(
                chunks, chunks_by_parent.get(document["id"], []), provider
            )
        ):
            changed.append(key)
    return changed


def _fetch_from_api(
    settings: Settings, keys: list[str]
) -> dict[str, dict[str, Any]]:
    username = settings.kemenag_username or ""
    password = settings.kemenag_password or ""
    token = settings.kemenag_token or ""
    if not all((username, password, token)):
        raise RuntimeError(
            "KEMENAG_USERNAME, KEMENAG_PASSWORD, dan KEMENAG_TOKEN wajib diisi "
            "untuk sync langsung dari API Kemenag"
        )
    client = KemenagPortalClient.from_settings(
        settings.kemenag_api_base_url,
        username,
        password,
        token,
        settings.request_timeout_seconds,
    )
    try:
        client.login()
        return _fetch_verses_by_surah(client, keys)
    finally:
        client.close()


def fetch_all(settings: Settings, keys: list[str], attempts: int = 2) -> dict[str, dict[str, Any]]:
    """Fetch straight from Kemenag; one retry covers transient portal errors."""
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            return _fetch_from_api(settings, keys)
        except Exception as exc:
            # Portal raises httpx, parse, and login errors; one retry is enough.
            last_error = exc
            if attempt == attempts:
                break
            print(f"Kemenag API attempt {attempt} failed: {exc}; retrying in 15s")
            time.sleep(15)
    raise RuntimeError("Kemenag API fetch failed") from last_error


async def run(
    dry_run: bool = False, manifest_path: Path = CORPUS_MANIFEST
) -> None:
    settings = get_settings()
    if not settings.database_dsn:
        raise RuntimeError("DATABASE_URL atau SUPABASE_DB_URL wajib dikonfigurasi")

    checked = 0
    updated = 0
    manifest_version: str | None = None
    pool = await get_pool(settings)
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_version = manifest["version"]
        requested = expand_ranges(manifest["ranges"])
        checked = len(requested)

        existing_documents = await corpus_rows(
            pool, "quran_documents", manifest["corpus"], DOCUMENT_COLUMNS
        )
        existing_chunks = await corpus_rows(
            pool, "quran_chunks", manifest["corpus"], CHUNK_COLUMNS
        )
        provider = build_embedding_provider(settings)

        started = time.perf_counter()
        print(f"Fetching {len(requested)} ayat directly from Kemenag API...")
        fetched = fetch_all(settings, requested)
        print(
            f"Fetched {len(fetched)}/{len(requested)} ayat from Kemenag API "
            f"in {time.perf_counter() - started:.1f}s"
        )

        by_verse, _ = category_index(load_category_manifest())
        rows = [
            (key, *payload_to_document(key, fetched[key], manifest, by_verse.get(key, [])))
            for key in requested
            if key in fetched
        ]
        if len(rows) != len(requested):
            raise RuntimeError("Kemenag fetch did not return every manifest verse")

        validate_chunk_rows([(document, chunks) for _, document, chunks in rows], requested)
        changed = keys_with_changes(rows, existing_documents, existing_chunks, provider)
        print(f"Checked {checked} ayat; {len(changed)} perlu update")
        if dry_run:
            print("Would update:", ", ".join(changed) or "none")
            return

        if changed:
            changed_keys = set(changed)
            changed_rows = [
                (document, chunks)
                for key, document, chunks in rows
                if key in changed_keys
            ]
            chunks = [chunk for _, row_chunks in changed_rows for chunk in row_chunks]
            await _embed_chunks(chunks, provider, manifest["version"])
            await upsert_documents(pool, [document for document, _ in changed_rows])
            await upsert_chunks(pool, chunks)
            await _delete_stale_rows(
                pool,
                manifest,
                changed_rows,
                existing_documents,
                existing_chunks,
                changed,
            )
            updated = len(changed)

        await record_sync(
            pool,
            checked=checked,
            updated=updated,
            manifest_version=manifest_version,
            error=None,
        )
        print(f"Sync selesai: {checked} ayat dicek, {updated} diperbarui")
    except Exception as exc:
        logger.exception("kemenag_auto_sync_failed")
        try:
            await record_sync(
                pool,
                checked=checked,
                updated=updated,
                manifest_version=manifest_version,
                error=str(exc)[:1000],
            )
        except Exception:
            logger.exception("kemenag_sync_state_write_failed")
        raise
    finally:
        await close_pool()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--manifest",
        type=Path,
        default=CORPUS_MANIFEST,
        help="Manifest path, defaulting to the full corpus manifest.",
    )
    args = parser.parse_args()
    asyncio.run(run(args.dry_run, args.manifest))


if __name__ == "__main__":
    main()
