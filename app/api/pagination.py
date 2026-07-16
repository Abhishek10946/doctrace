"""Pagination helpers shared by routers."""

from __future__ import annotations

from typing import Annotated, TypeVar

from fastapi import Query
from pydantic import BaseModel

from app.repositories.base import PageResult
from app.schemas.common import Page

M = TypeVar("M", bound=BaseModel)

PageParam = Annotated[int, Query(ge=1, description="1-based page number")]
SizeParam = Annotated[int, Query(ge=1, le=200, description="Items per page")]


def to_page(result: PageResult, model: type[M]) -> Page[M]:
    """Project a repository page of ORM rows into an API page of schemas."""
    return Page[model](  # type: ignore[valid-type]
        items=[model.model_validate(item) for item in result.items],
        total=result.total,
        page=result.page,
        size=result.size,
    )
