"""Selection service: create and resolve version-pinned node sets."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import ConflictError, ValidationAppError
from app.core.logging import get_logger
from app.models import Node, NodeType, Selection, SelectionItem
from app.repositories.documents import VersionRepository
from app.repositories.nodes import NodeRepository
from app.repositories.selections import SelectionRepository
from app.schemas.selection import SelectionCreate, SelectionItemOut, SelectionOut
from app.services.adapters import section_path_of
from app.utils.text import truncate

logger = get_logger("services.selections")


class SelectionService:
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.repo = SelectionRepository(db)
        self.versions = VersionRepository(db)
        self.nodes = NodeRepository(db)

    def create(self, payload: SelectionCreate) -> Selection:
        version = self.versions.get(payload.version_id)
        if self.repo.by_name(version.document_id, payload.name) is not None:
            raise ConflictError(
                f"A selection named {payload.name!r} already exists for this "
                "document. Selection names are unique per document."
            )

        # Preserve caller order, drop duplicates.
        seen: set[str] = set()
        ordered_ids = [n for n in payload.node_ids if not (n in seen or seen.add(n))]

        nodes = {n.id: n for n in self.nodes.by_ids(ordered_ids)}
        missing = [nid for nid in ordered_ids if nid not in nodes]
        if missing:
            raise ValidationAppError(
                f"Unknown node ids: {missing[:5]}"
                + (" …" if len(missing) > 5 else "")
            )
        foreign = [nid for nid in ordered_ids if nodes[nid].version_id != version.id]
        if foreign:
            raise ValidationAppError(
                "All nodes must belong to the selection's version "
                f"({version.id}); these do not: {foreign[:5]}"
            )
        items_are_leaves = [
            nid for nid in ordered_ids if nodes[nid].node_type == NodeType.LIST_ITEM
        ]
        if items_are_leaves:
            raise ValidationAppError(
                "LIST_ITEM nodes cannot be selected directly — select their "
                f"parent LIST instead. Offending ids: {items_are_leaves[:5]}. "
                "(Individual items are not tracked across versions.)"
            )

        selection = Selection(
            document_id=version.document_id,
            version_id=version.id,
            name=payload.name,
            description=payload.description,
        )
        items = [
            SelectionItem(
                selection_id="",
                node_id=nid,
                position=idx,
                content_hash_snapshot=nodes[nid].content_hash,
                section_path_snapshot=section_path_of(nodes[nid]) or None,
            )
            for idx, nid in enumerate(ordered_ids)
        ]
        created = self.repo.create(selection, items)
        logger.info(
            "Selection %r created: %d nodes pinned to version %s",
            payload.name, len(items), version.id,
        )
        return created

    def to_out(self, selection: Selection, *, resolve: bool = False) -> SelectionOut:
        """Serialise, optionally resolving items to their exact pinned text."""
        node_map: dict[str, Node] = {}
        if resolve:
            node_map = {
                n.id: n
                for n in self.nodes.by_ids([i.node_id for i in selection.items])
            }
        items_out = []
        for item in selection.items:
            node = node_map.get(item.node_id)
            items_out.append(
                SelectionItemOut(
                    node_id=item.node_id,
                    position=item.position,
                    content_hash=item.content_hash_snapshot,
                    section_path=item.section_path_snapshot,
                    node_type=(
                        node.node_type.value
                        if node and hasattr(node.node_type, "value")
                        else (str(node.node_type) if node else None)
                    ),
                    label=node.label if node else None,
                    heading=(
                        truncate(node.text, 120)
                        if node and NodeType(node.node_type) in NodeType.heading_types()
                        else None
                    ),
                    text=node.text if node else None,
                )
            )
        out = SelectionOut(
            id=selection.id,
            document_id=selection.document_id,
            version_id=selection.version_id,
            name=selection.name,
            description=selection.description,
            created_at=selection.created_at,
            item_count=len(selection.items),
            items=items_out,
        )
        return out

    def suggest(
        self,
        version_id: str,
        *,
        min_score: float | None = None,
        max_nodes: int | None = None,
    ) -> list[dict]:
        """Heuristic helper: nodes worth selecting for QA generation.

        Convenience only — the assignment's flow is user-chosen selections;
        this endpoint just makes choosing faster by ranking testable nodes
        (requirement keywords, thresholds/units, tables, safety language).
        """
        from app.selection.engine import SelectionEngine
        from app.services.adapters import to_selectable

        self.versions.get(version_id)
        engine = SelectionEngine(
            min_score=(
                min_score
                if min_score is not None
                else self.settings.selection_min_score
            ),
            max_nodes=(
                max_nodes
                if max_nodes is not None
                else self.settings.selection_max_nodes
            ),
        )
        nodes = self.nodes.for_version(version_id)
        child_counts: dict[str, int] = {}
        for node in nodes:
            if node.parent_id:
                child_counts[node.parent_id] = child_counts.get(node.parent_id, 0) + 1
        scored = engine.select(
            [to_selectable(n, n_children=child_counts.get(n.id, 0)) for n in nodes]
        )
        return [
            {
                "node_id": s.node.id,
                "node_type": (
                    s.node.node_type.value
                    if hasattr(s.node.node_type, "value")
                    else str(s.node.node_type)
                ),
                "score": round(s.score, 3),
                "reasons": s.reasons,
                "excerpt": s.excerpt,
            }
            for s in scored
        ]
