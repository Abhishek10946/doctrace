"""Document and version API schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class DocumentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    slug: str | None = Field(default=None, max_length=80)
    description: str | None = None


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    slug: str
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime


class VersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    document_id: str
    version_number: int
    label: str | None
    file_name: str
    file_sha256: str
    file_size: int
    page_count: int
    ocr_page_count: int
    created_at: datetime


class VersionDetailOut(VersionOut):
    parser_meta: dict[str, Any] | None = None
    node_counts: dict[str, int] = Field(default_factory=dict)
    title: str | None = None


class IngestResponse(BaseModel):
    """Returned by version upload: what was ingested and what changed."""

    document: DocumentOut
    version: VersionDetailOut
    diff_summary: dict[str, int] | None = None
    reconciliation: dict[str, int] | None = None
    warnings: list[str] = Field(default_factory=list)
