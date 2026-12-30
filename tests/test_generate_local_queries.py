import json

import httpx
import pytest

from training.generate_local_queries import (
    LocalOllamaQueryGenerator,
    copies_source_span,
    is_usable_query,
    parse_args,
    prompt_content,
)
from training.generate_queries import parse_queries_content, response_cache_key


@pytest.mark.asyncio
async def test_generator_posts_expected_payload_and_parses_queries():
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["headers"] = dict(request.headers)
        payload = json.loads(request.content)
        seen["payload"] = payload
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "queries": [
                                        "Aku merasa hampa dan ingin menyerah.",
                                        "Aku capek menjalani semuanya.",
                                    ]
                                }
                            )
                        }
                    }
                ],
                "usage": {"prompt_tokens": 120, "completion_tokens": 30},
            },
        )

    content = (
        "Surah 2, ayat 45\nTerjemahan Kemenag:\n"
        "Jadikanlah sabar dan salat sebagai penolongmu."
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        generator = LocalOllamaQueryGenerator(client=client)
        queries, usage = await generator.generate("translation", content, 3)

    assert queries == [
        "Aku merasa hampa dan ingin menyerah.",
        "Aku capek menjalani semuanya.",
    ]
    assert usage == {"prompt_tokens": 120, "completion_tokens": 30}
    assert seen["path"] == "/v1/chat/completions"
    assert "authorization" not in seen["headers"]
    payload = seen["payload"]
    assert isinstance(payload, dict)
    assert payload["model"] == "qwen2.5:3b"
    assert payload["response_format"] == {"type": "json_object"}
    assert payload["stream"] is False
    user_prompt = payload["messages"][1]["content"]
    assert "Surah 2, ayat 45" not in user_prompt
    assert "Terjemahan Kemenag" not in user_prompt
    assert "Jadikanlah sabar dan salat" in user_prompt


@pytest.mark.asyncio
async def test_generator_returns_empty_queries_on_bad_json_content():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "maaf, bukan json"}}]},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        generator = LocalOllamaQueryGenerator(client=client)
        queries, usage = await generator.generate("themes", "Kategori: sedih", 2)

    assert queries == []
    assert usage == {"prompt_tokens": 0, "completion_tokens": 0}
    assert generator.last_content == "maaf, bukan json"


@pytest.mark.asyncio
async def test_generator_raises_after_retries_on_http_error():
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(500, json={"error": "boom"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        generator = LocalOllamaQueryGenerator(max_retries=2, client=client)
        with pytest.raises(httpx.HTTPStatusError):
            await generator.generate("translation", "Teks pendek.", 2)

    assert len(calls) == 2


def test_parse_queries_content_drops_empty_duplicates_and_citations():
    content = json.dumps(
        {
            "queries": [
                "Aku cemas",
                "   ",
                "aku cemas",
                "QS 2:45",
                "Aku takut surah ini",
                "Aku sedih",
                "Aku lelah",
                "Aku kesepian",
            ]
        }
    )

    assert parse_queries_content(content, 3) == ["Aku cemas", "Aku sedih", "Aku lelah"]


def test_response_cache_key_changes_with_model_version_chunk_and_count():
    base = response_cache_key("qwen2.5:3b", "qalbu-query-gen-v2", "c1", "tafsir", 2)

    assert base == response_cache_key(
        "qwen2.5:3b", "qalbu-query-gen-v2", "c1", "tafsir", 2
    )
    assert base != response_cache_key(
        "qwen2.5:0.5b", "qalbu-query-gen-v2", "c1", "tafsir", 2
    )
    assert base != response_cache_key("qwen2.5:3b", "v3", "c1", "tafsir", 2)
    assert base != response_cache_key(
        "qwen2.5:3b", "qalbu-query-gen-v2", "c2", "tafsir", 2
    )
    assert base != response_cache_key(
        "qwen2.5:3b", "qalbu-query-gen-v2", "c1", "translation", 2
    )
    assert base != response_cache_key(
        "qwen2.5:3b", "qalbu-query-gen-v2", "c1", "tafsir", 3
    )


def test_parse_args_defaults_and_overrides():
    defaults = parse_args([])
    assert defaults.out == parse_args([]).out
    assert str(defaults.out).replace("\\", "/") == "data/training/query_pairs_ollama.jsonl"
    assert str(defaults.cache).replace("\\", "/") == "data/training/query_cache_ollama.json"
    assert defaults.base_url == "http://localhost:11434"
    assert defaults.model == "qwen2.5:3b"
    assert defaults.per_translation == 3
    assert defaults.per_tafsir == 2
    assert defaults.per_themes == 2
    assert defaults.limit == 0
    assert (
        str(defaults.locked_test).replace("\\", "/") == "evaluation/retrieval_cases.json"
    )
    assert (
        str(defaults.locked_dev).replace("\\", "/")
        == "evaluation/retrieval_dev_cases.json"
    )

    overrides = parse_args(
        [
            "--out",
            "x.jsonl",
            "--cache",
            "y.json",
            "--base-url",
            "http://localhost:1234",
            "--model",
            "qwen2.5:0.5b",
            "--per-translation",
            "1",
            "--per-tafsir",
            "1",
            "--per-themes",
            "1",
            "--limit",
            "120",
        ]
    )
    assert overrides.out.name == "x.jsonl"
    assert overrides.cache.name == "y.json"
    assert overrides.base_url == "http://localhost:1234"
    assert overrides.model == "qwen2.5:0.5b"
    assert (overrides.per_translation, overrides.per_tafsir, overrides.per_themes) == (
        1,
        1,
        1,
    )
    assert overrides.limit == 120


def test_is_usable_query_drops_bad_word_counts_and_copied_spans():
    source = "Jadikanlah sabar dan salat sebagai penolongmu dalam menghadapi cobaan hidup."

    assert is_usable_query("Aku merasa lelah dan ingin menyerah", source)
    assert copies_source_span("Aku butuh sabar dan salat sebagai penolongmu", source)
    assert not copies_source_span("Aku butuh sabar dan salat penolongku", source)
    assert not is_usable_query("Aku butuh sabar dan salat sebagai penolongmu", source)
    assert not is_usable_query("Aku cemas", source)
    assert not is_usable_query(
        "Aku merasa sangat lelah sekali hari ini dan tidak tahu harus mulai dari mana lagi",
        source,
    )
    assert is_usable_query("Aku merasa sangat lelah hari ini", "teks lain sepenuhnya")


def test_prompt_content_strips_heading_and_truncates_long_body():
    short = "Surah 2, ayat 45\nTerjemahan Kemenag:\nJadikanlah sabar dan salat sebagai penolongmu."
    assert prompt_content(short, 1200) == "Jadikanlah sabar dan salat sebagai penolongmu."

    long_body = " ".join(f"kata{index}" for index in range(400))
    capped = prompt_content(f"Surah 12, ayat 86\nTafsir Kemenag:\n{long_body}", 100)
    assert len(capped) <= 100
    assert "Surah" not in capped
    assert "Tafsir Kemenag" not in capped
    assert long_body.startswith(capped)
    assert "kata399" not in capped
