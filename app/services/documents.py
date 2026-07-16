"""Document/version read-side service."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError
from app.models import Document, DocumentVersion, NodeType
from app.repositories.base import PageResult
from app.repositories.documents import DocumentRepository, VersionRepository
from app.repositories.nodes import NodeRepository
from app.schemas.document import DocumentCreate, VersionDetailOut, VersionOut
from app.utils.ids import slugify


class DocumentService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.documents = DocumentRepository(db)
        self.versions = VersionRepository(db)
        self.nodes = NodeRepository(db)

    def create(self, payload: DocumentCreate) -> Document:
        slug = payload.slug or slugify(payload.name)
        if self.documents.get_by_slug(slug) is not None:
            raise ConflictError(f"A document with slug '{slug}' already exists.")
        return self.documents.create(
            name=payload.name, slug=slug, description=payload.description
        )

    def get(self, document_id: str) -> Document:
        return self.documents.get(document_id)

    def list(self, *, page: int, size: int) -> PageResult[Document]:
        return self.documents.list(page=page, size=size)

    def list_versions(self, document_id: str) -> list[VersionOut]:
        self.documents.get(document_id)
        return [
            VersionOut.model_validate(v)
            for v in self.versions.list_for_document(document_id)
        ]

    def version_detail(self, version: DocumentVersion) -> VersionDetailOut:
        detail = VersionDetailOut.model_validate(version)
        detail.node_counts = self.nodes.counts_by_type(version.id)
        for root in self.nodes.roots_for_version(version.id):
            root_type = root.node_type.value if hasattr(root.node_type, "value") else root.node_type
            if root_type == NodeType.TITLE.value:
                detail.title = root.text
                break
        return detail
