"""Adapters projecting ORM rows into engine-facing dataclasses.

Keeps the matcher, diff, and selection engines free of any SQLAlchemy
knowledge — they operate on plain dataclasses and stay unit-testable in
isolation.
"""

from __future__ import annotations

from app.models import ListKind, Node, NodeType
from app.selection.engine import SelectableNode
from app.versioning.matcher import MatchableNode


def section_path_of(node: Node) -> str:
    """Human breadcrumb of ancestor headings, stored at ingest time."""
    return (node.meta or {}).get("section_path", "") or ""


def to_matchable(node: Node) -> MatchableNode:
    return MatchableNode(
        id=node.id,
        node_type=NodeType(node.node_type),
        content_hash=node.content_hash,
        text=node.text,
        label=node.label,
        section_path=section_path_of(node),
        seq=node.seq,
    )


def to_selectable(node: Node, *, n_children: int = 0) -> SelectableNode:
    meta = node.meta or {}
    kind_raw = meta.get("list_kind")
    return SelectableNode(
        id=node.id,
        node_type=NodeType(node.node_type),
        text=node.text,
        section_path=section_path_of(node),
        list_kind=ListKind(kind_raw) if kind_raw else None,
        n_items=n_children,
    )
