"""Single-node detail, children, and cross-version change history."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import DB, Store, get_staleness_service
from app.models import Change, VersionDiff
from app.repositories.documents import VersionRepository
from app.repositories.nodes import NodeRepository
from app.schemas.node import (
    NodeChangeEntryOut,
    NodeChangesOut,
    NodeChildOut,
    NodeDetailOut,
)
from app.services.adapters import section_path_of
from app.services.staleness import StalenessService, severity_for
from app.traceability.resolver import resolve_node

router = APIRouter(prefix="/nodes", tags=["nodes"])

Staleness = Annotated[StalenessService, Depends(get_staleness_service)]


@router.get("/{node_id}", response_model=NodeDetailOut)
def get_node(
    node_id: str,
    db: DB,
    store: Store,
    include_content: bool = Query(
        default=True, description="Fetch table cell grid from the document store"
    ),
) -> NodeDetailOut:
    """Node by ID with children, full text, and content hash."""
    repo = NodeRepository(db)
    node = repo.get(node_id)
    detail = NodeDetailOut.model_validate(node)
    detail.section_path = section_path_of(node) or None
    detail.children = [NodeChildOut.model_validate(c) for c in repo.children_of(node_id)]
    key = (node.meta or {}).get("table_store_key")
    if include_content and key:
        payload = store.get(key)
        if payload:
            detail.table_rows = payload.get("rows")
    return detail


@router.get("/{node_id}/changes", response_model=NodeChangesOut)
def node_changes(node_id: str, db: DB, store: Store) -> NodeChangesOut:
    """Has this node changed across versions? With a lightweight summary.

    Combines two views: (a) the chain-walked status of this node versus
    the document's latest version, and (b) every stored diff record that
    touches the node (as old or new side), each carrying its word-level
    diff detail.
    """
    from sqlalchemy import or_, select

    node = NodeRepository(db).get(node_id)
    versions = VersionRepository(db)
    node_version = versions.get(node.version_id)
    ordered = versions.list_for_document(node_version.document_id)
    latest = ordered[-1] if ordered else None

    resolution = resolve_node(node_id, node.version_id, ordered, store)

    rows = db.execute(
        select(Change, VersionDiff)
        .join(VersionDiff, Change.diff_id == VersionDiff.id)
        .where(or_(Change.old_node_id == node_id, Change.new_node_id == node_id))
        .order_by(VersionDiff.created_at)
    ).all()
    numbers = {v.id: v.version_number for v in ordered}
    entries = [
        NodeChangeEntryOut(
            diff_id=change.diff_id,
            from_version_id=diff.from_version_id,
            to_version_id=diff.to_version_id,
            from_version_number=numbers.get(diff.from_version_id),
            to_version_number=numbers.get(diff.to_version_id),
            change_type=(
                change.change_type.value
                if hasattr(change.change_type, "value")
                else str(change.change_type)
            ),
            similarity=change.similarity,
            counterpart_node_id=(
                change.new_node_id
                if change.old_node_id == node_id
                else change.old_node_id
            ),
            detail=change.detail or {},
        )
        for change, diff in rows
    ]
    return NodeChangesOut(
        node_id=node_id,
        version_id=node.version_id,
        version_number=numbers.get(node.version_id),
        status_vs_latest=resolution.status.value,
        latest_version_id=latest.id if latest else None,
        latest_version_number=latest.version_number if latest else None,
        current_node_id=resolution.final_node_id,
        min_similarity=resolution.min_similarity,
        severity=severity_for(resolution.min_similarity),
        changed=resolution.status.value in ("modified", "removed"),
        hops=[
            {
                "from_version_id": h.from_version_id,
                "to_version_id": h.to_version_id,
                "change": h.change,
                "similarity": h.similarity,
                "note": h.note,
            }
            for h in resolution.hops
        ],
        changes=entries,
    )
