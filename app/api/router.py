"""Aggregated v1 API router."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    diffs,
    selections,
    documents,
    generations,
    health,
    nodes,
    search,
    test_cases,
    versions,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(documents.router)
api_router.include_router(versions.router)
api_router.include_router(selections.router)
api_router.include_router(nodes.router)
api_router.include_router(diffs.router)
api_router.include_router(generations.router)
api_router.include_router(test_cases.router)
api_router.include_router(search.router)
