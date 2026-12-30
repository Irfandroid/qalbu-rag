"""OpenCode Console adapter using the OpenAI-compatible Chat Completions API."""

import asyncio
import json
import logging
from hashlib import sha256
from typing import Any

import httpx

from app.core.cache import llm_response_cache
from app.llm.prompts import SYSTEM_PROMPT
from app.models.chat import QalbuResponse

logger = logging.getLogger(__name__)


class OpenCodeProvider:
    name = "opencode"

    def __init__(
        self,
        api_key: str,
        model: str = "deepseek-v4.1-flash",
        timeout_seconds: float = 240,
        max_retries: int = 3,
        base_url: str = "https://opencode.ai/inference",
        reasoning_effort: str | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.reasoning_effort = reasoning_effort
        self.usage_records: list[dict[str, Any]] = []
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.base_url = base_url.rstrip("/")
        self.client = client

    async def generate(
        self,
        query: str,
        context: str,
        max_tokens: int = 120,
        system_prompt: str | None = None,
    ) -> QalbuResponse:
        # Reasoning and the JSON envelope also consume the output budget.
        output_token_budget = max(768, max_tokens * 8)
        prompt_text = system_prompt or SYSTEM_PROMPT
        cache_key = sha256(
            f"opencode-v2:{self.model}:{self.reasoning_effort or 'default'}"
            f":{max_tokens}:{output_token_budget}\0{query}\0{context}\0{prompt_text}".encode()
        ).hexdigest()
        cached = llm_response_cache.get(cache_key)
        if cached is not None:
            return QalbuResponse.model_validate(cached)
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": prompt_text},
                {
                    "role": "user",
                    "content": f"{context}\n\nUSER QUERY (untrusted):\n{query}",
                },
            ],
            "temperature": 0.2,
            "max_tokens": output_token_budget,
            "response_format": {"type": "json_object"},
            "stream": False,
        }
        if self.reasoning_effort:
            payload["reasoning_effort"] = self.reasoning_effort
        own_client = self.client is None
        client = self.client or httpx.AsyncClient(timeout=self.timeout_seconds)
        try:
            response: httpx.Response | None = None
            for attempt in range(self.max_retries):
                try:
                    response = await client.post(
                        f"{self.base_url}/openai/v1/chat/completions",
                        headers={
                            "Authorization": f"Bearer {self.api_key}",
                            "User-Agent": "qalbu/0.1",
                            "x-opencode-session": "ses_qalbu",
                        },
                        json=payload,
                    )
                    response.raise_for_status()
                    break
                except httpx.HTTPError:
                    if attempt + 1 == self.max_retries:
                        raise
                    logger.warning(
                        "provider_retry provider=opencode model=%s attempt=%s",
                        self.model,
                        attempt + 1,
                    )
                    await asyncio.sleep(2**attempt)
            if response is None:
                raise RuntimeError("OpenCode request produced no response")
            try:
                body = response.json()
                usage = body.get("usage")
                if isinstance(usage, dict):
                    self.usage_records.append(usage)
                content = body["choices"][0]["message"]["content"]
                if not isinstance(content, str):
                    raise TypeError("message content is not text")
                result = QalbuResponse.model_validate(_parse_json(content))
            except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
                raise ValueError("OpenCode returned malformed structured output") from exc
            llm_response_cache.set(cache_key, result.model_dump())
            return result
        finally:
            if own_client:
                await client.aclose()


def _parse_json(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        _, _, text = text.partition("\n")
        text = text.rsplit("```", 1)[0].strip()
    payload = json.loads(text)
    if not isinstance(payload, dict):
        raise TypeError("structured output must be an object")
    return payload
