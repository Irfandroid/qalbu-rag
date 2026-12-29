"""Build a clean Hugging Face Docker Space tree from the qalbu-rag checkout.

The output contains only runtime files and the Space README and Dockerfile.
Secrets, local caches, docs, tests, evaluation data, raw scrape files and
generated artifacts are excluded.
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = ROOT / "dist" / "huggingface-space"

INCLUDE_DIRS = (
    "app",
    "certs",
    "frontend",
    "data/manifests",
)
INCLUDE_FILES = (
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
)
IGNORE = shutil.ignore_patterns(
    "__pycache__",
    "*.pyc",
    "*.pyo",
    ".DS_Store",
    "Thumbs.db",
)


def prepare(output: Path) -> dict[str, int]:
    output = output.resolve()
    if output == ROOT or ROOT not in output.parents:
        raise ValueError(f"Refusing output outside repository: {output}")

    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)

    copied_files = 0
    copied_bytes = 0

    for relative in INCLUDE_DIRS:
        source = ROOT / relative
        if not source.exists():
            continue
        target = output / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, target, ignore=IGNORE, dirs_exist_ok=True)
        for path in target.rglob("*"):
            if path.is_file():
                copied_files += 1
                copied_bytes += path.stat().st_size

    for relative in INCLUDE_FILES:
        source = ROOT / relative
        if not source.exists():
            continue
        target = output / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        copied_files += 1
        copied_bytes += target.stat().st_size

    shutil.copy2(
        ROOT / "deploy/huggingface/space-README.md",
        output / "README.md",
    )
    shutil.copy2(
        ROOT / "deploy/huggingface/Dockerfile",
        output / "Dockerfile",
    )
    shutil.copy2(
        ROOT / "deploy/huggingface/requirements.txt",
        output / "requirements.txt",
    )
    dockerignore = ROOT / ".dockerignore"
    if dockerignore.exists():
        shutil.copy2(dockerignore, output / ".dockerignore")

    return {
        "files": copied_files + 4,
        "bytes": copied_bytes
        + (output / "README.md").stat().st_size
        + (output / "Dockerfile").stat().st_size
        + (output / "requirements.txt").stat().st_size,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Staging directory outside the repository or inside ignored dist/",
    )
    args = parser.parse_args()
    result = prepare(args.output)
    print(f"Space tree ready: {args.output}")
    print(f"Files: {result['files']} ({result['bytes']} bytes)")


if __name__ == "__main__":
    main()
