"""Groq provider (OpenAI-compatible chat completions endpoint).

Free-tier friendly, which matters for a take-home reviewers will actually
run. Error mapping mirrors the Anthropic client: 429/408/5xx and network
timeouts raise :class:`TransientLLMError` (retried with backoff by
``complete_with_retry``); anything else is a hard :class:`LLMError`.
"""

from __future__ import annotations

import httpx

from app.core.config import Settings
from app.core.exceptions import LLMError
from app.llm.client import LLMResponse, TransientLLMError


class GroqClient:
    provider_name = "groq"

    def __init__(self, settings: Settings) -> None:
        if not settings.groq_api_key:
            raise LLMError(
                "GROQ_API_KEY is not configured. Set it in the environment "
                "or switch LLM_PROVIDER to 'mock'."
            )
        self._settings = settings
        self.model = settings.groq_model

    def complete(self, system: str, user: str) -> LLMResponse:
        settings = self._settings
        try:
            response = httpx.post(
                settings.groq_api_url,
                headers={
                    "Authorization": f"Bearer {settings.groq_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": self.model,
                    "temperature": settings.llm_temperature,
                    "max_tokens": settings.llm_max_tokens,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                },
                timeout=settings.llm_timeout_seconds,
            )
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise TransientLLMError(f"Groq request failed: {exc}") from exc

        if response.status_code in (408, 429) or response.status_code >= 500:
            raise TransientLLMError(
                f"Groq transient error HTTP {response.status_code}: "
                f"{response.text[:200]}"
            )
        if response.status_code != 200:
            raise LLMError(
                f"Groq error HTTP {response.status_code}: {response.text[:300]}"
            )
        payload = response.json()
        try:
            text = payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"Unexpected Groq response shape: {exc}") from exc
        usage = payload.get("usage") or {}
        return LLMResponse(
            text=text or "",
            model=payload.get("model", self.model),
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
        )
