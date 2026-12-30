"""Knowledge-distillation fine-tune of multilingual-e5-base on Qalbu triplets.

Training needs the separate training environment (``requirements-train.txt``):

    python -m training.train_distill \
        --triplets data/training/triplets_v2.jsonl \
        --margins data/training/margins_v2.jsonl \
        --dev-cases evaluation/retrieval_dev_cases.json \
        --output-dir training_artifacts/e5-distill

Loss: MSE between teacher and student margin (cos(q, pos) - cos(q, neg)) plus
``--mnrl-weight`` times an in-batch MultipleNegativesRankingLoss (scale 20)
over queries against all positives and negatives in the batch.

Torch and sentence-transformers are imported inside the training functions so
this module imports in the normal unit-test environment.
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import random
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from training.train_e5 import MAX_SEQ_LENGTH, _library_versions, evaluate_dev, read_jsonl

LOGGER = logging.getLogger(__name__)

DEFAULT_BASE_MODEL = "intfloat/multilingual-e5-base"
DEFAULT_MIN_MARGIN = 0.05
QUERY_PREFIX = "query: "
PASSAGE_PREFIX = "passage: "
MNRL_SCALE = 20.0
MAX_GRAD_NORM = 1.0
WEIGHT_DECAY = 0.01
LOSS_DESCRIPTION = (
    "F.mse_loss(student_margin, teacher_margin) + mnrl_weight * in-batch MNRL(scale=20); "
    "student_margin = cos(query, positive) - cos(query, negative); "
    "inputs carry E5 query:/passage: prefixes"
)

JoinKey = tuple[str, str, str]


def join_triplets_with_margins(
    triplets: Sequence[dict[str, Any]], margins: Sequence[dict[str, Any]]
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Join triplet rows with teacher margins on (raw_query, pos_id, neg_id)."""
    triplet_by_key: dict[JoinKey, dict[str, Any]] = {}
    triplet_duplicates = 0
    for row in triplets:
        key = _join_key(row)
        if key in triplet_by_key:
            triplet_duplicates += 1
            continue
        triplet_by_key[key] = row

    margin_by_key: dict[JoinKey, dict[str, Any]] = {}
    margin_duplicates = 0
    for row in margins:
        key = _join_key(row)
        if key in margin_by_key:
            margin_duplicates += 1
            continue
        margin_by_key[key] = row

    joined: list[dict[str, Any]] = []
    for key, triplet in triplet_by_key.items():
        margin_row = margin_by_key.get(key)
        if margin_row is None:
            continue
        joined.append(
            {
                **triplet,
                "teacher_cos_positive": float(margin_row["teacher_cos_positive"]),
                "teacher_cos_negative": float(margin_row["teacher_cos_negative"]),
                "margin": float(margin_row["margin"]),
            }
        )

    stats = {
        "triplet_rows": len(triplets),
        "margin_rows": len(margins),
        "triplet_duplicates": triplet_duplicates,
        "margin_duplicates": margin_duplicates,
        "triplets_without_margin": len(triplet_by_key) - len(joined),
        "margins_without_triplet": len(margin_by_key) - len(joined),
        "joined_rows": len(joined),
    }
    if not joined:
        raise RuntimeError(
            "No triplet rows matched the margins on (raw_query, positive_chunk_id, "
            f"negative_chunk_id): {stats}"
        )
    return joined, stats


def _join_key(row: dict[str, Any]) -> JoinKey:
    return (str(row["raw_query"]), str(row["positive_chunk_id"]), str(row["negative_chunk_id"]))


def filter_by_margin(
    rows: Sequence[dict[str, Any]], min_margin: float = DEFAULT_MIN_MARGIN
) -> tuple[list[dict[str, Any]], int]:
    """Keep rows whose teacher margin is strictly above ``min_margin``."""
    kept = [row for row in rows if float(row["margin"]) > min_margin]
    return kept, len(rows) - len(kept)


def is_better(metrics: dict[str, float], best: dict[str, float] | None) -> bool:
    if best is None:
        return True
    return (metrics["ceiling_mrr"], metrics["ceiling_recall_at_10"]) > (
        best["ceiling_mrr"],
        best["ceiling_recall_at_10"],
    )


def build_lr_lambda(total_steps: int, warmup_steps: int) -> Any:
    """Linear warmup over ``warmup_steps``, then cosine decay to 0."""
    decay_steps = max(1, total_steps - warmup_steps)

    def lr_lambda(step: int) -> float:
        if step < warmup_steps:
            return (step + 1) / warmup_steps
        progress = min(max((step - warmup_steps) / decay_steps, 0.0), 1.0)
        return 0.5 * (1.0 + math.cos(math.pi * progress))

    return lr_lambda


def build_config(
    args: argparse.Namespace,
    join_stats: dict[str, int],
    train_rows: int,
    dropped_rows: int,
    history: list[dict[str, Any]],
    best_epoch: int,
    best_metrics: dict[str, float],
) -> dict[str, Any]:
    config: dict[str, Any] = {
        key: str(value) if isinstance(value, Path) else value for key, value in vars(args).items()
    }
    config.update(
        {
            "join_stats": join_stats,
            "joined_rows": join_stats["joined_rows"],
            "dropped_rows": dropped_rows,
            "train_rows": train_rows,
            "max_seq_length": MAX_SEQ_LENGTH,
            "min_margin": float(args.min_margin),
            "weight_decay": WEIGHT_DECAY,
            "mnrl_scale": MNRL_SCALE,
            "max_grad_norm": MAX_GRAD_NORM,
            "loss": LOSS_DESCRIPTION,
            "best_epoch": best_epoch,
            "best_metrics": best_metrics,
            "history": history,
            "library_versions": _library_versions(),
        }
    )
    return config


def prefix_batch(batch: Sequence[dict[str, Any]]) -> tuple[list[str], list[str], list[str]]:
    """E5 was pretrained with query/passage prefixes; training must match inference."""
    return (
        [f"{QUERY_PREFIX}{row['processed_query']}" for row in batch],
        [f"{PASSAGE_PREFIX}{row['positive_text']}" for row in batch],
        [f"{PASSAGE_PREFIX}{row['negative_text']}" for row in batch],
    )


def embed_texts(model: Any, texts: list[str], device: Any) -> Any:
    import contextlib

    import torch
    import torch.nn.functional as functional

    features = model.tokenize(texts)
    features = {key: value.to(device) for key, value in features.items()}
    autocast = (
        torch.autocast("cuda", dtype=torch.float16)
        if torch.cuda.is_available()
        else contextlib.nullcontext()
    )
    with autocast:
        embeddings = model(features)["sentence_embedding"]
    return functional.normalize(embeddings.float(), p=2, dim=-1)


def distillation_loss(
    query_embs: Any,
    positive_embs: Any,
    negative_embs: Any,
    teacher_margins: Any,
    mnrl_weight: float,
    scale: float = MNRL_SCALE,
) -> tuple[Any, Any, Any]:
    """Return (total, mse, mnrl) for one batch of normalized embeddings."""
    import torch
    import torch.nn.functional as functional

    student_margins = (query_embs * positive_embs).sum(dim=-1) - (
        query_embs * negative_embs
    ).sum(dim=-1)
    loss_mse = functional.mse_loss(student_margins, teacher_margins)
    candidates = torch.cat([positive_embs, negative_embs], dim=0)
    logits = query_embs @ candidates.T * scale
    targets = torch.arange(query_embs.size(0), device=query_embs.device)
    loss_mnrl = functional.cross_entropy(logits, targets)
    return loss_mse + mnrl_weight * loss_mnrl, loss_mse, loss_mnrl


def train(args: argparse.Namespace) -> dict[str, Any]:
    import torch
    from sentence_transformers import SentenceTransformer

    random.seed(args.seed)
    torch.manual_seed(args.seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(args.seed)

    triplets = read_jsonl(Path(args.triplets))
    margins = read_jsonl(Path(args.margins))
    joined, join_stats = join_triplets_with_margins(triplets, margins)
    rows, dropped = filter_by_margin(joined, args.min_margin)
    message = (
        f"join: {join_stats}; dropped margin <= {args.min_margin}: {dropped}; "
        f"training rows: {len(rows)}"
    )
    LOGGER.info(message)
    print(message)
    if not rows:
        raise RuntimeError(f"No training rows left after margin filter (> {args.min_margin})")

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = SentenceTransformer(args.base_model, device=str(device))
    model.max_seq_length = MAX_SEQ_LENGTH
    model.to(device)
    dimensions = int(model.get_sentence_embedding_dimension())

    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=WEIGHT_DECAY)
    steps_per_epoch = math.ceil(len(rows) / args.batch_size)
    total_steps = args.epochs * steps_per_epoch
    warmup_steps = int(total_steps * args.warmup_ratio)
    scheduler = torch.optim.lr_scheduler.LambdaLR(
        optimizer, build_lr_lambda(total_steps, warmup_steps)
    )

    output_dir = Path(args.output_dir)
    best_dir = output_dir / "best"
    output_dir.mkdir(parents=True, exist_ok=True)

    shuffle = random.Random(args.seed)
    history: list[dict[str, Any]] = []
    best_metrics: dict[str, float] | None = None
    best_epoch = 0

    for epoch in range(1, args.epochs + 1):
        model.train()
        order = list(range(len(rows)))
        shuffle.shuffle(order)
        epoch_loss = 0.0
        steps = 0
        for start in range(0, len(order), args.batch_size):
            batch = [rows[index] for index in order[start : start + args.batch_size]]
            query_texts, positive_texts, negative_texts = prefix_batch(batch)
            queries = embed_texts(model, query_texts, device)
            positives = embed_texts(model, positive_texts, device)
            negatives = embed_texts(model, negative_texts, device)
            teacher_margins = torch.tensor(
                [float(row["margin"]) for row in batch], dtype=queries.dtype, device=device
            )
            loss, _, _ = distillation_loss(
                queries, positives, negatives, teacher_margins, args.mnrl_weight
            )
            optimizer.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), MAX_GRAD_NORM)
            optimizer.step()
            scheduler.step()
            epoch_loss += float(loss.item())
            steps += 1

        model.eval()
        metrics = evaluate_dev(model, args.base_model, Path(args.dev_cases), dimensions)
        mean_loss = epoch_loss / max(1, steps)
        history.append({"epoch": epoch, "loss": mean_loss, **metrics})
        print(f"epoch {epoch}: loss={mean_loss:.4f} {metrics}")
        if is_better(metrics, best_metrics):
            best_metrics = metrics
            best_epoch = epoch
            model.save(str(best_dir))

    if best_metrics is None:
        raise RuntimeError("Training produced no epochs; check --epochs")

    config = build_config(args, join_stats, len(rows), dropped, history, best_epoch, best_metrics)
    (output_dir / "training_config.json").write_text(
        json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return config


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--triplets", type=Path, required=True)
    parser.add_argument("--margins", type=Path, required=True)
    parser.add_argument("--dev-cases", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--base-model", default=DEFAULT_BASE_MODEL)
    parser.add_argument("--epochs", type=int, default=5)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--lr", type=float, default=1.5e-5)
    parser.add_argument("--warmup-ratio", type=float, default=0.1)
    parser.add_argument("--mnrl-weight", type=float, default=0.5)
    parser.add_argument("--min-margin", type=float, default=DEFAULT_MIN_MARGIN)
    parser.add_argument("--seed", type=int, default=42)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = train(args)
    print(f"best epoch: {config['best_epoch']} metrics={config['best_metrics']}")
    print(f"checkpoint: {Path(args.output_dir) / 'best'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
