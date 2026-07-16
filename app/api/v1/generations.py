"""Generation records: audit view of past LLM runs and their cases."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import DB
from app.repositories.generations import GenerationRepository
from app.repositories.test_cases import TestCaseRepository
from app.schemas.generation import GenerationDetailOut
from app.schemas.test_case import TestCaseOut

router = APIRouter(prefix="/generations", tags=["generations"])


@router.get("/{generation_id}", response_model=GenerationDetailOut)
def get_generation(generation_id: str, db: DB) -> GenerationDetailOut:
    generation = GenerationRepository(db).get(generation_id)
    cases = TestCaseRepository(db).list(generation_id=generation_id, page=1, size=500)
    detail = GenerationDetailOut.model_validate(generation)
    detail.test_cases = [TestCaseOut.model_validate(c) for c in cases.items]
    return detail
