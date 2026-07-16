"""Diff and change API schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.models.enums import ChangeType, NodeType


class ChangeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    change_type: ChangeType
    node_type: NodeType
    old_node_id: str | None
    new_node_id: str | None
    section_path: str | None
    similarity: float | None
    detail: dict[str, Any] | None


class DiffOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    from_version_id: str
    to_version_id: str
    summary: dict[str, int]
    created_at: datetime


class DiffDetailOut(DiffOut):
    from_version_number: int
    to_version_number: int
    changes: list[ChangeOut]
