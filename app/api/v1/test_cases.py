"""Test-case retrieval, lifecycle updates, and traceability."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import DB, get_test_case_service
from app.api.pagination import PageParam, SizeParam, to_page
from app.models import TestCasePriority, TestCaseStatus, TestCaseType
from app.repositories.test_cases import TestCaseRepository
from app.schemas.common import Page
from app.schemas.test_case import TestCaseOut, TestCaseUpdate, TraceOut
from app.services.test_cases import TestCaseService

router = APIRouter(prefix="/test-cases", tags=["test-cases"])

Cases = Annotated[TestCaseService, Depends(get_test_case_service)]


@router.get("", response_model=Page[TestCaseOut])
def list_test_cases(
    db: DB,
    document_id: str | None = None,
    selection_id: str | None = None,
    node_id: Annotated[
        str | None,
        Query(description="Cases generated from this source node"),
    ] = None,
    origin_version_id: str | None = None,
    generation_id: str | None = None,
    status_filter: Annotated[TestCaseStatus | None, Query(alias="status")] = None,
    priority: TestCasePriority | None = None,
    case_type: TestCaseType | None = None,
    needs_attention: Annotated[
        bool, Query(description="Only stale + orphaned cases")
    ] = False,
    q: Annotated[str | None, Query(max_length=200)] = None,
    page: PageParam = 1,
    size: SizeParam = 20,
) -> Page[TestCaseOut]:
    """Retrieval API: filter by selection, source node, status, and more.

    The ``status`` field on each row is the materialised staleness flag
    refreshed at every ingest; fetch a single case for the authoritative
    chain-walked verdict.
    """
    result = TestCaseRepository(db).list(
        document_id=document_id,
        selection_id=selection_id,
        node_id=node_id,
        origin_version_id=origin_version_id,
        generation_id=generation_id,
        status=status_filter,
        priority=priority,
        case_type=case_type,
        query=q,
        needs_attention=needs_attention,
        page=page,
        size=size,
    )
    return to_page(result, TestCaseOut)


@router.get("/{case_id}", response_model=TestCaseOut)
def get_test_case(
    case_id: str,
    service: Cases,
    verify: Annotated[
        bool,
        Query(
            description=(
                "Compute the authoritative staleness verdict at retrieval "
                "time (walks the stored version chain)"
            )
        ),
    ] = True,
) -> TestCaseOut:
    return service.to_out(service.get(case_id), verify=verify)


@router.patch("/{case_id}", response_model=TestCaseOut)
def update_test_case(
    case_id: str, patch: TestCaseUpdate, service: Cases
) -> TestCaseOut:
    """Manual lifecycle control: retire, re-activate, or retitle a case."""
    return service.to_out(service.update(case_id, patch), verify=False)


@router.get("/{case_id}/trace", response_model=TraceOut)
def trace_test_case(case_id: str, service: Cases) -> TraceOut:
    """Provenance: origin text vs. what stands in the latest version."""
    return service.trace(case_id)
