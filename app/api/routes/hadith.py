"""Hadith explorer, daily hadith, source versions, and QuranEnc error reports."""
from __future__ import annotations

import hashlib
from datetime import date
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.database.postgres import get_pool
from scripts.islamhouse.quranenc import list_translations, report_note

router = APIRouter(tags=["islamhouse"])
TOPICS: dict[str, tuple[str, ...]] = {
    "sabar": ("sabar", "sabar", "tabah"),
    "syukur": ("syukur", "nikmat", "rezeki"),
    "sedih": ("sedih", "duka", "kesedihan"),
    "cemas": ("cemas", "takut", "tenang"),
    "rezeki": ("rezeki", "rizki", "rezeki"),
    "keluarga": ("keluarga", "orang tua", "anak"),
    "doa": ("doa", "berdoa", "meminta"),
}


class ReportRequest(BaseModel):
    sura: int = Field(ge=1, le=114)
    aya: int = Field(ge=1)
    note: str = Field(min_length=3, max_length=1000)
    translation_key: str | None = None
    email: str | None = None


def _pool():
    settings = get_settings()
    if not settings.configured_for_rag:
        raise HTTPException(
            status_code=503,
            detail={"code": "DATABASE_UNAVAILABLE", "message": "Basis data belum dikonfigurasi."},
        )
    return settings


async def _fetch_hadiths(where: str, params: list[Any], limit: int) -> list[dict]:
    settings = _pool()
    pool = await get_pool(settings)
    rows = await pool.fetch(
        f"""
        select hadith_id, title, hadeeth, explanation, grade, attribution,
               source_url, ar_hadeeth, ar_explanation
        from public.islamhouse_hadiths
        where language = 'id' {where}
        order by hadith_id
        limit ${len(params) + 1}
        """,
        *params,
        limit,
    )
    return [dict(row) for row in rows]


def _serialize(rows: list[dict]) -> list[dict]:
    return [
        {
            "hadith_id": row["hadith_id"],
            "title": row["title"],
            "text": row["hadeeth"],
            "arabic_text": row["ar_hadeeth"],
            "explanation": row["explanation"],
            "arabic_explanation": row["ar_explanation"],
            "grade": row["grade"],
            "attribution": row["attribution"],
            "source_url": row["source_url"],
            "source_status": "Sumber: HadeethEnc.com",
        }
        for row in rows
    ]


@router.get("/api/v1/hadith")
async def search_hadith(
    q: str | None = Query(default=None, max_length=120),
    topic: str | None = Query(default=None, max_length=40),
    limit: int = Query(default=20, ge=1, le=50),
) -> dict:
    if topic and topic not in TOPICS:
        raise HTTPException(status_code=400, detail={"code": "UNKNOWN_TOPIC"})
    terms = list(TOPICS.get(topic, ())) if topic else []
    if q:
        terms.append(q.strip())
    if not terms:
        rows = await _fetch_hadiths("", [], limit)
    else:
        clauses, params = [], []
        for term in terms:
            params.append(f"%{term}%")
            idx = len(params)
            clauses.append(
                f"(title ilike ${idx} or hadeeth ilike ${idx} or explanation ilike ${idx})"
            )
        rows = await _fetch_hadiths("and (" + " or ".join(clauses) + ")", params, limit)
    return {
        "source": "HadeethEnc.com",
        "attribution": "Sumber: HadeethEnc.com",
        "topics": list(TOPICS),
        "hadiths": _serialize(rows),
    }


@router.get("/api/v1/hadith/daily")
async def daily_hadith() -> dict:
    settings = _pool()
    pool = await get_pool(settings)
    count = await pool.fetchval(
        "select count(*) from public.islamhouse_hadiths "
        "where language = 'id' and embedding is not null"
    )
    if not count:
        raise HTTPException(status_code=404, detail={"code": "HADITH_EMPTY"})
    digest = hashlib.sha256(date.today().isoformat().encode()).hexdigest()
    offset = int(digest, 16) % int(count)
    rows = await pool.fetch(
        """
        select hadith_id, title, hadeeth, explanation, grade, attribution,
               source_url, ar_hadeeth, ar_explanation
        from public.islamhouse_hadiths
        where language = 'id' and embedding is not null
        order by hadith_id offset $1 limit 1
        """,
        offset,
    )
    return {
        "source": "HadeethEnc.com",
        "attribution": "Sumber: HadeethEnc.com",
        "hadith": _serialize([dict(rows[0])])[0],
    }


@router.get("/api/v1/islamhouse/versions")
async def islamhouse_versions() -> dict:
    settings = _pool()
    pool = await get_pool(settings)
    hadith_count = await pool.fetchval(
        "select count(*) from public.islamhouse_hadiths where language = 'id'"
    )
    rows = await pool.fetch(
        "select metadata from public.quran_documents where corpus = $1 order by id limit 1",
        settings.quran_corpus,
    )
    active_source: dict = {}
    if rows:
        meta = dict(rows[0]["metadata"] or {})
        active_source = {
            "corpus": settings.quran_corpus,
            "source_provider": meta.get("source_provider", "unknown"),
            "source_authority": meta.get("source_authority"),
            "translation_name": meta.get("translation_name"),
            "translation_version": meta.get("translation_version"),
            "source_status": (
                "Sumber: QuranEnc.com"
                if meta.get("source_provider") == "quranenc"
                else "Sumber: API Al-Qur'an Kemenag · LPMQ Kementerian Agama RI"
            ),
        }
    try:
        translations = [
            {
                "key": item.get("key"),
                "title": item.get("title"),
                "version": item.get("version"),
            }
            for item in list_translations("id")
        ]
    except Exception:
        translations = []
    return {
        "active": active_source,
        "quranenc_translations": translations,
        "quranenc_active_key": settings.quranenc_translation_key,
        "hadeethenc": {
            "language": settings.hadeethenc_language,
            "hadith_count": int(hadith_count or 0),
            "source_status": "Sumber: HadeethEnc.com",
        },
    }


@router.post("/api/v1/islamhouse/report")
async def report_translation_error(payload: ReportRequest) -> dict:
    settings = get_settings()
    key = payload.translation_key or settings.quranenc_translation_key
    try:
        result = report_note(
            key, payload.sura, payload.aya, payload.note, email=payload.email
        )
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail={"code": "QURANENC_REPORT_FAILED", "message": "Gagal mengirim laporan."},
        ) from exc
    return {"status": "sent", "translation_key": key, "response": result}
