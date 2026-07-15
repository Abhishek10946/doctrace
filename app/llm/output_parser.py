"""Validation of LLM output into typed test-case drafts.

Models are probabilistic; this module is the deterministic gate. It
tolerates cosmetic noise (markdown fences, prose before/after the array)
but strictly validates structure and enum values via Pydantic, raising
:class:`LLMOutputError` with an actionable message used by the repair loop.
"""

from __future__ import annotations

import json

from pydantic import BaseModel, Field, ValidationError, field_validator

from app.core.exceptions import LLMOutputError
from app.models.enums import TestCasePriority, TestCaseType


class TestCaseDraft(BaseModel):
    """One validated test case as emitted by the model."""

    title: str = Field(min_length=5, max_length=300)
    preconditions: list[str] = Field(default_factory=list)
    steps: list[str] = Field(min_length=1)
    expected_result: str = Field(min_length=3)
    priority: TestCasePriority
    case_type: TestCaseType
    source_node_ids: list[str] = Field(default_factory=list)

    @field_validator("priority", mode="before")
    @classmethod
    def _norm_priority(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("case_type", mode="before")
    @classmethod
    def _norm_type(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip().lower()
            aliases = {"regression": "functional", "smoke": "functional", "edge": "boundary"}
            return aliases.get(value, value)
        return value

    @field_validator("steps", "preconditions", "source_node_ids", mode="before")
    @classmethod
    def _coerce_str_items(cls, value: object) -> object:
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        return value


def constrain_source_ids(
    drafts: list[TestCaseDraft], allowed_ids: list[str]
) -> list[str]:
    """Constrain each draft's attribution to the selection's real node ids.

    Unknown ids are dropped; a draft left with no valid attribution falls
    back to *all* selection nodes (conservative for staleness: the case is
    then invalidated if anything it may have used changes). Returns a list
    of human-readable notes describing every correction made.
    """
    allowed = set(allowed_ids)
    notes: list[str] = []
    for index, draft in enumerate(drafts):
        cleaned = [nid for nid in draft.source_node_ids if nid in allowed]
        dropped = [nid for nid in draft.source_node_ids if nid not in allowed]
        if dropped:
            notes.append(
                f"case[{index}]: dropped unknown source ids {dropped[:3]}"
            )
        if not cleaned:
            cleaned = list(allowed_ids)
            notes.append(
                f"case[{index}]: no valid attribution; defaulted to all "
                f"{len(allowed_ids)} selection nodes"
            )
        draft.source_node_ids = cleaned
    return notes


def extract_json_array(text: str) -> str:
    """Locate the first balanced top-level JSON array in ``text``.

    Handles markdown fences and surrounding prose. Bracket matching is
    string-aware so ``]`` inside values does not terminate early.
    """
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:]
    start = cleaned.find("[")
    if start == -1:
        raise LLMOutputError("No JSON array found in model output.")
    depth, in_string, escape = 0, False, False
    for idx in range(start, len(cleaned)):
        char = cleaned[idx]
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth == 0:
                return cleaned[start : idx + 1]
    raise LLMOutputError("Unterminated JSON array in model output.")


def parse_test_cases(text: str) -> list[TestCaseDraft]:
    """Parse and validate model output into drafts.

    Raises:
        LLMOutputError: On malformed JSON, wrong top-level type, an empty
            array, or any per-item schema violation.
    """
    raw = extract_json_array(text)
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise LLMOutputError(f"Invalid JSON: {exc}") from exc
    if not isinstance(payload, list):
        raise LLMOutputError("Top-level JSON value must be an array.")
    if not payload:
        raise LLMOutputError("Model returned an empty test-case array.")
    drafts: list[TestCaseDraft] = []
    errors: list[str] = []
    for idx, item in enumerate(payload):
        try:
            drafts.append(TestCaseDraft.model_validate(item))
        except ValidationError as exc:
            errors.append(f"item[{idx}]: {exc.errors()[0].get('msg', 'invalid')}")
    if errors:
        raise LLMOutputError("Schema validation failed: " + "; ".join(errors[:5]))
    return drafts
