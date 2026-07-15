"""Anthropic Messages API client (plain httpx, no SDK dependency)."""

from __future__ import annotations

import httpx

from app.core.config import Settings
from app.core.exceptions import LLMError
from app.core.logging import get_logger
from app.llm.client import LLMResponse, TransientLLMError

logger = get_logger("llm.anthropic")

_RETRYABLE_STATUS = {408, 409, 429, 500, 502, 503, 504, 529}


class AnthropicClient:
    """Synchronous client for ``POST /v1/messages``.

    Requires ``ANTHROPIC_API_KEY``; model and limits come from settings.
    API reference: https://docs.claude.com/en/api/overview
    """

    provider_name = "anthropic"

    def __init__(self, settings: Settings) -> None:
        if not settings.anthropic_api_key:
            raise LLMError(
                "ANTHROPIC_API_KEY is not configured. Set it in the environment "
                "or switch LLM_PROVIDER=mock for offline operation."
            )
        self.model = settings.llm_model
        self._settings = settings
        self._client = httpx.Client(timeout=settings.llm_timeout_seconds)

    def complete(self, system: str, user: str) -> LLMResponse:
        """Send one message exchange and return the concatenated text."""
        payload = {
            "model": self.model,
            "max_tokens": self._settings.llm_max_tokens,
            "temperature": self._settings.llm_temperature,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }
        headers = {
            "x-api-key": self._settings.anthropic_api_key,
            "anthropic-version": self._settings.anthropic_version,
            "content-type": "application/json",
        }
        try:
            response = self._client.post(
                self._settings.anthropic_api_url, json=payload, headers=headers
            )
        except httpx.TimeoutException as exc:
            raise TransientLLMError(f"Anthropic API timeout: {exc}") from exc
        except httpx.HTTPError as exc:
            raise TransientLLMError(f"Anthropic API network error: {exc}") from exc

        if response.status_code in _RETRYABLE_STATUS:
            raise TransientLLMError(
                f"Anthropic API {response.status_code}: {response.text[:200]}"
            )
        if response.status_code != 200:
            raise LLMError(
                f"Anthropic API {response.status_code}: {response.text[:400]}"
            )

        data = response.json()
        text = "".join(
            block.get("text", "")
            for block in data.get("content", [])
            if block.get("type") == "text"
        )
        usage = data.get("usage", {})
        return LLMResponse(
            text=text,
            model=data.get("model", self.model),
            input_tokens=usage.get("input_tokens"),
            output_tokens=usage.get("output_tokens"),
        )

    def close(self) -> None:
        self._client.close()
