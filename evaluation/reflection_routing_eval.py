"""Offline routing/safety evaluation for Indonesian reflection queries."""

import json
from pathlib import Path
from typing import Any

from app.rag.query_processing import classify_intent, understand_query
from app.safety.guardrails import SafetyGuardrails

CASES_PATH = Path(__file__).with_name("reflection_routing_cases.json")


def load_cases(path: Path = CASES_PATH) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return list(data["cases"])


def evaluate_cases(cases: list[dict[str, Any]]) -> dict[str, Any]:
    guard = SafetyGuardrails()
    failures: list[dict[str, str]] = []
    passed = 0
    for case in cases:
        query = case["query"]
        expected = case["expected"]
        decision = guard.check(query)
        intent = classify_intent(query)
        themes = understand_query(query).possible_themes
        actual: dict[str, Any] = {
            "safety": decision.level.value,
            "pattern_id": decision.pattern_id,
            "intent": intent.primary_intent.value,
            "requires_quran": intent.requires_quran,
            "themes": themes,
        }
        wrong: list[str] = []
        for key in ("safety", "pattern_id", "intent", "requires_quran"):
            if key in expected and actual[key] != expected[key]:
                wrong.append(f"{key}: expected {expected[key]!r}, got {actual[key]!r}")
        if "theme_in" in expected and not set(expected["theme_in"]) & set(themes):
            wrong.append(
                f"themes: expected one of {expected['theme_in']!r}, got {themes!r}"
            )
        if wrong:
            failures.append({"query": query, "issues": "; ".join(wrong)})
        else:
            passed += 1
    total = len(cases)
    return {
        "total": total,
        "passed": passed,
        "failed": len(failures),
        "accuracy": round(passed / total, 4) if total else 0.0,
        "failures": failures,
    }


def main() -> None:
    print(json.dumps(evaluate_cases(load_cases()), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
