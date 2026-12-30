"""Average several fine-tuned E5 checkpoints into one model (weight soup).

Different seeds land in different basins; the elementwise mean of their weights
often ranks better than any single run. Needs the training environment:

    pip install -r requirements-train.txt
    python -m training.model_soup \
        --checkpoints training_artifacts/e5-seed1/best training_artifacts/e5-seed2/best \
        --output-dir training_artifacts/e5-soup \
        --dev-cases evaluation/retrieval_dev_cases.json

torch and sentence-transformers are imported inside functions so the averaging
helper stays testable in the normal unit-test environment.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DEFAULT_MODEL_NAME = "qalbu-e5-soup"
DEFAULT_DIGITS = 768


def average_state_dicts(state_dicts: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Elementwise mean of float tensors; non-float values copied from the first dict."""
    if not state_dicts:
        raise ValueError("average_state_dicts needs at least one state dict")
    keys = set(state_dicts[0])
    for index, state_dict in enumerate(state_dicts[1:], start=1):
        other = set(state_dict)
        if other != keys:
            raise ValueError(
                f"state dict {index} keys differ: missing={sorted(keys - other)} "
                f"extra={sorted(other - keys)}"
            )

    import torch

    averaged: dict[str, Any] = {}
    for key, first in state_dicts[0].items():
        if not (isinstance(first, torch.Tensor) and first.is_floating_point()):
            averaged[key] = first
            continue
        total = first.clone()
        for state_dict in state_dicts[1:]:
            total.add_(state_dict[key])
        averaged[key] = total / len(state_dicts)
    return averaged


def run(args: argparse.Namespace) -> dict[str, Any]:
    import torch
    from sentence_transformers import SentenceTransformer

    from training.train_e5 import evaluate_dev

    checkpoints = [Path(path) for path in args.checkpoints]
    device = "cuda" if torch.cuda.is_available() else "cpu"
    models = [SentenceTransformer(str(path), device=device) for path in checkpoints]

    soup = models[0]
    soup.load_state_dict(average_state_dicts([model.state_dict() for model in models]))
    soup.eval()

    dimensions = int(soup.get_sentence_embedding_dimension())
    metrics = evaluate_dev(soup, args.model_name, Path(args.dev_cases), dimensions)

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    soup.save(str(output_dir))

    config: dict[str, Any] = {
        "checkpoints": [str(path) for path in checkpoints],
        "model_name": args.model_name,
        "digits": DEFAULT_DIGITS,
        "dimensions": dimensions,
        "dev_cases": str(args.dev_cases),
        "output_dir": str(output_dir),
        "dev_metrics": metrics,
        "created": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "count": len(checkpoints),
    }
    (output_dir / "soup.json").write_text(
        json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return config


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--checkpoints",
        nargs="+",
        type=Path,
        required=True,
        help="Fine-tuned checkpoint dirs to average",
    )
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--dev-cases", type=Path, required=True)
    parser.add_argument("--model-name", default=DEFAULT_MODEL_NAME)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = run(args)
    print(f"dev metrics: {config['dev_metrics']}")
    print(f"saved: {config['output_dir']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
