"""Caption detection and attachment to nearby figures/tables."""

from __future__ import annotations

from app.models.enums import NodeType
from app.parser.elements import Element
from app.utils.text import CAPTION_RE

_MAX_VERTICAL_GAP = 90.0


def _h_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0]))


def _v_gap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    if a[3] <= b[1]:
        return b[1] - a[3]
    if b[3] <= a[1]:
        return a[1] - b[3]
    return 0.0


def attach_captions(page_elements: list[Element]) -> None:
    """Convert caption-looking paragraphs and link them to targets in place.

    A paragraph starting with ``Figure N`` / ``Table N`` becomes a CAPTION.
    ``Figure`` captions bind to the nearest vertically-adjacent FIGURE with
    horizontal overlap; ``Table`` captions bind to the nearest TABLE.
    Unmatched captions are kept as standalone CAPTION elements.
    """
    figures = [e for e in page_elements if e.type is NodeType.FIGURE]
    tables = [e for e in page_elements if e.type is NodeType.TABLE]

    for element in page_elements:
        if element.type is not NodeType.PARAGRAPH:
            continue
        match = CAPTION_RE.match(element.text)
        if not match:
            continue
        element.type = NodeType.CAPTION
        element.label = f"{match.group('kind').rstrip('.').title()} {match.group('num')}"
        kind = match.group("kind").lower()
        pool = tables if kind.startswith("table") else figures
        if element.bbox is None:
            continue
        best: tuple[float, Element] | None = None
        for target in pool:
            if target.bbox is None:
                continue
            if _h_overlap(element.bbox, target.bbox) <= 0:
                continue
            gap = _v_gap(element.bbox, target.bbox)
            if gap <= _MAX_VERTICAL_GAP and (best is None or gap < best[0]):
                best = (gap, target)
        if best is not None:
            element.attached_eid = best[1].eid
            best[1].meta.setdefault("caption", element.text)
