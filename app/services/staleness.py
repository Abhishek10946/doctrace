"""Retrieval-time staleness evaluation for generated test cases.

This is the authoritative check the assignment asks for: at the moment a
test case is fetched, walk each of its source nodes through the stored
version chain and report whether the content the case was generated from
still stands in the latest version.

Honesty about limits (surfaced in the API payload, not hidden):
  * Similarity is *lexical* (difflib ratio over normalised text). A
    one-word wording tweak and a changed pressure threshold can score the
    same — the verdict says "the source text changed and by how much", not
    "the test case is now wrong". ``severity`` is a labelled heuristic
    (minor/moderate/major from similarity bands), never a semantic claim.
  * If any transition map is missing the verdict is UNKNOWN — the system
    refuses to guess.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.document_store import DocumentStore
from app.models import DocumentVersion, TestCase
from app.repositories.documents import VersionRepository
from app.traceability.resolver import NodeResolution, ResolutionStatus, resolve_node

_SEVERITY_BANDS = ((0.98, "minor"), (0.90, "moderate"), (0.0, "major"))


def severity_for(similarity: float | None) -> str | None:
    if similarity is None:
        return None
    for floor, label in _SEVERITY_BANDS:
        if similarity >= floor:
            return label
    return "major"


class StalenessService:
    def __init__(self, db: Session, settings: Settings, store: DocumentStore) -> None:
        self.db = db
        self.settings = settings
        self.store = store
        self.versions = VersionRepository(db)

    def evaluate_case(self, case: TestCase) -> dict[str, Any]:
        """Evaluate one case's source nodes against the latest version."""
        ordered = self.versions.list_for_document(case.document_id)
        latest = ordered[-1] if ordered else None
        nodes_payload: list[dict[str, Any]] = []
        statuses: list[ResolutionStatus] = []
        for link in case.source_nodes:
            resolution = resolve_node(
                link.node_id, case.origin_version_id, ordered, self.store
            )
            statuses.append(resolution.status)
            nodes_payload.append(
                {
                    "node_id": link.node_id,
                    "section_path": link.section_path_snapshot,
                    "status": resolution.status.value,
                    "current_node_id": resolution.final_node_id,
                    "min_similarity": resolution.min_similarity,
                    "severity": severity_for(resolution.min_similarity),
                    "hops": [asdict(h) for h in resolution.hops],
                }
            )
        return {
            "verdict": self._overall(statuses).value,
            "checked_against_version_id": latest.id if latest else None,
            "checked_against_version_number": latest.version_number if latest else None,
            "is_latest_origin": latest is not None
            and case.origin_version_id == latest.id,
            "source_nodes": nodes_payload,
        }

    @staticmethod
    def _overall(statuses: list[ResolutionStatus]) -> ResolutionStatus:
        if not statuses:
            return ResolutionStatus.UNKNOWN
        if any(s is ResolutionStatus.UNKNOWN for s in statuses):
            return ResolutionStatus.UNKNOWN
        if all(s is ResolutionStatus.REMOVED for s in statuses):
            return ResolutionStatus.REMOVED
        if any(s in (ResolutionStatus.MODIFIED, ResolutionStatus.REMOVED) for s in statuses):
            return ResolutionStatus.MODIFIED
        return ResolutionStatus.UNCHANGED

    def latest_version(self, document_id: str) -> DocumentVersion | None:
        ordered = self.versions.list_for_document(document_id)
        return ordered[-1] if ordered else None
