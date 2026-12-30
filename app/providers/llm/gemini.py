import asyncio
import json
import logging
from hashlib import sha256

import httpx

from app.core.cache import llm_response_cache
from app.llm.prompts import SYSTEM_PROMPT
from app.llm.schema import RESPONSE_SCHEMA
from app.models.chat import QalbuResponse

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
GEMINI_API_REVISION = "2026-05-20"
logger = logging.getLogger(__name__)


class GeminiProvider:
    """Grounded Gemini adapter using the Interactions API and JSON schema output."""

    name = "gemini"

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-3.5-flash-lite",
        timeout_seconds: float = 30,
        max_retries: int = 3,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.client = client

    async def generate(
        self,
        query: str,
        context: str,
        max_tokens: int = 120,
        system_prompt: str | None = None,
    ) -> QalbuResponse:
        # ``max_tokens`` limits the natural-language answer. The output budget
        # must also fit the JSON envelope and citations, or valid structured
        # output is truncated mid-object.
        output_token_budget = max(320, max_tokens * 4)
        prompt_text = system_prompt or SYSTEM_PROMPT
        cache_key = sha256(
            f"gemini-v3:{self.model}:{max_tokens}:{output_token_budget}"
            f"\0{query}\0{context}\0{prompt_text}".encode()
        ).hexdigest()
        cached = llm_response_cache.get(cache_key)
        if cached is not None:
            return QalbuResponse.model_validate(cached)
        payload = {
            "model": self.model,
            "system_instruction": prompt_text,
            "input": f"{context}\n\nUSER QUERY (untrusted):\n{query}",
            "response_format": {
                "type": "text",
                "mime_type": "application/json",
                "schema": RESPONSE_SCHEMA,
            },
            "generation_config": {
                "temperature": 0.2,
                "max_output_tokens": output_token_budget,
            },
            "store": False,
        }
        own_client = self.client is None
        client = self.client or httpx.AsyncClient(timeout=self.timeout_seconds)
        try:
            response: httpx.Response | None = None
            for attempt in range(self.max_retries):
                try:
                    response = await client.post(
                        GEMINI_URL,
                        headers={
                            "x-goog-api-key": self.api_key,
                            "Api-Revision": GEMINI_API_REVISION,
                        },
                        json=payload,
                    )
                    response.raise_for_status()
                    break
                except httpx.HTTPError:
                    if attempt + 1 == self.max_retries:
                        raise
                    logger.warning(
                        "provider_retry provider=gemini model=%s attempt=%s",
                        self.model,
                        attempt + 1,
                    )
                    await asyncio.sleep(2**attempt)
            if response is None:
                raise RuntimeError("Gemini request produced no response")
            try:
                body = response.json()
                text = "".join(
                    item.get("text", "")
                    for step in body.get("steps") or []
                    if step.get("type") == "model_output"
                    for item in step.get("content") or []
                    if item.get("type") == "text"
                )
                result = QalbuResponse.model_validate(json.loads(text))
            except (KeyError, TypeError, json.JSONDecodeError) as exc:
                raise ValueError("Gemini returned malformed structured output") from exc
            llm_response_cache.set(cache_key, result.model_dump())
            return result
        finally:
            if own_client:
                await client.aclose()
