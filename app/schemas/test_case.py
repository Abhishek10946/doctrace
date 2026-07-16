"""Test case, staleness, and trace API schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import TestCasePriority, TestCaseStatus, TestCaseType


class SourceNodeOut(BaseModel):
    """One source node a case was generated from (frozen snapshot)."""

    model_config = ConfigDict(from_attributes=True)

    node_id: str
    section_path: str | None = Field(default=None, alias="section_path_snapshot")
    content_hash: str = Field(alias="content_hash_snapshot")
    excerpt: str | None = None


class StalenessNodeOut(BaseModel):
    """Retrieval-time verdict for one source node."""

    node_id: str
    section_path: str | None
    status: str
    current_node_id: str | None
    min_similarity: float | None
    severity: str | None
    hops: list[dict[str, Any]] = Field(default_factory=list)


class StalenessOut(BaseModel):
    """Authoritative, computed-at-retrieval staleness verdict."""

    verdict: str
    checked_against_version_id: str | None
    checked_against_version_number: int | None
    is_latest_origin: bool
    source_nodes: list[StalenessNodeOut] = Field(default_factory=list)


class TestCaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: str
    document_id: str
    selection_id: str
    generation_id: str
    external_key: str
    title: str
    preconditions: list[str]
    steps: list[str]
    expected_result: str
    priority: TestCasePriority
    case_type: TestCaseType
    #: Materialised flag, refreshed at each ingest (fast filterable signal).
    status: TestCaseStatus
    stale_reason: str | None
    origin_version_id: str
    checked_against_version_id: str | None
    source_nodes: list[SourceNodeOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
    #: Populated on single-case fetches: the live, chain-walked verdict.
    staleness: StalenessOut | None = None


class TestCaseUpdate(BaseModel):
    status: TestCaseStatus | None = None
    title: str | None = Field(default=None, min_length=5, max_length=300)


class TraceSideOut(BaseModel):
    """One end of the origin→current trace for a single source node."""

    version_id: str | None = None
    version_number: int | None = None
    node_id: str | None = None
    section_path: str | None = None
    excerpt: str | None = None
    content_hash: str | None = None
    exists: bool = False


class TraceEntryOut(BaseModel):
    """Origin vs. current comparison for one source node of a case."""

    origin: TraceSideOut
    current: TraceSideOut
    status: str
    min_similarity: float | None = None
    severity: str | None = None
    hops: list[dict[str, Any]] = Field(default_factory=list)


class TraceOut(BaseModel):
    """Full provenance view for a test case."""

    test_case_id: str
    external_key: str
    selection_id: str
    generation_id: str
    status: TestCaseStatus
    stale_reason: str | None
    verdict: str
    origin_version_id: str
    origin_version_number: int | None
    latest_version_id: str | None
    latest_version_number: int | None
    entries: list[TraceEntryOut] = Field(default_factory=list)
