"""Hierarchy reconstruction: fold a flat element stream into a node tree.

A heading stack keeps parent/child relationships consistent even when
levels skip (e.g. a level-3 heading directly under a level-1 section).
Captions parent under the figure/table they annotate; list items parent
under their list.
"""

from __future__ import annotations

from app.core.logging import get_logger
from app.models.enums import NodeType
from app.parser.elements import Element, NodeDraft

logger = get_logger("parser.hierarchy")


def _draft_from(element: Element) -> NodeDraft:
    meta: dict[str, object] = dict(element.meta)
    if element.bbox is not None:
        meta["bbox"] = [round(v, 2) for v in element.bbox]
    if element.list_kind is not None:
        meta["list_kind"] = element.list_kind.value
    if element.size is not None:
        meta["font_size"] = round(element.size, 1)
    return NodeDraft(
        type=element.type,
        text=element.text,
        page_start=element.page,
        page_end=element.page,
        level=element.level,
        label=element.label,
        source=element.source,
        meta=meta,
        rows=element.rows or None,
    )


def build_tree(elements: list[Element], title_eid: int | None = None) -> list[NodeDraft]:
    """Build the document tree from reading-ordered elements.

    Args:
        elements: Classified elements in reading order across all pages.
        title_eid: Element id promoted to the document TITLE (level 0).

    Returns:
        Top-level :class:`NodeDraft` roots (usually a single TITLE node).
    """
    roots: list[NodeDraft] = []
    stack: list[tuple[int, NodeDraft]] = []  # (level, node)
    by_eid: dict[int, NodeDraft] = {}
    pending_captions: list[tuple[int, NodeDraft]] = []

    def attach(node: NodeDraft) -> None:
        if stack:
            parent = stack[-1][1]
            parent.children.append(node)
            parent.page_end = max(parent.page_end, node.page_end)
        else:
            roots.append(node)

    for element in elements:
        draft = _draft_from(element)
        by_eid[element.eid] = draft

        if element.eid == title_eid:
            draft.type = NodeType.TITLE
            draft.level = 0
            stack.clear()
            roots.append(draft)
            stack.append((0, draft))
            continue

        if element.type in (NodeType.SECTION, NodeType.SUBSECTION):
            level = element.level or 1
            draft.type = NodeType.SECTION if level <= 1 else NodeType.SUBSECTION
            draft.level = level
            while stack and stack[-1][0] >= level:
                stack.pop()
            attach(draft)
            stack.append((level, draft))
            continue

        if element.type is NodeType.LIST:
            for item_text in element.items:
                draft.children.append(
                    NodeDraft(
                        type=NodeType.LIST_ITEM,
                        text=item_text,
                        page_start=element.page,
                        page_end=element.page,
                        source=element.source,
                    )
                )
            attach(draft)
            continue

        if element.type is NodeType.CAPTION and element.attached_eid is not None:
            target = by_eid.get(element.attached_eid)
            if target is not None:
                target.children.append(draft)
                target.page_end = max(target.page_end, draft.page_end)
            else:
                pending_captions.append((element.attached_eid, draft))
            continue

        attach(draft)

    for target_eid, caption in pending_captions:
        target = by_eid.get(target_eid)
        (target.children if target is not None else roots).append(caption)

    # Propagate page_end up the tree.
    def _finalise(node: NodeDraft) -> int:
        for child in node.children:
            node.page_end = max(node.page_end, _finalise(child))
        return node.page_end

    for root in roots:
        _finalise(root)
    logger.debug("Hierarchy built: %d roots", len(roots))
    return roots
