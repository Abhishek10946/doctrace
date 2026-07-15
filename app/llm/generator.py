"""Selection-based test-case generation with a validation/repair loop.

Flow per generation:
  1. One completion over the selection's combined, marker-delimited content.
  2. Strict parse + schema validation (:mod:`app.llm.output_parser`).
  3. On validation failure → up to ``llm_repair_attempts`` repair rounds,
     feeding the exact error and the model's previous output back to it.
  4. Case-count contract (3–5 by default): too many → truncate (recorded);
     too few → one repair round; still short → return what validated, with
     the shortfall recorded so the Generation row is honest about it.
  5. Attribution ids constrained to the selection's real node ids.

Transient transport failures are retried inside ``complete_with_retry``
and are unrelated to the *validation* repair loop above.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from app.core.config import Settings
from app.core.exceptions import LLMOutputError
from app.core.logging import get_logger
from app.llm.client import LLMClient, LLMResponse, complete_with_retry
from app.llm.output_parser import TestCaseDraft, constrain_source_ids, parse_test_cases
from app.llm.prompts import (
    PROMPT_VERSION,
    SYSTEM_PROMPT,
    build_generation_prompt,
    build_repair_prompt,
)

logger = get_logger("llm.generator")


@dataclass(slots=True)
class GenerationOutcome:
    drafts: list[TestCaseDraft]
    attempts: int
    duration_ms: int
    warnings: list[str] = field(default_factory=list)
    exchanges: list[dict[str, str]] = field(default_factory=list)
    model: str = ""
    prompt_version: str = PROMPT_VERSION


class TestCaseGenerator:
    def __init__(self, client: LLMClient, settings: Settings) -> None:
        self.client = client
        self.settings = settings

    def generate_for_selection(
        self,
        content: str,
        node_ids: list[str],
        *,
        min_cases: int = 3,
        max_cases: int = 5,
    ) -> GenerationOutcome:
        started = time.perf_counter()
        prompt = build_generation_prompt(
            content, min_cases=min_cases, max_cases=max_cases
        )
        outcome = GenerationOutcome(
            drafts=[], attempts=0, duration_ms=0, model=self.client.model
        )

        response = self._call(prompt, outcome)
        drafts = self._parse_with_repair(response, outcome)

        if len(drafts) > max_cases:
            outcome.warnings.append(
                f"model returned {len(drafts)} cases; truncated to {max_cases}"
            )
            drafts = drafts[:max_cases]
        elif len(drafts) < min_cases:
            repaired = self._repair_once(
                response.text,
                f"Returned only {len(drafts)} cases; the contract requires "
                f"between {min_cases} and {max_cases}.",
                outcome,
            )
            if repaired is not None and len(repaired) >= len(drafts):
                drafts = repaired[:max_cases]
            if len(drafts) < min_cases:
                outcome.warnings.append(
                    f"only {len(drafts)} valid case(s) after repair; "
                    f"contract asked for {min_cases}-{max_cases}"
                )

        notes = constrain_source_ids(drafts, node_ids)
        outcome.warnings.extend(notes)
        outcome.drafts = drafts
        outcome.duration_ms = int((time.perf_counter() - started) * 1000)
        return outcome

    # --- internals -----------------------------------------------------------

    def _call(self, user_prompt: str, outcome: GenerationOutcome) -> LLMResponse:
        outcome.attempts += 1
        response = complete_with_retry(
            self.client, SYSTEM_PROMPT, user_prompt,
            max_retries=self.settings.llm_max_retries,
        )
        outcome.exchanges.append(
            {"prompt": user_prompt[:4000], "response": response.text[:8000]}
        )
        return response

    def _parse_with_repair(
        self, response: LLMResponse, outcome: GenerationOutcome
    ) -> list[TestCaseDraft]:
        try:
            return parse_test_cases(response.text)
        except LLMOutputError as exc:
            logger.warning("Generation output invalid: %s", exc.message)
            repaired = self._repair_once(response.text, exc.message, outcome)
            if repaired is None:
                raise
            return repaired

    def _repair_once(
        self, previous_output: str, error_message: str, outcome: GenerationOutcome
    ) -> list[TestCaseDraft] | None:
        """One repair round; returns drafts or None if repair also failed."""
        if outcome.attempts > self.settings.llm_repair_attempts:
            return None
        repair = build_repair_prompt(previous_output, error_message)
        response = self._call(repair, outcome)
        try:
            drafts = parse_test_cases(response.text)
            outcome.warnings.append(f"repaired after: {error_message[:120]}")
            return drafts
        except LLMOutputError as exc:
            logger.error("Repair attempt also invalid: %s", exc.message)
            outcome.warnings.append(f"repair failed: {exc.message[:120]}")
            return None
