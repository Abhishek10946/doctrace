"""Unified search API schemas."""

from __future__ import annotations

from pydantic import BaseModel


class NodeHit(BaseModel):
    kind: str = "node"
    id: str
    version_id: str
    node_type: str
    section_path: str | None
    excerpt: str
    page_start: int


class TestCaseHit(BaseModel):
    kind: str = "test_case"
    id: str
    external_key: str
    title: str
    status: str
    priority: str


class SearchResponse(BaseModel):
    query: str
    node_hits: list[NodeHit]
    test_case_hits: list[TestCaseHit]
    total_nodes: int
    total_test_cases: int
