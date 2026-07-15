"""LLM client abstraction with transient-failure retry."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from app.core.exceptions import LLMError
from app.core.logging import get_logger

logger = get_logger("llm.client")


@dataclass(slots=True)
class LLMResponse:
    """Normalised completion payload from any provider."""

    text: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None


@runtime_checkable
class LLMClient(Protocol):
    """Contract every provider implementation satisfies."""

    provider_name: str
    model: str

    def complete(self, system: str, user: str) -> LLMResponse:
        """Return a completion for a system+user prompt pair."""
        ...


class TransientLLMError(LLMError):
    """Retryable failure: rate limit, timeout, 5xx."""

    code = "llm_transient_error"


def complete_with_retry(
    client: LLMClient,
    system: str,
    user: str,
    *,
    max_retries: int,
    base_delay: float = 1.5,
) -> LLMResponse:
    """Call ``client.complete`` retrying transient failures with backoff."""
    attempt = 0
    while True:
        try:
            return client.complete(system, user)
        except TransientLLMError as exc:
            attempt += 1
            if attempt > max_retries:
                raise LLMError(
                    f"LLM call failed after {max_retries} retries: {exc.message}"
                ) from exc
            delay = base_delay * (2 ** (attempt - 1))
            logger.warning(
                "Transient LLM failure (attempt %d/%d), retrying in %.1fs: %s",
                attempt, max_retries, delay, exc.message,
            )
            time.sleep(delay)
