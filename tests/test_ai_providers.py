import json

import httpx
import pytest

from app.providers.llm.gemini import GeminiProvider
from app.providers.llm.ollama import OllamaProvider
from app.providers.llm.opencode import OpenCodeProvider


@pytest.mark.asyncio
async def test_ollama_parses_structured_grounded_response():
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert request.url.path == "/api/chat"
        assert payload["stream"] is False
        assert payload["format"]["required"] == ["answer", "references"]
        assert payload["options"]["num_predict"] == 360
        assert payload["keep_alive"] == "30m"
        assert payload["messages"][0]["role"] == "system"
        content = json.dumps(
            {"answer": "Rasa hampa itu terasa berat.", "references": [{"parent_id": "p1"}]}
        )
        return httpx.Response(200, json={"message": {"content": content}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await OllamaProvider(client=client).generate("hampa", "SOURCE 1")
    assert result.references[0].parent_id == "p1"


@pytest.mark.asyncio
async def test_ollama_uses_custom_system_prompt_for_listening():
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["messages"][0]["content"] == "PROMPT KHUSUS"
        content = json.dumps({"answer": "Kedengarannya berat.", "references": []})
        return httpx.Response(200, json={"message": {"content": content}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await OllamaProvider(client=client).generate(
            "hampa", "", 45, system_prompt="PROMPT KHUSUS"
        )
    assert result.references == []


@pytest.mark.asyncio
async def test_ollama_warm_up_uses_production_context_and_keep_alive():
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["keep_alive"] == "30m"
        assert payload["options"] == {"num_predict": 1, "num_ctx": 4096}
        return httpx.Response(200, json={"message": {"content": ""}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        await OllamaProvider(client=client).warm_up()


@pytest.mark.asyncio
async def test_ollama_rejects_malformed_structured_output():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"message": {"content": "bukan json"}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ValueError):
            await OllamaProvider(client=client).generate("kosong", "SOURCE 1")


@pytest.mark.asyncio
async def test_gemini_parses_structured_grounded_response():
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert request.url.path == "/v1beta/interactions"
        assert request.headers["x-goog-api-key"] == "test-key"
        assert request.headers["Api-Revision"] == "2026-05-20"
        assert payload["model"] == "gemini-test"
        assert payload["store"] is False
        assert payload["response_format"]["mime_type"] == "application/json"
        assert payload["response_format"]["schema"]["required"] == [
            "answer",
            "references",
        ]
        assert "system_instruction" in payload
        content = json.dumps(
            {"answer": "Tenang itu bisa dilatih.", "references": [{"parent_id": "p2"}]}
        )
        return httpx.Response(
            200,
            json={
                "steps": [
                    {"type": "thought", "signature": "ignored"},
                    {
                        "type": "model_output",
                        "content": [{"text": content, "type": "text"}],
                    },
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await GeminiProvider("test-key", "gemini-test", client=client).generate(
            "cemas", "SOURCE 2"
        )
    assert result.references[0].parent_id == "p2"


@pytest.mark.asyncio
async def test_gemini_rejects_malformed_structured_output():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "steps": [
                    {
                        "type": "model_output",
                        "content": [{"text": "not json", "type": "text"}],
                    }
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ValueError):
            await GeminiProvider("test-key", "gemini-test", client=client).generate(
                "kosong", "SOURCE 2"
            )


@pytest.mark.asyncio
async def test_opencode_parses_openai_compatible_structured_response():
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert request.url.path == "/inference/openai/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer test-key"
        assert request.headers["x-opencode-session"] == "ses_qalbu"
        assert payload["model"] == "deepseek-test"
        assert payload["response_format"] == {"type": "json_object"}
        assert payload["stream"] is False
        assert payload["max_tokens"] == 960
        assert payload["messages"][0]["role"] == "system"
        content = json.dumps(
            {"answer": "Rasa cemas itu nyata.", "references": [{"parent_id": "p3"}]}
        )
        return httpx.Response(
            200,
            json={"choices": [{"message": {"role": "assistant", "content": content}}]},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await OpenCodeProvider(
            "test-key", "deepseek-test", client=client
        ).generate("cemas", "SOURCE 1")
    assert result.references[0].parent_id == "p3"


@pytest.mark.asyncio
async def test_opencode_accepts_fenced_json_output():
    def handler(_request: httpx.Request) -> httpx.Response:
        content = (
            "```json\n"
            '{"answer":"Tenang itu bisa dilatih.","references":[]}\n'
            "```"
        )
        return httpx.Response(
            200,
            json={"choices": [{"message": {"role": "assistant", "content": content}}]},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await OpenCodeProvider(
            "test-key", "deepseek-fenced-test", client=client
        ).generate("cemas", "SOURCE 2")
    assert result.answer == "Tenang itu bisa dilatih."


@pytest.mark.asyncio
async def test_opencode_rejects_malformed_structured_output():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "not json"}}]},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ValueError):
            await OpenCodeProvider(
                "test-key", "deepseek-bad-test", client=client
            ).generate("kosong", "SOURCE 3")


@pytest.mark.asyncio
async def test_opencode_sends_reasoning_effort_only_when_configured():
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": '{"answer":"Rasa cemas itu nyata.","references":[]}',
                        }
                    }
                ],
                "usage": {"prompt_tokens": 1200, "completion_tokens": 80},
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        default_provider = OpenCodeProvider(
            "test-key", "deepseek-default-test", client=client
        )
        await default_provider.generate("cemas", "SOURCE 1")
        assert "reasoning_effort" not in seen[-1]
        assert default_provider.usage_records == [
            {"prompt_tokens": 1200, "completion_tokens": 80}
        ]

        tuned_provider = OpenCodeProvider(
            "test-key", "deepseek-tuned-test", reasoning_effort="low", client=client
        )
        await tuned_provider.generate("cemas", "SOURCE 1")
        assert seen[-1]["reasoning_effort"] == "low"
