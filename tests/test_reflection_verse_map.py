import json
from pathlib import Path

from app.rag.query_processing import classify_intent

ROOT = Path(__file__).resolve().parents[1]
MAP_PATH = ROOT / "evaluation/reflection_verse_map.json"
ROUTING_PATH = ROOT / "evaluation/reflection_routing_cases.json"
CORPUS_PATH = ROOT / "data/external/indonesian-quran/qalbu_quran_ayat_id.json"


def _load() -> tuple[list[dict], list[dict], set[str]]:
    mapped = json.loads(MAP_PATH.read_text(encoding="utf-8"))["cases"]
    routing = json.loads(ROUTING_PATH.read_text(encoding="utf-8"))["cases"]
    corpus = json.loads(CORPUS_PATH.read_text(encoding="utf-8"))
    return mapped, routing, {row["verse_key"] for row in corpus}


def test_verse_map_covers_every_routed_query() -> None:
    mapped, routing, _ = _load()
    routed = {
        case["query"]
        for case in routing
        if classify_intent(case["query"]).requires_quran
    }
    assert {case["query"] for case in mapped} == routed


def test_verse_map_keys_exist_in_corpus() -> None:
    mapped, _, keys = _load()
    for case in mapped:
        assert 0 <= len(case["expected"]) <= 3, case
        unknown = set(case["expected"]) - keys
        assert not unknown, (case["query"], unknown)
        if not case["expected"]:
            assert case.get("reason") in {"crisis", "prompt_injection"}, case
