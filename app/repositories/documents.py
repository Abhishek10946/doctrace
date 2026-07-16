"""Document and DocumentVersion repositories."""

from __future__ import annotations

from sqlalchemy import func, select

from app.core.exceptions import NotFoundError
from app.models import Document, DocumentVersion
from app.repositories.base import BaseRepository, PageResult


class DocumentRepository(BaseRepository):
    def create(self, *, name: str, slug: str, description: str | None) -> Document:
        document = Document(name=name, slug=slug, description=description)
        self.db.add(document)
        self.db.flush()
        return document

    def get(self, document_id: str) -> Document:
        document = self.db.get(Document, document_id)
        if document is None:
            raise NotFoundError(f"Document {document_id} not found.")
        return document

    def get_by_slug(self, slug: str) -> Document | None:
        return self.db.execute(
            select(Document).where(Document.slug == slug)
        ).scalar_one_or_none()

    def list(self, *, page: int, size: int) -> PageResult[Document]:
        stmt = select(Document).order_by(Document.created_at.desc())
        return self.paginate(stmt, page=page, size=size)

    def reserve_tc_sequences(self, document: Document, count: int) -> list[int]:
        """Atomically reserve ``count`` sequential TC numbers for a document."""
        start = document.tc_sequence + 1
        document.tc_sequence += count
        self.db.flush()
        return list(range(start, start + count))


class VersionRepository(BaseRepository):
    def create(self, **kwargs: object) -> DocumentVersion:
        version = DocumentVersion(**kwargs)
        self.db.add(version)
        self.db.flush()
        return version

    def get(self, version_id: str) -> DocumentVersion:
        version = self.db.get(DocumentVersion, version_id)
        if version is None:
            raise NotFoundError(f"Version {version_id} not found.")
        return version

    def list_for_document(self, document_id: str) -> list[DocumentVersion]:
        return list(
            self.db.execute(
                select(DocumentVersion)
                .where(DocumentVersion.document_id == document_id)
                .order_by(DocumentVersion.version_number)
            ).scalars()
        )

    def latest_for_document(self, document_id: str) -> DocumentVersion | None:
        return self.db.execute(
            select(DocumentVersion)
            .where(DocumentVersion.document_id == document_id)
            .order_by(DocumentVersion.version_number.desc())
            .limit(1)
        ).scalar_one_or_none()

    def by_number(self, document_id: str, number: int) -> DocumentVersion:
        version = self.db.execute(
            select(DocumentVersion).where(
                DocumentVersion.document_id == document_id,
                DocumentVersion.version_number == number,
            )
        ).scalar_one_or_none()
        if version is None:
            raise NotFoundError(f"Version {number} not found for document {document_id}.")
        return version

    def next_version_number(self, document_id: str) -> int:
        current = self.db.execute(
            select(func.max(DocumentVersion.version_number)).where(
                DocumentVersion.document_id == document_id
            )
        ).scalar_one()
        return (current or 0) + 1

    def find_by_sha(self, document_id: str, sha256: str) -> DocumentVersion | None:
        return self.db.execute(
            select(DocumentVersion).where(
                DocumentVersion.document_id == document_id,
                DocumentVersion.file_sha256 == sha256,
            )
        ).scalar_one_or_none()
