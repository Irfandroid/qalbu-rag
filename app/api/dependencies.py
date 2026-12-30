"""FastAPI dependency wiring: RAG pipeline, auth gate, and dataset lookups."""

from fastapi import Depends, HTTPException, Path, Request

from app.core.auth import SESSION_COOKIE, AuthUser, read_session
from app.core.config import get_settings
from app.database.postgres import get_pool
from app.database.queries import PostgresQuranRepository, chunk_type_counts
from app.models.quran import QuranDocument
from app.quran.catalog import (
    CHUNK_TYPES,
    CORPUS,
    build_catalog,
    daily_date_in_timezone,
    parent_id,
    select_verse_of_day,
)
from app.rag.citation_validator import is_official_kemenag
from app.rag.pipeline import QalbuRAG
from app.rag.runtime import build_rag_pipeline


async def require_user(request: Request) -> AuthUser | None:
    """Gate chat when Google login is configured; leave the app open otherwise."""
    settings = get_settings()
    if not settings.google_auth_enabled:
        return None
    user = read_session(settings, request.cookies.get(SESSION_COOKIE))
    if user is None:
        raise HTTPException(
            status_code=401,
            detail={
                "code": "AUTH_REQUIRED",
                "message": "Masuk dengan Google untuk melanjutkan.",
            },
        )
    return user


async def get_rag() -> QalbuRAG:
    """Build the full chat pipeline; reject requests without a database."""
    settings = get_settings()
    if not settings.configured_for_rag:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "RAG_UNAVAILABLE",
                "message": "DATABASE_URL atau SUPABASE_DB_URL wajib dikonfigurasi.",
            },
        )
    pool = await get_pool(settings)
    repository = PostgresQuranRepository(pool, settings.quran_corpus)
    try:
        return build_rag_pipeline(settings, repository)
    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "PROVIDER_UNAVAILABLE",
                "message": "Provider AI belum dikonfigurasi dengan lengkap.",
            },
        ) from exc


async def get_dataset_child_counts() -> dict[str, int] | None:
    """Count chunk types for the active corpus, or ``None`` when unavailable."""
    settings = get_settings()
    if not settings.configured_for_rag:
        return None
    counts = {chunk_type: 0 for chunk_type in CHUNK_TYPES}
    try:
        counts.update(
            await chunk_type_counts(await get_pool(settings), settings.quran_corpus)
        )
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "DATASET_CATALOG_UNAVAILABLE",
                "message": "Katalog dataset belum dapat dihubungi.",
            },
        ) from exc
    return counts


def _catalog_unavailable(message: str) -> HTTPException:
    return HTTPException(
        status_code=503,
        detail={"code": "DATASET_CATALOG_UNAVAILABLE", "message": message},
    )


async def get_active_catalog(
    child_counts: dict[str, int] | None = Depends(get_dataset_child_counts),  # noqa: B008
) -> dict:
    """Catalog for active corpus: manifest Kemenag or live DB rows for other sources."""
    settings = get_settings()
    if settings.quran_corpus == CORPUS:
        return build_catalog(child_counts)
    if not settings.quran_corpus.startswith("qalbu-quranenc"):
        raise _catalog_unavailable(
            "Katalog dinamis hanya tersedia untuk corpus Kemenag atau QuranEnc."
        )
    if not settings.configured_for_rag:
        raise _catalog_unavailable("Active Quran source is not configured.")
    try:
        pool = await get_pool(settings)
        rows = await pool.fetch(
            """
            select id, surah_number, surah_name, ayah_start, ayah_end, metadata
            from public.quran_documents
            where corpus = $1
            order by surah_number, ayah_start
            """,
            settings.quran_corpus,
        )
        counts = await chunk_type_counts(pool, settings.quran_corpus)
    except Exception as exc:
        raise _catalog_unavailable("Active Quran catalog is unavailable.") from exc
    if not rows:
        raise _catalog_unavailable("Active Quran corpus is empty.")
    first_meta = dict(rows[0]["metadata"] or {})
    source_name = str(
        first_meta.get("source_authority")
        or first_meta.get("source_provider")
        or "Sumber aktif"
    )
    verses = [
        {
            "verse_key": f"{row['surah_number']}:{row['ayah_start']}",
            "surah_number": row["surah_number"],
            "surah_name": row["surah_name"],
            "ayah_number": row["ayah_start"],
            "categories": [],
            "in_reflection_subset": False,
        }
        for row in rows
    ]
    return {
        "version": str(first_meta.get("source_manifest_version") or "active"),
        "corpus": settings.quran_corpus,
        "status": "active",
        "verified_at": None,
        "source": {"quran": source_name},
        "parent_count": len(verses),
        "child_counts": counts,
        "reflection_subset": len(verses),
        "category_options": [],
        "verses": verses,
    }


def _dataset_unavailable(message: str) -> HTTPException:
    return HTTPException(
        status_code=503,
        detail={"code": "DATASET_DETAIL_UNAVAILABLE", "message": message},
    )


async def _get_active_document(verse_key: str) -> QuranDocument:
    """Fetch one verse from active corpus with known provenance."""
    settings = get_settings()
    if settings.quran_corpus != CORPUS and not settings.quran_corpus.startswith(
        "qalbu-quranenc"
    ):
        raise _dataset_unavailable("Active corpus has no dataset source.")
    if not settings.configured_for_rag:
        raise _dataset_unavailable("Active Quran source is not configured.")

    try:
        pool = await get_pool(settings)
        repository = PostgresQuranRepository(pool, settings.quran_corpus)
        documents = await repository.get_documents(
            [parent_id(settings.quran_corpus, verse_key)]
        )
    except Exception as exc:
        raise _dataset_unavailable("Active Quran source is temporarily unavailable.") from exc

    if not documents:
        raise HTTPException(
            status_code=404,
            detail={"code": "VERSE_NOT_FOUND", "message": "Ayat tidak ditemukan."},
        )

    document = documents[0]
    provider = document.metadata.get("source_provider")
    if not is_official_kemenag(document.metadata) and provider not in {
        "quranenc",
        "hadeethenc",
    }:
        raise _dataset_unavailable("Ayat belum memiliki provenance sumber resmi yang valid.")
    return document


async def get_dataset_document(
    surah: int = Path(ge=1, le=114),
    ayah: int = Path(ge=1),
) -> QuranDocument:
    return await _get_active_document(f"{surah}:{ayah}")


async def get_daily_verse_document() -> QuranDocument:
    """Resolve today's manifest-selected verse through the official source."""
    try:
        catalog = build_catalog()
    except Exception as exc:
        raise _dataset_unavailable("Active Quran corpus manifest is unavailable.") from exc
    verse_keys = [verse["verse_key"] for verse in catalog["verses"]]
    key = select_verse_of_day(verse_keys, daily_date_in_timezone())
    return await _get_active_document(key)
