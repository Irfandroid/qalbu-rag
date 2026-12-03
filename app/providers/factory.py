"""Build the configured LLM and embedding adapters."""

from app.core.config import Settings
from app.providers.embeddings.base import EmbeddingProvider
from app.providers.embeddings.jina import JinaEmbeddingProvider
from app.providers.embeddings.ollama import OllamaEmbeddingProvider
from app.providers.llm.base import LLMProvider
from app.providers.llm.gemini import GeminiProvider
from app.providers.llm.ollama import OllamaProvider


def build_embedding_provider(settings: Settings) -> EmbeddingProvider:
    if settings.embedding_provider == "jina":
        if not settings.jina_api_key:
            raise RuntimeError("JINA_API_KEY is required when EMBEDDING_PROVIDER=jina")
        return JinaEmbeddingProvider(
            settings.jina_api_key,
            settings.jina_embedding_model,
            settings.embedding_dimensions,
            settings.request_timeout_seconds,
        )
    return OllamaEmbeddingProvider(
        settings.ollama_base_url,
        settings.ollama_embedding_model,
        settings.embedding_dimensions,
        settings.request_timeout_seconds,
    )


def embedding_identity(settings: Settings) -> tuple[str, str]:
    """Provider/model pair currently configured, without needing credentials."""
    if settings.embedding_provider == "jina":
        return "jina", settings.jina_embedding_model
    return "ollama", settings.ollama_embedding_model


def build_llm_provider(settings: Settings) -> LLMProvider:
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
    )
