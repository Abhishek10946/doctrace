"""Selection API: create, resolve, and generate from version-pinned sets."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import DB, get_generation_service, get_selection_service
from app.api.pagination import PageParam, SizeParam, to_page
from app.repositories.generations import GenerationRepository
from app.repositories.test_cases import TestCaseRepository
from app.schemas.common import Page
from app.schemas.generation import (
    GenerationDetailOut,
    GenerationOut,
    GenerationRequest,
)
from app.schemas.selection import SelectionCreate, SelectionOut
from app.schemas.test_case import TestCaseOut
from app.services.generations import GenerationService
from app.services.selections import SelectionService

router = APIRouter(prefix="/selections", tags=["selections"])

Selections = Annotated[SelectionService, Depends(get_selection_service)]
Generations = Annotated[GenerationService, Depends(get_generation_service)]


@router.post("", response_model=SelectionOut, status_code=status.HTTP_201_CREATED)
def create_selection(payload: SelectionCreate, service: Selections) -> SelectionOut:
    """Create a named selection pinned to exact node+version pairs."""
    selection = service.create(payload)
    return service.to_out(selection, resolve=False)


@router.get("", response_model=Page[SelectionOut])
def list_selections(
    service: Selections,
    document_id: str | None = None,
    version_id: str | None = None,
    page: PageParam = 1,
    size: SizeParam = 20,
) -> Page[SelectionOut]:
    result = service.repo.list(
        document_id=document_id, version_id=version_id, page=page, size=size
    )
    out = to_page(result, SelectionOut)
    out.items = [service.to_out(s, resolve=False) for s in result.items]
    return out


@router.get("/{selection_id}", response_model=SelectionOut)
def get_selection(
    selection_id: str,
    service: Selections,
    resolve: Annotated[
        bool,
        Query(description="Resolve items to the exact pinned node text"),
    ] = True,
) -> SelectionOut:
    """Fetch a selection; with ``resolve`` the exact original text returns
    unchanged no matter how many versions were ingested since."""
    return service.to_out(service.repo.get(selection_id), resolve=resolve)


@router.post(
    "/{selection_id}/generations",
    response_model=GenerationDetailOut,
    status_code=status.HTTP_201_CREATED,
)
def generate_test_cases(
    selection_id: str, request: GenerationRequest, service: Generations
) -> GenerationDetailOut:
    """Generate 3–5 QA test cases from the selection via the configured LLM.

    Duplicate policy: identical inputs return the previous completed
    generation with ``reused=true``; pass ``force=true`` to re-run anyway.
    """
    generation, reused = service.generate_for_selection(
        selection_id,
        force=request.force,
        min_cases=request.min_cases,
        max_cases=request.max_cases,
    )
    cases = TestCaseRepository(service.db).list(
        generation_id=generation.id, page=1, size=100
    )
    detail = GenerationDetailOut.model_validate(generation)
    detail.reused = reused
    detail.test_cases = [TestCaseOut.model_validate(c) for c in cases.items]
    return detail


@router.get("/{selection_id}/generations", response_model=Page[GenerationOut])
def list_generations(
    selection_id: str,
    service: Selections,
    db: DB,
    page: PageParam = 1,
    size: SizeParam = 20,
) -> Page[GenerationOut]:
    service.repo.get(selection_id)
    result = GenerationRepository(db).list_for_selection(
        selection_id, page=page, size=size
    )
    return to_page(result, GenerationOut)


@router.get("/{selection_id}/test-cases", response_model=Page[TestCaseOut])
def list_selection_test_cases(
    selection_id: str,
    service: Selections,
    db: DB,
    page: PageParam = 1,
    size: SizeParam = 20,
) -> Page[TestCaseOut]:
    """Retrieval API: previously generated cases for this selection."""
    service.repo.get(selection_id)
    result = TestCaseRepository(db).list(
        selection_id=selection_id, page=page, size=size
    )
    return to_page(result, TestCaseOut)
