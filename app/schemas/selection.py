"""Selection API schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class SelectionCreate(BaseModel):
    """A named, version-pinned set of node IDs."""

    name: str = Field(min_length=2, max_length=120)
    version_id: str
    node_ids: list[str] = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)


class SelectionItemOut(BaseModel):
    node_id: str
    position: int
    content_hash: str
    section_path: str | None
    node_type: str | None = None
    label: str | None = None
    heading: str | None = None
    #: Exact pinned text — populated when ``?resolve=true``.
    text: str | None = None


class SelectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    version_id: str
    name: str
    description: str | None
    created_at: datetime
    item_count: int = 0
    items: list[SelectionItemOut] = Field(default_factory=list)
