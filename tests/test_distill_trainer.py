import sys
from pathlib import Path
from typing import Any

import pytest


def _triplet(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "raw_query": "aku cemas",
        "processed_query": "Aku merasa cemas",
        "positive_chunk_id": "chunk-pos",
        "positive_text": "ayat tentang ketenangan",
        "negative_chunk_id": "chunk-neg",
        "negative_text": "ayat tentang azab",
        "target_parent_id": "parent-1",
        "negative_parent_id": "parent-2",
        "source_chunk_type": "translation",
        "split": "train",
    }
    row.update(overrides)
    return row


def _margin(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "raw_query": "aku cemas",
        "processed_query": "Aku merasa cemas",
        "positive_chunk_id": "chunk-pos",
        "negative_chunk_id": "chunk-neg",
        "teacher_cos_positive": 0.8,
        "teacher_cos_negative": 0.5,
        "margin": 0.3,
    }
    row.update(overrides)
    return row


def test_join_keeps_only_matching_keys_and_reports_counts():
    from training.train_distill import join_triplets_with_margins

    triplets = [
        _triplet(),
        _triplet(positive_chunk_id="chunk-other"),
        _triplet(negative_chunk_id="chunk-neg-2"),
    ]
    margins = [
        _margin(teacher_cos_positive=0.7, teacher_cos_negative=0.4, margin=0.3),
        _margin(positive_chunk_id="chunk-unmatched"),
    ]

    joined, stats = join_triplets_with_margins(triplets, margins)

    assert len(joined) == 1
    assert joined[0]["positive_chunk_id"] == "chunk-pos"
    assert joined[0]["processed_query"] == "Aku merasa cemas"
    assert joined[0]["positive_text"] == "ayat tentang ketenangan"
    assert joined[0]["teacher_cos_positive"] == pytest.approx(0.7)
    assert joined[0]["teacher_cos_negative"] == pytest.approx(0.4)
    assert joined[0]["margin"] == pytest.approx(0.3)
    assert stats == {
        "triplet_rows": 3,
        "margin_rows": 2,
        "triplet_duplicates": 0,
        "margin_duplicates": 0,
        "triplets_without_margin": 2,
        "margins_without_triplet": 1,
        "joined_rows": 1,
    }


def test_join_drops_duplicate_keys_keeping_first():
    from training.train_distill import join_triplets_with_margins

    joined, stats = join_triplets_with_margins(
        [_triplet(), _triplet(positive_text="teks lain")],
        [_margin(margin=0.4), _margin(margin=0.9)],
    )

    assert len(joined) == 1
    assert joined[0]["margin"] == pytest.approx(0.4)
    assert joined[0]["positive_text"] == "ayat tentang ketenangan"
    assert stats["triplet_duplicates"] == 1
    assert stats["margin_duplicates"] == 1


def test_join_raises_when_nothing_matches():
    from training.train_distill import join_triplets_with_margins

    with pytest.raises(RuntimeError, match="No triplet rows matched"):
        join_triplets_with_margins([_triplet()], [_margin(positive_chunk_id="chunk-unmatched")])


def test_filter_by_margin_drops_non_positive_margin_at_threshold():
    from training.train_distill import filter_by_margin

    rows = [
        _margin(margin=0.2),
        _margin(margin=-0.1),
        _margin(margin=0.04),
        _margin(margin=0.05),
        _margin(margin=0.06),
    ]

    kept, dropped = filter_by_margin(rows)

    assert [row["margin"] for row in kept] == [0.2, 0.06]
    assert dropped == 3


def _metrics(mrr: float, recall: float) -> dict[str, float]:
    return {"ceiling_mrr": mrr, "ceiling_recall_at_10": recall}


def test_is_better_ranks_mrr_first_then_recall():
    from training.train_distill import is_better

    assert is_better(_metrics(0.4, 0.5), None) is True
    assert is_better(_metrics(0.45, 0.4), _metrics(0.4, 0.9)) is True
    assert is_better(_metrics(0.4, 0.6), _metrics(0.4, 0.5)) is True
    assert is_better(_metrics(0.4, 0.5), _metrics(0.4, 0.5)) is False
    assert is_better(_metrics(0.3, 0.9), _metrics(0.4, 0.1)) is False


def test_lr_lambda_warms_up_then_decays_to_zero():
    from training.train_distill import build_lr_lambda

    schedule = build_lr_lambda(total_steps=20, warmup_steps=4)

    assert schedule(0) == pytest.approx(0.25)
    assert schedule(3) == pytest.approx(1.0)
    assert schedule(4) == pytest.approx(1.0)
    assert 0.0 < schedule(12) < 1.0
    assert schedule(20) == pytest.approx(0.0)


def test_build_config_records_args_and_training_summary():
    from training.train_distill import build_config, build_parser

    args = build_parser().parse_args(
        [
            "--triplets", "t.jsonl",
            "--margins", "m.jsonl",
            "--dev-cases", "d.json",
            "--output-dir", "o",
        ]
    )
    stats = {"joined_rows": 10}
    history = [{"epoch": 1, "loss": 0.2, **_metrics(0.3, 0.4)}]

    config = build_config(args, stats, train_rows=8, dropped_rows=2, history=history,
                          best_epoch=1, best_metrics=_metrics(0.3, 0.4))

    assert config["triplets"] == "t.jsonl"
    assert config["margins"] == "m.jsonl"
    assert config["dev_cases"] == "d.json"
    assert config["output_dir"] == "o"
    assert config["epochs"] == 5
    assert config["batch_size"] == 16
    assert config["lr"] == pytest.approx(1.5e-5)
    assert config["mnrl_weight"] == pytest.approx(0.5)
    assert config["seed"] == 42
    assert config["joined_rows"] == 10
    assert config["dropped_rows"] == 2
    assert config["train_rows"] == 8
    assert config["max_seq_length"] == 512
    assert config["best_epoch"] == 1
    assert config["best_metrics"] == _metrics(0.3, 0.4)
    assert config["history"] == history
    assert set(config["library_versions"]) == {"torch", "sentence-transformers", "transformers"}
    assert "mse_loss" in config["loss"] and "MNRL" in config["loss"]


def test_parser_defaults_and_overrides():
    from training.train_distill import build_parser

    parser = build_parser()
    required = ["--triplets", "a", "--margins", "b", "--dev-cases", "c", "--output-dir", "d"]
    args = parser.parse_args(required)
    assert args.triplets == Path("a")
    assert args.margins == Path("b")
    assert args.dev_cases == Path("c")
    assert args.output_dir == Path("d")
    assert args.base_model == "intfloat/multilingual-e5-base"
    assert args.epochs == 5
    assert args.batch_size == 16
    assert args.lr == pytest.approx(1.5e-5)
    assert args.warmup_ratio == pytest.approx(0.1)
    assert args.mnrl_weight == pytest.approx(0.5)
    assert args.seed == 42
    assert not hasattr(args, "amp")

    overridden = parser.parse_args(
        [*required, "--epochs", "2", "--batch-size", "8", "--lr", "1e-5",
         "--warmup-ratio", "0.2", "--mnrl-weight", "1.0", "--seed", "7"]
    )
    assert (overridden.epochs, overridden.batch_size, overridden.seed) == (2, 8, 7)
    assert overridden.lr == pytest.approx(1e-5)
    assert overridden.warmup_ratio == pytest.approx(0.2)
    assert overridden.mnrl_weight == pytest.approx(1.0)

    with pytest.raises(SystemExit):
        parser.parse_args(["--triplets", "a"])


def test_prefix_batch_matches_e5_convention():
    from training.train_distill import prefix_batch

    batch = [
        {"processed_query": "aku cemas", "positive_text": "pos", "negative_text": "neg"},
    ]
    queries, positives, negatives = prefix_batch(batch)
    assert queries == ["query: aku cemas"]
    assert positives == ["passage: pos"]
    assert negatives == ["passage: neg"]


def test_import_does_not_load_torch_or_sentence_transformers():
    import training.train_distill

    assert training.train_distill is not None
    assert "torch" not in sys.modules
    assert "sentence_transformers" not in sys.modules
