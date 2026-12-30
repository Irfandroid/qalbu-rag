"""Fine-tune multilingual-e5-base on Qalbu query/positive/negative triplets.

Training needs the separate training environment (``requirements-train.txt``):

    pip install -r requirements-train.txt
    python -m training.train_e5 \
        --train-file data/training/triplets.jsonl \
        --dev-cases evaluation/retrieval_dev_cases.json \
        --output-dir training_artifacts/e5-finetuned --epochs 3

Use a GPU host with >=16 GB VRAM (T4/L4). On 16 GB keep ``--batch-size 16``;
on a larger GPU use ``--batch-size 32``. sentence-transformers 3.4.1 has no
gradient accumulation flag, so the effective batch equals ``--batch-size``.

Helpers in this module are importable without torch/sentence-transformers so
data-shape tests run in the normal unit-test environment.
"""

from __future__ import annotations

import argparse
import asyncio
import inspect
import json
import random
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import Any

from training.st_provider import SentenceTransformerEmbeddingProvider

MAX_SEQ_LENGTH = 512
DEFAULT_BASE_MODEL = "intfloat/multilingual-e5-base"
QUERY_PREFIX = "query: "
PASSAGE_PREFIX = "passage: "


@dataclass
class TrainingExample:
    texts: list[str]


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def build_input_examples(rows: Sequence[dict[str, Any]]) -> list[TrainingExample]:
    examples: dict[tuple[str, str], TrainingExample] = {}
    for row in rows:
        query = str(row["processed_query"])
        key = (query, str(row["positive_chunk_id"]))
        negative = str(row["negative_text"])
        example = examples.get(key)
        if example is None:
            example = TrainingExample(texts=[query, str(row["positive_text"])])
            examples[key] = example
        if negative not in example.texts:
            example.texts.append(negative)
    return list(examples.values())


def format_input_texts(texts: Sequence[str]) -> list[str]:
    """E5 was pretrained with query/passage prefixes; training must match inference."""
    if len(texts) < 3:
        raise ValueError("Training examples must be (query, positive, negative...)")
    return [
        f"{QUERY_PREFIX}{texts[0]}",
        *(f"{PASSAGE_PREFIX}{text}" for text in texts[1:]),
    ]


def validate_training_rows(rows: Sequence[dict[str, Any]]) -> None:
    from training.data import validate_triplet

    for row in rows:
        validate_triplet(dict(row))


def evaluate_dev(
    model: Any,
    model_name: str,
    dev_cases: Path,
    dimensions: int,
) -> dict[str, float]:
    from evaluation.retrieval_eval import evaluate

    provider = SentenceTransformerEmbeddingProvider(model, model_name, dimensions)
    # refresh=True: cached vectors came from earlier weights, so each epoch must re-embed.
    result = evaluate(
        refresh=True, cases_path=Path(dev_cases), provider=provider, thresholds=(0.0,)
    )
    if inspect.isawaitable(result):
        result = asyncio.run(result)
    summary = result["summary"]
    return {
        "ceiling_recall_at_10": float(summary["ceiling"]["recall_at_10"]),
        "ceiling_mrr": float(summary["ceiling"]["mrr"]),
        "retrieval_recall_at_4": float(summary["retrieval"]["recall_at_4"]),
        "retrieval_empty_rate": float(summary["retrieval"]["empty_rate"]),
    }


def _library_versions() -> dict[str, str | None]:
    versions: dict[str, str | None] = {}
    for package in ("torch", "sentence-transformers", "transformers"):
        try:
            versions[package] = metadata.version(package)
        except metadata.PackageNotFoundError:
            versions[package] = None
    return versions


def _git_commit() -> str | None:
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            check=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return completed.stdout.strip() or None


def train(args: argparse.Namespace) -> dict[str, Any]:
    import torch
    from sentence_transformers import InputExample, SentenceTransformer, losses
    from torch.utils.data import DataLoader

    random.seed(args.seed)
    torch.manual_seed(args.seed)
    torch.set_num_threads(args.threads)

    rows = read_jsonl(Path(args.train_file))
    if not rows:
        raise RuntimeError(f"No training rows found in {args.train_file}")
    validate_training_rows(rows)
    examples = build_input_examples(rows)
    train_examples = [
        InputExample(texts=format_input_texts(example.texts)) for example in examples
    ]
    dataloader = DataLoader(train_examples, shuffle=True, batch_size=args.batch_size)

    model = SentenceTransformer(args.base_model)
    model.max_seq_length = MAX_SEQ_LENGTH
    dimensions = int(model.get_sentence_embedding_dimension())
    train_loss = losses.MultipleNegativesRankingLoss(model)
    warmup_steps = int(len(dataloader) * args.warmup_ratio)

    output_dir = Path(args.output_dir)
    best_dir = output_dir / "best"
    output_dir.mkdir(parents=True, exist_ok=True)

    best_score: tuple[float, float] | None = None
    best_epoch = 0
    best_metrics: dict[str, float] = {}
    history: list[dict[str, Any]] = []

    for epoch in range(1, args.epochs + 1):
        model.fit(
            train_objectives=[(dataloader, train_loss)],
            epochs=1,
            warmup_steps=warmup_steps,
            optimizer_params={"lr": args.lr},
            weight_decay=args.weight_decay,
            show_progress_bar=True,
            use_amp=args.amp,
        )
        metrics = evaluate_dev(model, args.base_model, Path(args.dev_cases), dimensions)
        history.append({"epoch": epoch, **metrics})
        # MRR first: run 2 picked an epoch with top recall@10 but collapsed MRR.
        score = (metrics["ceiling_mrr"], metrics["ceiling_recall_at_10"])
        print(f"epoch {epoch}: {metrics}")
        if best_score is None or score > best_score:
            best_score = score
            best_epoch = epoch
            best_metrics = metrics
            model.save(str(best_dir))

    if best_score is None:
        raise RuntimeError("Training produced no epochs; check --epochs")

    config: dict[str, Any] = {
        "base_model": args.base_model,
        "train_file": str(args.train_file),
        "dev_cases": str(args.dev_cases),
        "output_dir": str(output_dir),
        "best_checkpoint": str(best_dir),
        "epochs": args.epochs,
        "batch_size": args.batch_size,
        "effective_batch_size": args.batch_size,
        "gradient_accumulation": False,
        "learning_rate": args.lr,
        "warmup_ratio": args.warmup_ratio,
        "warmup_steps_per_epoch": warmup_steps,
        "weight_decay": args.weight_decay,
        "seed": args.seed,
        "threads": args.threads,
        "amp": args.amp,
        "max_seq_length": MAX_SEQ_LENGTH,
        "dimensions": dimensions,
        "loss": "MultipleNegativesRankingLoss",
        "train_rows": len(rows),
        "best_epoch": best_epoch,
        "best_metrics": best_metrics,
        "history": history,
        "library_versions": _library_versions(),
        "git_commit": _git_commit(),
    }
    (output_dir / "training_config.json").write_text(
        json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return config


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train-file", type=Path, required=True)
    parser.add_argument("--dev-cases", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--base-model", default=DEFAULT_BASE_MODEL)
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--lr", type=float, default=1.5e-5)
    parser.add_argument("--warmup-ratio", type=float, default=0.1)
    parser.add_argument("--weight-decay", type=float, default=0.01)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--amp", action="store_true", default=False)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = train(args)
    print(f"best epoch: {config['best_epoch']} metrics={config['best_metrics']}")
    print(f"checkpoint: {config['best_checkpoint']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
