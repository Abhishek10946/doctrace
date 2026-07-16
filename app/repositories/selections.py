"""Selection repository."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.exceptions import NotFoundError
from app.models import Selection, SelectionItem
from app.repositories.base import BaseRepository, PageResult


class SelectionRepository(BaseRepository):
    def create(
        self, selection: Selection, items: list[SelectionItem]
    ) -> Selection:
        self.db.add(selection)
        self.db.flush()
        for item in items:
            item.selection_id = selection.id
            self.db.add(item)
        self.db.flush()
        return selection

    def get(self, selection_id: str) -> Selection:
        selection = self.db.execute(
            select(Selection)
            .options(selectinload(Selection.items))
            .where(Selection.id == selection_id)
        ).scalar_one_or_none()
        if selection is None:
            raise NotFoundError(f"Selection {selection_id} not found.")
        return selection

    def by_name(self, document_id: str, name: str) -> Selection | None:
        return self.db.execute(
            select(Selection).where(
                Selection.document_id == document_id, Selection.name == name
            )
        ).scalar_one_or_none()

    def list(
        self,
        document_id: str | None = None,
        version_id: str | None = None,
        page: int = 1,
        size: int = 20,
    ) -> PageResult[Selection]:
        stmt = select(Selection).options(selectinload(Selection.items))
        if document_id:
            stmt = stmt.where(Selection.document_id == document_id)
        if version_id:
            stmt = stmt.where(Selection.version_id == version_id)
        stmt = stmt.order_by(Selection.created_at.desc())
        return self.paginate(stmt, page=page, size=size)
