"""Diff service: computes, persists, and serves version comparisons."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import ValidationAppError
from app.core.logging import get_logger
from app.db.document_store import DocumentStore, diff_node_map_key
from app.diff.engine import DiffResult, compute_diff
from app.models import Change, Document, DocumentVersion, NodeType, VersionDiff
from app.repositories.diffs import DiffRepository
from app.repositories.documents import VersionRepository
from app.repositories.nodes import NodeRepository
from app.services.adapters import to_matchable

logger = get_logger("services.diffs")


class DiffService:
    def __init__(self, db: Session, settings: Settings, store: DocumentStore) -> None:
        self.db = db
        self.settings = settings
        self.store = store
        self.repo = DiffRepository(db)
        self.versions = VersionRepository(db)
        self.nodes = NodeRepository(db)

    def compute_and_store(
        self,
        document: Document,
        from_version: DocumentVersion,
        to_version: DocumentVersion,
    ) -> tuple[VersionDiff, DiffResult]:
        """Compute the diff between two versions and persist it (idempotent)."""
        existing = self.repo.by_pair(from_version.id, to_version.id)
        old_nodes = [
            to_matchable(n)
            for n in self.nodes.for_version(from_version.id)
            if n.node_type != NodeType.LIST_ITEM
        ]
        new_nodes = [
            to_matchable(n)
            for n in self.nodes.for_version(to_version.id)
            if n.node_type != NodeType.LIST_ITEM
        ]
        result = compute_diff(
            old_nodes,
            new_nodes,
            similarity_threshold=self.settings.match_similarity_threshold,
        )
        self._persist_node_map(from_version.id, to_version.id, result)
        if existing is not None:
            return existing, result

        diff = VersionDiff(
            document_id=document.id,
            from_version_id=from_version.id,
            to_version_id=to_version.id,
            summary=result.summary,
        )
        changes = [
            Change(
                diff_id="",  # set by repository
                change_type=record.change_type,
                node_type=NodeType(record.node_type),
                old_node_id=record.old_id,
                new_node_id=record.new_id,
                section_path=record.section_path,
                similarity=record.similarity,
                detail=record.detail,
            )
            for record in result.changes
        ]
        self.repo.create(diff, changes)
        logger.info(
            "Diff v%d -> v%d stored: %s",
            from_version.version_number, to_version.version_number, result.summary,
        )
        return diff, result

    def between_numbers(
        self, document: Document, from_number: int, to_number: int
    ) -> tuple[VersionDiff, DocumentVersion, DocumentVersion]:
        """Fetch or lazily compute the diff between two version numbers."""
        if from_number == to_number:
            raise ValidationAppError("from_version and to_version must differ.")
        from_version = self.versions.by_number(document.id, from_number)
        to_version = self.versions.by_number(document.id, to_number)
        existing = self.repo.by_pair(from_version.id, to_version.id)
        if existing is not None:
            return existing, from_version, to_version
        diff, _ = self.compute_and_store(document, from_version, to_version)
        return diff, from_version, to_version

    def _persist_node_map(
        self, from_version_id: str, to_version_id: str, result: DiffResult
    ) -> None:
        """Persist the complete old->new transition map for this diff.

        Includes UNCHANGED matches and reflow secondaries — the staleness
        resolver walks these maps across consecutive versions, so every old
        node must appear exactly once, mapped to its successor (or None).
        """
        if result.match_result is None:
            return
        key = diff_node_map_key(from_version_id, to_version_id)
        if self.store.get(key) is not None:
            return
        node_map: dict[str, dict] = {}
        for match in result.match_result.matches:
            if match.old is None:
                continue  # pure additions have no old-side key
            node_map[match.old.id] = {
                "to": match.new.id if match.new else None,
                "change": match.change_type.value,
                "sim": match.similarity,
                "note": match.note,
            }
        self.store.put(key, {"map": node_map})
