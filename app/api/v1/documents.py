"""Document lifecycle: creation, listing, version upload (ingestion), diffs."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status

from app.api.deps import DB, get_diff_service, get_document_service, get_ingestion_service
from app.api.pagination import PageParam, SizeParam, to_page
from app.core.exceptions import NotFoundError
from app.models import ChangeType, NodeType, TestCasePriority, TestCaseStatus, TestCaseType
from app.repositories.documents import VersionRepository
from app.repositories.nodes import NodeRepository
from app.repositories.diffs import DiffRepository
from app.repositories.test_cases import TestCaseRepository
from app.schemas.common import Page
from app.schemas.diff import ChangeOut, DiffDetailOut
from app.schemas.node import NodeOut
from app.schemas.document import (
    DocumentCreate,
    DocumentOut,
    IngestResponse,
    VersionOut,
)
from app.schemas.test_case import TestCaseOut
from app.services.diffs import DiffService
from app.services.documents import DocumentService
from app.services.ingestion import IngestionService

router = APIRouter(prefix="/documents", tags=["documents"])

Docs = Annotated[DocumentService, Depends(get_document_service)]
Ingest = Annotated[IngestionService, Depends(get_ingestion_service)]
Diffs = Annotated[DiffService, Depends(get_diff_service)]


@router.post("", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
def create_document(payload: DocumentCreate, service: Docs) -> DocumentOut:
    """Register a logical document ahead of its first version upload."""
    return DocumentOut.model_validate(service.create(payload))


@router.get("", response_model=Page[DocumentOut])
def list_documents(
    service: Docs, page: PageParam = 1, size: SizeParam = 20
) -> Page[DocumentOut]:
    return to_page(service.list(page=page, size=size), DocumentOut)


@router.get("/{document_id}", response_model=DocumentOut)
def get_document(document_id: str, service: Docs) -> DocumentOut:
    return DocumentOut.model_validate(service.get(document_id))


@router.get("/{document_id}/versions", response_model=list[VersionOut])
def list_versions(document_id: str, service: Docs) -> list[VersionOut]:
    return service.list_versions(document_id)


@router.post(
    "/{document_id}/versions",
    response_model=IngestResponse,
    status_code=status.HTTP_201_CREATED,
)
def upload_version(
    document_id: str,
    service: Ingest,
    docs: Docs,
    file: Annotated[UploadFile, File(description="PDF file")],
    label: Annotated[str | None, Form()] = None,
    force: Annotated[bool, Query(description="Ingest even if content is a duplicate")] = False,
) -> IngestResponse:
    """Ingest a PDF as the next version of an existing document.

    Runs the full pipeline: parse + OCR, hierarchy persistence, diff against
    the previous version, and staleness reconciliation of test cases.
    """
    outcome = service.ingest(
        stream=file.file,
        file_name=file.filename or "upload.pdf",
        document_id=document_id,
        label=label,
        force=force,
    )
    return IngestResponse(
        document=DocumentOut.model_validate(outcome.document),
        version=docs.version_detail(outcome.version),
        diff_summary=outcome.diff_summary,
        reconciliation=outcome.reconciliation,
        warnings=outcome.warnings,
    )


@router.get("/{document_id}/sections", response_model=list[NodeOut])
def list_sections(
    document_id: str,
    db: DB,
    docs: Docs,
    version: Annotated[
        str,
        Query(
            description="Version number, or 'latest' (default)",
            pattern=r"^(latest|\d+)$",
        ),
    ] = "latest",
) -> list[NodeOut]:
    """Top-level sections of a document version (Browse API #1).

    Returns the root heading nodes — for the CT-200 manual that is the
    document title node; its child sections are one call away via
    /nodes/{id} or /versions/{id}/tree.
    """
    document = docs.documents.get(document_id)
    versions = VersionRepository(db)
    resolved = (
        versions.latest_for_document(document.id)
        if version == "latest"
        else versions.by_number(document.id, int(version))
    )
    if resolved is None:
        raise NotFoundError(f"Document {document_id} has no versions yet.")
    roots = NodeRepository(db).roots_for_version(resolved.id)
    out: list[NodeOut] = []
    for root in roots:
        out.append(NodeOut.model_validate(root))
        if NodeType(root.node_type) is NodeType.TITLE:
            out.extend(
                NodeOut.model_validate(child)
                for child in NodeRepository(db).children_of(root.id)
                if NodeType(child.node_type) in NodeType.heading_types()
            )
    return out


@router.get("/{document_id}/diff", response_model=DiffDetailOut)
def diff_versions(
    document_id: str,
    docs: Docs,
    diffs: Diffs,
    from_version: Annotated[int, Query(ge=1)],
    to_version: Annotated[int, Query(ge=1)],
    change_type: ChangeType | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> DiffDetailOut:
    """Compare any two versions of a document (computed lazily, then cached)."""
    document = docs.get(document_id)
    diff, from_v, to_v = diffs.between_numbers(document, from_version, to_version)
    changes = DiffRepository(diffs.db).changes_for(
        diff.id, change_type=change_type, page=1, size=limit
    )
    return DiffDetailOut(
        id=diff.id,
        document_id=diff.document_id,
        from_version_id=diff.from_version_id,
        to_version_id=diff.to_version_id,
        summary=diff.summary,
        created_at=diff.created_at,
        from_version_number=from_v.version_number,
        to_version_number=to_v.version_number,
        changes=[ChangeOut.model_validate(c) for c in changes.items],
    )


@router.get("/{document_id}/stale-test-cases", response_model=Page[TestCaseOut])
def stale_test_cases(
    document_id: str,
    docs: Docs,
    status_filter: Annotated[
        TestCaseStatus | None,
        Query(alias="status", description="Default: stale + orphaned"),
    ] = None,
    priority: TestCasePriority | None = None,
    case_type: TestCaseType | None = None,
    page: PageParam = 1,
    size: SizeParam = 20,
) -> Page[TestCaseOut]:
    """Test cases invalidated by newer versions of this document."""
    docs.get(document_id)
    repo = TestCaseRepository(docs.db)
    result = repo.list(
        document_id=document_id,
        status=status_filter,
        needs_attention=status_filter is None,
        priority=priority,
        case_type=case_type,
        page=page,
        size=size,
    )
    return to_page(result, TestCaseOut)
