"""Narrow embedding provider contract used by the OpenCode adapter."""

from typing import Protocol


class EmbeddingProvider(Protocol):
    name: str
    model: str
    dimensions: int
    manifest_version: str

    async def embed_query(self, text: str) -> list[float]: ...

    async def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def fingerprint(self, content: str) -> str: ...
