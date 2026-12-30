import json

import httpx
import pytest

from app.providers.embeddings.opencode import (
    OpenCodeEmbeddingProvider,
)
from app.providers.embeddings.opencode import (
    embedding_fingerprint as opencode_fingerprint,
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
