"""Process and configuration health for uptime probes."""

from fastapi import APIRouter

from app.core.config import get_settings

router = APIRouter(tags=["health"])


@router.get("/api/health")
async def health() -> dict[str, str]:
    settings = get_settings()
    return {
        "status": "ok",
        "rag": "configured" if settings.configured_for_rag else "configuration_required",
        "corpus": settings.quran_corpus,
        "llm": settings.llm_provider,
        "embeddings": "local" if settings.uses_local_embeddings else "opencode",
        "cache": "redis" if settings.redis_url else "memory",
    }


@router.get("/health", include_in_schema=False)
async def health_alias() -> dict[str, str]:
    """Keep simple uptime probes working without documenting a second API."""
    return await health()
