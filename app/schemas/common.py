"""Cross-cutting API schemas: pagination envelope and error shape."""

from __future__ import annotations

from typing import Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    """Standard offset pagination envelope."""

    items: list[T]
    total: int
    page: int = Field(ge=1)
    size: int = Field(ge=1)

    @property
    def pages(self) -> int:
        return max(1, -(-self.total // self.size))


class ErrorPayload(BaseModel):
    code: str
    message: str
    detail: object | None = None


class ErrorEnvelope(BaseModel):
    """All non-2xx responses use this envelope."""

    error: ErrorPayload
