import json

import httpx
import pytest

from training.generate_queries import (
    OpenCodeQueryGenerator,
    estimate_cost_usd,
    parse_args,
    parse_queries_content,
    response_cache_key,
)


@pytest.mark.asyncio
async def test_generator_posts_expected_payload_and_parses_queries():
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["authorization"] = request.headers["authorization"]
        seen["session"] = request.headers["x-opencode-session"]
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
        generator = OpenCodeQueryGenerator("test-key", client=client)
        queries, usage = await generator.generate("translation", content, 3)

    assert queries == [
        "Aku merasa hampa dan ingin menyerah.",
        "Aku capek menjalani semuanya.",
    ]
    assert usage == {"prompt_tokens": 120, "completion_tokens": 30}
    assert seen["path"] == "/inference/openai/v1/chat/completions"
    assert seen["authorization"] == "Bearer test-key"
    assert seen["session"] == "ses_qalbu"
    payload = seen["payload"]
    assert isinstance(payload, dict)
    assert payload["model"] == "deepseek-v4.1-flash"
    assert payload["response_format"] == {"type": "json_object"}
    user_prompt = payload["messages"][1]["content"]
    assert "Surah 2, ayat 45" not in user_prompt
    assert "Jadikanlah sabar dan salat" in user_prompt


def test_parse_queries_content_drops_empty_duplicates_and_citations():
    content = json.dumps(
        {
            "queries": [
                "Aku cemas",
                "   ",
                "aku cemas",
                "QS 2:45",
                "Aku takut surah ini",
                "Aku baca qs ini",
                "Aku sedih",
                "Aku lelah",
                "Aku kesepian",
            ]
        }
    )

    assert parse_queries_content(content, 3) == ["Aku cemas", "Aku sedih", "Aku lelah"]


@pytest.mark.asyncio
async def test_generator_themes_prompt_sends_categories_without_heading():
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {"queries": ["Aku butuh pertolongan dan doa."]}
                            )
                        }
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            },
        )

    content = (
        "Surah Al-Baqarah (2), ayat 45\n"
        "Kategori kesehatan mental: doa_pertolongan, syukur_nikmat"
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        generator = OpenCodeQueryGenerator("test-key", client=client)
        queries, _ = await generator.generate("themes", content, 2)

    assert queries == ["Aku butuh pertolongan dan doa."]
    payload = seen["payload"]
    assert isinstance(payload, dict)
    user_prompt = payload["messages"][1]["content"]
    assert "doa pertolongan" in user_prompt
    assert "syukur nikmat" in user_prompt
    assert "Surah" not in user_prompt
    assert "2:45" not in user_prompt


def test_parse_args_per_themes_default_and_override():
    assert parse_args([]).per_themes == 4
    assert parse_args(["--per-themes", "6"]).per_themes == 6
    assert parse_args([]).per_translation == 3
    assert parse_args([]).per_tafsir == 4


def test_estimate_cost_usd():
    assert estimate_cost_usd(1_000_000, 1_000_000, 0.15, 0.60) == pytest.approx(0.75)
    assert estimate_cost_usd(0, 0, 0.15, 0.60) == 0.0


def test_response_cache_key_changes_with_model_version_chunk_and_count():
    base = response_cache_key(
        "deepseek-v4.1-flash", "qalbu-query-gen-v1", "c1", "tafsir", 4
    )

    assert base == response_cache_key(
        "deepseek-v4.1-flash", "qalbu-query-gen-v1", "c1", "tafsir", 4
    )
    assert base != response_cache_key(
        "other-model", "qalbu-query-gen-v1", "c1", "tafsir", 4
    )
    assert base != response_cache_key("deepseek-v4.1-flash", "v2", "c1", "tafsir", 4)
    assert base != response_cache_key(
        "deepseek-v4.1-flash", "qalbu-query-gen-v1", "c2", "tafsir", 4
    )
    assert base != response_cache_key(
        "deepseek-v4.1-flash", "qalbu-query-gen-v1", "c1", "translation", 4
    )
    assert base != response_cache_key(
        "deepseek-v4.1-flash", "qalbu-query-gen-v1", "c1", "tafsir", 3
    )
    assert base != response_cache_key(
        "deepseek-v4.1-flash", "qalbu-query-gen-v1", "c1", "themes", 4
    )
