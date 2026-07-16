"""Direct diff resources (by id) with paged change listings."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import DB
from app.api.pagination import PageParam, SizeParam, to_page
from app.models import ChangeType
from app.repositories.diffs import DiffRepository
from app.schemas.common import Page
from app.schemas.diff import ChangeOut, DiffOut

router = APIRouter(prefix="/diffs", tags=["diffs"])


@router.get("/{diff_id}", response_model=DiffOut)
def get_diff(diff_id: str, db: DB) -> DiffOut:
    return DiffOut.model_validate(DiffRepository(db).get(diff_id))


@router.get("/{diff_id}/changes", response_model=Page[ChangeOut])
def list_changes(
    diff_id: str,
    db: DB,
    change_type: ChangeType | None = None,
    page: PageParam = 1,
    size: SizeParam = 50,
) -> Page[ChangeOut]:
    repo = DiffRepository(db)
    repo.get(diff_id)
    result = repo.changes_for(diff_id, change_type=change_type, page=page, size=size)
    return to_page(result, ChangeOut)
