"""Ingestion service: the end-to-end pipeline for a new document version.

Steps (single transaction):
  resolve/create document → persist original file → duplicate guard →
  parse (layout + OCR) → persist node tree (hashes, paths, breadcrumbs) →
  archive parse tree & table grids in the document store → diff against
  the previous version → reconcile existing test cases (staleness).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import BinaryIO

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import ConflictError
from app.core.logging import get_logger
from app.db.document_store import DocumentStore, table_key, tree_key
from app.models import (
    ContentSource,
    Document,
    DocumentVersion,
    Node,
    NodeType,
    TestCaseStatus,
)
from app.parser.elements import NodeDraft, ParsedDocument
from app.parser.pdf_parser import PDFParser
from app.repositories.documents import DocumentRepository, VersionRepository
from app.repositories.nodes import NodeRepository
from app.repositories.test_cases import TestCaseRepository
from app.services.diffs import DiffService
from app.services.storage import FileStorage
from app.utils.ids import new_id, slugify
from app.versioning.hasher import node_content_hash

logger = get_logger("services.ingestion")


@dataclass(slots=True)
class IngestOutcome:
    document: Document
    version: DocumentVersion
    node_counts: dict[str, int]
    title: str | None
    diff_summary: dict[str, int] | None = None
    reconciliation: dict[str, int] | None = None
    warnings: list[str] = field(default_factory=list)


class IngestionService:
    def __init__(
        self,
        db: Session,
        settings: Settings,
        store: DocumentStore,
        parser: PDFParser,
        storage: FileStorage,
    ) -> None:
        self.db = db
        self.settings = settings
        self.store = store
        self.parser = parser
        self.storage = storage
        self.documents = DocumentRepository(db)
        self.versions = VersionRepository(db)
        self.nodes = NodeRepository(db)
        self.test_cases = TestCaseRepository(db)
        self.diffs = DiffService(db, settings, store)

    # ------------------------------------------------------------------ API
    def ingest(
        self,
        *,
        stream: BinaryIO,
        file_name: str,
        document_id: str | None = None,
        document_name: str | None = None,
        label: str | None = None,
        force: bool = False,
    ) -> IngestOutcome:
        """Ingest one PDF as a new version of a (possibly new) document."""
        document = self._resolve_document(document_id, document_name, file_name)
        path, sha256, size = self.storage.save_pdf(document.id, stream)

        duplicate = self.versions.find_by_sha(document.id, sha256)
        if duplicate and not (force or self.settings.allow_duplicate_versions):
            path.unlink(missing_ok=True)
            raise ConflictError(
                f"Identical content already ingested as version "
                f"{duplicate.version_number}. Pass force=true to ingest anyway.",
                detail={"existing_version_id": duplicate.id},
            )

        parsed = self.parser.parse(path)
        previous = self.versions.latest_for_document(document.id)
        version = self.versions.create(
            document_id=document.id,
            version_number=self.versions.next_version_number(document.id),
            label=label,
            file_name=file_name,
            file_path=str(path),
            file_sha256=sha256,
            file_size=size,
            page_count=parsed.page_count,
            ocr_page_count=len(parsed.ocr_pages),
            parser_meta={
                "font_profile": parsed.font_profile,
                "ocr_pages": parsed.ocr_pages,
                "warnings": parsed.warnings,
            },
        )
        self._persist_nodes(version, parsed)
        self.store.put(tree_key(version.id), self._tree_payload(parsed))

        outcome = IngestOutcome(
            document=document,
            version=version,
            node_counts=self.nodes.counts_by_type(version.id),
            title=parsed.title,
            warnings=list(parsed.warnings),
        )
        if previous is not None:
            outcome.diff_summary, outcome.reconciliation = self._diff_and_reconcile(
                document, previous, version
            )
        logger.info(
            "Ingested %s as %s v%d (%d nodes)",
            file_name, document.slug, version.version_number,
            sum(outcome.node_counts.values()),
        )
        return outcome

    # ------------------------------------------------------------- internals
    def _resolve_document(
        self, document_id: str | None, name: str | None, file_name: str
    ) -> Document:
        if document_id:
            return self.documents.get(document_id)
        resolved_name = name or file_name.rsplit(".", 1)[0]
        slug = slugify(resolved_name)
        existing = self.documents.get_by_slug(slug)
        if existing is not None:
            return existing
        return self.documents.create(name=resolved_name, slug=slug, description=None)

    def _persist_nodes(self, version: DocumentVersion, parsed: ParsedDocument) -> None:
        rows: list[Node] = []
        seq_counter = {"seq": 0}

        def walk(
            draft: NodeDraft,
            parent: Node | None,
            sibling_index: int,
            breadcrumb: list[str],
        ) -> None:
            seq_counter["seq"] += 1
            node_id = new_id()
            path = (f"{parent.path}." if parent else "") + f"{sibling_index:04d}"
            meta = dict(draft.meta)
            meta["section_path"] = " > ".join(breadcrumb)
            if draft.rows:
                key = table_key(version.id, node_id)
                self.store.put(key, {"rows": draft.rows})
                meta["table_store_key"] = key
            node = Node(
                id=node_id,
                version_id=version.id,
                parent_id=parent.id if parent else None,
                node_type=draft.type,
                level=draft.level,
                seq=seq_counter["seq"],
                path=path,
                label=draft.label,
                text=draft.text,
                meta=meta,
                page_start=draft.page_start,
                page_end=draft.page_end,
                source=ContentSource(draft.source),
                content_hash=node_content_hash(draft.type, draft.text),
            )
            rows.append(node)
            child_breadcrumb = breadcrumb
            if draft.type in NodeType.heading_types():
                display = f"{draft.label} {draft.text}".strip() if draft.label else draft.text
                child_breadcrumb = breadcrumb + [display]
            for index, child in enumerate(draft.children, start=1):
                walk(child, node, index, child_breadcrumb)

        for index, root in enumerate(parsed.roots, start=1):
            walk(root, None, index, [])
        self.nodes.bulk_add(rows)

    @staticmethod
    def _tree_payload(parsed: ParsedDocument) -> dict[str, object]:
        def encode(draft: NodeDraft) -> dict[str, object]:
            return {
                "type": draft.type.value,
                "level": draft.level,
                "label": draft.label,
                "text": draft.text,
                "pages": [draft.page_start, draft.page_end],
                "source": draft.source.value,
                "children": [encode(child) for child in draft.children],
            }

        return {
            "title": parsed.title,
            "page_count": parsed.page_count,
            "ocr_pages": parsed.ocr_pages,
            "roots": [encode(root) for root in parsed.roots],
        }

    def _diff_and_reconcile(
        self,
        document: Document,
        previous: DocumentVersion,
        current: DocumentVersion,
    ) -> tuple[dict[str, int], dict[str, int]]:
        """Diff consecutive versions, then refresh materialised case flags.

        The refresh resolves every non-retired case's source nodes from
        their ORIGIN version to the just-ingested version by walking the
        stored transition maps — multi-hop, so cases generated against v1
        stay correctly classified when v3, v4, ... arrive. The same
        resolver backs the retrieval-time staleness endpoint, keeping the
        cheap flag and the authoritative check consistent by construction.
        """
        from app.traceability.resolver import ResolutionStatus, resolve_node

        diff_row, _ = self.diffs.compute_and_store(document, previous, current)

        ordered = self.versions.list_for_document(document.id)
        stats = {"active": 0, "stale": 0, "orphaned": 0, "unknown": 0}
        for case in self.test_cases.evaluable_for_document(document.id):
            statuses: list[ResolutionStatus] = []
            worst_sim: float | None = None
            reasons: list[str] = []
            for link in case.source_nodes:
                resolution = resolve_node(
                    link.node_id, case.origin_version_id, ordered, self.store
                )
                statuses.append(resolution.status)
                if resolution.min_similarity is not None:
                    worst_sim = (
                        resolution.min_similarity
                        if worst_sim is None
                        else min(worst_sim, resolution.min_similarity)
                    )
                if resolution.status is ResolutionStatus.MODIFIED:
                    reasons.append(
                        f"source node {link.node_id[:8]} "
                        f"({link.section_path_snapshot or 'unknown section'}) "
                        f"modified, similarity {resolution.min_similarity}"
                    )
                elif resolution.status is ResolutionStatus.REMOVED:
                    reasons.append(
                        f"source node {link.node_id[:8]} "
                        f"({link.section_path_snapshot or 'unknown section'}) "
                        "no longer exists"
                    )

            if not statuses or any(
                s is ResolutionStatus.UNKNOWN for s in statuses
            ):
                stats["unknown"] += 1
                continue  # refuse to guess; keep the previous flag
            if all(s is ResolutionStatus.REMOVED for s in statuses):
                case.status = TestCaseStatus.ORPHANED
                case.stale_reason = "; ".join(reasons)[:1000]
                stats["orphaned"] += 1
            elif any(
                s in (ResolutionStatus.MODIFIED, ResolutionStatus.REMOVED)
                for s in statuses
            ):
                case.status = TestCaseStatus.STALE
                case.stale_reason = "; ".join(reasons)[:1000]
                stats["stale"] += 1
            else:
                case.status = TestCaseStatus.ACTIVE
                case.stale_reason = None
                stats["active"] += 1
            case.checked_against_version_id = current.id
        self.db.flush()
        logger.info(
            "Reconciled cases after v%d ingest: %s",
            current.version_number, stats,
        )
        return dict(diff_row.summary), stats
