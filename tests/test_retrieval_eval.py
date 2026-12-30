import json
import math
from pathlib import Path

import pytest

from app.models.quran import QuranDocument
from evaluation.retrieval_eval import (
    CASES_PATH,
    RAW_SCRAPE,
    LocalRepository,
    load_cases,
    load_corpus,
    ndcg_at,
    parse_thresholds,
    recall_at,
    reciprocal_rank,
)

DEV_CASES_PATH = Path(__file__).resolve().parents[1] / "evaluation/retrieval_dev_cases.json"

requires_scrape = pytest.mark.skipif(
    not RAW_SCRAPE.exists(),
    reason="local Kemenag scrape is gitignored; run the scraper or copy it to data/raw",
)


def test_load_cases_uses_explicit_path(tmp_path):
    path = tmp_path / "cases.json"
    path.write_text(
        json.dumps({"cases": [{"query": "q", "expected": []}]}),
        encoding="utf-8",
    )
    assert load_cases(path) == [{"query": "q", "expected": []}]


def test_parse_thresholds_accepts_comma_list():
    assert parse_thresholds("0.0,0.32,0.6") == (0.0, 0.32, 0.6)
    assert parse_thresholds(" 0.1 , 0.5 ") == (0.1, 0.5)


@pytest.mark.parametrize("raw", ["", "   ", "0.2,abc", "1.2", "-0.1", "0.2,,0.4"])
def test_parse_thresholds_rejects_out_of_range_or_blank(raw):
    with pytest.raises(ValueError):
        parse_thresholds(raw)


def test_recall_mrr_and_ndcg_match_known_rankings():
    ranked = ["1:1", "2:2", "3:3"]
    assert recall_at(ranked, ["2:2"], 1) == 0.0
    assert recall_at(ranked, ["2:2", "3:3"], 2) == 0.5
    assert recall_at(ranked, ["2:2", "3:3"], 3) == 1.0
    assert reciprocal_rank(ranked, ["3:3"]) == pytest.approx(1 / 3)
    assert reciprocal_rank(ranked, ["9:9"]) == 0.0
    assert ndcg_at(ranked, ["2:2"], 3) == pytest.approx(1 / math.log2(3))
    assert ndcg_at(ranked, ["1:1", "2:2"], 2) == 1.0


async def test_local_repository_orders_children_by_cosine_and_keeps_metadata():
    documents = [
        QuranDocument(
            id="corpus-001-001",
            surah_number=1,
            surah_name="Al-Fatihah",
            ayah_start=1,
            ayah_end=1,
            source={"quran": "test"},
            metadata={"verse_keys": ["1:1"]},
        ),
        QuranDocument(
            id="corpus-002-001",
            surah_number=2,
            surah_name="Al-Baqarah",
            ayah_start=1,
            ayah_end=1,
            source={"quran": "test"},
            metadata={"verse_keys": ["2:1"]},
        ),
    ]
    chunks = [
        {"id": "a", "parent_id": "corpus-001-001", "chunk_type": "tafsir", "content": ""},
        {"id": "b", "parent_id": "corpus-002-001", "chunk_type": "translation", "content": ""},
    ]
    repository = LocalRepository(documents, chunks, {"a": [1.0, 0.0], "b": [0.0, 1.0]})

    results = await repository.match_chunks([0.9, 0.1], 10)

    assert [result.parent_id for result in results] == ["corpus-001-001", "corpus-002-001"]
    assert results[0].chunk_type == "tafsir"
    assert results[0].score == pytest.approx(0.9939, abs=1e-4)


@requires_scrape
def test_local_corpus_rebuilds_every_verse_with_tafsir():
    documents, chunks, verse_by_parent = load_corpus()

    assert len(documents) == 282
    assert len(verse_by_parent) == 282
    assert all(document.tafsir and document.translation for document in documents)
    assert {chunk["chunk_type"] for chunk in chunks} <= {
        "arabic",
        "translation",
        "tafsir",
        "themes",
    }


@requires_scrape
def test_every_label_is_answerable_in_the_local_corpus():
    _, _, verse_by_parent = load_corpus()
    corpus_keys = set(verse_by_parent.values())
    cases = load_cases()

    assert len(cases) >= 30
    assert len({case["query"] for case in cases}) == len(cases)
    grounded = [case for case in cases if case["expected"]]
    refusals = [case for case in cases if not case["expected"]]
    assert grounded and refusals
    for case in grounded:
        assert 1 <= len(case["expected"]) <= 3, case["query"]
        assert set(case["expected"]) <= corpus_keys, case["query"]


@pytest.mark.parametrize("path", [CASES_PATH, DEV_CASES_PATH])
def test_case_files_match_declared_schema(path):
    payload = json.loads(path.read_text(encoding="utf-8"))

    assert payload["version"] == 1
    assert payload["corpus"] == "qalbu-kemenag-v1"
    assert payload["cases"]


@requires_scrape
@pytest.mark.parametrize(
    ("path", "min_grounded", "min_refusal"),
    [(CASES_PATH, 60, 10), (DEV_CASES_PATH, 30, 5)],
)
def test_case_files_meet_grounded_and_refusal_floor(path, min_grounded, min_refusal):
    _, _, verse_by_parent = load_corpus()
    corpus_keys = set(verse_by_parent.values())
    cases = load_cases(path)

    for case in cases:
        assert set(case) == {"query", "expected", "tags"}, case["query"]
        assert isinstance(case["query"], str) and case["query"].strip() == case["query"]
        assert case["query"]
        assert isinstance(case["expected"], list)
        assert case["tags"] and all(isinstance(tag, str) and tag for tag in case["tags"])

    grounded = [case for case in cases if case["expected"]]
    refusals = [case for case in cases if not case["expected"]]
    assert len(grounded) >= min_grounded
    assert len(refusals) >= min_refusal
    for case in grounded:
        assert 1 <= len(case["expected"]) <= 3, case["query"]
        assert len(set(case["expected"])) == len(case["expected"]), case["query"]
        assert set(case["expected"]) <= corpus_keys, case["query"]
    for case in refusals:
        assert case["expected"] == [], case["query"]


def test_case_queries_are_unique_within_and_across_both_files():
    queries = [
        case["query"].casefold()
        for path in (CASES_PATH, DEV_CASES_PATH)
        for case in load_cases(path)
    ]

    duplicates = sorted({query for query in queries if queries.count(query) > 1})
    assert not duplicates, duplicates
