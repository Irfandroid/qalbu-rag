import pytest

from app.core.config import Settings
from app.providers.embeddings.jina import JinaEmbeddingProvider
from app.providers.embeddings.ollama import OllamaEmbeddingProvider
from app.providers.embeddings.opencode import OpenCodeEmbeddingProvider
from app.providers.factory import (
    build_embedding_provider,
    build_llm_provider,
    embedding_identity,
)
from app.providers.llm.gemini import GeminiProvider
from app.providers.llm.ollama import OllamaProvider
from app.providers.llm.opencode import OpenCodeProvider


def settings(**overrides) -> Settings:
    return Settings(_env_file=None, **overrides)


def test_defaults_stay_on_local_ollama():
    current = settings()
    assert isinstance(build_llm_provider(current), OllamaProvider)
    assert isinstance(build_embedding_provider(current), OllamaEmbeddingProvider)


def test_cloud_providers_are_built_from_settings():
    current = settings(
        llm_provider="gemini",
        gemini_api_key="test-key",
        embedding_provider="jina",
        jina_api_key="test-key",
    )
    assert isinstance(build_llm_provider(current), GeminiProvider)
    assert isinstance(build_embedding_provider(current), JinaEmbeddingProvider)


def test_missing_cloud_keys_fail_fast():
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        build_llm_provider(settings(llm_provider="gemini", gemini_api_key=None))
    with pytest.raises(RuntimeError, match="JINA_API_KEY"):
        build_embedding_provider(settings(embedding_provider="jina", jina_api_key=None))
    with pytest.raises(RuntimeError, match="OPENCODE_API_KEY"):
        build_llm_provider(settings(llm_provider="opencode", opencode_api_key=None))
    with pytest.raises(RuntimeError, match="OPENCODE_API_KEY"):
        build_embedding_provider(
            settings(embedding_provider="opencode", opencode_api_key=None)
        )


def test_opencode_providers_are_built_from_settings():
    current = settings(
        llm_provider="opencode",
        embedding_provider="opencode",
        opencode_api_key="test-key",
    )
    llm = build_llm_provider(current)
    embeddings = build_embedding_provider(current)
    assert isinstance(llm, OpenCodeProvider)
    assert llm.model == "deepseek-v4.1-flash"
    assert llm.base_url == "https://opencode.ai/inference"
    assert isinstance(embeddings, OpenCodeEmbeddingProvider)
    assert embeddings.model == "qwen3-embedding-8b"
    assert embeddings.dimensions == 768
    assert embedding_identity(current) == ("opencode", "qwen3-embedding-8b")
    assert llm.reasoning_effort is None


def test_opencode_reasoning_effort_env_is_optional():
    tuned = settings(
        llm_provider="opencode",
        opencode_api_key="test-key",
        opencode_reasoning_effort="low",
    )
    assert build_llm_provider(tuned).reasoning_effort == "low"
    blank = settings(
        llm_provider="opencode",
        opencode_api_key="test-key",
        opencode_reasoning_effort="  ",
    )
    assert build_llm_provider(blank).reasoning_effort is None


def test_supabase_dsn_wins_and_enables_ssl():
    current = settings(
        database_url="postgresql://local/qalbu",
        supabase_db_url="postgresql://postgres.ref:pw@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres",
    )
    assert current.database_dsn == current.supabase_db_url
    assert current.requires_database_ssl is True


def test_plain_local_database_has_no_forced_ssl():
    current = settings(
        database_url="postgresql://qalbu:qalbu@localhost:5432/qalbu",
        supabase_db_url=None,
    )
    assert current.requires_database_ssl is False
