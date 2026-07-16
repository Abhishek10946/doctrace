"""Unified search across parsed nodes and generated test cases."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.repositories.nodes import NodeRepository
from app.repositories.test_cases import TestCaseRepository
from app.schemas.search import NodeHit, SearchResponse, TestCaseHit
from app.services.adapters import section_path_of


def _excerpt_around(text: str, query: str, radius: int = 70) -> str:
    lowered = text.lower()
    idx = lowered.find(query.lower())
    if idx < 0:
        return text[: radius * 2].strip()
    start = max(0, idx - radius)
    end = min(len(text), idx + len(query) + radius)
    prefix = "\u2026" if start > 0 else ""
    suffix = "\u2026" if end < len(text) else ""
    return f"{prefix}{text[start:end].strip()}{suffix}"


class SearchService:
    def __init__(self, db: Session) -> None:
        self.nodes = NodeRepository(db)
        self.test_cases = TestCaseRepository(db)

    def search(
        self,
        *,
        query: str,
        version_id: str | None,
        document_id: str | None,
        scope: str,
        limit: int,
    ) -> SearchResponse:
        node_hits: list[NodeHit] = []
        case_hits: list[TestCaseHit] = []
        total_nodes = total_cases = 0
        document_ids = [document_id] if document_id else None

        if scope in ("all", "nodes"):
            nodes, total_nodes = self.nodes.search_across(
                query=query, version_id=version_id,
                document_ids=document_ids, limit=limit,
            )
            node_hits = [
                NodeHit(
                    id=node.id,
                    version_id=node.version_id,
                    node_type=str(node.node_type.value if hasattr(node.node_type, "value") else node.node_type),
                    section_path=section_path_of(node) or None,
                    excerpt=_excerpt_around(node.text, query),
                    page_start=node.page_start,
                )
                for node in nodes
            ]
        if scope in ("all", "test_cases"):
            cases, total_cases = self.test_cases.search_across(
                query=query, document_ids=document_ids, limit=limit
            )
            case_hits = [
                TestCaseHit(
                    id=case.id,
                    external_key=case.external_key,
                    title=case.title,
                    status=str(case.status.value if hasattr(case.status, "value") else case.status),
                    priority=str(case.priority.value if hasattr(case.priority, "value") else case.priority),
                )
                for case in cases
            ]
        return SearchResponse(
            query=query,
            node_hits=node_hits,
            test_case_hits=case_hits,
            total_nodes=total_nodes,
            total_test_cases=total_cases,
        )
