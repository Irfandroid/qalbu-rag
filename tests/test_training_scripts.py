import asyncio
import sys
import tempfile
import types
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from app.rag.query_processing import enrich_query


def _triplet_row(**overrides: Any) -> dict[str, Any]:
    raw_query = "Aku merasa hampa dan kehilangan arah"
    row: dict[str, Any] = {
        "raw_query": raw_query,
        "processed_query": enrich_query(raw_query)[0],
        "positive_chunk_id": "chunk-pos",
        "positive_text": "Terjemahan ayat tentang pertolongan Allah.",
        "target_parent_id": "parent-1",
        "source_chunk_type": "translation",
        "split": "train",
        "negative_chunk_id": "chunk-neg",
        "negative_text": "Terjemahan ayat tentang hukuman.",
        "negative_parent_id": "parent-2",
    }
    row.update(overrides)
    return row


def _stub_validate_triplet(row: dict[str, Any]) -> None:
    required = {
        "raw_query",
        "processed_query",
        "positive_chunk_id",
        "positive_text",
        "target_parent_id",
        "source_chunk_type",
        "split",
        "negative_chunk_id",
        "negative_text",
        "negative_parent_id",
    }
    missing = sorted(required - set(row))
    if missing:
        raise ValueError(f"Training row is missing required fields: {', '.join(missing)}")
    if row["processed_query"] != enrich_query(row["raw_query"])[0]:
        raise ValueError("processed_query must equal enrich_query(raw_query)[0]")
    if row["negative_chunk_id"] == row["positive_chunk_id"]:
        raise ValueError("negative_chunk_id must differ from positive_chunk_id")
    if row["negative_parent_id"] == row["target_parent_id"]:
        raise ValueError("negative_parent_id must differ from target_parent_id")


@pytest.fixture
def training_data(monkeypatch):
    try:
        import training.data

        return training.data
    except ModuleNotFoundError:
        stub = types.ModuleType("training.data")
        stub.validate_triplet = _stub_validate_triplet
        monkeypatch.setitem(sys.modules, "training.data", stub)
        return stub


class FakeSTModel:
    def __init__(self) -> None:
        self.calls: list[tuple[list[str], dict[str, Any]]] = []

    def encode(self, texts: list[str], **kwargs: Any) -> np.ndarray:
        self.calls.append((list(texts), kwargs))
        return np.array([[3.0, 4.0] for _ in texts], dtype=np.float32)


async def test_st_provider_uses_prefixes_and_normalizes():
    from training.st_provider import SentenceTransformerEmbeddingProvider

    model = FakeSTModel()
    provider = SentenceTransformerEmbeddingProvider(model, "qalbu-e5-test", dimensions=2)

    query_vector = await provider.embed_query("aku cemas")
    document_vectors = await provider.embed_documents(["ayat satu", "ayat dua"])

    assert provider.name == "st"
    assert provider.manifest_version == "qalbu-e5-st-v1"
    assert model.calls[0][0] == ["query: aku cemas"]
    assert model.calls[0][1]["normalize_embeddings"] is True
    assert model.calls[1][0] == ["passage: ayat satu", "passage: ayat dua"]
    assert model.calls[1][1]["normalize_embeddings"] is True
    assert query_vector == [3.0, 4.0]
    assert isinstance(query_vector, list)
    assert all(isinstance(value, float) for value in query_vector)
    assert isinstance(document_vectors, list) and len(document_vectors) == 2
    assert all(isinstance(row, list) for row in document_vectors)
    assert all(isinstance(value, float) for row in document_vectors for value in row)
    assert await provider.embed_documents([]) == []
    assert len(model.calls) == 2


def test_st_provider_rejects_wrong_dimensions():
    from training.st_provider import SentenceTransformerEmbeddingProvider

    provider = SentenceTransformerEmbeddingProvider(
        FakeSTModel(), "qalbu-e5-test", dimensions=768
    )
    with pytest.raises(ValueError):
        asyncio.run(provider.embed_query("aku cemas"))


def test_build_input_examples_single_row_is_query_positive_negative():
    from training.train_e5 import build_input_examples

    row = _triplet_row()

    assert build_input_examples([row])[0].texts == [
        row["processed_query"],
        row["positive_text"],
        row["negative_text"],
    ]


def test_build_input_examples_groups_negatives_per_anchor():
    from training.train_e5 import build_input_examples

    base = _triplet_row()
    rows = [
        base,
        _triplet_row(
            negative_chunk_id="chunk-neg-2",
            negative_text="negatif kedua",
            negative_parent_id="parent-3",
        ),
        _triplet_row(
            negative_chunk_id="chunk-neg-3",
            negative_text="negatif kedua",
            negative_parent_id="parent-4",
        ),
        _triplet_row(
            positive_chunk_id="chunk-pos-2",
            positive_text="positif lain",
            negative_chunk_id="chunk-neg-4",
            negative_text="negatif lain",
            negative_parent_id="parent-5",
        ),
        _triplet_row(
            negative_chunk_id="chunk-neg-5",
            negative_text=base["negative_text"],
            negative_parent_id="parent-6",
        ),
    ]

    examples = build_input_examples(rows)

    assert [example.texts for example in examples] == [
        [
            base["processed_query"],
            base["positive_text"],
            base["negative_text"],
            "negatif kedua",
        ],
        [base["processed_query"], "positif lain", "negatif lain"],
    ]


def test_validate_training_rows_rejects_bad_triplet(training_data):
    from training.train_e5 import validate_training_rows

    validate_training_rows([_triplet_row()])
    with pytest.raises(ValueError):
        validate_training_rows([_triplet_row(negative_parent_id="parent-1")])
    with pytest.raises(ValueError):
        validate_training_rows([_triplet_row()] * 1 + [{"raw_query": "kurang lengkap"}])


def test_export_validates_artifact_files():
    from training.export_onnx import validate_onnx_artifact

    with tempfile.TemporaryDirectory(prefix="qalbu-test-") as directory:
        artifact_dir = Path(directory)
        with pytest.raises(RuntimeError, match="model.onnx"):
            validate_onnx_artifact(artifact_dir)
        (artifact_dir / "model.onnx").write_bytes(b"fake-onnx")
        with pytest.raises(RuntimeError, match="tokenizer.json"):
            validate_onnx_artifact(artifact_dir)
        (artifact_dir / "tokenizer.json").write_text("{}", encoding="utf-8")
        assert validate_onnx_artifact(artifact_dir) == artifact_dir


def test_evaluate_dev_refreshes_embedding_cache(monkeypatch):
    import evaluation.retrieval_eval as retrieval_eval
    import training.train_e5 as train_e5

    captured: dict[str, Any] = {}

    async def fake_evaluate(**kwargs: Any) -> dict[str, Any]:
        captured.update(kwargs)
        return {
            "summary": {
                "ceiling": {"recall_at_10": 0.1, "mrr": 0.2},
                "retrieval": {"recall_at_4": 0.3, "empty_rate": 0.0},
            }
        }

    monkeypatch.setattr(retrieval_eval, "evaluate", fake_evaluate)
    metrics = train_e5.evaluate_dev(object(), "model-name", Path("dev.json"), 768)

    assert captured["refresh"] is True
    assert captured["thresholds"] == (0.0,)
    assert metrics == {
        "ceiling_recall_at_10": 0.1,
        "ceiling_mrr": 0.2,
        "retrieval_recall_at_4": 0.3,
        "retrieval_empty_rate": 0.0,
    }


def test_parser_accepts_amp_flag_default_false():
    from training.train_e5 import build_parser

    base = ["--train-file", "x", "--dev-cases", "y", "--output-dir", "z"]
    assert build_parser().parse_args(base).amp is False
    args = build_parser().parse_args([*base, "--amp", "--threads", "4"])
    assert args.amp is True
    assert args.threads == 4


def test_format_input_texts_adds_e5_prefixes():
    from training.train_e5 import format_input_texts

    assert format_input_texts(["aku cemas", "ayat pos", "ayat neg"]) == [
        "query: aku cemas",
        "passage: ayat pos",
        "passage: ayat neg",
    ]
    assert format_input_texts(["aku cemas", "ayat pos", "ayat neg", "ayat neg 2"]) == [
        "query: aku cemas",
        "passage: ayat pos",
        "passage: ayat neg",
        "passage: ayat neg 2",
    ]
    with pytest.raises(ValueError):
        format_input_texts(["only", "two"])


def test_training_modules_import_without_training_dependencies():
    import training.export_onnx
    import training.st_provider
    import training.train_e5

    assert training.export_onnx is not None
    assert training.st_provider is not None
    assert training.train_e5 is not None
    assert "torch" not in sys.modules
    assert "sentence_transformers" not in sys.modules
