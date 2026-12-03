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
