import json
import tempfile
from pathlib import Path
from typing import Any

import pytest

from evaluation.model_gate import evaluate_gate, paired_bootstrap, select_threshold


def _row(
    query: str,
    *,
    recall_at_4: float,
    wide_recall_at_10: float,
    wide_mrr: float,
    ranked: bool = True,
    expected: tuple[str, ...] = ("1:1",),
    routed: bool = True,
) -> dict[str, Any]:
    return {
        "query": query,
        "expected": list(expected),
        "routed_to_retrieval": routed,
        "ranked": ["1:1"] if ranked else [],
        "wide_ranked": ["1:1"],
        "recall_at_4": recall_at_4,
        "wide_recall_at_10": wide_recall_at_10,
        "wide_mrr": wide_mrr,
    }


def _report(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {"summary": {}, "cases": rows}


def _passing_reports() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    baseline = _report(
        [
            _row("q1", recall_at_4=0.5, wide_recall_at_10=0.5, wide_mrr=0.5),
            _row("q2", recall_at_4=0.5, wide_recall_at_10=0.5, wide_mrr=0.5),
            _row("q3", recall_at_4=0.0, wide_recall_at_10=0.5, wide_mrr=0.25, ranked=False),
            _row("q4", recall_at_4=1.0, wide_recall_at_10=1.0, wide_mrr=1.0),
            _row("refusal", recall_at_4=0.0, wide_recall_at_10=0.0, wide_mrr=0.0, expected=()),
            _row(
                "routed-away",
                recall_at_4=0.0,
                wide_recall_at_10=0.0,
                wide_mrr=0.0,
                routed=False,
            ),
        ]
    )
    e5_base = _report(
        [
            _row("q1", recall_at_4=0.5, wide_recall_at_10=0.5, wide_mrr=0.5),
            _row("q2", recall_at_4=0.5, wide_recall_at_10=0.5, wide_mrr=0.5),
            _row("q3", recall_at_4=0.0, wide_recall_at_10=0.25, wide_mrr=0.25, ranked=False),
            _row("q4", recall_at_4=1.0, wide_recall_at_10=0.75, wide_mrr=0.75),
        ]
    )
    finetuned = _report(
        [
            _row("q1", recall_at_4=1.0, wide_recall_at_10=1.0, wide_mrr=1.0),
            _row("q2", recall_at_4=0.5, wide_recall_at_10=0.5, wide_mrr=1.0),
            _row("q3", recall_at_4=0.5, wide_recall_at_10=0.5, wide_mrr=0.5),
            _row("q4", recall_at_4=1.0, wide_recall_at_10=1.0, wide_mrr=1.0),
        ]
    )
    return baseline, e5_base, finetuned


def test_select_threshold_maximizes_recall_without_worse_empty_rate():
    sweep = {
        "0.2": {"recall_at_4": 0.5, "empty_rate": 0.1},
        "0.4": {"recall_at_4": 0.6, "empty_rate": 0.1},
        "0.6": {"recall_at_4": 0.6, "empty_rate": 0.05},
        "0.8": {"recall_at_4": 0.9, "empty_rate": 0.2},
    }

    assert select_threshold(sweep, baseline_empty_rate=0.1) == 0.6


def test_select_threshold_raises_when_every_candidate_is_worse():
    with pytest.raises(ValueError):
        select_threshold(
            {"0.2": {"recall_at_4": 0.5, "empty_rate": 0.4}},
            baseline_empty_rate=0.1,
        )


def test_evaluate_gate_passes_when_finetune_beats_both_on_primary_metrics():
    baseline, e5_base, finetuned = _passing_reports()

    result = evaluate_gate(baseline, e5_base, finetuned, samples=200)

    assert result["passed"] is True
    assert all(result["checks"].values())
    assert result["metrics"]["finetuned"]["wide_recall_at_10"] == pytest.approx(0.75)
    assert result["metrics"]["baseline"]["wide_recall_at_10"] == pytest.approx(0.625)
    assert result["metrics"]["finetuned"]["wide_mrr"] == pytest.approx(0.875)
    assert result["metrics"]["finetuned"]["recall_at_4"] == pytest.approx(0.75)
    assert result["metrics"]["finetuned"]["empty_rate"] == 0.0
    assert result["bootstrap"]["finetuned_vs_baseline"]["wide_recall_at_10"][
        "mean_difference"
    ] == pytest.approx(0.125)


def test_evaluate_gate_fails_on_mrr_drop_or_empty_rate_regression():
    baseline, e5_base, finetuned = _passing_reports()
    finetuned["cases"][0]["wide_mrr"] = 0.0
    finetuned["cases"][1]["wide_mrr"] = 0.0

    mrr_result = evaluate_gate(baseline, e5_base, finetuned, samples=100)

    assert mrr_result["passed"] is False
    assert mrr_result["checks"]["wide_mrr_beats_baseline"] is False

    baseline, e5_base, finetuned = _passing_reports()
    for row in finetuned["cases"]:
        row["ranked"] = []
    empty_result = evaluate_gate(baseline, e5_base, finetuned, samples=100)

    assert empty_result["passed"] is False
    assert empty_result["checks"]["empty_rate_within_tolerance"] is False


def test_evaluate_gate_rejects_mismatched_query_sets():
    baseline, e5_base, finetuned = _passing_reports()
    finetuned["cases"] = finetuned["cases"][:-1]

    with pytest.raises(ValueError):
        evaluate_gate(baseline, e5_base, finetuned)


def test_paired_bootstrap_identical_is_zero():
    result = paired_bootstrap([0.5, 0.25, 1.0], [0.5, 0.25, 1.0], samples=200, seed=1)

    assert result["mean_difference"] == 0.0
    assert result["ci_low"] == 0.0
    assert result["ci_high"] == 0.0


def test_paired_bootstrap_all_positive_difference_ci_positive():
    result = paired_bootstrap([0.5, 0.7, 0.9, 1.0], [0.1, 0.2, 0.3, 0.4], samples=200, seed=1)

    assert result["mean_difference"] == pytest.approx(0.525)
    assert result["ci_low"] > 0.0
    assert result["ci_high"] >= result["ci_low"]


def test_cli_compare_writes_report_and_returns_pass_code():
    from evaluation.model_gate import main

    baseline, e5_base, finetuned = _passing_reports()
    with tempfile.TemporaryDirectory(prefix="qalbu-test-") as directory:
        tmp_dir = Path(directory)
        paths = {}
        for name, report in (
            ("baseline", baseline),
            ("e5-base", e5_base),
            ("finetune", finetuned),
        ):
            path = tmp_dir / f"{name}.json"
            path.write_text(json.dumps(report), encoding="utf-8")
            paths[name] = path
        out = tmp_dir / "comparison.json"

        code = main(
            [
                "compare",
                "--baseline",
                str(paths["baseline"]),
                "--e5-base",
                str(paths["e5-base"]),
                "--finetune",
                str(paths["finetune"]),
                "--out",
                str(out),
            ]
        )

        assert code == 0
        payload = json.loads(out.read_text(encoding="utf-8"))
        assert payload["passed"] is True
