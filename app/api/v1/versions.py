"""Version-scoped browse resources: detail, nodes, tree, suggestions."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import DB, get_document_service, get_selection_service
from app.api.pagination import PageParam, SizeParam, to_page
from app.models import Node, NodeType
from app.repositories.documents import VersionRepository
from app.repositories.nodes import NodeRepository
from app.schemas.common import Page
from app.schemas.document import VersionDetailOut
from app.schemas.generation import SelectionSuggestionOut
from app.schemas.node import NodeOut, NodeTreeOut
from app.services.documents import DocumentService
from app.services.selections import SelectionService

router = APIRouter(prefix="/versions", tags=["versions"])

Docs = Annotated[DocumentService, Depends(get_document_service)]
Selections = Annotated[SelectionService, Depends(get_selection_service)]


@router.get("/{version_id}", response_model=VersionDetailOut)
def get_version(version_id: str, docs: Docs) -> VersionDetailOut:
    version = VersionRepository(docs.db).get(version_id)
    return docs.version_detail(version)


@router.get("/{version_id}/nodes", response_model=Page[NodeOut])
def list_nodes(
    version_id: str,
    db: DB,
    node_type: NodeType | None = None,
    parent_id: str | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    page: PageParam = 1,
    size: SizeParam = 50,
) -> Page[NodeOut]:
    """Flat, filterable listing of a version's structural nodes."""
    VersionRepository(db).get(version_id)
    result = NodeRepository(db).search(
        version_id, node_type=node_type, query=q,
        parent_id=parent_id, page=page, size=size,
    )
    return to_page(result, NodeOut)


@router.get("/{version_id}/tree", response_model=list[NodeTreeOut])
def get_tree(version_id: str, db: DB) -> list[NodeTreeOut]:
    """Full reconstructed hierarchy of the version."""
    VersionRepository(db).get(version_id)
    nodes = NodeRepository(db).for_version(version_id)
    children: dict[str | None, list[Node]] = {}
    for node in nodes:
        children.setdefault(node.parent_id, []).append(node)

    def build(node: Node) -> NodeTreeOut:
        return NodeTreeOut(
            id=node.id,
            node_type=NodeType(node.node_type),
            level=node.level,
            label=node.label,
            text=node.text,
            page_start=node.page_start,
            page_end=node.page_end,
            children=[build(child) for child in children.get(node.id, [])],
        )

    return [build(root) for root in children.get(None, [])]


@router.get(
    "/{version_id}/selection-suggestions",
    response_model=list[SelectionSuggestionOut],
)
def selection_suggestions(
    version_id: str,
    service: Selections,
    min_score: Annotated[float | None, Query(ge=0.0, le=1.0)] = None,
    max_nodes: Annotated[int | None, Query(ge=1, le=100)] = None,
) -> list[SelectionSuggestionOut]:
    """Convenience ranking of nodes worth putting into a selection."""
    return [
        SelectionSuggestionOut(**item)
        for item in service.suggest(
            version_id, min_score=min_score, max_nodes=max_nodes
        )
    ]
