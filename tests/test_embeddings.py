import json

import httpx
import pytest

from app.providers.embeddings.jina import (
    JinaEmbeddingProvider,
)
from app.providers.embeddings.jina import (
    embedding_fingerprint as jina_fingerprint,
)
from app.providers.embeddings.ollama import (
    OllamaEmbeddingProvider,
    embedding_fingerprint,
)
from app.providers.embeddings.opencode import (
    OpenCodeEmbeddingProvider,
)
from app.providers.embeddings.opencode import (
    embedding_fingerprint as opencode_fingerprint,
)


@pytest.mark.asyncio
async def test_ollama_embeddings_use_retrieval_prefixes_and_validate_dimensions():
    inputs: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert request.url.path == "/api/embed"
        inputs.extend(payload["input"])
        return httpx.Response(
            200,
            json={"embeddings": [[0.1, 0.2] for _ in payload["input"]]},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = OllamaEmbeddingProvider(dimensions=2, client=client)
        assert len(await provider.embed_query("kecemasan")) == 2
        assert len(await provider.embed_documents(["Ar-Ra'd 13:28"])) == 1
    assert inputs == [
        "task: search result | query: kecemasan",
        "title: none | text: Ar-Ra'd 13:28",
    ]


@pytest.mark.asyncio
async def test_ollama_embeddings_reject_wrong_dimensions():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"embeddings": [[0.1, 0.2]]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = OllamaEmbeddingProvider(dimensions=768, client=client)
        with pytest.raises(ValueError):
            await provider.embed_documents(["Ar-Ra'd 13:28"])


def test_embedding_fingerprint_changes_with_input_or_model():
    current = embedding_fingerprint("embeddinggemma", 768, "Terjemahan")
    assert current == embedding_fingerprint("embeddinggemma", 768, "Terjemahan")
    assert current != embedding_fingerprint("embeddinggemma", 768, "Berubah")
    assert current != embedding_fingerprint("another-model", 768, "Terjemahan")


@pytest.mark.asyncio
async def test_jina_uses_task_specific_embeddings_and_resorts_rows():
    tasks: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert request.headers["authorization"] == "Bearer test-key"
        assert payload["dimensions"] == 2
        tasks.append(payload["task"])
        rows = [
            {"index": index, "embedding": [float(index), 0.0]}
            for index in range(len(payload["input"]))
        ]
        return httpx.Response(200, json={"data": list(reversed(rows))})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = JinaEmbeddingProvider(
            "test-key", "jina-test", dimensions=2, client=client
        )
        assert await provider.embed_query("kecemasan") == [0.0, 0.0]
        vectors = await provider.embed_documents(["ayat satu", "ayat dua"])
    assert tasks == ["retrieval.query", "retrieval.passage"]
    assert vectors == [[0.0, 0.0], [1.0, 0.0]]


def test_jina_fingerprint_changes_with_task_manifest():
    assert jina_fingerprint("jina-test", 768, "ayat") == jina_fingerprint(
        "jina-test", 768, "ayat"
    )
    assert jina_fingerprint("jina-test", 768, "ayat") != jina_fingerprint(
        "jina-test", 768, "ayat lain"
    )


@pytest.mark.asyncio
async def test_opencode_embeddings_use_openai_endpoint_and_dimensions():
    inputs: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert request.url.path == "/inference/openai/v1/embeddings"
        assert request.headers["authorization"] == "Bearer test-key"
        assert request.headers["x-opencode-session"] == "ses_qalbu"
        assert payload["model"] == "qwen3-embedding-8b"
        assert payload["dimensions"] == 2
        inputs.extend(payload["input"])
        rows = [
            {"index": index, "embedding": [float(index), 0.0]}
            for index in range(len(payload["input"]))
        ]
        return httpx.Response(200, json={"data": list(reversed(rows))})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = OpenCodeEmbeddingProvider(
            "test-key", "qwen3-embedding-8b", dimensions=2, client=client
        )
        assert await provider.embed_query("kecemasan") == [0.0, 0.0]
        vectors = await provider.embed_documents(["ayat satu", "ayat dua"])
    assert inputs == ["kecemasan", "ayat satu", "ayat dua"]
    assert vectors == [[0.0, 0.0], [1.0, 0.0]]


@pytest.mark.asyncio
async def test_opencode_embeddings_reject_wrong_dimensions():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [0.1, 0.2]}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = OpenCodeEmbeddingProvider(
            "test-key", "qwen3-embedding-8b", dimensions=768, client=client
        )
        with pytest.raises(ValueError):
            await provider.embed_documents(["ayat"])


def test_opencode_fingerprint_changes_with_input_or_model():
    current = opencode_fingerprint("qwen3-embedding-8b", 768, "Terjemahan")
    assert current == opencode_fingerprint("qwen3-embedding-8b", 768, "Terjemahan")
    assert current != opencode_fingerprint("qwen3-embedding-8b", 768, "Berubah")
    assert current != opencode_fingerprint("another-model", 768, "Terjemahan")
