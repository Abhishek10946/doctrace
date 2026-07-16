"""VersionDiff and Change repositories."""

from __future__ import annotations

from sqlalchemy import select

from app.core.exceptions import NotFoundError
from app.models import Change, ChangeType, VersionDiff
from app.repositories.base import BaseRepository, PageResult


class DiffRepository(BaseRepository):
    def create(self, diff: VersionDiff, changes: list[Change]) -> VersionDiff:
        self.db.add(diff)
        self.db.flush()
        for change in changes:
            change.diff_id = diff.id
        self.db.add_all(changes)
        self.db.flush()
        return diff

    def get(self, diff_id: str) -> VersionDiff:
        diff = self.db.get(VersionDiff, diff_id)
        if diff is None:
            raise NotFoundError(f"Diff {diff_id} not found.")
        return diff

    def by_pair(self, from_version_id: str, to_version_id: str) -> VersionDiff | None:
        return self.db.execute(
            select(VersionDiff).where(
                VersionDiff.from_version_id == from_version_id,
                VersionDiff.to_version_id == to_version_id,
            )
        ).scalar_one_or_none()

    def changes_for(
        self,
        diff_id: str,
        *,
        change_type: ChangeType | None,
        page: int,
        size: int,
    ) -> PageResult[Change]:
        stmt = select(Change).where(Change.diff_id == diff_id)
        if change_type is not None:
            stmt = stmt.where(Change.change_type == change_type)
        stmt = stmt.order_by(Change.change_type, Change.id)
        return self.paginate(stmt, page=page, size=size)
