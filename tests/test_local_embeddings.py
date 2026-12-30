from types import SimpleNamespace

import numpy as np
import pytest

from app.api.routes import health
from app.core.config import Settings
from app.providers.embeddings.local import (
    LOCAL_EMBEDDING_MANIFEST_VERSION,
    PASSAGE_PREFIX,
    QUERY_PREFIX,
    LocalOnnxEmbeddingProvider,
    local_embedding_fingerprint,
)
from app.providers.embeddings.opencode import OpenCodeEmbeddingProvider
from app.providers.factory import build_embedding_provider, embedding_identity


class FakeEncoding:
    def __init__(self, ids: list[int], attention_mask: list[int] | None = None) -> None:
        self.ids = ids
        self.attention_mask = attention_mask if attention_mask is not None else [1] * len(ids)


class FakeTokenizer:
    def __init__(self, mapping: dict[str, list[int]]) -> None:
        self.mapping = mapping
        self.calls: list[str] = []

    def token_to_id(self, token: str) -> int | None:
        return 0 if token == "<pad>" else None

    def encode_batch(self, texts: list[str]) -> list[FakeEncoding]:
        self.calls.extend(texts)
        return [FakeEncoding(self.mapping.get(text, [1, 2])) for text in texts]


class FakeSession:
    def __init__(
        self,
        token_vectors: dict[int, np.ndarray],
        dimensions: int,
        input_names: tuple[str, ...] = ("input_ids", "attention_mask", "token_type_ids"),
    ) -> None:
        self.token_vectors = token_vectors
        self.dimensions = dimensions
        self.input_names = input_names
        self.feeds: list[dict[str, np.ndarray]] = []

    def get_inputs(self) -> list[SimpleNamespace]:
        return [SimpleNamespace(name=name) for name in self.input_names]

    def run(self, _output_names: object, feed: dict[str, np.ndarray]) -> list[np.ndarray]:
        ids = feed["input_ids"]
        batch, seq = ids.shape
        output = np.zeros((batch, seq, self.dimensions), dtype=np.float32)
        for row in range(batch):
            for position in range(seq):
                output[row, position] = self.token_vectors[int(ids[row, position])]
        self.feeds.append(feed)
        return [output]


def test_blank_local_dir_falls_back_to_opencode():
    settings = Settings(
        _env_file=None,
        opencode_api_key="test-key",
        local_embedding_dir="  ",
    )
    assert settings.local_embedding_dir is None
    assert settings.uses_local_embeddings is False
    assert isinstance(build_embedding_provider(settings), OpenCodeEmbeddingProvider)
    assert embedding_identity(settings) == ("opencode", "qwen3-embedding-8b")


def test_local_dir_builds_local_provider(monkeypatch):
    calls: dict[str, object] = {}

    class FakeLocal:
        def __init__(self, model_name: str, model_dir: str, dimensions: int) -> None:
            calls.update(model_name=model_name, model_dir=model_dir, dimensions=dimensions)

    monkeypatch.setattr("app.providers.factory.LocalOnnxEmbeddingProvider", FakeLocal)
    settings = Settings(
        _env_file=None,
        opencode_api_key="test-key",
        local_embedding_dir="models/test",
        local_embedding_model="qalbu-e5-base-v1",
    )
    provider = build_embedding_provider(settings)
    assert isinstance(provider, FakeLocal)
    assert calls == {
        "model_name": "qalbu-e5-base-v1",
        "model_dir": "models/test",
        "dimensions": 768,
    }
    assert embedding_identity(settings) == ("local", "qalbu-e5-base-v1")


async def test_provider_prefixes_mean_pool_normalizes_and_checks_dimensions(tmp_path):
    tokenizer = FakeTokenizer(
        {
            f"{QUERY_PREFIX}cemas": [1, 2],
            f"{PASSAGE_PREFIX}ayat satu": [3],
            f"{PASSAGE_PREFIX}ayat dua": [1, 2],
        }
    )
    session = FakeSession(
        {
            0: np.array([10.0, 10.0], dtype=np.float32),
            1: np.array([1.0, 0.0], dtype=np.float32),
            2: np.array([0.0, 1.0], dtype=np.float32),
            3: np.array([3.0, 4.0], dtype=np.float32),
        },
        dimensions=2,
    )
    provider = LocalOnnxEmbeddingProvider(
        "qalbu-e5-base-v1",
        tmp_path,
        dimensions=2,
        tokenizer=tokenizer,
        session=session,
    )

    query = await provider.embed_query("cemas")
    documents = await provider.embed_documents(["ayat satu", "ayat dua"])

    assert tokenizer.calls == [
        f"{QUERY_PREFIX}cemas",
        f"{PASSAGE_PREFIX}ayat satu",
        f"{PASSAGE_PREFIX}ayat dua",
    ]
    assert provider.name == "local"
    assert provider.model == "qalbu-e5-base-v1"
    assert provider.manifest_version == LOCAL_EMBEDDING_MANIFEST_VERSION
    assert query == pytest.approx([0.5**0.5, 0.5**0.5], abs=1e-6)

    doc_feed = session.feeds[1]
    assert doc_feed["input_ids"].tolist() == [[3, 0], [1, 2]]
    assert doc_feed["attention_mask"].tolist() == [[1, 0], [1, 1]]
    assert doc_feed["token_type_ids"].tolist() == [[0, 0], [0, 0]]
    assert len(documents) == 2
    assert documents[0] == pytest.approx([0.6, 0.8], abs=1e-6)
    for vector in [query, *documents]:
        assert sum(value * value for value in vector) == pytest.approx(1.0, abs=1e-6)


async def test_provider_rejects_wrong_dimension(tmp_path):
    tokenizer = FakeTokenizer({f"{PASSAGE_PREFIX}ayat": [1]})
    session = FakeSession({1: np.array([1.0, 0.0], dtype=np.float32)}, dimensions=2)
    provider = LocalOnnxEmbeddingProvider(
        "qalbu-e5-base-v1",
        tmp_path,
        dimensions=768,
        tokenizer=tokenizer,
        session=session,
    )

    with pytest.raises(ValueError):
        await provider.embed_documents(["ayat"])


def test_provider_reports_missing_artifact_files(tmp_path):
    with pytest.raises(RuntimeError) as missing_both:
        LocalOnnxEmbeddingProvider("qalbu-e5-base-v1", tmp_path, dimensions=768)
    assert "model.onnx" in str(missing_both.value)
    assert "tokenizer.json" in str(missing_both.value)

    (tmp_path / "tokenizer.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="model.onnx"):
        LocalOnnxEmbeddingProvider("qalbu-e5-base-v1", tmp_path, dimensions=768)


async def test_empty_document_batch_returns_empty_list(tmp_path):
    provider = LocalOnnxEmbeddingProvider(
        "qalbu-e5-base-v1",
        tmp_path,
        dimensions=2,
        tokenizer=FakeTokenizer({}),
        session=FakeSession({}, dimensions=2),
    )
    assert await provider.embed_documents([]) == []


def test_fingerprint_changes_with_model_dimension_and_content():
    current = local_embedding_fingerprint("qalbu-e5-base-v1", 768, "Terjemahan")
    assert current == local_embedding_fingerprint("qalbu-e5-base-v1", 768, "Terjemahan")
    assert current != local_embedding_fingerprint("qalbu-e5-base-v1", 768, "Berubah")
    assert current != local_embedding_fingerprint("another-model", 768, "Terjemahan")
    assert current != local_embedding_fingerprint("qalbu-e5-base-v1", 512, "Terjemahan")


async def test_health_reports_local_when_local_dir_enabled(monkeypatch):
    local = Settings(
        _env_file=None,
        opencode_api_key="test-key",
        local_embedding_dir="models/qalbu-e5-base-v1",
    )
    monkeypatch.setattr("app.api.routes.health.get_settings", lambda: local)

    assert (await health.health())["embeddings"] == "local"
