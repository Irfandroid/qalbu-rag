import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]


def _run_python(code: str) -> None:
    # torch cannot be unloaded from sys.modules (re-import dies in torch.overrides),
    # and other tests assert "torch" not in sys.modules, so torch work runs isolated.
    completed = subprocess.run(
        [sys.executable, "-c", textwrap.dedent(code)],
        capture_output=True,
        cwd=REPO_ROOT,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr


def test_average_state_dicts_means_float_tensors():
    _run_python(
        """
        import torch
        from training.model_soup import average_state_dicts

        first = {
            "weight": torch.tensor([[1.0, 3.0], [5.0, 7.0]]),
            "bias": torch.tensor([2.0, 4.0]),
        }
        second = {
            "weight": torch.tensor([[3.0, 1.0], [1.0, 3.0]]),
            "bias": torch.tensor([6.0, 0.0]),
        }
        averaged = average_state_dicts([first, second])

        assert torch.allclose(averaged["weight"], torch.tensor([[2.0, 2.0], [3.0, 5.0]]))
        assert torch.allclose(averaged["bias"], torch.tensor([4.0, 2.0]))
        assert averaged["weight"].dtype == first["weight"].dtype
        assert torch.allclose(first["weight"], torch.tensor([[1.0, 3.0], [5.0, 7.0]]))

        single = average_state_dicts([first])
        assert torch.allclose(single["weight"], first["weight"])
        """
    )


def test_average_state_dicts_copies_non_float_from_first():
    _run_python(
        """
        import torch
        from training.model_soup import average_state_dicts

        first = {
            "weight": torch.tensor([1.0, 1.0]),
            "num_batches_tracked": torch.tensor(7, dtype=torch.long),
            "mask": torch.tensor([True, False]),
        }
        second = {
            "weight": torch.tensor([3.0, 3.0]),
            "num_batches_tracked": torch.tensor(99, dtype=torch.long),
            "mask": torch.tensor([False, True]),
        }
        averaged = average_state_dicts([first, second])

        assert torch.allclose(averaged["weight"], torch.tensor([2.0, 2.0]))
        assert averaged["num_batches_tracked"].item() == 7
        assert averaged["mask"].tolist() == [True, False]
        """
    )


def test_average_state_dicts_rejects_mismatched_keys():
    from training.model_soup import average_state_dicts

    with pytest.raises(ValueError, match="keys differ"):
        average_state_dicts([{"weight": 1, "bias": 2}, {"weight": 1, "scale": 2}])


def test_average_state_dicts_rejects_empty_input():
    from training.model_soup import average_state_dicts

    with pytest.raises(ValueError):
        average_state_dicts([])


def test_parser_checkpoints_nargs_required_and_defaults():
    from training.model_soup import build_parser

    parser = build_parser()
    args = parser.parse_args(
        [
            "--checkpoints",
            "ckpt-a",
            "ckpt-b",
            "ckpt-c",
            "--output-dir",
            "out",
            "--dev-cases",
            "dev.json",
        ]
    )
    assert args.checkpoints == [Path("ckpt-a"), Path("ckpt-b"), Path("ckpt-c")]
    assert args.output_dir == Path("out")
    assert args.dev_cases == Path("dev.json")
    assert args.model_name == "qalbu-e5-soup"

    for argv in (
        ["--output-dir", "out", "--dev-cases", "dev.json"],
        ["--checkpoints", "ckpt-a", "--dev-cases", "dev.json"],
        ["--checkpoints", "ckpt-a", "--output-dir", "out"],
    ):
        with pytest.raises(SystemExit):
            parser.parse_args(argv)

    overridden = parser.parse_args(
        [
            "--checkpoints",
            "ckpt-a",
            "--output-dir",
            "out",
            "--dev-cases",
            "dev.json",
            "--model-name",
            "custom-soup",
        ]
    )
    assert overridden.model_name == "custom-soup"


def test_model_soup_import_leaves_torch_absent():
    _run_python(
        """
        import sys
        import training.model_soup as model_soup

        assert callable(model_soup.average_state_dicts)
        assert "torch" not in sys.modules
        assert "sentence_transformers" not in sys.modules
        """
    )
