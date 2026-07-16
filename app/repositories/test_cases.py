"""TestCase repository: filtering (incl. by source node) and staleness writes."""

from __future__ import annotations

from sqlalchemy import or_, select

from app.core.exceptions import NotFoundError
from app.models import (
    TestCase,
    TestCasePriority,
    TestCaseSourceNode,
    TestCaseStatus,
    TestCaseType,
)
from app.repositories.base import BaseRepository, PageResult


class TestCaseRepository(BaseRepository):
    def get(self, case_id: str) -> TestCase:
        case = self.db.get(TestCase, case_id)
        if case is None:
            raise NotFoundError(f"Test case {case_id} not found.")
        return case

    def list(
        self,
        *,
        document_id: str | None = None,
        selection_id: str | None = None,
        node_id: str | None = None,
        origin_version_id: str | None = None,
        generation_id: str | None = None,
        status: TestCaseStatus | None = None,
        priority: TestCasePriority | None = None,
        case_type: TestCaseType | None = None,
        query: str | None = None,
        needs_attention: bool = False,
        page: int = 1,
        size: int = 20,
    ) -> PageResult[TestCase]:
        stmt = select(TestCase)
        if needs_attention:
            stmt = stmt.where(
                TestCase.status.in_([TestCaseStatus.STALE, TestCaseStatus.ORPHANED])
            )
        if document_id:
            stmt = stmt.where(TestCase.document_id == document_id)
        if selection_id:
            stmt = stmt.where(TestCase.selection_id == selection_id)
        if node_id:
            # "Fetch by node ID" — via the indexed source-node link table.
            stmt = stmt.where(
                TestCase.id.in_(
                    select(TestCaseSourceNode.test_case_id).where(
                        TestCaseSourceNode.node_id == node_id
                    )
                )
            )
        if origin_version_id:
            stmt = stmt.where(TestCase.origin_version_id == origin_version_id)
        if generation_id:
            stmt = stmt.where(TestCase.generation_id == generation_id)
        if status:
            stmt = stmt.where(TestCase.status == status)
        if priority:
            stmt = stmt.where(TestCase.priority == priority)
        if case_type:
            stmt = stmt.where(TestCase.case_type == case_type)
        if query:
            pattern = f"%{query}%"
            stmt = stmt.where(
                or_(
                    TestCase.title.ilike(pattern),
                    TestCase.expected_result.ilike(pattern),
                )
            )
        stmt = stmt.order_by(TestCase.sequence)
        return self.paginate(stmt, page=page, size=size)

    def evaluable_for_document(self, document_id: str) -> list[TestCase]:
        """Cases whose materialised staleness flag should track new versions.

        RETIRED cases are deliberately excluded: retirement is a human
        decision that reconciliation must not overwrite.
        """
        return list(
            self.db.execute(
                select(TestCase).where(
                    TestCase.document_id == document_id,
                    TestCase.status != TestCaseStatus.RETIRED,
                )
            ).scalars()
        )

    def search_across(
        self, *, query: str, document_ids: list[str] | None, limit: int
    ) -> tuple[list[TestCase], int]:
        from sqlalchemy import func

        pattern = f"%{query}%"
        base = or_(
            TestCase.title.ilike(pattern), TestCase.expected_result.ilike(pattern)
        )
        stmt = select(TestCase).where(base)
        count_stmt = select(func.count(TestCase.id)).where(base)
        if document_ids:
            stmt = stmt.where(TestCase.document_id.in_(document_ids))
            count_stmt = count_stmt.where(TestCase.document_id.in_(document_ids))
        total = self.db.execute(count_stmt).scalar_one()
        items = list(
            self.db.execute(stmt.order_by(TestCase.sequence).limit(limit)).scalars()
        )
        return items, total
