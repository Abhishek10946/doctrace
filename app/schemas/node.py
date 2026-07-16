"""Node API schemas (flat and recursive tree forms)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ContentSource, NodeType


class NodeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    version_id: str
    parent_id: str | None
    node_type: NodeType
    level: int | None
    seq: int
    path: str
    label: str | None
    text: str
    page_start: int
    page_end: int
    source: ContentSource
    content_hash: str
    meta: dict[str, Any] | None = None


class NodeDetailOut(NodeOut):
    """Node plus children and optional heavy content from the store."""

    table_rows: list[list[str]] | None = None
    section_path: str | None = None
    children: list["NodeChildOut"] = Field(default_factory=list)


class NodeTreeOut(BaseModel):
    """Recursive tree projection for whole-document rendering."""

    id: str
    node_type: NodeType
    level: int | None
    label: str | None
    text: str
    page_start: int
    page_end: int
    children: list["NodeTreeOut"] = Field(default_factory=list)


NodeTreeOut.model_rebuild()


class NodeChildOut(BaseModel):
    """Compact child summary embedded in node detail."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    node_type: NodeType
    level: int | None
    label: str | None
    text: str
    content_hash: str


class NodeChangeEntryOut(BaseModel):
    """One stored diff record touching this node."""

    diff_id: str
    from_version_id: str
    to_version_id: str
    from_version_number: int | None = None
    to_version_number: int | None = None
    change_type: str
    similarity: float | None = None
    counterpart_node_id: str | None = None
    detail: dict[str, Any] = Field(default_factory=dict)


class NodeChangesOut(BaseModel):
    """Cross-version change status for one node (assignment: Browse API #4)."""

    node_id: str
    version_id: str
    version_number: int | None = None
    #: unchanged | modified | removed | unknown — vs the latest version.
    status_vs_latest: str
    latest_version_id: str | None = None
    latest_version_number: int | None = None
    current_node_id: str | None = None
    min_similarity: float | None = None
    severity: str | None = None
    changed: bool = False
    hops: list[dict[str, Any]] = Field(default_factory=list)
    changes: list[NodeChangeEntryOut] = Field(default_factory=list)
