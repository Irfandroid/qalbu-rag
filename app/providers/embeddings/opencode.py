"""OpenCode Console adapter using the OpenAI-compatible Embeddings API."""

import asyncio
from hashlib import sha256

import httpx

from app.core.cache import query_embedding_cache

OPENCODE_EMBEDDING_MANIFEST_VERSION = "opencode-manifest-v1"


def embedding_fingerprint(model_name: str, dimensions: int, content: str) -> str:
    source = (
        f"{OPENCODE_EMBEDDING_MANIFEST_VERSION}:{model_name}:{dimensions}:{content}"
    )
    return sha256(source.encode()).hexdigest()


class OpenCodeEmbeddingProvider:
    name = "opencode"
    manifest_version = OPENCODE_EMBEDDING_MANIFEST_VERSION

    def __init__(
        self,
        api_key: str,
        model: str = "qwen3-embedding-8b",
        dimensions: int = 768,
        timeout_seconds: float = 90,
        max_retries: int = 3,
        base_url: str = "https://opencode.ai/inference",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.dimensions = dimensions
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.base_url = base_url.rstrip("/")
        self.client = client

    def fingerprint(self, content: str) -> str:
        return embedding_fingerprint(self.model, self.dimensions, content)

    async def embed_query(self, text: str) -> list[float]:
        key = sha256(
            f"opencode:q:{self.model}:{self.dimensions}:{text}".encode()
        ).hexdigest()
        cached = query_embedding_cache.get(key)
        if cached is not None:
            return cached
        vectors = await self._embed([text])
        query_embedding_cache.set(key, vectors[0])
        return vectors[0]

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        return await self._embed(texts)

    async def _embed(self, texts: list[str]) -> list[list[float]]:
        payload = {
            "model": self.model,
            "input": texts,
            "dimensions": self.dimensions,
        }
        own_client = self.client is None
        client = self.client or httpx.AsyncClient(timeout=self.timeout_seconds)
        try:
            for attempt in range(self.max_retries):
                try:
                    response = await client.post(
                        f"{self.base_url}/openai/v1/embeddings",
                        headers={
                            "Authorization": f"Bearer {self.api_key}",
                            "User-Agent": "qalbu/0.1",
                            "x-opencode-session": "ses_qalbu",
                        },
                        json=payload,
                    )
                    response.raise_for_status()
                    rows = sorted(
                        response.json()["data"], key=lambda row: row["index"]
                    )
                    vectors = [row["embedding"] for row in rows]
                    if len(vectors) != len(texts) or any(
                        len(vector) != self.dimensions for vector in vectors
                    ):
                        raise ValueError(
                            "OpenCode returned unexpected embedding dimensions"
                        )
                    return vectors
                except (httpx.HTTPError, KeyError, TypeError) as exc:
                    if attempt + 1 == self.max_retries:
                        raise RuntimeError(
                            "OpenCode embedding request failed"
                        ) from exc
                    await asyncio.sleep(2**attempt)
        finally:
            if own_client:
                await client.aclose()
        raise RuntimeError("Unreachable OpenCode embedding state")
