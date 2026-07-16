"""Repository base: shared session plumbing and pagination helper."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Generic, TypeVar

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

T = TypeVar("T")


@dataclass(slots=True)
class PageResult(Generic[T]):
    items: list[T]
    total: int
    page: int
    size: int


class BaseRepository:
    """All repositories receive an externally-managed session.

    Transaction boundaries belong to the request/service layer (the
    ``get_db`` dependency commits or rolls back); repositories only
    ``flush`` when they need generated state visible inside the unit of
    work.
    """

    def __init__(self, db: Session) -> None:
        self.db = db

    def paginate(self, stmt: Select, *, page: int, size: int) -> PageResult:
        """Execute ``stmt`` with count + offset/limit pagination."""
        total = self.db.execute(
            select(func.count()).select_from(stmt.order_by(None).subquery())
        ).scalar_one()
        items = list(
            self.db.execute(stmt.offset((page - 1) * size).limit(size)).scalars().all()
        )
        return PageResult(items=items, total=total, page=page, size=size)
