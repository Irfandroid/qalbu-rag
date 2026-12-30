"""Build the configured LLM and embedding adapters."""

from app.core.config import Settings
from app.providers.embeddings.base import EmbeddingProvider
from app.providers.embeddings.local import LocalOnnxEmbeddingProvider
from app.providers.embeddings.opencode import OpenCodeEmbeddingProvider
from app.providers.llm.base import LLMProvider
from app.providers.llm.gemini import GeminiProvider
from app.providers.llm.ollama import OllamaProvider
from app.providers.llm.opencode import OpenCodeProvider


def build_embedding_provider(settings: Settings) -> EmbeddingProvider:
    if settings.uses_local_embeddings:
        local_dir = settings.local_embedding_dir
        assert local_dir is not None
        return LocalOnnxEmbeddingProvider(
            settings.local_embedding_model,
            local_dir,
            settings.embedding_dimensions,
        )
    if not settings.opencode_api_key:
        raise RuntimeError(
            "OPENCODE_API_KEY is required for the OpenCode embedding provider"
        )
    return OpenCodeEmbeddingProvider(
        settings.opencode_api_key,
        settings.opencode_embedding_model,
        settings.embedding_dimensions,
        settings.request_timeout_seconds,
        base_url=settings.opencode_base_url,
    )


def embedding_identity(settings: Settings) -> tuple[str, str]:
    """Provider/model pair currently configured, without needing credentials."""
    if settings.uses_local_embeddings:
        return "local", settings.local_embedding_model
    return "opencode", settings.opencode_embedding_model


def build_llm_provider(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "opencode":
        if not settings.opencode_api_key:
            raise RuntimeError(
                "OPENCODE_API_KEY is required when LLM_PROVIDER=opencode"
            )
        return OpenCodeProvider(
            settings.opencode_api_key,
            settings.opencode_model,
            settings.request_timeout_seconds,
            base_url=settings.opencode_base_url,
            reasoning_effort=settings.opencode_reasoning_effort,
        )
    if settings.llm_provider == "gemini":
        if not settings.gemini_api_key:
            raise RuntimeError("GEMINI_API_KEY is required when LLM_PROVIDER=gemini")
        return GeminiProvider(
            settings.gemini_api_key,
            settings.gemini_model,
            settings.request_timeout_seconds,
        )
    return OllamaProvider(
        settings.ollama_base_url,
        settings.ollama_model,
        settings.request_timeout_seconds,
        num_ctx=settings.ollama_num_ctx,
        keep_alive=settings.ollama_keep_alive,
    )
