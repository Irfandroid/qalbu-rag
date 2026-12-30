"""Compare baseline, E5-base, and fine-tuned retrieval reports.

Threshold selection uses dev reports; the release gate uses the locked test
reports. Bootstrap confidence intervals are paired and deterministic per seed.
"""

from __future__ import annotations

import argparse
import json
import random
from collections.abc import Sequence
from pathlib import Path
from typing import Any

PRIMARY_METRICS = ("wide_recall_at_10", "wide_mrr")
EMPTY_RATE_TOLERANCE = 0.02


def _mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _percentile(values: Sequence[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(fraction * (len(ordered) - 1)))))
    return float(ordered[index])


def select_threshold(sweep: dict[str, dict[str, float]], baseline_empty_rate: float) -> float:
    candidates: list[tuple[float, float]] = []
    for raw_threshold, metrics in sweep.items():
        threshold = float(raw_threshold)
        if float(metrics["empty_rate"]) <= baseline_empty_rate + 1e-9:
            candidates.append((float(metrics["recall_at_4"]), threshold))
    if not candidates:
        raise ValueError(
            f"No threshold keeps empty_rate <= baseline {baseline_empty_rate}"
        )
    best_recall = max(recall for recall, _ in candidates)
    tied = [
        threshold
        for recall, threshold in candidates
        if abs(recall - best_recall) <= 1e-12
    ]
    return max(tied)


def paired_bootstrap(
    left: Sequence[float],
    right: Sequence[float],
    samples: int = 1000,
    seed: int = 0,
) -> dict[str, float]:
    if len(left) != len(right):
        raise ValueError("paired_bootstrap requires equal-length sequences")
    if not left:
        raise ValueError("paired_bootstrap requires at least one pair")
    differences = [float(a) - float(b) for a, b in zip(left, right, strict=True)]
    rng = random.Random(seed)
    count = len(differences)
    boot_means: list[float] = []
    for _ in range(samples):
        total = 0.0
        for _ in range(count):
            total += differences[rng.randrange(count)]
        boot_means.append(total / count)
    return {
        "mean_difference": round(_mean(differences), 6),
        "ci_low": round(_percentile(boot_means, 0.025), 6),
        "ci_high": round(_percentile(boot_means, 0.975), 6),
    }


def _grounded_routed_by_query(
    report: dict[str, Any], label: str
) -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for row in report.get("cases", []):
        if not row.get("expected") or not row.get("routed_to_retrieval"):
            continue
        query = str(row["query"])
        if query in rows:
            raise ValueError(f"Duplicate grounded routed query in {label}: {query}")
        rows[query] = row
    return rows


def case_metrics(report: dict[str, Any]) -> dict[str, list[float]]:
    rows = _grounded_routed_by_query(report, "report")
    ordered = [rows[query] for query in sorted(rows)]
    return {
        "wide_recall_at_10": [float(row["wide_recall_at_10"]) for row in ordered],
        "wide_mrr": [float(row["wide_mrr"]) for row in ordered],
        "recall_at_4": [float(row["recall_at_4"]) for row in ordered],
        "empty": [0.0 if row.get("ranked") else 1.0 for row in ordered],
    }


def _summarize(report: dict[str, Any]) -> dict[str, float]:
    metrics = case_metrics(report)
    return {
        "wide_recall_at_10": round(_mean(metrics["wide_recall_at_10"]), 6),
        "wide_mrr": round(_mean(metrics["wide_mrr"]), 6),
        "recall_at_4": round(_mean(metrics["recall_at_4"]), 6),
        "empty_rate": round(_mean(metrics["empty"]), 6),
        "cases": float(len(metrics["empty"])),
    }


def evaluate_gate(
    baseline: dict[str, Any],
    e5_base: dict[str, Any],
    finetuned: dict[str, Any],
    samples: int = 1000,
) -> dict[str, Any]:
    baseline_rows = _grounded_routed_by_query(baseline, "baseline")
    e5_rows = _grounded_routed_by_query(e5_base, "e5_base")
    ft_rows = _grounded_routed_by_query(finetuned, "finetuned")
    baseline_queries = set(baseline_rows)
    if set(e5_rows) != baseline_queries or set(ft_rows) != baseline_queries:
        raise ValueError(
            "Grounded routed query sets differ between reports: "
            f"baseline={len(baseline_queries)} e5_base={len(e5_rows)} "
            f"finetuned={len(ft_rows)}"
        )
    if not baseline_queries:
        raise ValueError("No grounded routed cases to compare")

    metrics = {
        "baseline": _summarize(baseline),
        "e5_base": _summarize(e5_base),
        "finetuned": _summarize(finetuned),
    }
    base = metrics["baseline"]
    e5 = metrics["e5_base"]
    ft = metrics["finetuned"]

    checks = {
        "wide_recall_at_10_beats_baseline": ft["wide_recall_at_10"] > base["wide_recall_at_10"],
        "wide_recall_at_10_beats_e5_base": ft["wide_recall_at_10"] > e5["wide_recall_at_10"],
        "wide_mrr_beats_baseline": ft["wide_mrr"] > base["wide_mrr"],
        "wide_mrr_beats_e5_base": ft["wide_mrr"] > e5["wide_mrr"],
        "recall_at_4_not_worse_than_baseline": ft["recall_at_4"] >= base["recall_at_4"],
        "empty_rate_within_tolerance": ft["empty_rate"]
        <= base["empty_rate"] + EMPTY_RATE_TOLERANCE + 1e-9,
    }

    baseline_metrics = case_metrics(baseline)
    e5_metrics = case_metrics(e5_base)
    ft_metrics = case_metrics(finetuned)
    bootstrap: dict[str, dict[str, dict[str, float]]] = {
        "finetuned_vs_baseline": {
            metric: paired_bootstrap(
                ft_metrics[metric], baseline_metrics[metric], samples=samples
            )
            for metric in PRIMARY_METRICS
        },
        "finetuned_vs_e5_base": {
            metric: paired_bootstrap(
                ft_metrics[metric], e5_metrics[metric], samples=samples
            )
            for metric in PRIMARY_METRICS
        },
    }

    return {
        "passed": all(checks.values()),
        "cases_compared": len(baseline_queries),
        "checks": checks,
        "metrics": metrics,
        "bootstrap": bootstrap,
    }


def _load_report(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _baseline_empty_rate(report: dict[str, Any]) -> float:
    retrieval = report.get("summary", {}).get("retrieval", {})
    if "empty_rate" in retrieval:
        return float(retrieval["empty_rate"])
    return _mean(case_metrics(report)["empty"])


def _select_threshold_command(args: argparse.Namespace) -> int:
    candidate = _load_report(args.report)
    baseline = _load_report(args.baseline_report)
    sweep = candidate["summary"]["threshold_sweep"]
    threshold = select_threshold(sweep, _baseline_empty_rate(baseline))
    print(f"selected_threshold: {threshold}")
    return 0


def _compare_command(args: argparse.Namespace) -> int:
    result = evaluate_gate(
        _load_report(args.baseline),
        _load_report(args.e5_base),
        _load_report(args.finetune),
        samples=args.samples,
    )
    args.out.write_text(
        json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"gate passed: {result['passed']} ({result['cases_compared']} cases)")
    for name, ok in result["checks"].items():
        print(f"  {name}: {'PASS' if ok else 'FAIL'}")
    print(f"report: {args.out}")
    return 0 if result["passed"] else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    select = subparsers.add_parser("select-threshold")
    select.add_argument("--report", type=Path, required=True)
    select.add_argument("--baseline-report", type=Path, required=True)
    select.set_defaults(handler=_select_threshold_command)

    compare = subparsers.add_parser("compare")
    compare.add_argument("--baseline", type=Path, required=True)
    compare.add_argument("--e5-base", type=Path, required=True)
    compare.add_argument("--finetune", type=Path, required=True)
    compare.add_argument("--out", type=Path, required=True)
    compare.add_argument("--samples", type=int, default=1000)
    compare.set_defaults(handler=_compare_command)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
