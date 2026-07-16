"""Test-case service: retrieval enrichment, lifecycle updates, tracing."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import ValidationAppError
from app.core.logging import get_logger
from app.db.document_store import DocumentStore
from app.models import Node, TestCase, TestCaseStatus
from app.repositories.documents import VersionRepository
from app.repositories.nodes import NodeRepository
from app.repositories.test_cases import TestCaseRepository
from app.schemas.test_case import (
    StalenessOut,
    TestCaseOut,
    TestCaseUpdate,
    TraceEntryOut,
    TraceOut,
    TraceSideOut,
)
from app.services.staleness import StalenessService, severity_for
from app.traceability.resolver import resolve_node
from app.utils.text import truncate

logger = get_logger("services.test_cases")


class TestCaseService:
    def __init__(self, db: Session, settings: Settings, store: DocumentStore) -> None:
        self.db = db
        self.settings = settings
        self.store = store
        self.repo = TestCaseRepository(db)
        self.nodes = NodeRepository(db)
        self.versions = VersionRepository(db)
        self.staleness = StalenessService(db, settings, store)

    def get(self, case_id: str) -> TestCase:
        return self.repo.get(case_id)

    def to_out(self, case: TestCase, *, verify: bool = False) -> TestCaseOut:
        out = TestCaseOut.model_validate(case)
        if verify:
            out.staleness = StalenessOut.model_validate(
                self.staleness.evaluate_case(case)
            )
        return out

    def update(self, case_id: str, patch: TestCaseUpdate) -> TestCase:
        case = self.repo.get(case_id)
        if patch.status is not None:
            allowed = {TestCaseStatus.ACTIVE, TestCaseStatus.RETIRED}
            if patch.status not in allowed:
                raise ValidationAppError(
                    "Only 'active' (re-activate) and 'retired' can be set "
                    "manually; 'stale'/'orphaned' are computed by the system."
                )
            case.status = patch.status
            if patch.status is TestCaseStatus.ACTIVE:
                case.stale_reason = None
        if patch.title is not None:
            case.title = patch.title
        self.db.flush()
        return case

    def trace(self, case_id: str) -> TraceOut:
        """Origin vs. current content for every source node of the case."""
        case = self.repo.get(case_id)
        ordered = self.versions.list_for_document(case.document_id)
        latest = ordered[-1] if ordered else None
        origin_version = next(
            (v for v in ordered if v.id == case.origin_version_id), None
        )
        verdict = self.staleness.evaluate_case(case)

        current_ids = [
            n["current_node_id"]
            for n in verdict["source_nodes"]
            if n.get("current_node_id")
        ]
        current_nodes: dict[str, Node] = {
            n.id: n for n in self.nodes.by_ids(current_ids)
        }

        entries: list[TraceEntryOut] = []
        for link, node_verdict in zip(case.source_nodes, verdict["source_nodes"]):
            origin_side = TraceSideOut(
                version_id=case.origin_version_id,
                version_number=origin_version.version_number if origin_version else None,
                node_id=link.node_id,
                section_path=link.section_path_snapshot,
                excerpt=link.excerpt,
                content_hash=link.content_hash_snapshot,
                exists=True,
            )
            current_node = current_nodes.get(node_verdict.get("current_node_id") or "")
            current_side = TraceSideOut(
                version_id=latest.id if latest else None,
                version_number=latest.version_number if latest else None,
                node_id=current_node.id if current_node else None,
                section_path=(
                    (current_node.meta or {}).get("section_path")
                    if current_node
                    else None
                ),
                excerpt=truncate(current_node.text, 240) if current_node else None,
                content_hash=current_node.content_hash if current_node else None,
                exists=current_node is not None,
            )
            entries.append(
                TraceEntryOut(
                    origin=origin_side,
                    current=current_side,
                    status=node_verdict["status"],
                    min_similarity=node_verdict["min_similarity"],
                    severity=node_verdict["severity"],
                    hops=node_verdict["hops"],
                )
            )
        return TraceOut(
            test_case_id=case.id,
            external_key=case.external_key,
            selection_id=case.selection_id,
            generation_id=case.generation_id,
            status=TestCaseStatus(case.status),
            stale_reason=case.stale_reason,
            verdict=verdict["verdict"],
            origin_version_id=case.origin_version_id,
            origin_version_number=(
                origin_version.version_number if origin_version else None
            ),
            latest_version_id=latest.id if latest else None,
            latest_version_number=latest.version_number if latest else None,
            entries=entries,
        )
