"""Generation and selection-suggestion API schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.enums import GenerationStatus
from app.schemas.test_case import TestCaseOut


class GenerationRequest(BaseModel):
    """Parameters for a generation run against one selection.

    ``force`` bypasses the duplicate-submission reuse policy and records a
    brand-new generation for identical inputs.
    """

    force: bool = False
    min_cases: int = Field(default=3, ge=1, le=5)
    max_cases: int = Field(default=5, ge=1, le=8)

    @model_validator(mode="after")
    def _range_ok(self) -> "GenerationRequest":
        if self.min_cases > self.max_cases:
            raise ValueError("min_cases cannot exceed max_cases")
        return self


class SelectionSuggestionOut(BaseModel):
    """One node the heuristic engine suggests including in a selection."""

    node_id: str
    node_type: str
    score: float
    reasons: list[str]
    excerpt: str


class GenerationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    version_id: str
    selection_id: str
    provider: str
    model: str
    prompt_version: str
    params: dict[str, Any]
    input_fingerprint: str
    status: GenerationStatus
    produced_cases: int
    attempts: int
    duration_ms: int
    error: str | None
    created_at: datetime


class GenerationDetailOut(GenerationOut):
    #: True when the duplicate policy returned a prior run instead of
    #: re-invoking the LLM.
    reused: bool = False
    test_cases: list[TestCaseOut] = Field(default_factory=list)
