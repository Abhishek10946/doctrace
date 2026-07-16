"""Unified search endpoint across nodes and test cases."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_search_service
from app.schemas.search import SearchResponse
from app.services.search import SearchService

router = APIRouter(prefix="/search", tags=["search"])


@router.get("", response_model=SearchResponse)
def search(
    q: Annotated[str, Query(min_length=2, max_length=200)],
    service: Annotated[SearchService, Depends(get_search_service)],
    scope: Literal["all", "nodes", "test_cases"] = "all",
    document_id: str | None = None,
    version_id: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> SearchResponse:
    """Substring search over parsed content and generated test cases."""
    return service.search(
        query=q, version_id=version_id, document_id=document_id,
        scope=scope, limit=limit,
    )
