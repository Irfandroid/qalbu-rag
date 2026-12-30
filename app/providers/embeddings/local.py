"""Local ONNX embedding provider.

Tokenizer/onnxruntime artifacts are loaded lazily so unit tests can inject fake
collaborators and the app imports without loading native ONNX libraries.
"""

import asyncio
from hashlib import sha256
from pathlib import Path
from typing import Any

from app.core.cache import query_embedding_cache

LOCAL_EMBEDDING_MANIFEST_VERSION = "qalbu-e5-onnx-v1"
QUERY_PREFIX = "query: "
PASSAGE_PREFIX = "passage: "


def local_embedding_fingerprint(model_name: str, dimensions: int, content: str) -> str:
    source = (
        f"{LOCAL_EMBEDDING_MANIFEST_VERSION}:{model_name}:{dimensions}:"
        f"{PASSAGE_PREFIX}:{content}"
    )
    return sha256(source.encode()).hexdigest()


class LocalOnnxEmbeddingProvider:
    name = "local"
    manifest_version = LOCAL_EMBEDDING_MANIFEST_VERSION

    def __init__(
        self,
        model_name: str,
        model_dir: str | Path,
        dimensions: int,
        max_length: int = 512,
        batch_size: int = 32,
        tokenizer: Any | None = None,
        session: Any | None = None,
    ) -> None:
        self.model = model_name
        self.model_dir = Path(model_dir)
        self.dimensions = dimensions
        self.max_length = max_length
        self.batch_size = batch_size
        self._tokenizer: Any = tokenizer
        self._session: Any = session
        if self._tokenizer is None or self._session is None:
            self._require_artifacts()
        if self._tokenizer is None:
            self._tokenizer = self._load_tokenizer()
        if self._session is None:
            self._session = self._load_session()

    def _require_artifacts(self) -> None:
        missing: list[str] = []
        if self._session is None and not (self.model_dir / "model.onnx").is_file():
            missing.append("model.onnx")
        if self._tokenizer is None and not (self.model_dir / "tokenizer.json").is_file():
            missing.append("tokenizer.json")
        if missing:
            raise RuntimeError(
                f"Local embedding artifacts missing in {self.model_dir}: "
                f"{', '.join(missing)}"
            )

    def _load_tokenizer(self) -> Any:
        from tokenizers import Tokenizer

        tokenizer = Tokenizer.from_file(str(self.model_dir / "tokenizer.json"))
        tokenizer.enable_truncation(max_length=self.max_length)
        return tokenizer

    def _load_session(self) -> Any:
        import onnxruntime

        return onnxruntime.InferenceSession(
            str(self.model_dir / "model.onnx"),
            providers=["CPUExecutionProvider"],
        )

    def fingerprint(self, content: str) -> str:
        return local_embedding_fingerprint(self.model, self.dimensions, content)

    async def embed_query(self, text: str) -> list[float]:
        key = sha256(
            f"local:q:{self.model}:{self.dimensions}:{text}".encode()
        ).hexdigest()
        cached = query_embedding_cache.get(key)
        if cached is not None:
            return cached
        vectors = await asyncio.to_thread(self._embed_sync, [QUERY_PREFIX + text])
        query_embedding_cache.set(key, vectors[0])
        return vectors[0]

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.batch_size):
            batch = [
                PASSAGE_PREFIX + text for text in texts[start : start + self.batch_size]
            ]
            vectors.extend(await asyncio.to_thread(self._embed_sync, batch))
        return vectors

    def _embed_sync(self, texts: list[str]) -> list[list[float]]:
        import numpy as np

        encodings = self._tokenizer.encode_batch(texts)
        if len(encodings) != len(texts):
            raise ValueError("Local tokenizer returned an unexpected batch size")
        rows: list[tuple[list[int], list[int]]] = []
        for encoding in encodings:
            ids = list(encoding.ids)[: self.max_length]
            raw_mask = getattr(encoding, "attention_mask", None)
            row_mask = list(raw_mask) if raw_mask is not None else [1] * len(encoding.ids)
            row_mask = row_mask[: self.max_length]
            if len(row_mask) < len(ids):
                row_mask.extend([1] * (len(ids) - len(row_mask)))
            rows.append((ids, row_mask[: len(ids)]))
        seq_len = max((len(ids) for ids, _ in rows), default=0)
        if seq_len == 0:
            raise ValueError("Local tokenizer returned no tokens")

        pad_id = self._tokenizer.token_to_id("<pad>")
        if pad_id is None:
            pad_id = 0
        input_ids = np.full((len(rows), seq_len), pad_id, dtype=np.int64)
        attention_mask = np.zeros((len(rows), seq_len), dtype=np.int64)
        for index, (ids, mask) in enumerate(rows):
            input_ids[index, : len(ids)] = ids
            attention_mask[index, : len(mask)] = mask

        feed: dict[str, Any] = {
            "input_ids": input_ids,
            "attention_mask": attention_mask,
        }
        input_names = {
            getattr(item, "name", item) for item in self._session.get_inputs()
        }
        if "token_type_ids" in input_names:
            feed["token_type_ids"] = np.zeros_like(input_ids)

        raw_outputs = self._session.run(None, feed)
        if not raw_outputs:
            raise ValueError("Local embedding model returned no outputs")
        output = np.asarray(raw_outputs[0], dtype=np.float32)
        expected_shape = (len(rows), seq_len, self.dimensions)
        if output.shape != expected_shape:
            raise ValueError(
                f"Local embedding model returned shape {output.shape}, "
                f"expected {expected_shape}"
            )
        if not np.all(np.isfinite(output)):
            raise ValueError("Local embedding model returned non-finite values")

        weights = attention_mask.astype(np.float32)[..., None]
        pooled = (output * weights).sum(axis=1) / np.maximum(weights.sum(axis=1), 1.0)
        norms = np.linalg.norm(pooled, axis=1, keepdims=True)
        if not np.all(np.isfinite(norms)) or np.any(norms <= 0):
            raise ValueError("Local embedding model returned zero or non-finite vectors")
        normalized = pooled / norms
        if not np.all(np.isfinite(normalized)):
            raise ValueError("Local embedding model returned non-finite vectors")
        vectors: list[list[float]] = normalized.astype(np.float32).tolist()
        return vectors
