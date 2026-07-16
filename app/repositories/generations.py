"""Generation repository."""

from __future__ import annotations

from sqlalchemy import select

from app.core.exceptions import NotFoundError
from app.models import Generation
from app.repositories.base import BaseRepository, PageResult


class GenerationRepository(BaseRepository):
    def add(self, generation: Generation) -> Generation:
        self.db.add(generation)
        self.db.flush()
        return generation

    def get(self, generation_id: str) -> Generation:
        generation = self.db.get(Generation, generation_id)
        if generation is None:
            raise NotFoundError(f"Generation {generation_id} not found.")
        return generation

    def list_for_version(
        self, version_id: str, *, page: int, size: int
    ) -> PageResult[Generation]:
        stmt = (
            select(Generation)
            .where(Generation.version_id == version_id)
            .order_by(Generation.created_at.desc())
        )
        return self.paginate(stmt, page=page, size=size)

    def list_for_selection(
        self, selection_id: str, *, page: int, size: int
    ) -> PageResult[Generation]:
        stmt = (
            select(Generation)
            .where(Generation.selection_id == selection_id)
            .order_by(Generation.created_at.desc())
        )
        return self.paginate(stmt, page=page, size=size)

    def by_fingerprint(
        self, selection_id: str, fingerprint: str
    ) -> Generation | None:
        """Most recent COMPLETED generation matching this exact input."""
        from app.models import GenerationStatus

        return self.db.execute(
            select(Generation)
            .where(
                Generation.selection_id == selection_id,
                Generation.input_fingerprint == fingerprint,
                Generation.status == GenerationStatus.COMPLETED,
            )
            .order_by(Generation.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()
