from evaluation.reflection_routing_eval import evaluate_cases, load_cases


def test_reflection_routing_seed_covers_the_user_queries() -> None:
    cases = load_cases()
    assert len(cases) == 116


def test_reflection_routing_seed_passes_offline() -> None:
    report = evaluate_cases(load_cases())
    assert report["failed"] == 0, report["failures"]
    assert report["accuracy"] == 1.0
