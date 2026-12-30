"""Export an E5 encoder checkpoint to ONNX for ``LocalOnnxEmbeddingProvider``.

Requires the training environment (``requirements-train.txt``). Run on a host
with enough RAM/disk to load the fp32 encoder (~1.1 GB ONNX output).

    python -m training.export_onnx \
        --model-dir training_artifacts/e5-finetuned/best \
        --output-dir models/qalbu-e5-base-v1

Baseline E5 without fine-tuning:

    python -m training.export_onnx \
        --model-dir intfloat/multilingual-e5-base --base-only \
        --output-dir models/qalbu-e5-base-baseline
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import tempfile
from collections.abc import Sequence
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import Any

REQUIRED_ARTIFACT_FILES = ("model.onnx", "tokenizer.json")
DEFAULT_BASE_MODEL = "intfloat/multilingual-e5-base"
DEFAULT_OUTPUT_DIR = "models/qalbu-e5-base-v1"
DIMENSIONS = 768
MAX_LENGTH = 512


def validate_onnx_artifact(directory: str | Path) -> Path:
    path = Path(directory)
    missing = [name for name in REQUIRED_ARTIFACT_FILES if not (path / name).is_file()]
    if missing:
        raise RuntimeError(
            f"ONNX artifact directory {path} is missing required files: {', '.join(missing)}"
        )
    return path


def sha256_file(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as handle:
        while block := handle.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def _prepare_encoder(model_dir: str, workdir: Path, *, base_only: bool) -> tuple[str, Any]:
    """Return an HF-format model path (local dir or hub id) and its tokenizer."""
    source = Path(model_dir)
    if not base_only and (source / "modules.json").is_file():
        from sentence_transformers import SentenceTransformer

        model = SentenceTransformer(model_dir, device="cpu")
        encoder = model[0].auto_model
        tokenizer = model.tokenizer
        encoder_dir = workdir / "encoder"
        encoder.save_pretrained(encoder_dir)
        tokenizer.save_pretrained(encoder_dir)
        return str(encoder_dir), tokenizer
    from transformers import AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(model_dir)
    return model_dir, tokenizer


def verify_onnx_artifact(
    directory: Path,
    model_name: str,
    dimensions: int = DIMENSIONS,
) -> list[float]:
    from app.providers.embeddings.local import LocalOnnxEmbeddingProvider

    provider = LocalOnnxEmbeddingProvider(
        model_name=model_name,
        model_dir=directory,
        dimensions=dimensions,
        max_length=MAX_LENGTH,
    )

    async def _embed() -> list[float]:
        vectors = await provider.embed_documents(["verifikasi artefak onnx qalbu"])
        return vectors[0]

    vector = asyncio.run(_embed())
    if len(vector) != dimensions:
        raise RuntimeError(
            f"Exported ONNX model returned {len(vector)} dimensions, expected {dimensions}"
        )
    return vector


def export_onnx_artifact(
    model_dir: str,
    output_dir: str | Path,
    *,
    base_only: bool = False,
    base_model: str = DEFAULT_BASE_MODEL,
    model_name: str | None = None,
    verify: bool = True,
) -> dict[str, Any]:
    from optimum.exporters.onnx import main_export

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    resolved_name = model_name or out.name
    resolved_base = model_dir if base_only else base_model

    with tempfile.TemporaryDirectory(prefix="qalbu-onnx-") as tmp:
        workdir = Path(tmp)
        encoder_path, tokenizer = _prepare_encoder(model_dir, workdir, base_only=base_only)
        export_dir = workdir / "export"
        main_export(
            model_name_or_path=encoder_path,
            output=str(export_dir),
            task="feature-extraction",
            framework="pt",
            opset=17,
            no_post_process=True,
        )
        onnx_files = sorted(export_dir.rglob("*.onnx"))
        if not onnx_files:
            raise RuntimeError(f"ONNX export produced no .onnx file in {export_dir}")
        preferred = export_dir / "model.onnx"
        exported = preferred if preferred.is_file() else onnx_files[0]
        target = out / "model.onnx"
        shutil.copy2(exported, target)
        external_data = exported.with_name(exported.name + "_data")
        if external_data.is_file():
            shutil.copy2(external_data, out / (target.name + "_data"))
        tokenizer.save_pretrained(str(out))

    validate_onnx_artifact(out)
    if verify:
        verify_onnx_artifact(out, resolved_name)

    artifact: dict[str, Any] = {
        "model_name": resolved_name,
        "base_model": resolved_base,
        "dimensions": DIMENSIONS,
        "max_length": MAX_LENGTH,
        "files": sorted(path.name for path in out.iterdir() if path.is_file()),
        "model_sha256": sha256_file(out / "model.onnx"),
        "exported_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
    }
    (out / "artifact.json").write_text(
        json.dumps(artifact, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return artifact


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model-dir",
        required=True,
        help="SentenceTransformers checkpoint dir, HF encoder dir, or HF model id",
    )
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)
    parser.add_argument(
        "--base-only",
        action="store_true",
        help="Export base E5 for baseline comparison (no fine-tuned config)",
    )
    parser.add_argument("--base-model", default=DEFAULT_BASE_MODEL)
    parser.add_argument("--model-name", default=None)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    artifact = export_onnx_artifact(
        args.model_dir,
        args.output_dir,
        base_only=args.base_only,
        base_model=args.base_model,
        model_name=args.model_name,
    )
    print(f"artifact: {Path(args.output_dir) / 'artifact.json'}")
    print(f"model_sha256: {artifact['model_sha256']}")
    print(f"files: {artifact['files']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
