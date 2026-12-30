"""SentenceTransformers-backed embedding provider for training/eval scripts.

Uses the same E5 prefixes as ``LocalOnnxEmbeddingProvider`` so training, eval,
and local serving produce comparable vectors. No training libraries are
imported here: callers supply a loaded ``SentenceTransformer`` instance.
"""

from __future__ import annotations

import asyncio
from hashlib import sha256
from typing import Any

ST_MANIFEST_VERSION = "qalbu-e5-st-v1"
QUERY_PREFIX = "query: "
PASSAGE_PREFIX = "passage: "


def st_embedding_fingerprint(model_name: str, dimensions: int, content: str) -> str:
    source = f"{ST_MANIFEST_VERSION}:{model_name}:{dimensions}:{PASSAGE_PREFIX}:{content}"
    return sha256(source.encode()).hexdigest()


class SentenceTransformerEmbeddingProvider:
    name = "st"
    manifest_version = ST_MANIFEST_VERSION

    def __init__(self, model_obj: Any, model_name: str, dimensions: int = 768) -> None:
        self.model_obj = model_obj
        self.model = model_name
        self.dimensions = dimensions

    def fingerprint(self, content: str) -> str:
        return st_embedding_fingerprint(self.model, self.dimensions, content)

    async def embed_query(self, text: str) -> list[float]:
        vectors = await asyncio.to_thread(self._encode, [f"{QUERY_PREFIX}{text}"])
        return vectors[0]

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        prefixed = [f"{PASSAGE_PREFIX}{text}" for text in texts]
        return await asyncio.to_thread(self._encode, prefixed)

    def _encode(self, texts: list[str]) -> list[list[float]]:
        raw_vectors = self.model_obj.encode(texts, normalize_embeddings=True)
        vectors = [[float(value) for value in vector] for vector in raw_vectors]
        wrong_dimensions = [len(vector) for vector in vectors if len(vector) != self.dimensions]
        if len(vectors) != len(texts) or wrong_dimensions:
            raise ValueError(
                f"Expected {len(texts)} vectors of dimension {self.dimensions}, "
                f"got {len(vectors)} vectors with dimensions {[len(v) for v in vectors]}"
            )
        return vectors
